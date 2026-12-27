import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from app.models import database


class TestInvalidationAndMigration(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "test_studio.db"
        self._patcher = mock.patch.object(database, "DB_PATH", self.db_path)
        self._patcher.start()

    def tearDown(self) -> None:
        self._patcher.stop()
        self._tmp.cleanup()

    def test_legacy_migration_preserves_rows(self) -> None:
        conn = sqlite3.connect(self.db_path)
        conn.execute(
            """
            CREATE TABLE projects (
                project_id TEXT PRIMARY KEY,
                title TEXT,
                style TEXT,
                created_at TEXT,
                final_video_path TEXT
            )
            """
        )
        conn.execute(
            "INSERT INTO projects VALUES ('legacy', 'Old Project', 'anime', '2026-01-01T00:00:00Z', 'storage/projects/legacy/exports/final.mp4')"
        )
        conn.execute(
            """
            CREATE TABLE scenes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                project_id TEXT,
                scene_number INTEGER,
                title TEXT,
                narration TEXT,
                visual_prompt TEXT,
                camera_angle TEXT,
                duration_seconds INTEGER,
                keyframe_path TEXT,
                clip_path TEXT,
                audio_path TEXT
            )
            """
        )
        conn.execute(
            """
            INSERT INTO scenes (project_id, scene_number, title, narration, visual_prompt, camera_angle, duration_seconds)
            VALUES ('legacy', 1, 'Opening', 'Hello', 'Prompt', 'wide shot', 5)
            """
        )
        conn.commit()
        conn.close()

        database.init_db()

        project = database.get_project("legacy")
        self.assertIsNotNone(project)
        self.assertEqual(project["title"], "Old Project")
        self.assertFalse(project["export_stale"])
        self.assertIsNone(project["export_updated_at"])

        scenes = database.list_scenes("legacy")
        self.assertEqual(len(scenes), 1)
        self.assertEqual(scenes[0]["title"], "Opening")
        self.assertFalse(scenes[0]["clip_stale"])
        self.assertIsNone(scenes[0]["audio_duration_seconds"])
        self.assertIsNone(scenes[0]["clip_duration_seconds"])

    def test_all_mutations_mark_export_stale_and_export_clears_it(self) -> None:
        database.init_db()
        database.upsert_project("p1", "Test Project", "anime")
        char = database.add_character("p1", "Hero", "Lead", voice_preset="en-US-AndrewNeural")

        def reset_export() -> None:
            updated = database.update_project_final_video("p1", "exports/final.mp4")
            self.assertFalse(updated["export_stale"])
            self.assertIsNotNone(updated["export_updated_at"])

        # replace_scenes
        reset_export()
        database.replace_scenes(
            "p1",
            [
                {
                    "scene_number": 1,
                    "title": "S1",
                    "narration": "Line 1",
                    "visual_prompt": "P1",
                    "camera_angle": "medium shot",
                    "duration_seconds": 5,
                }
            ],
        )
        self.assertTrue(database.get_project("p1")["export_stale"])

        # append_scene
        reset_export()
        database.append_scene(
            "p1",
            {
                "scene_number": 2,
                "title": "S2",
                "narration": "Line 2",
                "visual_prompt": "P2",
                "camera_angle": "close-up",
                "duration_seconds": 4,
            },
        )
        self.assertTrue(database.get_project("p1")["export_stale"])

        # update_scene_clip clears clip_stale and marks export_stale
        reset_export()
        scene = database.update_scene_clip("p1", 1, "clips/scene_1.mp4", clip_duration_seconds=5.0)
        self.assertFalse(scene["clip_stale"])
        self.assertEqual(scene["clip_duration_seconds"], 5.0)
        self.assertTrue(database.get_project("p1")["export_stale"])

        # update_scene_keyframe marks both clip_stale and export_stale
        reset_export()
        scene = database.update_scene_keyframe("p1", 1, "keyframes/scene_1.png")
        self.assertTrue(scene["clip_stale"])
        self.assertTrue(database.get_project("p1")["export_stale"])

        # re-render clears clip_stale
        scene = database.update_scene_clip("p1", 1, "clips/scene_1.mp4", clip_duration_seconds=5.0)
        self.assertFalse(scene["clip_stale"])

        # shorter audio keeps clip_stale False, marks export_stale True
        reset_export()
        scene = database.update_scene_audio("p1", 1, "audio/scene_1.mp3", audio_duration_seconds=3.0)
        self.assertFalse(scene["clip_stale"])
        self.assertEqual(scene["audio_duration_seconds"], 3.0)
        self.assertTrue(database.get_project("p1")["export_stale"])

        # longer audio marks clip_stale True and export_stale True
        reset_export()
        scene = database.update_scene_audio("p1", 1, "audio/scene_1.mp3", audio_duration_seconds=8.2)
        self.assertTrue(scene["clip_stale"])
        self.assertTrue(database.get_project("p1")["export_stale"])

        # updating non-voice character trait does NOT mark export_stale
        reset_export()
        database.update_character("p1", char["id"], hair="black")
        self.assertFalse(database.get_project("p1")["export_stale"])

        # updating voice_preset DOES mark export_stale
        database.update_character("p1", char["id"], voice_preset="en-US-BrianNeural")
        self.assertTrue(database.get_project("p1")["export_stale"])

        # delete_scene marks export_stale
        reset_export()
        database.delete_scene("p1", 2)
        self.assertTrue(database.get_project("p1")["export_stale"])


if __name__ == "__main__":
    unittest.main()
