import asyncio
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from app import main
from app.models import database
from app.providers.base import (
    FFmpegLocalVideoProvider,
    MockVideoProvider,
    VideoGenerationRequest,
    list_registered_video_providers,
    validate_video_generation_request,
)
from app.providers.registry import list_all_providers
from app.providers.runway_provider import RunwayVideoProvider


class TestCharacterMemoryStage4(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_dir = Path(self._tmp.name)
        self.db_path = self.tmp_dir / "stage4.db"
        self.projects_dir = self.tmp_dir / "storage" / "projects"
        self.projects_dir.mkdir(parents=True, exist_ok=True)
        self._p_db = mock.patch.object(database, "DB_PATH", self.db_path)
        self._p_root = mock.patch.object(main, "REPO_ROOT", self.tmp_dir)
        self._p_proj = mock.patch.object(main, "PROJECTS_DIR", self.projects_dir)
        self._p_db.start()
        self._p_root.start()
        self._p_proj.start()
        database.init_db()
        database.upsert_project("p1", "Stage 4", "anime")

    def tearDown(self) -> None:
        self._p_proj.stop()
        self._p_root.stop()
        self._p_db.stop()
        self._tmp.cleanup()

    def test_honest_capabilities_on_providers_and_registry(self) -> None:
        ff = FFmpegLocalVideoProvider().capabilities
        self.assertTrue(ff["supports_image_to_video"])
        self.assertFalse(ff["supports_text_to_video"])
        self.assertFalse(ff["supports_multi_reference"])
        self.assertEqual(ff["max_reference_images"], 0)
        self.assertFalse(ff["supports_character_identity"])
        self.assertFalse(ff["supports_multiple_characters"])
        self.assertFalse(ff["supports_negative_prompt"])

        mk = MockVideoProvider().capabilities
        self.assertTrue(mk["supports_image_to_video"])
        self.assertFalse(mk["supports_multi_reference"])
        self.assertEqual(mk["max_reference_images"], 0)
        self.assertFalse(mk["supports_async_jobs"])

        rw = RunwayVideoProvider(api_key="rk_dummy").capabilities
        self.assertTrue(rw["supports_image_to_video"])
        self.assertEqual(rw["max_reference_images"], 1)
        self.assertFalse(rw["supports_multi_reference"])
        self.assertFalse(rw["supports_character_identity"])
        self.assertFalse(rw["supports_multiple_characters"])
        self.assertFalse(rw["supports_negative_prompt"])
        self.assertTrue(rw["supports_duration"])
        self.assertTrue(rw["supports_aspect_ratio"])
        self.assertTrue(rw["supports_async_jobs"])
        self.assertTrue(rw["supports_cancellation"])

        # Registry endpoints expose capabilities cleanly.
        reg_by_id = {p["id"]: p for p in list_all_providers() if p["domain"] == "video"}
        self.assertEqual(reg_by_id["ffmpeg"]["capabilities"], ff)
        self.assertEqual(reg_by_id["runway"]["capabilities"], rw)
        self.assertEqual(reg_by_id["mock_video"]["capabilities"], mk)

        listed_by_id = {p["provider_id"]: p for p in list_registered_video_providers()}
        self.assertIn("capabilities", listed_by_id["ffmpeg"])
        self.assertIn("capabilities", listed_by_id["runway"])
        self.assertIn("capabilities", listed_by_id["mock"])

    def test_validate_rejects_unsupported_character_guided_and_multi_ref(self) -> None:
        req = VideoGenerationRequest(
            keyframe_path="scene_1.png",
            prompt_text="Two heroes duel",
            output_path="out.mp4",
            generation_mode="character_guided",
            reference_image_paths=["ref1.png", "ref2.png"],
            character_context="Sora & Kiri",
            negative_prompt="blurry hands",
        )

        ff_val = validate_video_generation_request(
            FFmpegLocalVideoProvider(),
            req,
            character_count=2,
        )
        self.assertFalse(ff_val["valid"])
        self.assertTrue(any("at most 0 reference" in e for e in ff_val["errors"]))
        self.assertTrue(any("character-identity" in e for e in ff_val["errors"]))
        self.assertTrue(any("multiple simultaneous" in e for e in ff_val["errors"]))
        self.assertTrue(any("negative_prompt" in w for w in ff_val["warnings"]))
        self.assertIsNotNone(ff_val["fallback_suggestion"])

        rw_val = validate_video_generation_request(
            RunwayVideoProvider(api_key="rk_dummy"),
            req,
            character_count=2,
        )
        self.assertFalse(rw_val["valid"])
        self.assertTrue(any("at most 1 reference" in e for e in rw_val["errors"]))
        self.assertIsNotNone(rw_val["fallback_suggestion"])

        # Simple image_to_video on ffmpeg passes cleanly.
        ok_val = validate_video_generation_request(
            FFmpegLocalVideoProvider(),
            VideoGenerationRequest(
                keyframe_path="scene_1.png",
                prompt_text="Subtle pan",
                output_path="out.mp4",
                generation_mode="image_to_video",
            ),
        )
        self.assertTrue(ok_val["valid"])
        self.assertEqual(ok_val["errors"], [])

    def test_video_prepare_dry_run_and_cost_offline_guards(self) -> None:
        c1 = database.add_character("p1", "Sora", "Mage", hair="silver")
        c2 = database.add_character("p1", "Kiri", "Knight", hair="black")
        o_battle = database.add_character_outfit("p1", int(c1["id"]), "Battle", description="Black cloak")
        database.add_character_reference(
            "p1",
            int(c1["id"]),
            "storage/projects/p1/characters/sora_face.png",
            category="face",
            is_primary=True,
        )
        database.add_character_reference(
            "p1",
            int(c1["id"]),
            "storage/projects/p1/characters/sora_battle.png",
            category="outfit",
            outfit_id=int(o_battle["id"]),
        )
        scene = database.append_scene(
            "p1",
            {
                "scene_number": 1,
                "title": "Bridge",
                "narration": "Sora and Kiri stand ready.",
                "visual_prompt": "Rainy bridge at night",
                "camera_angle": "wide",
                "duration_seconds": 5,
                "keyframe_path": "storage/projects/p1/keyframes/scene_1.png",
            },
        )
        sid = int(scene["id"])
        database.upsert_scene_character_assignment("p1", sid, int(c1["id"]), outfit_id=int(o_battle["id"]))
        database.upsert_scene_character_assignment("p1", sid, int(c2["id"]))

        # Dry-run never instantiates Runway or logs usage.
        with mock.patch.object(main, "RunwayVideoProvider") as rw_cls:
            prep_rw = asyncio.run(
                main.prepare_scene_video_request(
                    "p1",
                    sid,
                    main.VideoPrepareRequest(
                        provider_id="runway",
                        generation_mode="character_guided",
                        negative_prompt="extra fingers",
                    ),
                )
            )
        rw_cls.assert_not_called()
        self.assertEqual(database.get_provider_usage_summary("p1")["count"], 0)
        self.assertEqual(prep_rw["estimated_cost_usd"], 0.25)
        self.assertTrue(prep_rw["requires_paid_approval"])
        self.assertTrue(prep_rw["blocked_by_production_mode"])
        self.assertFalse(prep_rw["validation"]["valid"])
        self.assertEqual(
            prep_rw["request_preview"]["reference_image_paths"],
            [
                "storage/projects/p1/characters/sora_face.png",
                "storage/projects/p1/characters/sora_battle.png",
            ],
        )
        self.assertIn("Battle (Black cloak)", prep_rw["request_preview"]["prompt_text"])

        # Offline + tight budget flags surface clearly.
        database.update_project_settings(
            "p1",
            production_mode="premium",
            offline_mode=True,
            budget_limit_usd=0.10,
        )
        prep_guarded = asyncio.run(
            main.prepare_scene_video_request(
                "p1",
                sid,
                main.VideoPrepareRequest(provider_id="runway", generation_mode="image_to_video"),
            )
        )
        self.assertTrue(prep_guarded["offline_mode"])
        self.assertTrue(prep_guarded["blocked_by_offline"])
        self.assertTrue(prep_guarded["would_exceed_budget"])

        # Free local ffmpeg dry-run with use_character_memory=False passes cleanly at $0.00.
        prep_ff = asyncio.run(
            main.prepare_scene_video_request(
                "p1",
                sid,
                main.VideoPrepareRequest(
                    provider_id="ffmpeg",
                    generation_mode="image_to_video",
                    use_character_memory=False,
                ),
            )
        )
        self.assertEqual(prep_ff["estimated_cost_usd"], 0.0)
        self.assertFalse(prep_ff["requires_paid_approval"])
        self.assertTrue(prep_ff["validation"]["valid"])


if __name__ == "__main__":
    unittest.main()
