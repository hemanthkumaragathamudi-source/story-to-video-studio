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


class TestPhaseBRefUploads(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_dir = Path(self._tmp.name)
        self.db_path = self.tmp_dir / "uploads.db"
        self.projects_dir = self.tmp_dir / "storage" / "projects"
        self.projects_dir.mkdir(parents=True, exist_ok=True)
        self._p_db = mock.patch.object(database, "DB_PATH", self.db_path)
        self._p_root = mock.patch.object(main, "REPO_ROOT", self.tmp_dir)
        self._p_proj = mock.patch.object(main, "PROJECTS_DIR", self.projects_dir)
        self._p_db.start()
        self._p_root.start()
        self._p_proj.start()
        database.init_db()
        database.upsert_project("up", "Uploads", "anime")
        self.char = database.add_character("up", "Sora", "Mage")
        sample = self.tmp_dir / "sample.png"
        MockImageProvider().generate_keyframe("Thumb Test", str(sample))
        self.png_bytes = sample.read_bytes()

    def tearDown(self) -> None:
        self._p_proj.stop()
        self._p_root.stop()
        self._p_db.stop()
        self._tmp.cleanup()

    def test_oversized_upload_rejected_413_without_orphan_files(self) -> None:
        with mock.patch.object(main, "MAX_REFERENCE_IMAGE_BYTES", 1024):
            with self.assertRaises(HTTPException) as ctx1:
                asyncio.run(
                    main.upload_character_reference(
                        "up",
                        int(self.char["id"]),
                        file=UploadFile(filename="big.png", file=io.BytesIO(self.png_bytes)),
                    )
                )
            self.assertEqual(ctx1.exception.status_code, 413)

            with self.assertRaises(HTTPException) as ctx2:
                asyncio.run(
                    main.upload_character_extra_reference(
                        "up",
                        int(self.char["id"]),
                        file=UploadFile(filename="big2.png", file=io.BytesIO(self.png_bytes)),
                    )
                )
            self.assertEqual(ctx2.exception.status_code, 413)

        chars_dir = self.projects_dir / "up" / "characters"
        self.assertFalse(chars_dir.exists())

    def test_thumbnail_cached_original_untouched_and_cleaned_up(self) -> None:
        cid = int(self.char["id"])
        ref = asyncio.run(
            main.upload_character_extra_reference(
                "up",
                cid,
                file=UploadFile(filename="face.png", file=io.BytesIO(self.png_bytes)),
                category="face",
            )
        )
        orig_path = self.tmp_dir / ref["image_path"]
        orig_size = orig_path.stat().st_size
        filename = orig_path.name

        resp = asyncio.run(main.get_character_reference_thumbnail("up", filename))
        thumb_path = Path(resp.path)
        self.assertTrue(thumb_path.is_file())
        self.assertEqual(thumb_path.parent.name, ".thumbs")
        self.assertEqual(orig_path.stat().st_size, orig_size)

        # Traversal blocked cleanly.
        with self.assertRaises(HTTPException) as bad:
            asyncio.run(main.get_character_reference_thumbnail("up", "../secret.png"))
        self.assertEqual(bad.exception.status_code, 400)

        # Replace removes old file + old cached thumb.
        replaced = asyncio.run(
            main.replace_character_extra_reference(
                "up",
                cid,
                int(ref["id"]),
                file=UploadFile(filename="face_v2.png", file=io.BytesIO(self.png_bytes)),
            )
        )
        self.assertFalse(thumb_path.exists())
        new_filename = Path(replaced["image_path"]).name

        # Generate thumb for replacement then delete reference -> cleans thumb too.
        resp2 = asyncio.run(main.get_character_reference_thumbnail("up", new_filename))
        thumb_path2 = Path(resp2.path)
        self.assertTrue(thumb_path2.is_file())
        asyncio.run(main.remove_character_extra_reference("up", cid, int(ref["id"])))
        self.assertFalse(thumb_path2.exists())


if __name__ == "__main__":
    unittest.main()
