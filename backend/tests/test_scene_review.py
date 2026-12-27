import tempfile
import unittest
from pathlib import Path
from unittest import mock

from app.models import database


class TestSceneReview(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "review.db"
        self._p_db = mock.patch.object(database, "DB_PATH", self.db_path)
        self._p_db.start()
        database.init_db()
        database.upsert_project("p1", "Review Project", "anime")

    def tearDown(self) -> None:
        self._p_db.stop()
        self._tmp.cleanup()

    def test_split_merge_and_review_statuses(self) -> None:
        s1 = database.append_scene(
            "p1",
            {
                "scene_number": 1,
                "title": "Opening",
                "narration": "Line A\nLine B\nLine C\nLine D",
                "visual_prompt": "Rainy city",
                "camera_angle": "wide shot",
                "duration_seconds": 8,
            },
        )
        shot = database.add_shot("p1", s1["id"], description="Zoom shot")
        database.set_shot_review_status("p1", shot["id"], "approved")
        self.assertEqual(database.get_shot("p1", shot["id"])["review_status"], "approved")

        # Split scene 1 into 1 & 2.
        split_list = database.split_scene_row(
            "p1",
            1,
            part_a_narration="Line A\nLine B",
            part_b_narration="Line C\nLine D",
            part_b_title="Opening (Part 2)",
        )
        self.assertEqual(len(split_list), 2)
        self.assertEqual(split_list[0]["scene_number"], 1)
        self.assertEqual(split_list[1]["scene_number"], 2)
        self.assertEqual(split_list[0]["narration"], "Line A\nLine B")
        self.assertEqual(split_list[1]["narration"], "Line C\nLine D")

        # Review statuses on scene.
        reviewed = database.set_scene_review_status("p1", 1, "rejected")
        self.assertEqual(reviewed["review_status"], "rejected")

        # Add a shot on scene 2 and merge scene 1 + 2.
        database.add_shot("p1", split_list[1]["id"], description="Second shot")
        merged = database.merge_adjacent_scenes("p1", 1)
        self.assertEqual(len(merged), 1)
        self.assertIn("Line A", merged[0]["narration"])
        self.assertIn("Line D", merged[0]["narration"])
        # Shots from scene 2 moved onto scene 1 cleanly.
        self.assertEqual(len(database.list_shots(merged[0]["id"])), 2)


if __name__ == "__main__":
    unittest.main()
