import asyncio
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fastapi.responses import JSONResponse

from app import main
from app.models import database
from app.providers.image_provider import MockImageProvider


class TestPhaseBRenderMemory(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_dir = Path(self._tmp.name)
        self.db_path = self.tmp_dir / "phase_b.db"
        self.projects_dir = self.tmp_dir / "storage" / "projects"
        self.projects_dir.mkdir(parents=True, exist_ok=True)
        self._p_db = mock.patch.object(database, "DB_PATH", self.db_path)
        self._p_root = mock.patch.object(main, "REPO_ROOT", self.tmp_dir)
        self._p_proj = mock.patch.object(main, "PROJECTS_DIR", self.projects_dir)
        self._p_db.start()
        self._p_root.start()
        self._p_proj.start()
        database.init_db()
        database.upsert_project("pb", "Phase B", "anime")

        kf_dir = self.projects_dir / "pb" / "keyframes"
        kf_dir.mkdir(parents=True, exist_ok=True)
        kf_file = Path(MockImageProvider().generate_keyframe("PB", str(kf_dir / "scene_1.png")))
        self.kf_rel = kf_file.relative_to(self.tmp_dir).as_posix()

        self.c1 = database.add_character(
            "pb",
            "Sora",
            "Wind mage",
            hair="silver",
            eye_color="amber",
            consistency_mode="locked",
            consistency_instructions="Keep scar visible.",
        )
        self.c2 = database.add_character("pb", "Kiri", "Knight", hair="black")
        self.o_battle = database.add_character_outfit(
            "pb",
            int(self.c1["id"]),
            "Battle Cloak",
            description="Indigo cloak",
        )
        database.add_character_reference(
            "pb",
            int(self.c1["id"]),
            "storage/projects/pb/characters/sora_1.png",
            category="front",
            is_primary=True,
        )
        database.add_character_reference(
            "pb",
            int(self.c1["id"]),
            "storage/projects/pb/characters/sora_2.png",
            category="outfit",
            outfit_id=int(self.o_battle["id"]),
        )
        self.scene = database.append_scene(
            "pb",
            {
                "scene_number": 1,
                "title": "Storm Gate",
                "narration": "Sora and Kiri brace for impact.",
                "visual_prompt": "Rainy iron gate",
                "camera_angle": "low angle",
                "duration_seconds": 5,
                "keyframe_path": self.kf_rel,
            },
        )
        database.upsert_scene_character_assignment(
            "pb",
            int(self.scene["id"]),
            int(self.c1["id"]),
            outfit_id=int(self.o_battle["id"]),
            appearance_override="Cloak soaked in rain",
        )
        database.upsert_scene_character_assignment(
            "pb",
            int(self.scene["id"]),
            int(self.c2["id"]),
        )

    def tearDown(self) -> None:
        self._p_proj.stop()
        self._p_root.stop()
        self._p_db.stop()
        self._tmp.cleanup()

    def test_single_scene_runway_receives_compiled_prompt_and_honest_metadata(self) -> None:
        database.update_project_settings("pb", production_mode="premium", offline_mode=False)
        with mock.patch.object(main, "RunwayVideoProvider") as rw_cls:
            rw_inst = rw_cls.return_value
            rw_inst.model = "gen4.5"
            rw_inst.estimate_cost.return_value = {"duration_seconds": 5, "estimated_usd": 0.25}
            rw_inst.generate_clip.return_value = {"status": "runway_error", "rendered": False, "message": "mocked"}

            res = asyncio.run(
                main.render_project_scene_clip(
                    project_id="pb",
                    scene_number=1,
                    x_runway_key="rk_secret",
                    x_confirm_paid="true",
                )
            )
        call_kwargs = rw_inst.generate_clip.call_args.kwargs
        self.assertIn("Rainy iron gate", call_kwargs["prompt_text"])
        self.assertIn("Battle Cloak (Indigo cloak)", call_kwargs["prompt_text"])
        self.assertIn("Cloak soaked in rain", call_kwargs["prompt_text"])
        self.assertIn("Keep scar visible.", call_kwargs["prompt_text"])
        self.assertTrue(res["render"]["character_memory_used"])
        self.assertEqual(res["render"]["character_count"], 2)
        self.assertFalse(res["render"]["validation"]["valid"])
        self.assertIn("1 keyframe image only", res["render"]["provider_note"])

    def test_worker_render_scene_receives_compiled_prompt_and_honest_metadata(self) -> None:
        database.update_project_settings("pb", production_mode="premium", offline_mode=False, budget_limit_usd=5.0)
        with mock.patch.object(main, "RunwayVideoProvider") as rw_cls:
            rw_inst = rw_cls.return_value
            rw_inst.model = "gen4.5"
            rw_inst.estimate_cost.return_value = {"duration_seconds": 5, "estimated_usd": 0.25}
            rw_inst.generate_clip.return_value = {"status": "runway_error", "rendered": False, "message": "mocked"}

            res = main._worker_render_scene(
                "pb",
                self.scene,
                runway_key="rk_secret",
                confirm_paid=True,
            )
        call_kwargs = rw_inst.generate_clip.call_args.kwargs
        self.assertIn("Battle Cloak (Indigo cloak)", call_kwargs["prompt_text"])
        self.assertIn("Cloak soaked in rain", call_kwargs["prompt_text"])
        self.assertTrue(res["character_memory_used"])
        self.assertEqual(res["character_count"], 2)
        self.assertIn("validation", res)

    def test_ffmpeg_local_render_is_honest_and_respects_offline_budget(self) -> None:
        with mock.patch.object(
            main,
            "render_scene_clip",
            return_value={"status": "rendered", "rendered": True, "provider": "ffmpeg", "message": "ok"},
        ):
            res = asyncio.run(
                main.render_project_scene_clip(
                    project_id="pb",
                    scene_number=1,
                    x_runway_key=None,
                    x_confirm_paid=None,
                )
            )
        render = res["render"]
        self.assertFalse(render["character_memory_used"])
        self.assertEqual(render["character_count"], 2)
        self.assertIn("static keyframe image only", render["animation_note"])
        self.assertIn("not AI character video generation", render["animation_note"])

        # Budget guard still returns 402 without confirmation.
        database.update_project_settings("pb", production_mode="premium", budget_limit_usd=0.05)
        blocked = asyncio.run(
            main.render_project_scene_clip(
                project_id="pb",
                scene_number=1,
                x_runway_key="rk_secret",
                x_confirm_paid=None,
            )
        )
        self.assertIsInstance(blocked, JSONResponse)
        self.assertEqual(blocked.status_code, 402)


if __name__ == "__main__":
    unittest.main()
