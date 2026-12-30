import asyncio
import io
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fastapi import HTTPException, UploadFile

from app import main
from app.models import database
from app.providers.image_provider import MockImageProvider
from app.services.character_consistency import build_character_consistency_block


class TestCharacterMemoryStage2(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_dir = Path(self._tmp.name)
        self.db_path = self.tmp_dir / "stage2.db"
        self.projects_dir = self.tmp_dir / "storage" / "projects"
        self.projects_dir.mkdir(parents=True, exist_ok=True)
        self._p_db = mock.patch.object(database, "DB_PATH", self.db_path)
        self._p_root = mock.patch.object(main, "REPO_ROOT", self.tmp_dir)
        self._p_proj = mock.patch.object(main, "PROJECTS_DIR", self.projects_dir)
        self._p_db.start()
        self._p_root.start()
        self._p_proj.start()
        database.init_db()
        database.upsert_project("p1", "Cast", "anime")
        database.upsert_project("p2", "Other", "anime")
        sample = self.tmp_dir / "sample.png"
        MockImageProvider().generate_keyframe("Stage 2", str(sample))
        self.png_bytes = sample.read_bytes()

    def tearDown(self) -> None:
        self._p_proj.stop()
        self._p_root.stop()
        self._p_db.stop()
        self._tmp.cleanup()

    def test_outfit_crud_single_default_and_scoping(self) -> None:
        c1 = database.add_character("p1", "Sora", "Lead")
        c2 = database.add_character("p1", "Kiri", "Rival")
        cid1, cid2 = int(c1["id"]), int(c2["id"])

        o1 = asyncio.run(
            main.create_character_outfit(
                "p1",
                cid1,
                main.CharacterOutfitCreateRequest(
                    name="Casual",
                    description="White hoodie",
                    is_default=True,
                ),
            )
        )
        self.assertIs(o1["is_default"], True)

        o2 = asyncio.run(
            main.create_character_outfit(
                "p1",
                cid1,
                main.CharacterOutfitCreateRequest(
                    name="Battle Armor",
                    description="Black cloak with silver clasp",
                    is_default=True,
                ),
            )
        )
        self.assertIs(o2["is_default"], True)
        listed = asyncio.run(main.get_character_outfits("p1", cid1))
        self.assertEqual(len(listed), 2)
        by_id = {int(o["id"]): o for o in listed}
        self.assertIs(by_id[int(o1["id"])]["is_default"], False)
        self.assertIs(by_id[int(o2["id"])]["is_default"], True)

        edited = asyncio.run(
            main.edit_character_outfit(
                "p1",
                cid1,
                int(o1["id"]),
                main.CharacterOutfitUpdateRequest(description="Navy jacket", is_default=True),
            )
        )
        self.assertEqual(edited["description"], "Navy jacket")
        self.assertIs(edited["is_default"], True)
        self.assertIs(database.get_character_outfit("p1", cid1, int(o2["id"]))["is_default"], False)

        # Reject cross-character outfit_id on reference upload.
        with self.assertRaises(HTTPException) as bad_upload:
            asyncio.run(
                main.upload_character_extra_reference(
                    "p1",
                    cid2,
                    file=UploadFile(filename="x.png", file=io.BytesIO(self.png_bytes)),
                    outfit_id=str(o1["id"]),
                )
            )
        self.assertEqual(bad_upload.exception.status_code, 400)

        # Reject cross-character outfit_id on reference patch.
        c2_ref = asyncio.run(
            main.upload_character_extra_reference(
                "p1",
                cid2,
                file=UploadFile(filename="c2.png", file=io.BytesIO(self.png_bytes)),
            )
        )
        with self.assertRaises(HTTPException) as bad_patch:
            asyncio.run(
                main.edit_character_extra_reference(
                    "p1",
                    cid2,
                    int(c2_ref["id"]),
                    main.CharacterReferenceUpdateRequest(outfit_id=int(o1["id"])),
                )
            )
        self.assertEqual(bad_patch.exception.status_code, 400)

    def test_delete_outfit_preserves_character_and_nulls_reference_outfit_id(self) -> None:
        c = database.add_character("p1", "Jin", "Hunter", outfit="School Uniform")
        cid = int(c["id"])
        outfit = database.add_character_outfit("p1", cid, "Shadow Coat", description="Long black coat")
        oid = int(outfit["id"])

        ref = asyncio.run(
            main.upload_character_extra_reference(
                "p1",
                cid,
                file=UploadFile(filename="coat.png", file=io.BytesIO(self.png_bytes)),
                category="outfit",
                outfit_id=str(oid),
            )
        )
        self.assertEqual(ref["outfit_id"], oid)
        ref_file = self.tmp_dir / ref["image_path"]
        self.assertTrue(ref_file.is_file())

        res = asyncio.run(main.remove_character_outfit("p1", cid, oid))
        self.assertTrue(res["deleted"])

        # Character's legacy flat outfit column stays untouched.
        char_after = database.get_character("p1", cid)
        self.assertEqual(char_after["outfit"], "School Uniform")

        # Reference row & file remain intact, with outfit_id nulled.
        ref_after = database.get_character_reference("p1", cid, int(ref["id"]))
        self.assertIsNotNone(ref_after)
        self.assertIsNone(ref_after["outfit_id"])
        self.assertTrue(ref_file.is_file())

    def test_consistency_block_locked_unlocked_and_custom_with_outfit(self) -> None:
        char = {
            "id": 1,
            "name": "Aoi",
            "character_role": "protagonist",
            "description": "Calm swordswoman",
            "facial_features": "scar over left brow",
            "eye_color": "amber",
            "hair": "silver ponytail",
            "body_type": "lean",
            "outfit": "School Uniform",
            "consistency_mode": "locked",
            "consistency_instructions": "Always keep the scar visible.",
        }
        battle_outfit = {"id": 9, "name": "Battle Gear", "description": "Black armor plates"}

        locked = build_character_consistency_block(char, battle_outfit)
        self.assertEqual(locked["consistency_mode"], "locked")
        self.assertIn("silver ponytail", locked["prompt_block"])
        self.assertIn("amber", locked["prompt_block"])
        self.assertIn("Battle Gear (Black armor plates)", locked["prompt_block"])
        self.assertNotIn("School Uniform", locked["prompt_block"])

        unlocked_char = {**char, "consistency_mode": "unlocked"}
        unlocked = build_character_consistency_block(unlocked_char)
        self.assertEqual(unlocked["consistency_mode"], "unlocked")
        self.assertIn("flexible visual interpretation", unlocked["prompt_block"].lower())
        self.assertIn("School Uniform", unlocked["prompt_block"])

        custom_char = {**char, "consistency_mode": "custom"}
        custom = build_character_consistency_block(custom_char, battle_outfit)
        self.assertEqual(custom["consistency_mode"], "custom")
        self.assertIn("Always keep the scar visible.", custom["prompt_block"])
        self.assertIn("Battle Gear (Black armor plates)", custom["prompt_block"])


if __name__ == "__main__":
    unittest.main()
