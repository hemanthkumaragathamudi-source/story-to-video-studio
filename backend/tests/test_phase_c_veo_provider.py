"""Stage C2 mocked unit tests for Google Veo 3.1 adapter & Runway cost estimate fix."""

from __future__ import annotations

import asyncio
import io
import json
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

from app import main
from app.models import database
from app.providers.base import (
    PROVIDER_REGISTRY,
    VIDEO_PROVIDER_CAPABILITIES,
    VideoGenerationRequest,
    list_registered_video_providers,
    validate_video_generation_request,
)
from app.providers.registry import list_all_providers
from app.providers.runway_provider import (
    RUNWAY_EST_USD_PER_SEC,
    RUNWAY_MODEL_EST_USD_PER_SEC,
    RunwayVideoProvider,
)
from app.providers.veo_provider import (
    DEFAULT_VEO_MODEL,
    VEO_EST_USD_PER_SEC,
    VEO_FORCED_REF_DURATION,
    VeoVideoProvider,
)


def _fake_response(payload: bytes | dict) -> mock.MagicMock:
    raw = json.dumps(payload).encode("utf-8") if isinstance(payload, dict) else payload
    cm = mock.MagicMock()
    cm.read.return_value = raw
    cm.__enter__.return_value = cm
    cm.__exit__.return_value = False
    return cm


class TestPhaseCVeoProvider(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_dir = Path(self._tmp.name)
        self.db_path = self.tmp_dir / "stage_c2.db"
        self.projects_dir = self.tmp_dir / "storage" / "projects"
        self.projects_dir.mkdir(parents=True, exist_ok=True)
        self._p_db = mock.patch.object(database, "DB_PATH", self.db_path)
        self._p_root = mock.patch.object(main, "REPO_ROOT", self.tmp_dir)
        self._p_proj = mock.patch.object(main, "PROJECTS_DIR", self.projects_dir)
        self._p_db.start()
        self._p_root.start()
        self._p_proj.start()
        database.init_db()
        database.upsert_project("p_veo", "Phase C Veo", "anime")

    def tearDown(self) -> None:
        self._p_proj.stop()
        self._p_root.stop()
        self._p_db.stop()
        self._tmp.cleanup()

    def test_capabilities_and_registry_registration(self) -> None:
        self.assertIn("veo", VIDEO_PROVIDER_CAPABILITIES)
        self.assertIn("veo", PROVIDER_REGISTRY)

        caps = VIDEO_PROVIDER_CAPABILITIES["veo"]
        self.assertTrue(caps["supports_text_to_video"])
        self.assertTrue(caps["supports_image_to_video"])
        self.assertTrue(caps["supports_multi_reference"])
        self.assertEqual(caps["max_reference_images"], 3)
        self.assertTrue(caps["supports_character_identity"])
        self.assertFalse(caps["supports_multiple_characters"])
        self.assertFalse(caps["supports_negative_prompt"])
        self.assertTrue(caps["supports_duration"])
        self.assertTrue(caps["supports_aspect_ratio"])
        self.assertTrue(caps["supports_async_jobs"])
        self.assertFalse(caps["supports_cancellation"])
        self.assertEqual(caps["supported_resolutions"], ["720p", "1080p"])
        self.assertTrue(caps["supports_native_audio"])
        self.assertTrue(caps["supports_last_frame"])
        self.assertEqual(caps["reference_forces_duration"], 8)

        # Backward-compatible optional keys exist on every registered capability block
        for pid, entry in VIDEO_PROVIDER_CAPABILITIES.items():
            for key in (
                "supported_resolutions",
                "supports_native_audio",
                "supports_last_frame",
                "reference_forces_duration",
            ):
                self.assertIn(key, entry, f"Missing {key} on {pid}")

        veo = VeoVideoProvider(api_key="gm_secret_test")
        self.assertEqual(veo.capabilities, caps)
        self.assertEqual(veo.model, DEFAULT_VEO_MODEL)
        self.assertTrue(veo.is_paid)

        video_ids = {item["provider_id"] for item in list_registered_video_providers()}
        self.assertIn("veo", video_ids)

        unified = list_all_providers()
        veo_desc = next((d for d in unified if d["id"] == "veo" and d["domain"] == "video"), None)
        self.assertIsNotNone(veo_desc)
        self.assertTrue(veo_desc["is_paid"])
        self.assertFalse(veo_desc["is_local"])
        self.assertTrue(veo_desc["requires_key"])

    def test_validate_request_forced_duration_and_ref_limit(self) -> None:
        veo_caps = VIDEO_PROVIDER_CAPABILITIES["veo"]
        req_warn = VideoGenerationRequest(
            keyframe_path="scene_1.png",
            prompt_text="Hero looks over the city",
            output_path="out.mp4",
            duration_seconds=5.0,
            generation_mode="character_guided",
            reference_image_paths=["r1.png", "r2.png"],
        )
        res_warn = validate_video_generation_request(
            veo_caps, req_warn, provider_id="veo", character_count=1
        )
        self.assertTrue(res_warn["valid"])
        self.assertTrue(any("8s" in w for w in res_warn["warnings"]))

        req_too_many = VideoGenerationRequest(
            keyframe_path="scene_1.png",
            prompt_text="Crowd scene",
            output_path="out.mp4",
            duration_seconds=8.0,
            generation_mode="character_guided",
            reference_image_paths=["r1.png", "r2.png", "r3.png", "r4.png"],
        )
        res_err = validate_video_generation_request(
            veo_caps, req_too_many, provider_id="veo", character_count=1
        )
        self.assertFalse(res_err["valid"])
        self.assertTrue(any("at most 3" in e for e in res_err["errors"]))

    def test_veo_generate_clip_mocked_polling_and_atomic_write(self) -> None:
        kf = self.tmp_dir / "kf.png"
        r1 = self.tmp_dir / "r1.png"
        r2 = self.tmp_dir / "r2.png"
        for p in (kf, r1, r2):
            p.write_bytes(b"\x89PNG\r\n\x1a\n" + b"0" * 16)
        out = self.tmp_dir / "clips" / "scene_1.mp4"

        secret = "gm_live_secret_xyz987"
        provider = VeoVideoProvider(api_key=secret, poll_interval_seconds=0.01, max_wait_seconds=5.0)
        captured_requests: list = []

        responses = [
            _fake_response({"name": "operations/veo-op-123"}),
            _fake_response({"name": "operations/veo-op-123", "done": False}),
            _fake_response(
                {
                    "name": "operations/veo-op-123",
                    "done": True,
                    "response": {
                        "generateVideoResponse": {
                            "generatedSamples": [
                                {"video": {"uri": "https://example.invalid/video.mp4"}}
                            ]
                        }
                    },
                }
            ),
            _fake_response(b"FAKE_MP4_BYTES_FOR_TEST"),
        ]

        def _fake_urlopen(req, timeout=30):
            captured_requests.append(req)
            return responses.pop(0)

        req = VideoGenerationRequest(
            keyframe_path=str(kf),
            prompt_text="Anime hero steps forward in the rain",
            output_path=str(out),
            duration_seconds=5.0,
            aspect_ratio="16:9",
            generation_mode="character_guided",
            reference_image_paths=[str(r1), str(r2)],
        )

        with (
            mock.patch("urllib.request.urlopen", side_effect=_fake_urlopen),
            mock.patch("time.sleep", return_value=None),
        ):
            res = provider.generate_clip(req)

        self.assertTrue(res.rendered)
        self.assertEqual(res.status, "rendered")
        self.assertEqual(res.provider, "veo")
        self.assertEqual(res.task_id, "operations/veo-op-123")
        self.assertEqual(res.duration_seconds, float(VEO_FORCED_REF_DURATION))
        self.assertEqual(res.estimated_cost_usd, round(8 * VEO_EST_USD_PER_SEC, 2))
        self.assertTrue(out.is_file())
        self.assertEqual(out.read_bytes(), b"FAKE_MP4_BYTES_FOR_TEST")
        self.assertTrue(any("8s" in w for w in res.extra.get("warnings", [])))

        # Verify request payload encodes refs + forces durationSeconds=8 + uses x-goog-api-key header
        create_req = captured_requests[0]
        self.assertIn(":predictLongRunning", create_req.full_url)
        self.assertEqual(create_req.get_header("X-goog-api-key"), secret)
        body = json.loads(create_req.data.decode("utf-8"))
        self.assertEqual(body["parameters"]["durationSeconds"], 8)
        self.assertEqual(body["parameters"]["aspectRatio"], "16:9")
        inst = body["instances"][0]
        self.assertIn("image", inst)
        self.assertEqual(len(inst["referenceImages"]), 2)
        self.assertEqual(inst["referenceImages"][0]["referenceType"], "asset")

    def test_veo_redacts_secret_on_http_and_url_errors(self) -> None:
        out = self.tmp_dir / "fail.mp4"
        secret = "gm_ultra_secret_token_456"
        provider = VeoVideoProvider(api_key=secret, poll_interval_seconds=0.01, max_wait_seconds=5.0)
        req = VideoGenerationRequest(
            keyframe_path="",
            prompt_text="Test",
            output_path=str(out),
            duration_seconds=4.0,
            generation_mode="text_to_video",
        )

        http_err = urllib.error.HTTPError(
            url="https://generativelanguage.googleapis.com/v1beta/test",
            code=403,
            msg="Forbidden",
            hdrs=None,
            fp=io.BytesIO(f"Invalid key {secret}".encode("utf-8")),
        )
        try:
            with mock.patch("urllib.request.urlopen", side_effect=http_err):
                res_http = provider.generate_clip(req)
        finally:
            http_err.close()
        self.assertFalse(res_http.rendered)
        self.assertEqual(res_http.status, "veo_error")
        self.assertNotIn(secret, res_http.error_message or "")
        self.assertIn("[REDACTED]", res_http.error_message or "")

        url_err = urllib.error.URLError(f"proxy auth failed for {secret}")
        with mock.patch("urllib.request.urlopen", side_effect=url_err):
            res_url = provider.generate_clip(req)
        self.assertFalse(res_url.rendered)
        self.assertEqual(res_url.status, "veo_error")
        self.assertNotIn(secret, res_url.error_message or "")
        self.assertIn("[REDACTED]", res_url.error_message or "")

    def test_veo_rejects_more_than_three_references_and_empty_key(self) -> None:
        with self.assertRaises(ValueError):
            VeoVideoProvider(api_key="   ")

        provider = VeoVideoProvider(api_key="gm_key_ok")
        refs = []
        for i in range(4):
            rp = self.tmp_dir / f"ref_{i}.png"
            rp.write_bytes(b"\x89PNG\r\n\x1a\n")
            refs.append(str(rp))

        with mock.patch("urllib.request.urlopen") as m_open:
            res = provider.generate_clip(
                VideoGenerationRequest(
                    keyframe_path="",
                    prompt_text="Too many refs",
                    output_path=str(self.tmp_dir / "nope.mp4"),
                    duration_seconds=8.0,
                    reference_image_paths=refs,
                )
            )
        m_open.assert_not_called()
        self.assertFalse(res.rendered)
        self.assertEqual(res.status, "invalid_request")

    def test_runway_cost_estimates_gen45_and_gen4_turbo(self) -> None:
        self.assertEqual(RUNWAY_EST_USD_PER_SEC, 0.12)
        self.assertEqual(RUNWAY_MODEL_EST_USD_PER_SEC["gen4.5"], 0.12)
        self.assertEqual(RUNWAY_MODEL_EST_USD_PER_SEC["gen4_turbo"], 0.05)

        rw_default = RunwayVideoProvider(api_key="rk_dummy")
        self.assertEqual(rw_default.estimate_cost(5.0)["estimated_usd"], 0.60)
        self.assertEqual(rw_default.estimate_cost(9.0)["estimated_usd"], 1.20)

        rw_turbo = RunwayVideoProvider(api_key="rk_dummy", model="gen4_turbo")
        self.assertEqual(rw_turbo.estimate_cost(5.0)["estimated_usd"], 0.25)
        self.assertEqual(rw_turbo.estimate_cost(9.0)["estimated_usd"], 0.50)

    def test_prepare_endpoint_with_veo_dry_run_and_guards(self) -> None:
        c1 = database.add_character("p_veo", "Sora", "Hero", hair="Black")
        database.add_character_reference(
            "p_veo",
            int(c1["id"]),
            "storage/projects/p_veo/characters/sora_face.png",
            category="face",
            is_primary=True,
        )
        scene = database.append_scene(
            "p_veo",
            {
                "scene_number": 1,
                "title": "Rooftop",
                "narration": "Wind picks up.",
                "visual_prompt": "Anime hero on rooftop at sunset",
                "camera_angle": "medium",
                "duration_seconds": 5,
                "keyframe_path": "storage/projects/p_veo/keyframes/scene_1.png",
            },
        )
        sid = int(scene["id"])
        database.upsert_scene_character_assignment("p_veo", sid, int(c1["id"]))

        with mock.patch("app.providers.veo_provider.VeoVideoProvider.generate_clip") as m_gen:
            prep = asyncio.run(
                main.prepare_scene_video_request(
                    "p_veo",
                    sid,
                    main.VideoPrepareRequest(
                        provider_id="veo",
                        generation_mode="character_guided",
                    ),
                )
            )
        m_gen.assert_not_called()
        self.assertEqual(prep["provider_id"], "veo")
        self.assertEqual(prep["estimated_cost_usd"], 3.20)
        self.assertTrue(prep["requires_paid_approval"])
        self.assertTrue(prep["blocked_by_production_mode"])
        self.assertTrue(prep["validation"]["valid"])
        self.assertTrue(any("8s" in w for w in prep["validation"]["warnings"]))
        self.assertEqual(database.get_provider_usage_summary("p_veo")["count"], 0)

        database.update_project_settings(
            "p_veo",
            production_mode="premium",
            offline_mode=True,
            budget_limit_usd=2.00,
        )
        prep_guarded = asyncio.run(
            main.prepare_scene_video_request(
                "p_veo",
                sid,
                main.VideoPrepareRequest(
                    provider_id="veo",
                    generation_mode="image_to_video",
                    use_character_memory=False,
                    duration_seconds=4.0,
                ),
            )
        )
        # No refs + requested 4s -> 4 * $0.40 = $1.60 (within $2.00 budget, blocked by offline)
        self.assertEqual(prep_guarded["estimated_cost_usd"], 1.60)
        self.assertTrue(prep_guarded["blocked_by_offline"])
        self.assertFalse(prep_guarded["would_exceed_budget"])

        # With ref attached -> forced 8s ($3.20) exceeds $2.00 budget
        prep_over = asyncio.run(
            main.prepare_scene_video_request(
                "p_veo",
                sid,
                main.VideoPrepareRequest(
                    provider_id="veo",
                    generation_mode="character_guided",
                    duration_seconds=4.0,
                ),
            )
        )
        self.assertEqual(prep_over["estimated_cost_usd"], 3.20)
        self.assertTrue(prep_over["would_exceed_budget"])
        self.assertTrue(prep_over["blocked_by_offline"])


if __name__ == "__main__":
    unittest.main()
