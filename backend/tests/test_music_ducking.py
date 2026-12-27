import tempfile
import unittest
from pathlib import Path
from unittest import mock

from app.models import database
from app.providers.audio_provider import MockAudioProvider
from app.providers.image_provider import MockImageProvider
from app.services.video_assembler import (
    assemble_final_video,
    build_music_filter_graph,
    check_ffmpeg_available,
    render_scene_clip,
)


class TestMusicDucking(unittest.TestCase):
    def test_music_settings_db_and_filter_graph(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "test.db"
            with mock.patch.object(database, "DB_PATH", db_path):
                database.init_db()
                database.upsert_project("p1", "Music Project", "anime")
                updated = database.update_project_music_settings(
                    "p1",
                    music_volume=0.35,
                    music_start_sec=2.0,
                    music_end_sec=20.0,
                    music_fade_in_sec=1.0,
                    music_fade_out_sec=2.0,
                    music_loop=False,
                    music_ducking_enabled=True,
                    music_duck_amount=0.8,
                )
                self.assertAlmostEqual(updated["music_volume"], 0.35)
                self.assertAlmostEqual(updated["music_start_sec"], 2.0)
                self.assertAlmostEqual(updated["music_end_sec"], 20.0)
                self.assertFalse(updated["music_loop"])
                self.assertTrue(updated["music_ducking_enabled"])

        fc_duck = build_music_filter_graph(
            total_duration=10.0,
            music_volume=0.35,
            music_start_sec=2.0,
            music_end_sec=20.0,
            music_fade_in_sec=1.0,
            music_fade_out_sec=2.0,
            ducking_enabled=True,
            duck_amount=0.8,
        )
        self.assertIn("atrim=start=2.000:end=20.000", fc_duck)
        self.assertIn("afade=t=in:st=0:d=1.000", fc_duck)
        self.assertIn("afade=t=out:st=8.000:d=2.000", fc_duck)
        self.assertIn("sidechaincompress=", fc_duck)
        self.assertIn("normalize=0", fc_duck)

        fc_flat = build_music_filter_graph(total_duration=10.0, ducking_enabled=False)
        self.assertNotIn("sidechaincompress", fc_flat)
        self.assertIn("normalize=0", fc_flat)

    @unittest.skipUnless(check_ffmpeg_available(), "FFmpeg not available")
    def test_real_export_with_ducked_music_and_missing_music_warning(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            kf = Path(MockImageProvider().generate_keyframe("Hero", str(tdir / "kf.png")))
            if kf.suffix.lower() != ".png":
                self.skipTest("FFmpeg PNG unavailable")
            clip = tdir / "clip.mp4"
            r = render_scene_clip(str(kf), str(clip), duration_seconds=2.5)
            self.assertTrue(r["rendered"])
            dlg = tdir / "dlg.wav"
            music = tdir / "music.wav"
            MockAudioProvider().generate_narration("One two three four five", str(dlg))
            MockAudioProvider().generate_narration("Background music tone sample here", str(music))

            out_ok = tdir / "final_duck.mp4"
            res = assemble_final_video(
                scenes=[{"scene_number": 1, "clip_path": str(clip), "audio_path": str(dlg)}],
                output_path=str(out_ok),
                music_path=str(music),
                music_volume=0.35,
                music_fade_in_sec=0.3,
                music_fade_out_sec=0.5,
                music_ducking_enabled=True,
                music_duck_amount=0.7,
            )
            self.assertTrue(res["assembled"], res.get("message"))
            self.assertTrue(res["music_mixed"])
            self.assertTrue(res["music_ducking_enabled"])
            self.assertTrue(out_ok.is_file() and out_ok.stat().st_size > 0)

            out_warn = tdir / "final_warn.mp4"
            res_warn = assemble_final_video(
                scenes=[{"scene_number": 1, "clip_path": str(clip), "audio_path": str(dlg)}],
                output_path=str(out_warn),
                music_path=str(tdir / "missing.mp3"),
            )
            self.assertTrue(res_warn["assembled"])
            self.assertFalse(res_warn["music_mixed"])
            self.assertIn("missing", res_warn.get("music_warning", "").lower())


if __name__ == "__main__":
    unittest.main()
