import asyncio
import io
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fastapi import HTTPException, UploadFile

from app import main
from app.models import database
from app.providers.image_provider import MockImageProvider


class TestCharacterMemoryStage1(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_dir = Path(self._tmp.name)
        self.db_path = self.tmp_dir / "stage1.db"
        self.storage_dir = self.tmp_dir / "storage"
        self.projects_dir = self.storage_dir / "projects"
        self.projects_dir.mkdir(parents=True, exist_ok=True)
        self._p_db = mock.patch.object(database, "DB_PATH", self.db_path)
        self._p_root = mock.patch.object(main, "REPO_ROOT", self.tmp_dir)
        self._p_proj = mock.patch.object(main, "PROJECTS_DIR", self.projects_dir)
        self._p_db.start()
        self._p_root.start()
        self._p_proj.start()

        # Generate real PNG bytes once for uploads.
        sample_png = self.tmp_dir / "sample.png"
        MockImageProvider().generate_keyframe("Stage 1", str(sample_png))
        self.png_bytes = sample_png.read_bytes()

    def tearDown(self) -> None:
        self._p_proj.stop()
        self._p_root.stop()
        self._p_db.stop()
        self._tmp.cleanup()

    def test_additive_migration_from_v101_schema_preserves_characters(self) -> None:
        conn = sqlite3.connect(self.db_path)
        conn.execute(
            "CREATE TABLE projects (project_id TEXT PRIMARY KEY, title TEXT, style TEXT, created_at TEXT)"
        )
        conn.execute(
            "INSERT INTO projects (project_id, title, style, created_at) VALUES ('demo', 'Demo', 'anime', '2026-01-01')"
        )
        conn.execute(
            """
            CREATE TABLE characters (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                project_id TEXT,
                name TEXT,
                description TEXT,
                reference_image_path TEXT,
                voice_preset TEXT,
                body_type TEXT,
                height TEXT,
                hair TEXT,
                outfit TEXT,
                art_style TEXT,
                accessories TEXT,
                personality TEXT
            )
            """
        )
        conn.execute(
            "INSERT INTO characters (project_id, name, description, hair) VALUES ('demo', 'Jin', 'Hero', 'black')"
        )
        conn.execute(
            """
            CREATE TABLE character_references (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                project_id TEXT NOT NULL,
                character_id INTEGER NOT NULL,
                image_path TEXT NOT NULL,
                label TEXT,
                created_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            "INSERT INTO character_references (project_id, character_id, image_path, label, created_at) "
            "VALUES ('demo', 1, 'storage/projects/demo/characters/char_1_old.png', 'Front', '2026-01-01')"
        )
        conn.commit()
        conn.close()

        database.init_db()

        chars = database.list_characters("demo")
        self.assertEqual(len(chars), 1)
        self.assertEqual(chars[0]["name"], "Jin")
        self.assertEqual(chars[0]["consistency_mode"], "locked")
        self.assertIsNone(chars[0]["facial_features"])

        refs = database.list_character_references("demo", 1)
        self.assertEqual(len(refs), 1)
        self.assertEqual(refs[0]["category"], "custom")
        self.assertIs(refs[0]["is_primary"], False)
        self.assertEqual(refs[0]["sort_order"], 0)

    def test_character_profile_fields_and_consistency_validation(self) -> None:
        database.init_db()
        database.upsert_project("p1", "Cast", "anime")

        created = asyncio.run(
            main.create_project_character(
                "p1",
                main.CharacterCreateRequest(
                    name="Sora",
                    description="Lead mage",
                    facial_features="scar across left cheek",
                    eye_color="amber",
                    character_role="protagonist",
                    consistency_mode="custom",
                    consistency_instructions="Keep scar visible on left side.",
                ),
            )
        )
        self.assertEqual(created["facial_features"], "scar across left cheek")
        self.assertEqual(created["eye_color"], "amber")
        self.assertEqual(created["character_role"], "protagonist")
        self.assertEqual(created["consistency_mode"], "custom")
        self.assertIsNotNone(created["created_at"])
        self.assertIsNotNone(created["updated_at"])

        updated = asyncio.run(
            main.edit_project_character(
                "p1",
                int(created["id"]),
                main.CharacterUpdateRequest(consistency_mode="unlocked", eye_color="blue"),
            )
        )
        self.assertEqual(updated["consistency_mode"], "unlocked")
        self.assertEqual(updated["eye_color"], "blue")

        with self.assertRaises(HTTPException) as bad_create:
            asyncio.run(
                main.create_project_character(
                    "p1",
                    main.CharacterCreateRequest(name="Bad", consistency_mode="invalid"),
                )
            )
        self.assertEqual(bad_create.exception.status_code, 400)

        with self.assertRaises(HTTPException) as bad_patch:
            asyncio.run(
                main.edit_project_character(
                    "p1",
                    int(created["id"]),
                    main.CharacterUpdateRequest(consistency_mode="bogus"),
                )
            )
        self.assertEqual(bad_patch.exception.status_code, 400)

    def test_reference_upload_metadata_primary_replace_and_reorder(self) -> None:
        database.init_db()
        database.upsert_project("p1", "Refs", "anime")
        char = database.add_character("p1", "Aoi", "Fighter")
        cid = int(char["id"])

        ref1 = asyncio.run(
            main.upload_character_extra_reference(
                "p1",
                cid,
                file=UploadFile(filename="face.png", file=io.BytesIO(self.png_bytes)),
                label="Face close-up",
                category="face",
                description="Neutral expression",
                is_primary=True,
            )
        )
        self.assertEqual(ref1["category"], "face")
        self.assertIs(ref1["is_primary"], True)
        self.assertEqual(ref1["mime_type"], "image/png")
        self.assertEqual(ref1["size_bytes"], len(self.png_bytes))
        self.assertEqual(ref1["sort_order"], 0)
        self.assertEqual(ref1["width"], 1280)
        self.assertEqual(ref1["height"], 720)

        ref2 = asyncio.run(
            main.upload_character_extra_reference(
                "p1",
                cid,
                file=UploadFile(filename="outfit.png", file=io.BytesIO(self.png_bytes)),
                label="Battle outfit",
                category="outfit",
                is_primary=False,
            )
        )
        self.assertEqual(ref2["sort_order"], 1)

        # Toggle primary to ref2 -> clears ref1.
        updated2 = asyncio.run(
            main.edit_character_extra_reference(
                "p1",
                cid,
                int(ref2["id"]),
                main.CharacterReferenceUpdateRequest(is_primary=True, description="Armored look"),
            )
        )
        self.assertIs(updated2["is_primary"], True)
        ref1_after = database.get_character_reference("p1", cid, int(ref1["id"]))
        self.assertIs(ref1_after["is_primary"], False)

        # Replace ref1 image keeping DB id intact & removing old file.
        old_path = self.tmp_dir / ref1["image_path"]
        self.assertTrue(old_path.is_file())
        replaced = asyncio.run(
            main.replace_character_extra_reference(
                "p1",
                cid,
                int(ref1["id"]),
                file=UploadFile(filename="face_v2.png", file=io.BytesIO(self.png_bytes)),
            )
        )
        self.assertEqual(replaced["id"], ref1["id"])
        self.assertNotEqual(replaced["image_path"], ref1["image_path"])
        self.assertFalse(old_path.is_file())
        self.assertTrue((self.tmp_dir / replaced["image_path"]).is_file())

        # Reorder [ref2, ref1].
        reordered = asyncio.run(
            main.reorder_character_extra_references(
                "p1",
                cid,
                main.CharacterReferenceReorderRequest(ref_ids=[int(ref2["id"]), int(ref1["id"])]),
            )
        )
        self.assertEqual([int(r["id"]) for r in reordered], [int(ref2["id"]), int(ref1["id"])])

        # Invalid category returns 400.
        with self.assertRaises(HTTPException) as bad_cat:
            asyncio.run(
                main.upload_character_extra_reference(
                    "p1",
                    cid,
                    file=UploadFile(filename="x.png", file=io.BytesIO(self.png_bytes)),
                    category="unknown_cat",
                )
            )
        self.assertEqual(bad_cat.exception.status_code, 400)

    def test_delete_character_removes_disk_files_and_scrubs_scene_character_ids(self) -> None:
        database.init_db()
        database.upsert_project("p1", "Cleanup", "anime")
        c1 = database.add_character("p1", "Hero", "Lead")
        c2 = database.add_character("p1", "Rival", "Foil")
        cid1, cid2 = int(c1["id"]), int(c2["id"])

        chars_dir = self.projects_dir / "p1" / "characters"
        chars_dir.mkdir(parents=True, exist_ok=True)
        primary_c1 = chars_dir / f"char_{cid1}.png"
        extra_c1 = chars_dir / f"char_{cid1}_deadbeef.png"
        keep_c2 = chars_dir / f"char_{cid2}.png"
        primary_c1.write_bytes(self.png_bytes)
        extra_c1.write_bytes(self.png_bytes)
        keep_c2.write_bytes(self.png_bytes)

        database.append_scene(
            "p1",
            {
                "scene_number": 1,
                "title": "Duel",
                "narration": "They clash.",
                "visual_prompt": "Sword clash",
                "camera_angle": "wide",
                "duration_seconds": 5,
            },
        )
        database.update_scene("p1", 1, character_ids=[cid1, cid2])

        res = asyncio.run(main.remove_project_character("p1", cid1))
        self.assertTrue(res["deleted"])
        self.assertEqual(res["removed_files"], 2)
        self.assertFalse(primary_c1.exists())
        self.assertFalse(extra_c1.exists())
        self.assertTrue(keep_c2.exists())

        scene = database.get_scene("p1", 1)
        self.assertEqual(scene["character_ids"], [cid2])


if __name__ == "__main__":
    unittest.main()
