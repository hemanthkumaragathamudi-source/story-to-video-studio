import asyncio
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fastapi.responses import JSONResponse

from app import main
from app.models import database
from app.providers.image_provider import MockImageProvider


class TestProductionModes(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_dir = Path(self._tmp.name)
        self.db_path = self.tmp_dir / "test.db"
        self.storage_dir = self.tmp_dir / "storage"
        self.storage_dir.mkdir(parents=True, exist_ok=True)
        self._p_db = mock.patch.object(database, "DB_PATH", self.db_path)
        self._p_root = mock.patch.object(main, "REPO_ROOT", self.tmp_dir)
        self._p_storage = mock.patch.object(main, "PROJECTS_DIR", self.storage_dir / "projects")
        self._p_db.start()
        self._p_root.start()
        self._p_storage.start()
        database.init_db()
        database.upsert_project("p1", "Modes Project", "anime")

        kf_dir = self.storage_dir / "projects" / "p1" / "keyframes"
        kf_dir.mkdir(parents=True, exist_ok=True)
        kf_path = Path(MockImageProvider().generate_keyframe("Hero", str(kf_dir / "scene_1.png")))
        self.kf_rel = kf_path.relative_to(self.tmp_dir).as_posix()
        database.append_scene(
            "p1",
            {
                "scene_number": 1,
                "title": "Opening",
                "narration": "Begin",
                "visual_prompt": "Neon city",
                "camera_angle": "wide",
                "duration_seconds": 2,
                "keyframe_path": self.kf_rel,
                "keyframe_source": "imported",
            },
        )

    def tearDown(self) -> None:
        self._p_storage.stop()
        self._p_root.stop()
        self._p_db.stop()
        self._tmp.cleanup()

    def test_settings_and_provider_usage_db(self) -> None:
        p = database.get_project("p1")
        self.assertEqual(p["production_mode"], "free_local")
        self.assertEqual(p["aspect_ratio"], "16:9")

        updated = database.update_project_settings("p1", production_mode="premium", aspect_ratio="9:16")
        self.assertEqual(updated["production_mode"], "premium")
        self.assertEqual(updated["aspect_ratio"], "9:16")

        database.log_provider_usage(
            project_id="p1",
            provider="runway",
            model="gen4_turbo",
            scene_number=1,
            duration_seconds=5.0,
            estimated_cost_usd=0.25,
            status="rendered",
        )
        summary = database.get_provider_usage_summary("p1")
        self.assertEqual(summary["count"], 1)
        self.assertAlmostEqual(summary["total_estimated_usd"], 0.25)
        self.assertEqual(len(summary["entries"]), 1)

    def test_free_local_blocks_runway_even_with_key(self) -> None:
        with mock.patch.object(main, "RunwayVideoProvider") as rw_cls:
            with mock.patch.object(
                main,
                "render_scene_clip",
                return_value={"status": "rendered", "rendered": True, "provider": "ffmpeg", "message": "ok"},
            ):
                res = asyncio.run(
                    main.render_project_scene_clip(
                        project_id="p1",
                        scene_number=1,
                        x_runway_key="rk_should_not_be_used",
                        x_confirm_paid="true",
                    )
                )
        rw_cls.assert_not_called()
        self.assertEqual(res["render"]["provider"], "ffmpeg")

    def test_premium_requires_explicit_approval_402(self) -> None:
        database.update_project_settings("p1", production_mode="premium")
        resp = asyncio.run(
            main.render_project_scene_clip(
                project_id="p1",
                scene_number=1,
                x_runway_key="rk_secret_test_key",
                x_confirm_paid=None,
            )
        )
        self.assertIsInstance(resp, JSONResponse)
        self.assertEqual(resp.status_code, 402)
        body_text = resp.body.decode("utf-8")
        self.assertIn("approval_required", body_text)
        self.assertNotIn("rk_secret_test_key", body_text)

    def test_system_providers_and_estimate(self) -> None:
        info = asyncio.run(main.get_system_providers())
        self.assertIn("crossfade", info["transitions"])
        self.assertIn("free_local", info["production_modes"])

        est_free = asyncio.run(main.estimate_project_render("p1", provider="runway"))
        self.assertFalse(est_free["is_paid"])
        self.assertEqual(est_free["estimated_usd"], 0.0)

        database.update_project_settings("p1", production_mode="premium")
        est_paid = asyncio.run(main.estimate_project_render("p1", provider="runway"))
        self.assertTrue(est_paid["is_paid"])
        self.assertTrue(est_paid["approval_required"])
        self.assertGreater(est_paid["estimated_usd"], 0.0)


if __name__ == "__main__":
    unittest.main()
