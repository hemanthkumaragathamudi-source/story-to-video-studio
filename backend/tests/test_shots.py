import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from app.models import database
from app.providers.image_provider import MockImageProvider
from app.services.video_assembler import (
    _build_zoompan_filter,
    probe_media_duration,
    render_shots_to_scene_clip,
)


class TestShots(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_dir = Path(self._tmp.name)
        self.db_path = self.tmp_dir / "test.db"
        self._p_db = mock.patch.object(database, "DB_PATH", self.db_path)
        self._p_db.start()
        database.init_db()
        database.upsert_project("p1", "Shots Project", "anime")
        self.scene = database.append_scene(
            "p1",
            {
                "scene_number": 1,
                "title": "Action",
                "narration": "Run!",
                "visual_prompt": "Rooftop chase",
                "camera_angle": "wide shot",
                "duration_seconds": 5,
            },
        )

    def tearDown(self) -> None:
        self._p_db.stop()
        self._tmp.cleanup()

    def test_shot_crud_reorder_and_invalidation(self) -> None:
        database.update_project_final_video("p1", "exports/final.mp4")
        sh1 = database.add_shot("p1", self.scene["id"], description="Start", camera_movement="zoom_in")
        sh2 = database.add_shot("p1", self.scene["id"], description="Mid", camera_movement="pan_left", transition="fade")
        self.assertEqual([sh1["shot_number"], sh2["shot_number"]], [1, 2])
        self.assertTrue(database.get_project("p1")["export_stale"])

        reordered = database.reorder_shots("p1", self.scene["id"], [sh2["id"], sh1["id"]])
        self.assertEqual([s["description"] for s in reordered], ["Mid", "Start"])

        updated = database.update_shot("p1", sh1["id"], camera_movement="zoom_out", duration_seconds=4.5)
        self.assertEqual(updated["camera_movement"], "zoom_out")
        self.assertEqual(updated["duration_seconds"], 4.5)

        deleted = database.delete_shot("p1", sh2["id"])
        self.assertIsNotNone(deleted)
        self.assertEqual(len(database.list_shots(self.scene["id"])), 1)

        # Cascade delete parent scene removes remaining shots.
        database.delete_scene("p1", 1)
        self.assertEqual(database.list_shots(self.scene["id"]), [])

    def test_zoompan_filter_supports_all_movements(self) -> None:
        for movement in ("static", "zoom_in", "zoom_out", "pan_left", "pan_right"):
            vf = _build_zoompan_filter(movement, 3.0, fps=24)
            self.assertIn("scale=3840:2160", vf)
            self.assertIn("s=1280x720:fps=24", vf)

    @unittest.skipUnless(
        shutil.which("ffmpeg") and shutil.which("ffprobe"),
        "FFmpeg/ffprobe required for multi-shot render test",
    )
    def test_render_shots_to_scene_clip(self) -> None:
        provider = MockImageProvider()
        kf1 = self.tmp_dir / "shot_1.png"
        kf2 = self.tmp_dir / "shot_2.png"
        provider.generate_keyframe("Wide shot", str(kf1))
        provider.generate_keyframe("Close up", str(kf2))

        out_clip = self.tmp_dir / "scene_1.mp4"
        res = render_shots_to_scene_clip(
            [
                {
                    "shot_number": 1,
                    "keyframe_path": str(kf1),
                    "duration_seconds": 1.2,
                    "camera_movement": "pan_right",
                    "transition": "cut",
                },
                {
                    "shot_number": 2,
                    "keyframe_path": str(kf2),
                    "duration_seconds": 1.2,
                    "camera_movement": "zoom_out",
                    "transition": "fade",
                },
            ],
            str(out_clip),
        )
        self.assertTrue(res["rendered"], res)
        self.assertEqual(res["shots_included"], 2)
        dur = probe_media_duration(out_clip)
        self.assertIsNotNone(dur)
        self.assertGreaterEqual(dur, 2.2)


if __name__ == "__main__":
    unittest.main()
