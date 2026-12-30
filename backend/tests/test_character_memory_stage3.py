import asyncio
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fastapi import HTTPException

from app import main
from app.models import database
from app.services.character_prompt_builder import build_scene_reference_bundle


class TestCharacterMemoryStage3(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_dir = Path(self._tmp.name)
        self.db_path = self.tmp_dir / "stage3.db"
        self.projects_dir = self.tmp_dir / "storage" / "projects"
        self.projects_dir.mkdir(parents=True, exist_ok=True)
        self._p_db = mock.patch.object(database, "DB_PATH", self.db_path)
        self._p_root = mock.patch.object(main, "REPO_ROOT", self.tmp_dir)
        self._p_proj = mock.patch.object(main, "PROJECTS_DIR", self.projects_dir)
        self._p_db.start()
        self._p_root.start()
        self._p_proj.start()
        database.init_db()
        database.upsert_project("p1", "Stage 3", "anime")
        database.upsert_project("p2", "Other", "anime")

    def tearDown(self) -> None:
        self._p_proj.stop()
        self._p_root.stop()
        self._p_db.stop()
        self._tmp.cleanup()

    def test_assignment_crud_upsert_sync_and_cross_project_rejection(self) -> None:
        c1 = database.add_character("p1", "Sora", "Mage", hair="silver", eye_color="amber")
        c_other = database.add_character("p2", "Stranger", "Outsider")
        o_casual = database.add_character_outfit("p1", int(c1["id"]), "Casual", description="White hoodie", is_default=True)
        o_battle = database.add_character_outfit("p1", int(c1["id"]), "Battle", description="Dark cloak")
        scene = database.append_scene(
            "p1",
            {
                "scene_number": 1,
                "title": "Opening",
                "narration": "Sora enters the hall.",
                "visual_prompt": "Dim cathedral interior",
                "camera_angle": "wide",
                "duration_seconds": 5,
            },
        )
        sid, cid = int(scene["id"]), int(c1["id"])

        created = asyncio.run(
            main.assign_character_to_scene(
                "p1",
                sid,
                main.SceneCharacterAssignRequest(
                    character_id=cid,
                    outfit_id=int(o_battle["id"]),
                    appearance_override="Cloak wet with rain",
                ),
            )
        )
        self.assertEqual(created["character_name"], "Sora")
        self.assertEqual(created["resolved_outfit_id"], int(o_battle["id"]))
        self.assertEqual(database.get_scene_by_id("p1", sid)["character_ids"], [cid])

        # Re-posting same (scene_id, character_id) upserts cleanly (no duplicate row).
        upserted = asyncio.run(
            main.assign_character_to_scene(
                "p1",
                sid,
                main.SceneCharacterAssignRequest(
                    character_id=cid,
                    outfit_id=int(o_casual["id"]),
                    consistency_override="unlocked",
                ),
            )
        )
        self.assertEqual(upserted["id"], created["id"])
        self.assertEqual(upserted["resolved_outfit_name"], "Casual")
        self.assertEqual(upserted["consistency_mode"], "unlocked")
        self.assertEqual(len(asyncio.run(main.get_scene_character_assignments("p1", sid))), 1)

        # Reject cross-project character_id.
        with self.assertRaises(HTTPException) as bad_char:
            asyncio.run(
                main.assign_character_to_scene(
                    "p1",
                    sid,
                    main.SceneCharacterAssignRequest(character_id=int(c_other["id"])),
                )
            )
        self.assertEqual(bad_char.exception.status_code, 400)

        # Patch & delete keep scenes.character_ids synced.
        patched = asyncio.run(
            main.edit_scene_character_assignment(
                "p1",
                sid,
                int(upserted["id"]),
                main.SceneCharacterUpdateRequest(appearance_override="Bandaged wrist"),
            )
        )
        self.assertEqual(patched["appearance_override"], "Bandaged wrist")

        deleted = asyncio.run(main.remove_scene_character_assignment("p1", sid, int(upserted["id"])))
        self.assertTrue(deleted["deleted"])
        self.assertEqual(database.get_scene_by_id("p1", sid)["character_ids"], [])

    def test_scene_reorder_preserves_scene_id_assignments(self) -> None:
        c = database.add_character("p1", "Jin", "Hunter")
        outfit = database.add_character_outfit("p1", int(c["id"]), "Shadow Coat", description="Long coat")
        s1 = database.append_scene(
            "p1",
            {
                "scene_number": 1,
                "title": "One",
                "narration": "First.",
                "visual_prompt": "One",
                "camera_angle": "wide",
                "duration_seconds": 4,
            },
        )
        s2 = database.append_scene(
            "p1",
            {
                "scene_number": 2,
                "title": "Two",
                "narration": "Second.",
                "visual_prompt": "Two",
                "camera_angle": "close-up",
                "duration_seconds": 4,
            },
        )
        s2_id = int(s2["id"])
        database.upsert_scene_character_assignment(
            "p1",
            s2_id,
            int(c["id"]),
            outfit_id=int(outfit["id"]),
            appearance_override="Hood up",
        )

        # Reorder scenes [s2, s1] -> s2 becomes scene_number=1, keeping id=s2_id.
        reordered = database.apply_scene_reorder(
            "p1",
            [
                {"id": s2_id, "new_scene_number": 1, "keyframe_path": None, "clip_path": None, "audio_path": None},
                {"id": int(s1["id"]), "new_scene_number": 2, "keyframe_path": None, "clip_path": None, "audio_path": None},
            ],
        )
        self.assertEqual(int(reordered[0]["id"]), s2_id)
        self.assertEqual(int(reordered[0]["scene_number"]), 1)

        assigns = database.list_scene_character_assignments("p1", s2_id)
        self.assertEqual(len(assigns), 1)
        self.assertEqual(int(assigns[0]["outfit_id"]), int(outfit["id"]))
        self.assertEqual(assigns[0]["appearance_override"], "Hood up")

    def test_suggest_endpoint_is_read_only(self) -> None:
        database.add_character("p1", "Sora", "Mage")
        c2 = database.add_character("p1", "Kiri", "Knight")
        database.add_character("p1", "Mina", "Healer")
        scene = database.append_scene(
            "p1",
            {
                "scene_number": 1,
                "title": "Clash",
                "narration": "Sora: Watch out!\nKiri: I have your back, Sora.",
                "visual_prompt": "Bridge in rain",
                "camera_angle": "medium",
                "duration_seconds": 5,
            },
        )
        sid = int(scene["id"])
        database.upsert_scene_character_assignment("p1", sid, int(c2["id"]))

        resp = asyncio.run(main.suggest_scene_characters("p1", sid))
        names = {s["name"]: s for s in resp["suggestions"]}
        self.assertIn("Sora", names)
        self.assertEqual(names["Sora"]["match_count"], 2)
        self.assertFalse(names["Sora"]["already_assigned"])
        self.assertIn("Kiri", names)
        self.assertTrue(names["Kiri"]["already_assigned"])
        self.assertNotIn("Mina", names)

        # Must never mutate DB assignments.
        self.assertEqual(len(database.list_scene_character_assignments("p1", sid)), 1)

    def test_reference_bundle_determinism_and_ordering(self) -> None:
        char = {
            "id": 10,
            "name": "Aoi",
            "hair": "silver ponytail",
            "eye_color": "amber",
            "outfit": "Legacy Uniform",
            "consistency_mode": "locked",
            "consistency_instructions": "Keep scar visible.",
        }
        outfit_casual = {"id": 1, "character_id": 10, "name": "Casual", "description": "Hoodie", "is_default": True}
        outfit_battle = {"id": 2, "character_id": 10, "name": "Battle", "description": "Black armor", "is_default": False}
        refs = [
            {"id": 101, "image_path": "other_outfit.png", "outfit_id": 1, "is_primary": False, "sort_order": 0},
            {"id": 102, "image_path": "general_b.png", "outfit_id": None, "is_primary": False, "sort_order": 2},
            {"id": 103, "image_path": "battle_match.png", "outfit_id": 2, "is_primary": False, "sort_order": 5},
            {"id": 104, "image_path": "primary_face.png", "outfit_id": None, "is_primary": True, "sort_order": 9},
            {"id": 105, "image_path": "general_a.png", "outfit_id": None, "is_primary": False, "sort_order": 1},
        ]
        scene = {"id": 7, "scene_number": 3, "visual_prompt": "Moonlit rooftop", "camera_angle": "low angle"}
        assignments = [
            {
                "id": 50,
                "character_id": 10,
                "outfit_id": 2,
                "consistency_override": "custom",
                "appearance_override": "Dusty armor after duel",
                "sort_order": 0,
            }
        ]

        bundle = build_scene_reference_bundle(
            scene,
            assignments,
            {10: char},
            {1: outfit_casual, 2: outfit_battle},
            {10: refs},
        )
        self.assertIn("Moonlit rooftop", bundle["prompt_text"])
        self.assertIn("Keep scar visible.", bundle["prompt_text"])
        self.assertIn("Battle (Black armor)", bundle["prompt_text"])
        self.assertIn("Dusty armor after duel", bundle["prompt_text"])
        self.assertEqual(bundle["characters"][0]["consistency_mode"], "custom")
        self.assertEqual(
            [r["ref_id"] for r in bundle["reference_images"]],
            [104, 103, 105, 102, 101],  # primary -> outfit-match -> general sorted -> other outfit
        )
        self.assertTrue(bundle["reference_images"][1]["matches_assigned_outfit"])

        # Same check via dry-run API endpoint against SQLite.
        c_db = database.add_character("p1", "Aoi", "Lead")
        o_db = database.add_character_outfit("p1", int(c_db["id"]), "Battle", description="Black armor")
        s_db = database.append_scene(
            "p1",
            {
                "scene_number": 1,
                "title": "Rooftop",
                "narration": "Aoi draws her blade.",
                "visual_prompt": "Moonlit rooftop",
                "camera_angle": "low angle",
                "duration_seconds": 5,
            },
        )
        database.upsert_scene_character_assignment(
            "p1",
            int(s_db["id"]),
            int(c_db["id"]),
            outfit_id=int(o_db["id"]),
        )
        api_bundle = asyncio.run(main.get_scene_reference_bundle("p1", int(s_db["id"])))
        self.assertEqual(api_bundle["scene_id"], int(s_db["id"]))
        self.assertEqual(len(api_bundle["characters"]), 1)
        self.assertTrue(any("no uploaded reference images" in w for w in api_bundle["warnings"]))


if __name__ == "__main__":
    unittest.main()
