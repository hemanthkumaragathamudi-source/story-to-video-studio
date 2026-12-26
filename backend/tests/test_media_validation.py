import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from app.main import validate_image_bytes
from app.providers.image_provider import MockImageProvider
from app.services.video_assembler import render_scene_clip


class TestMediaValidation(unittest.TestCase):
    def test_validate_image_bytes_accepts_valid_headers(self) -> None:
        ok, _ = validate_image_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 16, ".png")
        self.assertTrue(ok)
        ok, _ = validate_image_bytes(b"\xff\xd8\xff\xe0" + b"\x00" * 16, ".jpg")
        self.assertTrue(ok)
        ok, _ = validate_image_bytes(b"\xff\xd8\xff\xe1" + b"\x00" * 16, ".jpeg")
        self.assertTrue(ok)

    def test_validate_image_bytes_rejects_empty_and_fake(self) -> None:
        ok, reason = validate_image_bytes(b"", ".png")
        self.assertFalse(ok)
        self.assertIn("empty", reason.lower())

        ok, reason = validate_image_bytes(b"hello world", ".png")
        self.assertFalse(ok)
        self.assertIn("png", reason.lower())

        ok, reason = validate_image_bytes(b"\x89PNG\r\n\x1a\n", ".jpg")
        self.assertFalse(ok)
        self.assertIn("jpeg", reason.lower())

    def test_mock_image_provider_falls_back_to_svg_without_ffmpeg(self) -> None:
        provider = MockImageProvider()
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "scene_1.png"
            with mock.patch("app.providers.image_provider.shutil.which", return_value=None):
                saved = Path(provider.generate_keyframe("A quiet city", str(target)))
            self.assertEqual(saved.suffix, ".svg")
            self.assertTrue(saved.is_file())
            self.assertIn("<svg", saved.read_text(encoding="utf-8"))

    @unittest.skipUnless(shutil.which("ffmpeg"), "FFmpeg required for mock PNG render test")
    def test_mock_image_provider_generates_png_and_renders_mp4(self) -> None:
        provider = MockImageProvider()
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            png_path = tmp_dir / "scene_1.png"
            saved = Path(
                provider.generate_keyframe(
                    "Rain falling over neon rooftops",
                    str(png_path),
                    character_descriptions=["Hero: black coat"],
                    style_label="MANHWA",
                )
            )
            self.assertEqual(saved.suffix, ".png")
            data = saved.read_bytes()
            self.assertTrue(data.startswith(b"\x89PNG\r\n\x1a\n"))

            mp4_path = tmp_dir / "scene_1.mp4"
            res = render_scene_clip(str(saved), str(mp4_path), duration_seconds=2)
            self.assertTrue(res["rendered"], res)
            self.assertTrue(mp4_path.is_file())
            self.assertGreater(mp4_path.stat().st_size, 0)

    @unittest.skipUnless(shutil.which("ffmpeg"), "FFmpeg required for legacy SVG test")
    def test_legacy_svg_returns_svg_not_supported_when_undecodable(self) -> None:
        provider = MockImageProvider()
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            svg_path = tmp_dir / "scene_1.svg"
            provider.generate_keyframe("Legacy card", str(svg_path))
            res = render_scene_clip(str(svg_path), str(tmp_dir / "scene_1.mp4"), 2)
            # If this FFmpeg build lacks librsvg, verify clean svg_not_supported status.
            if not res["rendered"]:
                self.assertEqual(res["status"], "svg_not_supported")


if __name__ == "__main__":
    unittest.main()
