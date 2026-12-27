import tempfile
import unittest
from pathlib import Path

from app.providers.audio_provider import MockAudioProvider
from app.providers.image_provider import MockImageProvider
from app.services.video_assembler import (
    assemble_final_video,
    check_ffmpeg_available,
    render_scene_clip,
    validate_exported_video,
)


class TestExportValidation(unittest.TestCase):
    def test_missing_and_empty_file_fail(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            rep_missing = validate_exported_video(tdir / "nope.mp4")
            self.assertFalse(rep_missing["passed"])

            empty = tdir / "empty.mp4"
            empty.write_bytes(b"")
            rep_empty = validate_exported_video(empty)
            self.assertFalse(rep_empty["passed"])

    @unittest.skipUnless(check_ffmpeg_available(), "FFmpeg not available")
    def test_validate_real_mp4_and_subtitle_warnings(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            kf = Path(MockImageProvider().generate_keyframe("Val", str(tdir / "kf.png")))
            if kf.suffix.lower() != ".png":
                self.skipTest("FFmpeg PNG unavailable")
            clip = tdir / "clip.mp4"
            render_scene_clip(str(kf), str(clip), duration_seconds=2.0)
            audio = tdir / "a.wav"
            MockAudioProvider().generate_narration("Validation sample audio", str(audio))
            out = tdir / "final.mp4"
            res = assemble_final_video(
                [{"scene_number": 1, "clip_path": str(clip), "audio_path": str(audio)}],
                str(out),
                export_resolution="1280x720",
                export_fps=24,
            )
            self.assertTrue(res["assembled"])

            rep_ok = validate_exported_video(
                out,
                expected_resolution="1280x720",
                expected_duration=2.0,
                cues=[{"start_seconds": 0.0, "end_seconds": 1.5}],
            )
            self.assertTrue(rep_ok["passed"], rep_ok["errors"])
            self.assertEqual(rep_ok["decode_check"], "passed")
            self.assertEqual(rep_ok["video"]["width"], 1280)
            self.assertEqual(rep_ok["audio"]["codec"], "aac")

            rep_warn = validate_exported_video(
                out,
                cues=[
                    {"start_seconds": 0.0, "end_seconds": 2.0},
                    {"start_seconds": 1.0, "end_seconds": 99.0},
                ],
            )
            self.assertTrue(rep_warn["passed"])
            self.assertEqual(rep_warn["subtitle_checks"]["overlaps"], 1)
            self.assertEqual(rep_warn["subtitle_checks"]["out_of_bounds"], 1)


if __name__ == "__main__":
    unittest.main()
