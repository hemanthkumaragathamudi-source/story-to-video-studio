import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fastapi import HTTPException

from app import main
from app.models import database


class TestReadinessAndPreview(unittest.TestCase):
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
        database.upsert_project("p1", "Readiness Project", "anime")

    def tearDown(self) -> None:
        self._p_proj.stop()
        self._p_root.stop()
        self._p_db.stop()
        self._tmp.cleanup()

    def test_readiness_detects_missing_svg_stale_and_failed_jobs(self) -> None:
        database.append_scene(
            "p1",
            {
                "scene_number": 1,
                "title": "Legacy SVG",
                "narration": "Test",
                "visual_prompt": "Prompt",
                "camera_angle": "wide shot",
                "duration_seconds": 5,
            },
        )
        kf_dir = self.projects_dir / "p1" / "keyframes"
        kf_dir.mkdir(parents=True, exist_ok=True)
        (kf_dir / "scene_1.svg").write_text("<svg/>", encoding="utf-8")
        database.update_scene_keyframe("p1", 1, "storage/projects/p1/keyframes/scene_1.svg")
        database.update_scene_clip("p1", 1, "storage/projects/p1/clips/missing.mp4", 5.0)
        database.create_job("jf1", "p1", "export_video")
        database.finish_job("jf1", "failed", error_message="boom")

        report = main._compute_project_readiness("p1")
        self.assertFalse(report["can_export"])
        self.assertEqual(report["failed_jobs_count"], 1)
        self.assertTrue(report["scenes"][0]["is_svg_keyframe"])
        self.assertEqual(len(report["scenes"][0]["missing_disk_files"]), 1)

    def test_validate_preview_path_blocks_traversal_and_bad_ext(self) -> None:
        proj_dir = self.projects_dir / "p1" / "clips"
        proj_dir.mkdir(parents=True, exist_ok=True)
        clip = proj_dir / "scene_1.mp4"
        clip.write_bytes(b"mp4")
        resolved = main._validate_preview_path("p1", "storage/projects/p1/clips/scene_1.mp4")
        self.assertEqual(resolved, clip.resolve())

        with self.assertRaises(HTTPException) as ctx:
            main._validate_preview_path("p1", "../../outside.mp4")
        self.assertEqual(ctx.exception.status_code, 400)

        bad_ext = proj_dir / "script.exe"
        bad_ext.write_bytes(b"nope")
        with self.assertRaises(HTTPException) as ctx2:
            main._validate_preview_path("p1", "storage/projects/p1/clips/script.exe")
        self.assertEqual(ctx2.exception.status_code, 400)


if __name__ == "__main__":
    unittest.main()
