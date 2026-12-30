import io
import json
import math
import shutil
import subprocess
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

from app.services import scene_splitter, vision_analyzer
from app.services.video_assembler import assemble_final_video, render_scene_clip


class _FakeHttpResponse:
    def __init__(self, payload: dict) -> None:
        self._bytes = json.dumps(payload).encode("utf-8")

    def read(self) -> bytes:
        return self._bytes

    def __enter__(self) -> "_FakeHttpResponse":
        return self

    def __exit__(self, *args: object) -> None:
        return None


def _http_error(code: int, message: str) -> urllib.error.HTTPError:
    return urllib.error.HTTPError(
        url="https://example.com",
        code=code,
        msg=message,
        hdrs=None,  # type: ignore[arg-type]
        fp=io.BytesIO(message.encode("utf-8")),
    )


class TestErrorHandling(unittest.TestCase):
    def test_export_timeout_preserves_existing_final_mp4(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            clip = tmp_dir / "scene_1.mp4"
            clip.write_bytes(b"valid-clip-placeholder")
            final_mp4 = tmp_dir / "final.mp4"
            final_mp4.write_bytes(b"ORIGINAL-FINAL-VIDEO")

            with (
                mock.patch("app.services.video_assembler.shutil.which", return_value="ffmpeg"),
                mock.patch(
                    "app.services.video_assembler.probe_media_duration",
                    return_value=3.0,
                ),
                mock.patch(
                    "app.services.video_assembler.subprocess.run",
                    side_effect=subprocess.TimeoutExpired(cmd="ffmpeg", timeout=180),
                ),
            ):
                res = assemble_final_video(
                    [{"scene_number": 1, "clip_path": str(clip)}],
                    str(final_mp4),
                )

            self.assertFalse(res["assembled"])
            self.assertEqual(res["status"], "timeout")
            self.assertEqual(final_mp4.read_bytes(), b"ORIGINAL-FINAL-VIDEO")

    def test_render_file_locked_returns_clean_status(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            kf = tmp_dir / "kf.png"
            kf.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 16)
            out = tmp_dir / "scene_1.mp4"

            def fake_run(cmd, **_kwargs):
                # Last argument is tmp_target.
                Path(cmd[-1]).write_bytes(b"fake-mp4-data")
                return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

            with (
                mock.patch("app.services.video_assembler.shutil.which", return_value="ffmpeg"),
                mock.patch("app.services.video_assembler.subprocess.run", side_effect=fake_run),
                mock.patch("app.services.video_assembler.os.replace", side_effect=PermissionError("locked")),
            ):
                res = render_scene_clip(str(kf), str(out), 3)

            self.assertFalse(res["rendered"])
            self.assertEqual(res["status"], "file_locked")

    def test_parse_ai_scenes_malformed_inner_json_raises_value_error(self) -> None:
        with self.assertRaises(ValueError):
            scene_splitter._parse_ai_scenes("Here is output: [not: valid, json]", "anime")

    def test_scene_splitter_gemini_fallback_and_key_redaction(self) -> None:
        secret = "SUPER_SECRET_GEMINI_KEY_12345"
        good_payload = {
            "candidates": [
                {
                    "content": {
                        "parts": [
                            {
                                "text": json.dumps(
                                    [
                                        {
                                            "scene_number": 1,
                                            "title": "Start",
                                            "narration": "A hero awakens.",
                                            "visual_prompt": "anime sunrise",
                                            "camera_angle": "wide shot",
                                            "duration_seconds": 5,
                                        }
                                    ]
                                )
                            }
                        ]
                    }
                }
            ]
        }

        calls: list[str] = []

        def fake_urlopen(req, timeout=25):
            calls.append(req.full_url)
            if len(calls) == 1:
                err = _http_error(404, f"Model missing for key {secret}")
                self.addCleanup(err.close)
                raise err
            return _FakeHttpResponse(good_payload)

        with (
            mock.patch.object(scene_splitter.urllib.request, "urlopen", side_effect=fake_urlopen),
            mock.patch.object(scene_splitter.time, "sleep", return_value=None),
        ):
            scenes, provider = scene_splitter.split_story_with_ai(
                "A hero awakens.",
                style="anime",
                gemini_key=secret,
            )

        self.assertEqual(provider, "gemini")
        self.assertEqual(len(scenes), 1)
        self.assertGreaterEqual(len(calls), 2)

        # Persistent errors must raise ValueError with redacted key.
        def always_fail(req, timeout=25):
            err = _http_error(503, f"Overloaded for {secret}")
            self.addCleanup(err.close)
            raise err

        with (
            mock.patch.object(scene_splitter.urllib.request, "urlopen", side_effect=always_fail),
            mock.patch.object(scene_splitter.time, "sleep", return_value=None),
            self.assertRaises(ValueError) as ctx,
        ):
            scene_splitter.split_story_with_ai("Hi", gemini_key=secret)

        self.assertNotIn(secret, str(ctx.exception))
        self.assertIn("[REDACTED]", str(ctx.exception))

    def test_vision_analyzer_timeout_falls_back_and_redacts_key(self) -> None:
        secret = "SUPER_SECRET_VISION_KEY_999"
        calls: list[str] = []

        def always_timeout(req, timeout=25):
            calls.append(req.full_url)
            raise TimeoutError(f"Timed out with {secret}")

        with (
            mock.patch.object(vision_analyzer.urllib.request, "urlopen", side_effect=always_timeout),
            self.assertRaises(ValueError) as ctx,
        ):
            vision_analyzer.analyze_manhwa_panel(
                image_bytes=b"\x89PNG\r\n\x1a\n" + b"\x00" * 16,
                mime_type="image/png",
                gemini_key=secret,
            )

        self.assertEqual(len(calls), len(vision_analyzer.GEMINI_FALLBACK_MODELS))
        self.assertNotIn(secret, str(ctx.exception))
        self.assertIn("[REDACTED]", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
