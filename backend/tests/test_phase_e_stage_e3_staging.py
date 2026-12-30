"""Stage E3 tests: paid-clip staging (preview -> accept / reject), path traversal rejection, and cancel endpoint."""

from __future__ import annotations

import asyncio
import io
import json
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

from fastapi import HTTPException

from app import main
from app.models import database
from app.providers.runway_provider import RunwayVideoProvider


class TestPhaseEStageE3Staging(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_dir = Path(self._tmp.name)
        self.db_path = self.tmp_dir / "stage_e3.db"
        self.projects_dir = self.tmp_dir / "storage" / "projects"
        self.projects_dir.mkdir(parents=True, exist_ok=True)
        self._p_db = mock.patch.object(database, "DB_PATH", self.db_path)
        self._p_root = mock.patch.object(main, "REPO_ROOT", self.tmp_dir)
        self._p_proj = mock.patch.object(main, "PROJECTS_DIR", self.projects_dir)
        self._p_db.start()
        self._p_root.start()
        self._p_proj.start()
        database.init_db()
        database.upsert_project("e3", "Stage E3", "anime")
        database.update_project_settings(
            "e3",
            production_mode="premium",
            offline_mode=False,
            budget_limit_usd=5.0,
        )

        proj_dir = self.projects_dir / "e3"
        (proj_dir / "keyframes").mkdir(parents=True, exist_ok=True)
        (proj_dir / "clips").mkdir(parents=True, exist_ok=True)
        self.kf_rel = "storage/projects/e3/keyframes/scene_1.png"
        (self.tmp_dir / self.kf_rel).write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 16)
        self.active_clip = proj_dir / "clips" / "scene_1.mp4"
        self.active_clip.write_bytes(b"ORIGINAL_FFMPEG_CLIP")
        self.scene = database.append_scene(
            "e3",
            {
                "scene_number": 1,
                "title": "Bridge",
                "narration": "Rain falls.",
                "visual_prompt": "Neon bridge at night",
                "camera_angle": "wide",
                "duration_seconds": 5,
                "keyframe_path": self.kf_rel,
            },
        )
        database.update_scene_clip("e3", 1, "storage/projects/e3/clips/scene_1.mp4", 5.0)
        database.update_project_final_video("e3", "storage/projects/e3/exports/final.mp4")

    def tearDown(self) -> None:
        self._p_proj.stop()
        self._p_root.stop()
        self._p_db.stop()
        self._tmp.cleanup()

    def _mock_paid_stage(self, output_bytes: bytes = b"STAGED_RUNWAY_MP4") -> dict:
        def _fake_generate(keyframe_path, prompt_text, output_path, duration=5, aspect_ratio="16:9"):
            Path(output_path).write_bytes(output_bytes)
            return {
                "status": "rendered",
                "rendered": True,
                "provider": "runway",
                "output_path": output_path,
                "task_id": "task-e3-001",
                "duration_seconds": 5.0,
                "estimated_cost_usd": 0.25,
                "message": "mocked success",
            }

        with mock.patch.object(RunwayVideoProvider, "generate_clip", side_effect=_fake_generate):
            return asyncio.run(
                main.render_project_scene_clip(
                    project_id="e3",
                    scene_number=1,
                    x_runway_key="rk_secret_stage",
                    x_confirm_paid="true",
                    x_runway_model="gen4_turbo",
                )
            )

    def test_paid_render_stages_clip_and_accept_promotes_atomically(self) -> None:
        res = self._mock_paid_stage(b"PAID_CLIP_V2")
        render = res["render"]
        self.assertTrue(render["staged"])
        self.assertEqual(render["status"], "staged_pending_approval")
        self.assertIn("clips/.staging/scene_1_", render["output_path"])
        # Active clip untouched before accept
        self.assertEqual(self.active_clip.read_bytes(), b"ORIGINAL_FFMPEG_CLIP")

        info = asyncio.run(main.get_staged_scene_clip("e3", 1))
        self.assertTrue(info["exists"])
        self.assertEqual(info["provider"], "runway")
        self.assertEqual(info["model"], "gen4_turbo")
        self.assertEqual(info["estimated_cost_usd"], 0.25)
        self.assertEqual(info["size_bytes"], len(b"PAID_CLIP_V2"))

        accepted = asyncio.run(main.accept_staged_scene_clip("e3", 1))
        self.assertTrue(accepted["accepted"])
        self.assertEqual(self.active_clip.read_bytes(), b"PAID_CLIP_V2")
        self.assertTrue(bool(database.get_project("e3")["export_stale"]))

        # Staging cleared after accept
        after = asyncio.run(main.get_staged_scene_clip("e3", 1))
        self.assertFalse(after["exists"])

    def test_reject_deletes_only_staged_file_leaving_active_clip_intact(self) -> None:
        self._mock_paid_stage(b"REJECT_ME_MP4")
        rej = asyncio.run(main.reject_staged_scene_clip("e3", 1))
        self.assertTrue(rej["rejected"])
        self.assertGreaterEqual(rej["removed_files"], 2)
        self.assertEqual(self.active_clip.read_bytes(), b"ORIGINAL_FFMPEG_CLIP")
        self.assertFalse(asyncio.run(main.get_staged_scene_clip("e3", 1))["exists"])

        # Missing staged clip returns 404 from file route
        with self.assertRaises(HTTPException) as ctx_404:
            asyncio.run(main.get_staged_scene_clip_file("e3", 1))
        self.assertEqual(ctx_404.exception.status_code, 404)

    def test_staged_clip_file_route_serves_mp4_404_and_400_traversal(self) -> None:
        self._mock_paid_stage(b"STAGE_E4_MP4_STREAM_BYTES")
        resp = asyncio.run(main.get_staged_scene_clip_file("e3", 1))
        self.assertEqual(resp.media_type, "video/mp4")
        self.assertEqual(Path(resp.path).read_bytes(), b"STAGE_E4_MP4_STREAM_BYTES")

        # Overwrite metadata with traversal path -> 400
        meta_path = self.projects_dir / "e3" / "clips" / ".staging" / "scene_1.meta.json"
        meta_path.write_text(json.dumps({"filename": "../scene_1.mp4"}), encoding="utf-8")
        with self.assertRaises(HTTPException) as ctx_400:
            asyncio.run(main.get_staged_scene_clip_file("e3", 1))
        self.assertEqual(ctx_400.exception.status_code, 400)

    def test_staged_metadata_traversal_rejected_400(self) -> None:
        staging_dir = self.projects_dir / "e3" / "clips" / ".staging"
        staging_dir.mkdir(parents=True, exist_ok=True)
        meta_path = staging_dir / "scene_1.meta.json"
        meta_path.write_text(
            json.dumps({"filename": "../scene_1.mp4", "provider": "runway"}),
            encoding="utf-8",
        )
        with self.assertRaises(HTTPException) as ctx:
            asyncio.run(main.get_staged_scene_clip("e3", 1))
        self.assertEqual(ctx.exception.status_code, 400)

        with self.assertRaises(HTTPException) as ctx2:
            asyncio.run(main.accept_staged_scene_clip("e3", 1))
        self.assertEqual(ctx2.exception.status_code, 400)

    def test_cancel_endpoint_calls_delete_respects_offline_and_redacts_keys(self) -> None:
        secret = "rk_cancel_endpoint_secret"
        captured: list = []

        def _ok_open(req, timeout=20):
            captured.append(req)
            cm = mock.MagicMock()
            cm.__enter__.return_value = cm
            cm.__exit__.return_value = False
            return cm

        with mock.patch("urllib.request.urlopen", side_effect=_ok_open):
            res = asyncio.run(
                main.cancel_runway_video_task(
                    project_id="e3",
                    task_id="task_987",
                    x_runway_key=secret,
                )
            )
        self.assertTrue(res["cancelled"])
        self.assertEqual(captured[0].get_method(), "DELETE")
        self.assertTrue(captured[0].full_url.endswith("/tasks/task_987"))

        err = urllib.error.HTTPError(
            url="https://api.dev.runwayml.com/v1/tasks/task_987",
            code=500,
            msg="fail",
            hdrs=None,  # type: ignore[arg-type]
            fp=io.BytesIO(f"oops {secret}".encode("utf-8")),
        )
        self.addCleanup(err.close)
        with mock.patch("urllib.request.urlopen", side_effect=err):
            res_err = asyncio.run(
                main.cancel_runway_video_task(
                    project_id="e3",
                    task_id="task_987",
                    x_runway_key=secret,
                )
            )
        self.assertFalse(res_err["cancelled"])
        self.assertNotIn(secret, res_err["message"])
        self.assertIn("[REDACTED]", res_err["message"])

        # Invalid task_id rejected 400
        with self.assertRaises(HTTPException) as ctx_bad:
            asyncio.run(
                main.cancel_runway_video_task("e3", "../bad", x_runway_key=secret)
            )
        self.assertEqual(ctx_bad.exception.status_code, 400)

        # Offline mode blocks cancellation 409
        database.update_project_settings("e3", offline_mode=True)
        with self.assertRaises(HTTPException) as ctx_off:
            asyncio.run(
                main.cancel_runway_video_task("e3", "task_987", x_runway_key=secret)
            )
        self.assertEqual(ctx_off.exception.status_code, 409)


if __name__ == "__main__":
    unittest.main()
