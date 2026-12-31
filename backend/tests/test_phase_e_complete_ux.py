"""Phase E complete UX tests: prompt_override, multi-attempt staging history, traversal checks, preview/open."""

from __future__ import annotations

import asyncio
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from fastapi import HTTPException

from app import main
from app.models import database
from app.providers.runway_provider import RunwayVideoProvider


class TestPhaseECompleteUX(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_dir = Path(self._tmp.name)
        self.db_path = self.tmp_dir / "phase_e_ux.db"
        self.projects_dir = self.tmp_dir / "storage" / "projects"
        self.projects_dir.mkdir(parents=True, exist_ok=True)
        self._p_db = mock.patch.object(database, "DB_PATH", self.db_path)
        self._p_root = mock.patch.object(main, "REPO_ROOT", self.tmp_dir)
        self._p_proj = mock.patch.object(main, "PROJECTS_DIR", self.projects_dir)
        self._p_db.start()
        self._p_root.start()
        self._p_proj.start()
        database.init_db()
        database.upsert_project("pe", "Phase E UX", "anime")
        database.update_project_settings(
            "pe",
            production_mode="premium",
            offline_mode=False,
            budget_limit_usd=10.0,
        )

        proj_dir = self.projects_dir / "pe"
        (proj_dir / "keyframes").mkdir(parents=True, exist_ok=True)
        (proj_dir / "clips").mkdir(parents=True, exist_ok=True)
        self.kf_rel = "storage/projects/pe/keyframes/scene_1.png"
        (self.tmp_dir / self.kf_rel).write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 16)
        self.active_clip = proj_dir / "clips" / "scene_1.mp4"
        self.active_clip.write_bytes(b"ACCEPTED_BASE_CLIP")
        self.scene = database.append_scene(
            "pe",
            {
                "scene_number": 1,
                "title": "Rooftop",
                "narration": "Rain.",
                "visual_prompt": "Original rooftop prompt",
                "camera_angle": "wide",
                "duration_seconds": 5,
                "keyframe_path": self.kf_rel,
            },
        )
        database.update_scene_clip("pe", 1, "storage/projects/pe/clips/scene_1.mp4", 5.0)

    def tearDown(self) -> None:
        self._p_proj.stop()
        self._p_root.stop()
        self._p_db.stop()
        self._tmp.cleanup()

    def _stage_attempt(self, content: bytes, task_id: str) -> str:
        def _fake_gen(keyframe_path, prompt_text, output_path, duration=5, aspect_ratio="16:9"):
            Path(output_path).write_bytes(content)
            return {
                "status": "rendered",
                "rendered": True,
                "provider": "runway",
                "output_path": output_path,
                "task_id": task_id,
                "duration_seconds": 5.0,
                "estimated_cost_usd": 0.25,
                "message": "mocked",
            }

        with mock.patch.object(RunwayVideoProvider, "generate_clip", side_effect=_fake_gen):
            res = asyncio.run(
                main.render_project_scene_clip(
                    project_id="pe",
                    scene_number=1,
                    x_runway_key="rk_secret_ux",
                    x_confirm_paid="true",
                    x_runway_model="gen4_turbo",
                )
            )
        return str(res["render"]["staged_filename"])

    def test_prompt_override_does_not_modify_sqlite_scene(self) -> None:
        sid = int(self.scene["id"])
        prep = asyncio.run(
            main.prepare_scene_video_request(
                "pe",
                sid,
                main.VideoPrepareRequest(
                    provider_id="runway",
                    generation_mode="image_to_video",
                    prompt_override="Custom camera pan override",
                ),
            )
        )
        self.assertTrue(prep["prompt_override_used"])
        self.assertEqual(prep["request_preview"]["prompt_text"], "Custom camera pan override")
        self.assertIn("Original rooftop prompt", prep["compiled_prompt"])
        # SQLite scene remains untouched
        reloaded = database.get_scene_by_id("pe", sid)
        self.assertEqual(reloaded["visual_prompt"], "Original rooftop prompt")

    def test_multiple_staged_attempts_newest_first_accept_reject_and_traversal(self) -> None:
        f1 = self._stage_attempt(b"ATTEMPT_ONE", "task-1")
        time.sleep(0.02)
        f2 = self._stage_attempt(b"ATTEMPT_TWO", "task-2")
        self.assertNotEqual(f1, f2)

        listed = asyncio.run(main.list_staged_scene_clips("pe", 1))
        self.assertEqual(listed["count"], 2)
        self.assertEqual(listed["attempts"][0]["filename"], f2)
        self.assertEqual(listed["attempts"][1]["filename"], f1)

        # Reject older attempt f1 -> f2 and active clip stay intact
        rej = asyncio.run(main.reject_staged_scene_clip("pe", 1, filename=f1))
        self.assertTrue(rej["rejected"])
        self.assertEqual(rej["rejected_filename"], f1)
        self.assertEqual(self.active_clip.read_bytes(), b"ACCEPTED_BASE_CLIP")
        after_rej = asyncio.run(main.list_staged_scene_clips("pe", 1))
        self.assertEqual(after_rej["count"], 1)
        self.assertEqual(after_rej["attempts"][0]["filename"], f2)

        # Add third attempt f3, accept f2 explicitly -> f3 stays staged!
        time.sleep(0.02)
        f3 = self._stage_attempt(b"ATTEMPT_THREE", "task-3")
        acc = asyncio.run(main.accept_staged_scene_clip("pe", 1, filename=f2))
        self.assertTrue(acc["accepted"])
        self.assertEqual(acc["accepted_filename"], f2)
        self.assertEqual(self.active_clip.read_bytes(), b"ATTEMPT_TWO")

        remaining = asyncio.run(main.list_staged_scene_clips("pe", 1))
        self.assertEqual(remaining["count"], 1)
        self.assertEqual(remaining["attempts"][0]["filename"], f3)

        # Traversal attempts rejected with HTTP 400
        for bad in ("../scene_1.mp4", "scene_1_a/../../evil.mp4", "bad.txt"):
            with self.assertRaises(HTTPException) as c_acc:
                asyncio.run(main.accept_staged_scene_clip("pe", 1, filename=bad))
            self.assertEqual(c_acc.exception.status_code, 400)
            with self.assertRaises(HTTPException) as c_rej:
                asyncio.run(main.reject_staged_scene_clip("pe", 1, filename=bad))
            self.assertEqual(c_rej.exception.status_code, 400)
            with self.assertRaises(HTTPException) as c_file:
                asyncio.run(main.get_staged_scene_clip_file("pe", 1, filename=bad))
            self.assertEqual(c_file.exception.status_code, 400)

    def test_validate_preview_path_allows_staged_mp4_and_blocks_escape(self) -> None:
        f1 = self._stage_attempt(b"PREVIEW_STAGED_MP4", "task-prev")
        rel = f"storage/projects/pe/clips/.staging/{f1}"
        resolved = main._validate_preview_path("pe", rel)
        self.assertTrue(resolved.is_file())
        self.assertEqual(resolved.read_bytes(), b"PREVIEW_STAGED_MP4")

        with self.assertRaises(HTTPException) as ctx:
            main._validate_preview_path("pe", "storage/projects/pe/clips/.staging/../../../etc/passwd")
        self.assertEqual(ctx.exception.status_code, 400)


if __name__ == "__main__":
    unittest.main()
