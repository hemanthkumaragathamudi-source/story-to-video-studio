import asyncio
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fastapi import HTTPException, UploadFile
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

    def test_panel_and_story_analysis_log_usage_without_leaking_keys(self) -> None:
        kf_bytes = (self.tmp_dir / self.kf_rel).read_bytes()
        upload = UploadFile(filename="panel.png", file=io.BytesIO(kf_bytes))
        fake_panel_analysis = {
            "title": "Hero Entrance",
            "narration": "Silence falls.",
            "dialogue": [{"speaker": "Kai", "line": "I am here."}],
            "visual_prompt": "Anime hero silhouette",
            "camera_angle": "low angle",
            "duration_seconds": 5,
            "detected_characters": ["Kai"],
        }
        vision_secret = "gm_secret_vision_key_12345"
        llm_gemini_secret = "gm_secret_llm_key_67890"
        llm_groq_secret = "gq_secret_llm_key_54321"

        with mock.patch.object(main, "analyze_manhwa_panel", return_value=fake_panel_analysis):
            panel_resp = asyncio.run(
                main.analyze_project_panel(
                    project_id="p1",
                    file=upload,
                    x_gemini_key=vision_secret,
                )
            )
        self.assertEqual(panel_resp["provider_used"], "gemini_vision")
        self.assertNotIn(vision_secret, json.dumps(panel_resp))

        with mock.patch.object(
            main,
            "analyze_story",
            return_value=({"characters": [], "locations": [], "emotions": []}, "gemini"),
        ):
            gem_resp = asyncio.run(
                main.run_story_analysis(
                    project_id="p1",
                    payload=main.AnalyzeStoryRequest(text="Kai enters the hall."),
                    x_gemini_key=llm_gemini_secret,
                    x_groq_key=None,
                )
            )
        self.assertNotIn(llm_gemini_secret, json.dumps(gem_resp))

        with mock.patch.object(
            main,
            "analyze_story",
            return_value=({"characters": [], "locations": [], "emotions": []}, "groq"),
        ):
            groq_resp = asyncio.run(
                main.run_story_analysis(
                    project_id="p1",
                    payload=main.AnalyzeStoryRequest(text="Kai enters the hall."),
                    x_gemini_key=None,
                    x_groq_key=llm_groq_secret,
                )
            )
        self.assertNotIn(llm_groq_secret, json.dumps(groq_resp))

        with mock.patch.object(
            main,
            "analyze_story",
            return_value=({"characters": [], "locations": [], "emotions": []}, "rule_based"),
        ):
            asyncio.run(
                main.run_story_analysis(
                    project_id="p1",
                    payload=main.AnalyzeStoryRequest(text="Kai enters the hall."),
                    x_gemini_key=None,
                    x_groq_key=None,
                )
            )

        summary = database.get_provider_usage_summary("p1")
        self.assertEqual(summary["count"], 3)
        pairs = {(row["provider"], row["domain"]) for row in summary["entries"]}
        self.assertEqual(
            pairs,
            {
                ("gemini_vision", "vision"),
                ("gemini", "llm"),
                ("groq", "llm"),
            },
        )
        serialized = json.dumps(summary)
        self.assertNotIn(vision_secret, serialized)
        self.assertNotIn(llm_gemini_secret, serialized)
        self.assertNotIn(llm_groq_secret, serialized)

    def test_worker_render_scene_guards_offline_approval_and_budget(self) -> None:
        # 1. Offline mode forces free local render even with premium + key + confirm_paid.
        database.update_project_settings("p1", production_mode="premium", offline_mode=True)
        with mock.patch.object(main, "RunwayVideoProvider") as rw_cls:
            with mock.patch.object(
                main,
                "render_scene_clip",
                return_value={"status": "rendered", "rendered": True, "provider": "ffmpeg", "message": "ok"},
            ):
                res_off = main._worker_render_scene(
                    "p1",
                    self.scene,
                    runway_key="rk_secret",
                    confirm_paid=True,
                )
        rw_cls.assert_not_called()
        self.assertEqual(res_off["provider"], "ffmpeg")

        # 2. Without confirm_paid, returns approval_required without generating.
        database.update_project_settings("p1", production_mode="premium", offline_mode=False)
        with mock.patch.object(main, "RunwayVideoProvider") as rw_cls:
            rw_cls.return_value.estimate_cost.return_value = {"duration_seconds": 5, "estimated_usd": 0.25}
            res_unconf = main._worker_render_scene(
                "p1",
                self.scene,
                runway_key="rk_secret",
                confirm_paid=False,
            )
        self.assertEqual(res_unconf["status"], "approval_required")
        self.assertFalse(res_unconf["rendered"])
        rw_cls.return_value.generate_clip.assert_not_called()

        # 3. Over budget_limit_usd returns budget_exceeded without generating.
        database.update_project_settings(
            "p1",
            production_mode="premium",
            offline_mode=False,
            budget_limit_usd=0.10,
        )
        with mock.patch.object(main, "RunwayVideoProvider") as rw_cls:
            rw_cls.return_value.estimate_cost.return_value = {"duration_seconds": 5, "estimated_usd": 0.25}
            res_budget = main._worker_render_scene(
                "p1",
                self.scene,
                runway_key="rk_secret",
                confirm_paid=True,
            )
        self.assertEqual(res_budget["status"], "budget_exceeded")
        self.assertFalse(res_budget["rendered"])
        rw_cls.return_value.generate_clip.assert_not_called()

        # 4. When confirmed and within budget, logs usage with domain="video".
        database.update_project_settings(
            "p1",
            production_mode="premium",
            offline_mode=False,
            budget_limit_usd=10.0,
        )
        with mock.patch.object(main, "RunwayVideoProvider") as rw_cls:
            rw_inst = rw_cls.return_value
            rw_inst.model = "gen4.5"
            rw_inst.estimate_cost.return_value = {"duration_seconds": 5, "estimated_usd": 0.25}
            rw_inst.generate_clip.return_value = {"status": "runway_error", "rendered": False, "message": "mocked"}
            main._worker_render_scene(
                "p1",
                self.scene,
                runway_key="rk_secret",
                confirm_paid=True,
            )
        entries = database.get_provider_usage_summary("p1")["entries"]
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["provider"], "runway")
        self.assertEqual(entries[0]["domain"], "video")

    def test_byok_routes_respect_offline_mode(self) -> None:
        kf_bytes = (self.tmp_dir / self.kf_rel).read_bytes()
        upload = UploadFile(filename="panel.png", file=io.BytesIO(kf_bytes))

        # Seed a document page pointing to the existing PNG keyframe.
        pages = database.replace_document_pages(
            "p1",
            "comic.pdf",
            [
                {
                    "page_number": 1,
                    "page_type": "scanned",
                    "image_path": self.kf_rel,
                    "extracted_text": "",
                    "ocr_regions": [],
                    "ocr_provider": "manual",
                    "reading_order": "ltr",
                }
            ],
        )
        page_id = int(pages[0]["id"])

        # Test via X-Offline-Mode header even when project.offline_mode is False.
        with mock.patch.object(main, "analyze_manhwa_panel") as vis_mock:
            with self.assertRaises(HTTPException) as ctx:
                asyncio.run(
                    main.analyze_project_panel(
                        project_id="p1",
                        file=upload,
                        x_gemini_key="gm_secret",
                        x_offline_mode="true",
                    )
                )
        self.assertEqual(ctx.exception.status_code, 403)
        vis_mock.assert_not_called()

        with mock.patch.object(main, "GeminiVisionOCRProvider") as ocr_mock:
            with mock.patch.object(
                main,
                "check_local_ocr_available",
                return_value={"local_ocr_available": False, "engine": None},
            ):
                ocr_resp = asyncio.run(
                    main.run_page_ocr(
                        project_id="p1",
                        page_id=page_id,
                        payload=main.PageOcrRequest(prefer_gemini=True),
                        x_gemini_key="gm_secret",
                        x_offline_mode="true",
                    )
                )
        ocr_mock.assert_not_called()
        self.assertEqual(ocr_resp["ocr"]["provider"], "manual")

        with mock.patch.object(
            main,
            "analyze_story",
            return_value=({"characters": [], "locations": [], "emotions": []}, "rule_based"),
        ) as story_mock:
            asyncio.run(
                main.run_story_analysis(
                    project_id="p1",
                    payload=main.AnalyzeStoryRequest(text="A quiet hall."),
                    x_gemini_key="gm_secret",
                    x_groq_key="gq_secret",
                    x_offline_mode="true",
                )
            )
        story_mock.assert_called_once_with("A quiet hall.", gemini_key=None, groq_key=None)

        # Also verify persisted project.offline_mode=True blocks analyze_project_panel.
        database.update_project_settings("p1", offline_mode=True)
        upload2 = UploadFile(filename="panel.png", file=io.BytesIO(kf_bytes))
        with mock.patch.object(main, "analyze_manhwa_panel") as vis_mock2:
            with self.assertRaises(HTTPException) as ctx2:
                asyncio.run(
                    main.analyze_project_panel(
                        project_id="p1",
                        file=upload2,
                        x_gemini_key="gm_secret",
                    )
                )
        self.assertEqual(ctx2.exception.status_code, 403)
        vis_mock2.assert_not_called()


if __name__ == "__main__":
    unittest.main()
