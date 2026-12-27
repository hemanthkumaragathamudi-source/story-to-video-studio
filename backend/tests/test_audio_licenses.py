import tempfile
import unittest
from pathlib import Path
from unittest import mock

from app import main
from app.models import database


class TestAudioLicenses(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_dir = Path(self._tmp.name)
        self.db_path = self.tmp_dir / "test.db"
        self._p_db = mock.patch.object(database, "DB_PATH", self.db_path)
        self._p_db.start()
        database.init_db()
        database.upsert_project("p1", "License Project", "anime")

    def tearDown(self) -> None:
        self._p_db.stop()
        self._tmp.cleanup()

    def test_license_crud_and_credits_file(self) -> None:
        lic = database.add_audio_license(
            "p1",
            "music",
            original_filename="theme.mp3",
            source="https://example.org/theme",
            creator="Composer A",
            license_type="CC-BY-4.0",
            usage_restrictions="Attribution required",
            attribution_text="Music by Composer A (CC-BY-4.0)",
        )
        self.assertEqual(lic["media_role"], "music")
        updated = database.update_audio_license("p1", lic["id"], creator="Composer B")
        self.assertEqual(updated["creator"], "Composer B")
        self.assertEqual(len(database.list_audio_licenses("p1")), 1)

        exports_dir = self.tmp_dir / "exports"
        main._write_project_credits_file("p1", exports_dir)
        credits_path = exports_dir / "credits.txt"
        self.assertTrue(credits_path.is_file())
        content = credits_path.read_text(encoding="utf-8")
        self.assertIn("theme.mp3", content)
        self.assertIn("Composer B", content)
        self.assertIn("CC-BY-4.0", content)

        self.assertIsNotNone(database.delete_audio_license("p1", lic["id"]))
        self.assertEqual(len(database.list_audio_licenses("p1")), 0)


if __name__ == "__main__":
    unittest.main()
