import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fastapi.responses import JSONResponse

from app import main
from app.models import database


class TestPhaseBResplitGuard(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_dir = Path(self._tmp.name)
        self.db_path = self.tmp_dir / "resplit.db"
        self.projects_dir = self.tmp_dir / "storage" / "projects"
        self.proj_dir = self.projects_dir / "rp"
        self.proj_dir.mkdir(parents=True, exist_ok=True)
        (self.proj_dir / "story.txt").write_text("Scene one text.\n\nScene two text.", encoding="utf-8")
        self._p_db = mock.patch.object(database, "DB_PATH", self.db_path)
        self._p_root = mock.patch.object(main, "REPO_ROOT", self.tmp_dir)
        self._p_proj = mock.patch.object(main, "PROJECTS_DIR", self.projects_dir)
        self._p_db.start()
        self._p_root.start()
        self._p_proj.start()
        database.init_db()
        database.upsert_project("rp", "Resplit Project", "anime")

    def tearDown(self) -> None:
        self._p_proj.stop()
        self._p_root.stop()
        self._p_db.stop()
        self._tmp.cleanup()

    def test_split_impact_counts_and_409_guard(self) -> None:
        empty_impact = asyncio.run(main.get_project_split_impact("rp"))
        self.assertFalse(empty_impact["has_destructive_impact"])
        self.assertEqual(empty_impact["scene_count"], 0)

        char = database.add_character("rp", "Hero", "Lead")
        scene = database.append_scene(
            "rp",
            {
                "scene_number": 1,
                "title": "Existing",
                "narration": "Keep me unless confirmed.",
                "visual_prompt": "Old visual",
                "camera_angle": "wide",
                "duration_seconds": 5,
                "keyframe_path": "kf.png",
                "clip_path": "clip.mp4",
                "audio_path": "aud.wav",
            },
        )
        database.add_shot("rp", int(scene["id"]), "Shot A")
        database.upsert_scene_character_assignment("rp", int(scene["id"]), int(char["id"]))

        impact = asyncio.run(main.get_project_split_impact("rp"))
        self.assertTrue(impact["has_destructive_impact"])
        self.assertEqual(impact["scene_count"], 1)
        self.assertEqual(impact["shot_count"], 1)
        self.assertEqual(impact["assignment_count"], 1)
        self.assertEqual(impact["rendered_clip_count"], 1)
        self.assertEqual(impact["audio_count"], 1)
        self.assertEqual(impact["keyframe_count"], 1)

        # confirm_replace=False must return 409 and preserve existing scene/shot/assignment.
        blocked = asyncio.run(
            main.split_project_story(
                "rp",
                payload=main.SplitStoryRequest(filename="story.txt", confirm_replace=False),
            )
        )
        self.assertIsInstance(blocked, JSONResponse)
        self.assertEqual(blocked.status_code, 409)
        body = json.loads(blocked.body.decode("utf-8"))
        self.assertEqual(body["code"], "confirm_replace_required")
        self.assertEqual(body["impact"]["assignment_count"], 1)
        self.assertEqual(len(database.list_scenes("rp")), 1)
        self.assertEqual(len(database.list_scene_character_assignments("rp", int(scene["id"]))), 1)

        # confirm_replace=True proceeds cleanly.
        ok = asyncio.run(
            main.split_project_story(
                "rp",
                payload=main.SplitStoryRequest(filename="story.txt", confirm_replace=True),
            )
        )
        self.assertEqual(ok["scene_count"], 2)


if __name__ == "__main__":
    unittest.main()
