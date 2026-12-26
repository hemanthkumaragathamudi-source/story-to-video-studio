import tempfile
import unittest
from pathlib import Path
from unittest import mock

from app import main
from app.models import database


class TestSceneManagement(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.repo_root = Path(self._tmp.name)
        self.db_path = self.repo_root / "storage" / "test.db"
        self.projects_dir = self.repo_root / "storage" / "projects"
        self._p_db = mock.patch.object(database, "DB_PATH", self.db_path)
        self._p_root = mock.patch.object(main, "REPO_ROOT", self.repo_root)
        self._p_proj = mock.patch.object(main, "PROJECTS_DIR", self.projects_dir)
        self._p_db.start()
        self._p_root.start()
        self._p_proj.start()
        database.init_db()
        database.upsert_project("p1", "Test Project", "anime")

    def tearDown(self) -> None:
        self._p_proj.stop()
        self._p_root.stop()
        self._p_db.stop()
        self._tmp.cleanup()

    def test_update_scene_marks_export_and_clip_stale(self) -> None:
        database.append_scene(
            "p1",
            {
                "scene_number": 1,
                "title": "Opening",
                "narration": "Line 1",
                "visual_prompt": "Wide city",
                "camera_angle": "wide shot",
                "duration_seconds": 5,
            },
        )
        database.update_scene_clip("p1", 1, "storage/projects/p1/clips/scene_1.mp4", 5.0)
        database.update_project_final_video("p1", "storage/projects/p1/exports/final.mp4")

        # Title-only edit marks export stale but keeps clip fresh.
        updated = database.update_scene("p1", 1, title="New Title")
        self.assertEqual(updated["title"], "New Title")
        self.assertFalse(updated["clip_stale"])
        self.assertTrue(database.get_project("p1")["export_stale"])

        # Narration/character_ids edit marks clip stale.
        database.update_project_final_video("p1", "storage/projects/p1/exports/final.mp4")
        updated = database.update_scene("p1", 1, narration="Changed line", character_ids=[2, 5])
        self.assertTrue(updated["clip_stale"])
        self.assertEqual(updated["character_ids"], [2, 5])
        self.assertTrue(database.get_project("p1")["export_stale"])

    def test_two_phase_reorder_swaps_media_files_without_collision(self) -> None:
        s1 = database.append_scene(
            "p1",
            {
                "scene_number": 1,
                "title": "One",
                "narration": "A",
                "visual_prompt": "P1",
                "camera_angle": "wide shot",
                "duration_seconds": 3,
            },
        )
        s2 = database.append_scene(
            "p1",
            {
                "scene_number": 2,
                "title": "Two",
                "narration": "B",
                "visual_prompt": "P2",
                "camera_angle": "close-up",
                "duration_seconds": 4,
            },
        )
        kf_dir = self.projects_dir / "p1" / "keyframes"
        kf_dir.mkdir(parents=True, exist_ok=True)
        (kf_dir / "scene_1.png").write_bytes(b"IMG-ONE")
        (kf_dir / "scene_2.png").write_bytes(b"IMG-TWO")
        database.update_scene_keyframe("p1", 1, "storage/projects/p1/keyframes/scene_1.png")
        database.update_scene_keyframe("p1", 2, "storage/projects/p1/keyframes/scene_2.png")

        scenes = database.list_scenes("p1")
        new_order = [scenes[1], scenes[0]]
        updates = main._reorder_scene_files_two_phase("p1", scenes, new_order)
        reordered = database.apply_scene_reorder("p1", updates)

        self.assertEqual([s["title"] for s in reordered], ["Two", "One"])
        self.assertEqual((kf_dir / "scene_1.png").read_bytes(), b"IMG-TWO")
        self.assertEqual((kf_dir / "scene_2.png").read_bytes(), b"IMG-ONE")
        self.assertEqual(reordered[0]["id"], s2["id"])
        self.assertEqual(reordered[1]["id"], s1["id"])
        self.assertTrue(database.get_project("p1")["export_stale"])


if __name__ == "__main__":
    unittest.main()
