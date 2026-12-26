import tempfile
import unittest
from pathlib import Path
from unittest import mock

from app.main import _format_character_summary
from app.models import database


class TestCharacterConsistency(unittest.TestCase):
    def test_accessories_personality_and_multi_reference_cascade(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "chars.db"
            with mock.patch.object(database, "DB_PATH", db_path):
                database.init_db()
                database.upsert_project("p1", "Chars", "anime")
                char = database.add_character(
                    "p1",
                    "Kira",
                    "Detective",
                    hair="short black",
                    outfit="trench coat",
                    accessories="silver watch",
                    personality="calm, analytical",
                )
                summary = _format_character_summary(char)
                self.assertIn("accessories: silver watch", summary)
                self.assertIn("personality: calm, analytical", summary)

                r1 = database.add_character_reference("p1", char["id"], "refs/front.png", "front")
                r2 = database.add_character_reference("p1", char["id"], "refs/side.png", "side")
                self.assertEqual(len(database.list_character_references("p1", char["id"])), 2)

                database.delete_character_reference("p1", char["id"], r1["id"])
                self.assertEqual(len(database.list_character_references("p1", char["id"])), 1)
                self.assertEqual(database.list_character_references("p1", char["id"])[0]["id"], r2["id"])

                # Deleting character cascades remaining references.
                database.delete_character("p1", char["id"])
                self.assertEqual(database.list_character_references("p1", char["id"]), [])


if __name__ == "__main__":
    unittest.main()
