"""Stage E2 mocked unit tests: Runway gen4.5/gen4_turbo schema & cancel, Veo deprecation, strict budget guard."""

from __future__ import annotations

import asyncio
import io
import json
import os
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

from fastapi import HTTPException
from fastapi.responses import JSONResponse

from app import main
from app.models import database
from app.providers.base import VIDEO_PROVIDER_CAPABILITIES
from app.providers.runway_provider import (
    RUNWAY_MAX_PROMPT_BYTES,
    RunwayVideoProvider,
    truncate_utf8_bytes,
)
from app.providers.veo_provider import DEPRECATED_VEO_PREVIEW_MODEL, resolve_veo_model


def _fake_resp(payload: bytes | dict) -> mock.MagicMock:
    raw = json.dumps(payload).encode("utf-8") if isinstance(payload, dict) else payload
    cm = mock.MagicMock()
    cm.read.return_value = raw
    cm.__enter__.return_value = cm
    cm.__exit__.return_value = False
    return cm


class TestPhaseEStageE2(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_dir = Path(self._tmp.name)
        self.db_path = self.tmp_dir / "stage_e2.db"
        self.projects_dir = self.tmp_dir / "storage" / "projects"
        self.projects_dir.mkdir(parents=True, exist_ok=True)
        self._p_db = mock.patch.object(database, "DB_PATH", self.db_path)
        self._p_root = mock.patch.object(main, "REPO_ROOT", self.tmp_dir)
        self._p_proj = mock.patch.object(main, "PROJECTS_DIR", self.projects_dir)
        self._p_db.start()
        self._p_root.start()
        self._p_proj.start()
        database.init_db()
        database.upsert_project("e2", "Stage E2", "anime")

        proj_dir = self.projects_dir / "e2"
        kf_dir = proj_dir / "keyframes"
        kf_dir.mkdir(parents=True, exist_ok=True)
        self.kf_rel = "storage/projects/e2/keyframes/scene_1.png"
        self.kf_abs = self.tmp_dir / self.kf_rel
        self.kf_abs.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 16)
        self.scene = database.append_scene(
            "e2",
            {
                "scene_number": 1,
                "title": "Action",
                "narration": "Run!",
                "visual_prompt": "Hero leaps across rooftops",
                "camera_angle": "wide",
                "duration_seconds": 5,
                "keyframe_path": self.kf_rel,
            },
        )

    def tearDown(self) -> None:
        self._p_proj.stop()
        self._p_root.stop()
        self._p_db.stop()
        self._tmp.cleanup()

    def test_runway_gen45_omits_ratio_while_gen4_turbo_includes_it(self) -> None:
        out = self.tmp_dir / "out.mp4"
        for model, expect_ratio in (("gen4.5", False), ("gen4_turbo", True)):
            captured: list = []
            resps = [
                _fake_resp({"id": f"task-{model}"}),
                _fake_resp({"status": "SUCCEEDED", "output": ["https://example.invalid/clip.mp4"]}),
                _fake_resp(b"MP4_OK"),
            ]

            def _fake_open(req, timeout=30, _cap=captured, _resps=resps):
                _cap.append(req)
                return _resps.pop(0)

            rw = RunwayVideoProvider(api_key="rk_secret_e2", model=model, poll_interval_seconds=0.01)
            with (
                mock.patch("urllib.request.urlopen", side_effect=_fake_open),
                mock.patch("time.sleep", return_value=None),
            ):
                res = rw.generate_clip(
                    keyframe_path=str(self.kf_abs),
                    prompt_text="Camera sweeps left",
                    output_path=str(out),
                    duration=5,
                    aspect_ratio="16:9",
                )
            self.assertTrue(res["rendered"])
            payload = json.loads(captured[0].data.decode("utf-8"))
            self.assertEqual(payload["model"], model)
            if expect_ratio:
                self.assertEqual(payload.get("ratio"), "1280:720")
            else:
                self.assertNotIn("ratio", payload)

    def test_prompt_text_utf8_byte_capping_never_splits_multibyte_chars(self) -> None:
        # 700 3-byte Japanese characters = 2100 UTF-8 bytes (> 2048).
        text = "あ" * 700
        truncated = truncate_utf8_bytes(text, RUNWAY_MAX_PROMPT_BYTES)
        raw = truncated.encode("utf-8")
        self.assertLessEqual(len(raw), RUNWAY_MAX_PROMPT_BYTES)
        self.assertEqual(len(raw) % 3, 0)
        self.assertEqual(raw.decode("utf-8"), truncated)

        # Also verify Runway payload applies the 2048-byte UTF-8 cap
        captured: list = []
        resps = [
            _fake_resp({"id": "task-utf8"}),
            _fake_resp({"status": "SUCCEEDED", "output": ["https://example.invalid/u.mp4"]}),
            _fake_resp(b"MP4"),
        ]

        def _fake_open(req, timeout=30):
            captured.append(req)
            return resps.pop(0)

        rw = RunwayVideoProvider(api_key="rk_secret", model="gen4.5", poll_interval_seconds=0.01)
        with (
            mock.patch("urllib.request.urlopen", side_effect=_fake_open),
            mock.patch("time.sleep", return_value=None),
        ):
            rw.generate_clip(
                keyframe_path=str(self.kf_abs),
                prompt_text=text,
                output_path=str(self.tmp_dir / "u.mp4"),
                duration=5,
            )
        sent_prompt = json.loads(captured[0].data.decode("utf-8"))["promptText"]
        self.assertLessEqual(len(sent_prompt.encode("utf-8")), RUNWAY_MAX_PROMPT_BYTES)
        self.assertTrue(len(sent_prompt.encode("utf-8")) > 2000)

    def test_runway_cancel_task_sends_delete_and_redacts_errors(self) -> None:
        secret = "rk_top_secret_cancel_99"
        rw = RunwayVideoProvider(api_key=secret)
        captured: list = []

        def _ok_open(req, timeout=20):
            captured.append(req)
            return _fake_resp(b"")

        with mock.patch("urllib.request.urlopen", side_effect=_ok_open):
            res_ok = rw.cancel_task("task-abc-123")
        self.assertTrue(res_ok["cancelled"])
        self.assertEqual(res_ok["status"], "cancelled")
        self.assertEqual(captured[0].get_method(), "DELETE")
        self.assertTrue(captured[0].full_url.endswith("/tasks/task-abc-123"))

        err = urllib.error.HTTPError(
            url="https://api.dev.runwayml.com/v1/tasks/task-abc-123",
            code=403,
            msg="Forbidden",
            hdrs=None,  # type: ignore[arg-type]
            fp=io.BytesIO(f"Bad token {secret}".encode("utf-8")),
        )
        self.addCleanup(err.close)
        with mock.patch("urllib.request.urlopen", side_effect=err):
            res_err = rw.cancel_task("task-abc-123")
        self.assertFalse(res_err["cancelled"])
        self.assertNotIn(secret, res_err["message"])
        self.assertIn("[REDACTED]", res_err["message"])

        # Empty task id rejected without network call
        with mock.patch("urllib.request.urlopen") as m_open:
            res_empty = rw.cancel_task("   ")
        m_open.assert_not_called()
        self.assertFalse(res_empty["cancelled"])
        self.assertEqual(res_empty["status"], "invalid_request")

    def test_render_strictly_blocks_over_budget_even_with_confirm_paid_true(self) -> None:
        database.update_project_settings("e2", production_mode="premium", budget_limit_usd=0.20)
        with mock.patch.object(RunwayVideoProvider, "generate_clip") as m_gen:
            resp = asyncio.run(
                main.render_project_scene_clip(
                    project_id="e2",
                    scene_number=1,
                    x_runway_key="rk_secret_budget",
                    x_confirm_paid="true",
                )
            )
        m_gen.assert_not_called()
        self.assertIsInstance(resp, JSONResponse)
        self.assertEqual(resp.status_code, 402)
        body = json.loads(resp.body.decode("utf-8"))
        self.assertEqual(body["code"], "budget_exceeded")
        self.assertEqual(body["estimate"]["model"], "gen4_turbo")
        self.assertEqual(body["estimate"]["estimated_usd"], 0.25)
        self.assertNotIn("rk_secret_budget", resp.body.decode("utf-8"))

        # Explicit gen4.5 selection reflects $0.60 estimate and still blocks
        with mock.patch.object(RunwayVideoProvider, "generate_clip") as m_gen:
            resp_45 = asyncio.run(
                main.render_project_scene_clip(
                    project_id="e2",
                    scene_number=1,
                    x_runway_key="rk_secret_budget",
                    x_confirm_paid="true",
                    x_runway_model="gen4.5",
                )
            )
        m_gen.assert_not_called()
        self.assertIsInstance(resp_45, JSONResponse)
        self.assertEqual(resp_45.status_code, 402)
        body_45 = json.loads(resp_45.body.decode("utf-8"))
        self.assertEqual(body_45["estimate"]["model"], "gen4.5")
        self.assertEqual(body_45["estimate"]["estimated_usd"], 0.60)

        # Invalid model returns HTTP 400
        with self.assertRaises(HTTPException) as ctx:
            asyncio.run(
                main.render_project_scene_clip(
                    project_id="e2",
                    scene_number=1,
                    x_runway_key="rk_secret_budget",
                    x_confirm_paid="true",
                    x_runway_model="bad_model",
                )
            )
        self.assertEqual(ctx.exception.status_code, 400)

    def test_prepare_runway_model_selection_and_veo_deprecation_warning(self) -> None:
        sid = int(self.scene["id"])
        # Default Runway model in prepare is cost-safe gen4_turbo ($0.25 for 5s)
        prep_default = asyncio.run(
            main.prepare_scene_video_request(
                "e2",
                sid,
                main.VideoPrepareRequest(provider_id="runway", generation_mode="image_to_video"),
            )
        )
        self.assertEqual(prep_default["model"], "gen4_turbo")
        self.assertEqual(prep_default["estimated_cost_usd"], 0.25)

        # Explicit gen4.5 yields $0.60 for 5s
        prep_45 = asyncio.run(
            main.prepare_scene_video_request(
                "e2",
                sid,
                main.VideoPrepareRequest(
                    provider_id="runway",
                    generation_mode="image_to_video",
                    model="gen4.5",
                ),
            )
        )
        self.assertEqual(prep_45["model"], "gen4.5")
        self.assertEqual(prep_45["estimated_cost_usd"], 0.60)

        # Veo surfaces honest deprecated/unconfigured model metadata & warning
        self.assertTrue(VIDEO_PROVIDER_CAPABILITIES["veo"]["model_configuration_required"])
        self.assertIn(
            DEPRECATED_VEO_PREVIEW_MODEL,
            VIDEO_PROVIDER_CAPABILITIES["veo"]["deprecated_models"],
        )
        with mock.patch.dict(os.environ, {"VEO_MODEL": ""}, clear=False):
            _, needs_cfg, warn = resolve_veo_model()
            self.assertTrue(needs_cfg)
            self.assertIn("Oct 22, 2026", warn or "")
            prep_veo = asyncio.run(
                main.prepare_scene_video_request(
                    "e2",
                    sid,
                    main.VideoPrepareRequest(provider_id="veo", generation_mode="image_to_video"),
                )
            )
        self.assertTrue(
            any("Oct 22, 2026" in w for w in prep_veo["validation"]["warnings"])
        )

        # Explicit active replacement model clears the deprecation warning from resolve_veo_model
        model_id, needs_cfg_ok, warn_ok = resolve_veo_model("veo-3.1-generate-001")
        self.assertEqual(model_id, "veo-3.1-generate-001")
        self.assertFalse(needs_cfg_ok)
        self.assertIsNone(warn_ok)


if __name__ == "__main__":
    unittest.main()
