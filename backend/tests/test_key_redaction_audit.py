import tempfile
import unittest
from pathlib import Path
from unittest import mock

from app.models import database
from app.providers.registry import redact_secrets
from app.services.job_manager import JobManager


class TestKeyRedactionAudit(unittest.TestCase):
    def test_redact_secrets_strips_all_keys(self) -> None:
        raw = "Failed with gem_ABC123 and el_XYZ789 and rk_999"
        cleaned = redact_secrets(raw, ["gem_ABC123", "el_XYZ789", "rk_999", None, ""])
        self.assertNotIn("gem_ABC123", cleaned)
        self.assertNotIn("el_XYZ789", cleaned)
        self.assertNotIn("rk_999", cleaned)
        self.assertEqual(cleaned.count("[REDACTED]"), 3)

    def test_job_manager_strips_secret_fields_from_sqlite_payload(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "test.db"
            with mock.patch.object(database, "DB_PATH", db_path):
                database.init_db()
                database.upsert_project("p1", "Sec", "anime")
                jm = JobManager()
                job = jm.enqueue(
                    project_id="p1",
                    job_type="export_video",
                    payload={
                        "safe_flag": True,
                        "api_key": "SUPER_SECRET_1",
                        "runway_token": "SUPER_SECRET_2",
                        "my_secret": "SUPER_SECRET_3",
                    },
                    ephemeral_keys={"runway": "EPHEMERAL_SECRET"},
                )
                row = database.get_job(job["job_id"])
                serialized = str(row)
                self.assertNotIn("SUPER_SECRET_1", serialized)
                self.assertNotIn("SUPER_SECRET_2", serialized)
                self.assertNotIn("SUPER_SECRET_3", serialized)
                self.assertNotIn("EPHEMERAL_SECRET", serialized)


if __name__ == "__main__":
    unittest.main()
