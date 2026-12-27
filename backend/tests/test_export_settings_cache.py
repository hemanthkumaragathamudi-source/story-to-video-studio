import tempfile
import unittest
from pathlib import Path
from unittest import mock

from app.models import database
from app.providers.image_provider import MockImageProvider
from app.services.video_assembler import (
    assemble_final_video,
    check_ffmpeg_available,
    dynamic_ffmpeg_timeout,
    render_scene_clip,
)


class TestExportSettingsAndCache(unittest.TestCase):
    def test_export_settings_persistence_and_timeout_scaling(self) -> None:
        self.assertEqual(dynamic_ffmpeg_timeout(10), 180)
        self.assertEqual(dynamic_ffmpeg_timeout(200), 500)
        self.assertEqual(dynamic_ffmpeg_timeout(5000), 1800)

        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "test.db"
            with mock.patch.object(database, "DB_PATH", db_path):
                database.init_db()
                database.upsert_project("p1", "Export Project", "anime")
                upd = database.update_project_export_settings(
                    "p1",
                    export_resolution="1920x1080",
                    export_fps=30,
                    export_crf=10,  # clamped to 18
                    export_audio_bitrate="192k",
                    subtitle_mode="burn_in",
                    subtitle_style={"font_size": 48},
                )
                self.assertEqual(upd["export_resolution"], "1920x1080")
                self.assertEqual(upd["export_fps"], 30)
                self.assertEqual(upd["export_crf"], 18)
                self.assertEqual(upd["export_audio_bitrate"], "192k")
                self.assertEqual(upd["subtitle_mode"], "burn_in")
                self.assertEqual(upd["subtitle_style"]["font_size"], 48)

    @unittest.skipUnless(check_ffmpeg_available(), "FFmpeg not available")
    def test_incremental_segment_cache_reuses_unchanged_scene(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            kf = Path(MockImageProvider().generate_keyframe("Cache", str(tdir / "kf.png")))
            if kf.suffix.lower() != ".png":
                self.skipTest("FFmpeg PNG unavailable")
            clip = tdir / "clip.mp4"
            render_scene_clip(str(kf), str(clip), duration_seconds=1.5)
            out_mp4 = tdir / "exports" / "final.mp4"
            scenes = [{"scene_number": 1, "clip_path": str(clip)}]

            r1 = assemble_final_video(scenes, str(out_mp4), use_segment_cache=True)
            self.assertTrue(r1["assembled"])
            self.assertEqual(r1["cached_segments"], 0)

            r2 = assemble_final_video(scenes, str(out_mp4), use_segment_cache=True)
            self.assertTrue(r2["assembled"])
            self.assertEqual(r2["cached_segments"], 1)


if __name__ == "__main__":
    unittest.main()
