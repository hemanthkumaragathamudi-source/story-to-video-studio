import sqlite3
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from app.models import database
from app.services.job_manager import JobManager


class TestJobs(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "test_jobs.db"
        self._p_db = mock.patch.object(database, "DB_PATH", self.db_path)
        self._p_db.start()
        database.init_db()
        database.upsert_project("p1", "Jobs Project", "anime")

    def tearDown(self) -> None:
        self._p_db.stop()
        self._tmp.cleanup()

    def test_wal_mode_enabled(self) -> None:
        with database.get_connection() as conn:
            mode = conn.execute("PRAGMA journal_mode;").fetchone()[0]
        self.assertEqual(mode.lower(), "wal")

    def test_duplicate_active_job_rejected(self) -> None:
        database.create_job("j1", "p1", "render_episode", target_key="")
        with self.assertRaises(database.DuplicateJobError) as ctx:
            database.create_job("j2", "p1", "render_episode", target_key="")
        self.assertEqual(ctx.exception.existing_job["job_id"], "j1")

    def test_startup_recovery_marks_running_as_interrupted(self) -> None:
        database.create_job("j1", "p1", "export_video")
        claimed = database.claim_next_job()
        self.assertEqual(claimed["status"], "running")

        count = database.recover_interrupted_jobs()
        self.assertEqual(count, 1)
        recovered = database.get_job("j1")
        self.assertEqual(recovered["status"], "interrupted")

        retried = database.retry_job("j1")
        self.assertEqual(retried["status"], "queued")
        self.assertEqual(retried["retry_count"], 1)

    def test_job_manager_executes_progress_and_wipes_ephemeral_keys(self) -> None:
        secret = "ULTRA_SECRET_KEY_ABC"
        seen_keys: dict[str, str] = {}

        def fake_executor(job, keys, progress_cb, _is_cancelled, _set_proc):
            seen_keys.update(keys)
            progress_cb(1, 2, "Halfway")
            progress_cb(2, 2, "Done")
            return {"ok": True}

        mgr = JobManager()
        mgr.set_executor(fake_executor)
        mgr.start()
        try:
            job = mgr.enqueue(
                "p1",
                "generate_audio_batch",
                payload={"scene_numbers": [1], "api_key": secret},
                ephemeral_keys={"elevenlabs": secret},
            )
            # Confirm secret is NEVER written into SQLite jobs.payload_json.
            conn = sqlite3.connect(self.db_path)
            raw_payload = conn.execute(
                "SELECT payload_json FROM jobs WHERE job_id = ?",
                (job["job_id"],),
            ).fetchone()[0]
            conn.close()
            self.assertNotIn(secret, raw_payload)

            deadline = time.monotonic() + 5.0
            final = None
            while time.monotonic() < deadline:
                final = database.get_job(job["job_id"])
                if final and final["status"] == "succeeded":
                    break
                time.sleep(0.05)

            self.assertIsNotNone(final)
            self.assertEqual(final["status"], "succeeded")
            self.assertEqual(final["progress_percent"], 100)
            self.assertEqual(seen_keys.get("elevenlabs"), secret)
            self.assertNotIn(job["job_id"], mgr._ephemeral_keys)
        finally:
            mgr.stop()

    def test_cancel_queued_job(self) -> None:
        mgr = JobManager()
        job = mgr.enqueue("p1", "export_video")
        cancelled = mgr.cancel(job["job_id"])
        self.assertEqual(cancelled["status"], "cancelled")


if __name__ == "__main__":
    unittest.main()
