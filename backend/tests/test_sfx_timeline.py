import tempfile
import unittest
from pathlib import Path
from unittest import mock

from app.models import database
from app.providers.audio_provider import MockAudioProvider
from app.providers.image_provider import MockImageProvider
from app.services.video_assembler import (
    assemble_final_video,
    check_ffmpeg_available,
    mix_sfx_events_into_segment,
    render_scene_clip,
)
import shutil


class TestSfxTimeline(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_dir = Path(self._tmp.name)
        self.db_path = self.tmp_dir / "test.db"
        self._p_db = mock.patch.object(database, "DB_PATH", self.db_path)
        self._p_db.start()
        database.init_db()
        database.upsert_project("p1", "SFX Project", "anime")
        database.append_scene(
            "p1",
            {
                "scene_number": 1,
                "title": "Rainy Door",
                "narration": "A knock at the door.",
                "visual_prompt": "Doorway",
                "camera_angle": "medium",
                "duration_seconds": 3,
            },
        )

    def tearDown(self) -> None:
        self._p_db.stop()
        self._tmp.cleanup()

    def test_sfx_event_crud(self) -> None:
        ev = database.add_sfx_event(
            "p1",
            1,
            "storage/projects/p1/sfx/sfx_1.wav",
            original_filename="door.wav",
            category="door",
            label="Knock",
            start_seconds=1.2,
            volume=0.8,
            fade_in_sec=0.1,
            fade_out_sec=0.2,
        )
        self.assertEqual(ev["category"], "door")
        self.assertAlmostEqual(ev["start_seconds"], 1.2)
        updated = database.update_sfx_event("p1", ev["id"], start_seconds=0.5, volume=0.5)
        self.assertAlmostEqual(updated["start_seconds"], 0.5)
        self.assertEqual(len(database.list_sfx_events("p1", scene_number=1)), 1)
        self.assertIsNotNone(database.delete_sfx_event("p1", ev["id"]))
        self.assertEqual(len(database.list_sfx_events("p1")), 0)

    @unittest.skipUnless(check_ffmpeg_available(), "FFmpeg not available")
    def test_real_ffmpeg_sfx_timeline_mixing(self) -> None:
        kf = Path(MockImageProvider().generate_keyframe("Rain", str(self.tmp_dir / "kf.png")))
        if kf.suffix.lower() != ".png":
            self.skipTest("FFmpeg PNG unavailable")
        clip = self.tmp_dir / "clip.mp4"
        render_scene_clip(str(kf), str(clip), duration_seconds=3.0)
        dlg = self.tmp_dir / "dlg.wav"
        sfx1 = self.tmp_dir / "rain.wav"
        sfx2 = self.tmp_dir / "door.wav"
        MockAudioProvider().generate_narration("Dialog line here", str(dlg))
        MockAudioProvider().generate_narration("Rain sound", str(sfx1))
        MockAudioProvider().generate_narration("Door knock", str(sfx2))

        out_mp4 = self.tmp_dir / "final_sfx.mp4"
        res = assemble_final_video(
            scenes=[
                {
                    "scene_number": 1,
                    "clip_path": str(clip),
                    "audio_path": str(dlg),
                    "sfx_events": [
                        {"file_path": str(sfx1), "start_seconds": 0.0, "volume": 0.4, "fade_in_sec": 0.1},
                        {"file_path": str(sfx2), "start_seconds": 1.0, "volume": 0.8},
                    ],
                }
            ],
            output_path=str(out_mp4),
        )
        self.assertTrue(res["assembled"], res.get("message"))
        self.assertTrue(res["segments"][0]["sfx_mixed"])
        self.assertTrue(out_mp4.is_file() and out_mp4.stat().st_size > 0)


if __name__ == "__main__":
    unittest.main()
