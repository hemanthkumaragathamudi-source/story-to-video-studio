import io
import json
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

from app.models import database
from app.services import story_analyzer


class TestStoryAnalyzer(unittest.TestCase):
    def test_rule_based_extracts_speakers_locations_and_emotions(self) -> None:
        text = (
            "INT. ABANDONED CATHEDRAL - NIGHT\n\n"
            "Hero: We will never surrender.\n"
            "Mira: I am terrified, tears filling my eyes.\n"
            "Hero: Stay behind me in the Shadow Hall.\n"
        )
        result, provider = story_analyzer.analyze_story(text)
        self.assertEqual(provider, "rule_based")
        self.assertIn("ABANDONED CATHEDRAL", result["locations"])
        names = [c["name"] for c in result["characters"]]
        self.assertIn("Hero", names)
        self.assertIn("Mira", names)
        moods = [m["emotion"] for m in result["emotional_moments"]]
        self.assertIn("fear", moods)
        self.assertEqual(result["dialogue_count"], 3)

    def test_byok_redacts_key_on_error(self) -> None:
        secret = "SECRET_STORY_KEY_777"

        def fail(req, timeout=25):
            err = urllib.error.HTTPError(
                url="https://example.com",
                code=503,
                msg="fail",
                hdrs=None,  # type: ignore[arg-type]
                fp=io.BytesIO(f"bad key {secret}".encode("utf-8")),
            )
            self.addCleanup(err.close)
            raise err

        with (
            mock.patch.object(story_analyzer.urllib.request, "urlopen", side_effect=fail),
            mock.patch.object(story_analyzer.time, "sleep", return_value=None),
            self.assertRaises(ValueError) as ctx,
        ):
            story_analyzer.analyze_story("Short story", gemini_key=secret)
        self.assertNotIn(secret, str(ctx.exception))
        self.assertIn("[REDACTED]", str(ctx.exception))

    def test_import_analysis_persists_in_sqlite(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "story.db"
            with mock.patch.object(database, "DB_PATH", db_path):
                database.init_db()
                database.upsert_project("p1", "Story", "anime")
                database.save_story_analysis(
                    "p1",
                    "ch1.txt",
                    "rule_based",
                    {"plot_summary": "A duel.", "characters": [{"name": "Jin"}]},
                )
                latest = database.get_latest_story_analysis("p1")
                self.assertEqual(latest["analysis"]["plot_summary"], "A duel.")
                self.assertEqual(latest["analysis"]["characters"][0]["name"], "Jin")


if __name__ == "__main__":
    unittest.main()
