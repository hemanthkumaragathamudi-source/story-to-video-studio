import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fastapi.responses import JSONResponse

from app import main
from app.models import database
from app.providers.image_provider import MockImageProvider


class TestCostAndOfflineH(unittest.TestCase):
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
        database.upsert_project("p1", "Cost Project", "anime")
        kf_dir = self.storage_dir / "projects" / "p1" / "keyframes"
        kf_dir.mkdir(parents=True, exist_ok=True)
        kf_path = Path(MockImageProvider().generate_keyframe("H", str(kf_dir / "scene_1.png")))
        self.kf_rel = kf_path.relative_to(self.tmp_dir).as_posix()
        self.scene = database.append_scene(
            "p1",
            {
                "scene_number": 1,
                "title": "Opening",
                "narration": "A quiet dawn.",
                "visual_prompt": "Dawn city",
                "camera_angle": "wide",
                "duration_seconds": 5,
                "keyframe_path": self.kf_rel,
                "keyframe_source": "imported",
            },
        )

    def tearDown(self) -> None:
        self._p_storage.stop()
        self._p_root.stop()
        self._p_db.stop()
        self._tmp.cleanup()

    def test_free_local_blocks_elevenlabs_even_with_key(self) -> None:
        with mock.patch.object(main, "ElevenLabsAudioProvider") as el_cls:
            with mock.patch.object(main, "EdgeTTSAudioProvider") as edge_cls:
                edge_cls.return_value.generate_narration.side_effect = RuntimeError("offline")
                res = main._synthesize_scene_audio_sync(
                    "p1",
                    self.scene,
                    elevenlabs_key="el_secret_must_not_run",
                )
        el_cls.assert_not_called()
        self.assertEqual(res["audio"]["provider"], "mock")

    def test_offline_mode_forces_mock_audio_and_blocks_runway(self) -> None:
        database.update_project_settings("p1", production_mode="premium", offline_mode=True)
        with mock.patch.object(main, "ElevenLabsAudioProvider") as el_cls:
            with mock.patch.object(main, "EdgeTTSAudioProvider") as edge_cls:
                res_a = main._synthesize_scene_audio_sync(
                    "p1",
                    self.scene,
                    elevenlabs_key="el_secret",
                )
        el_cls.assert_not_called()
        edge_cls.assert_not_called()
        self.assertEqual(res_a["audio"]["provider"], "mock")

        with mock.patch.object(main, "RunwayVideoProvider") as rw_cls:
            with mock.patch.object(
                main,
                "render_scene_clip",
                return_value={"status": "rendered", "rendered": True, "provider": "ffmpeg", "message": "ok"},
            ):
                res_v = asyncio.run(
                    main.render_project_scene_clip(
                        project_id="p1",
                        scene_number=1,
                        x_runway_key="rk_secret",
                        x_confirm_paid="true",
                    )
                )
        rw_cls.assert_not_called()
        self.assertEqual(res_v["render"]["provider"], "ffmpeg")

    def test_budget_limit_blocks_over_budget_render_402(self) -> None:
        database.update_project_settings("p1", production_mode="premium", budget_limit_usd=0.10)
        resp = asyncio.run(
            main.render_project_scene_clip(
                project_id="p1",
                scene_number=1,
                x_runway_key="rk_secret",
                x_confirm_paid=None,
            )
        )
        self.assertIsInstance(resp, JSONResponse)
        self.assertEqual(resp.status_code, 402)
        body = json.loads(resp.body.decode("utf-8"))
        self.assertEqual(body["code"], "budget_exceeded")
        self.assertNotIn("rk_secret", resp.body.decode("utf-8"))

    def test_usage_export_csv_json_and_monthly(self) -> None:
        database.log_provider_usage(
            "p1", "runway", domain="video", model="gen4_turbo", duration_seconds=5.0, estimated_cost_usd=0.25, status="rendered"
        )
        database.log_provider_usage(
            "p1", "elevenlabs", domain="audio", model="eleven_multilingual_v2", estimated_cost_usd=0.05, status="generated"
        )
        csv_resp = asyncio.run(main.export_project_usage("p1", format="csv"))
        self.assertIn("text/csv", csv_resp.media_type)
        csv_text = csv_resp.body.decode("utf-8")
        self.assertIn("runway", csv_text)
        self.assertIn("elevenlabs", csv_text)

        json_resp = asyncio.run(main.export_project_usage("p1", format="json"))
        data = json.loads(json_resp.body.decode("utf-8"))
        self.assertEqual(data["count"], 2)

        monthly = database.get_monthly_usage_summary()
        self.assertEqual(monthly["count"], 2)
        self.assertAlmostEqual(monthly["total_estimated_usd"], 0.30)


if __name__ == "__main__":
    unittest.main()
