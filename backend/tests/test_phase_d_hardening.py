"""Phase D hardening tests: rotating logger redaction/rotation/OSError & safe cache endpoints."""

from __future__ import annotations

import asyncio
import logging
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fastapi import HTTPException

from app import logging_setup, main
from app.models import database


class TestPhaseDHardening(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_dir = Path(self._tmp.name)
        self.db_path = self.tmp_dir / "phase_d.db"
        self.projects_dir = self.tmp_dir / "storage" / "projects"
        self.projects_dir.mkdir(parents=True, exist_ok=True)
        self._p_db = mock.patch.object(database, "DB_PATH", self.db_path)
        self._p_root = mock.patch.object(main, "REPO_ROOT", self.tmp_dir)
        self._p_proj = mock.patch.object(main, "PROJECTS_DIR", self.projects_dir)
        self._p_db.start()
        self._p_root.start()
        self._p_proj.start()
        database.init_db()
        database.upsert_project("pd", "Phase D Project", "anime")

    def tearDown(self) -> None:
        self._remove_test_log_handlers()
        self._p_proj.stop()
        self._p_root.stop()
        self._p_db.stop()
        self._tmp.cleanup()

    def _remove_test_log_handlers(self) -> None:
        app_logger = logging.getLogger("app")
        for h in list(app_logger.handlers):
            if getattr(h, logging_setup._HANDLER_TAG, False):
                app_logger.removeHandler(h)
                h.close()

    def test_logger_redacts_secrets_rotates_and_guards_duplicates(self) -> None:
        log_file = self.tmp_dir / "logs" / "backend.log"
        h1 = logging_setup.configure_backend_logging(
            log_path=log_file,
            max_bytes=1200,
            backup_count=2,
        )
        self.assertIsNotNone(h1)
        # Calling again returns the existing tagged handler without adding a duplicate
        h2 = logging_setup.configure_backend_logging(
            log_path=log_file,
            max_bytes=1200,
            backup_count=2,
        )
        self.assertIs(h1, h2)
        tagged = [
            h for h in logging.getLogger("app").handlers if getattr(h, logging_setup._HANDLER_TAG, False)
        ]
        self.assertEqual(len(tagged), 1)

        test_logger = logging.getLogger("app.test_phase_d")
        # Force rotation first, then emit secrets so the redacted line remains in backend.log
        for i in range(40):
            test_logger.info("Rotation filler line %03d " + ("x" * 60), i)
        secret_gemini = "AIzaSyFAKEKEY1234567890"
        secret_groq = "gsk_FAKEGROQSECRET123456"
        secret_bearer = "Bearer eyJhbGciOiJIUzI1NiJ9.fake"
        test_logger.warning("Gemini=%s Groq=%s Auth=%s", secret_gemini, secret_groq, secret_bearer)
        assert h1 is not None
        h1.flush()

        all_text = "\n".join(
            p.read_text(encoding="utf-8")
            for p in (self.tmp_dir / "logs").glob("backend.log*")
        )
        self.assertNotIn(secret_gemini, all_text)
        self.assertNotIn(secret_groq, all_text)
        self.assertNotIn("eyJhbGciOiJIUzI1NiJ9.fake", all_text)
        self.assertIn("[REDACTED]", all_text)
        self.assertIn("Bearer [REDACTED]", all_text)
        self.assertTrue((self.tmp_dir / "logs" / "backend.log.1").is_file())

    def test_logger_skips_unittest_by_default_and_survives_oserror(self) -> None:
        self.assertIsNone(logging_setup.configure_backend_logging())
        # OSError during mkdir never crashes startup
        bad_path = self.tmp_dir / "blocked" / "backend.log"
        with mock.patch.object(Path, "mkdir", side_effect=OSError("read-only filesystem")):
            self.assertIsNone(logging_setup.configure_backend_logging(log_path=bad_path))

    def test_cache_scan_clear_and_originals_preserved(self) -> None:
        proj_dir = self.projects_dir / "pd"
        chars_dir = proj_dir / "characters"
        thumbs_dir = chars_dir / ".thumbs"
        exports_dir = proj_dir / "exports"
        export_cache = exports_dir / ".cache"
        for d in (thumbs_dir, export_cache):
            d.mkdir(parents=True, exist_ok=True)

        orig_ref = chars_dir / "sora_front.png"
        orig_ref.write_bytes(b"ORIG_REF_BYTES")
        orig_export = exports_dir / "final.mp4"
        orig_export.write_bytes(b"ORIG_FINAL_MP4")

        thumb_1 = thumbs_dir / "sora_front_w256.png"
        thumb_1.write_bytes(b"T" * 100)
        seg_1 = export_cache / "seg_1.mp4"
        seg_1.write_bytes(b"S" * 250)
        tmp_1 = export_cache / "seg_2.tmp"
        tmp_1.write_bytes(b"P" * 50)
        unexpected_file = export_cache / "keep_me.txt"
        unexpected_file.write_bytes(b"KEEP")

        info = asyncio.run(main.get_project_cache_info("pd"))
        self.assertEqual(info["thumbs_files"], 1)
        self.assertEqual(info["thumbs_bytes"], 100)
        self.assertEqual(info["export_cache_files"], 3)
        self.assertEqual(info["export_cache_bytes"], 304)
        self.assertEqual(info["total_bytes"], 404)
        self.assertEqual(info["active_jobs_count"], 0)

        res = asyncio.run(main.clear_project_cache("pd", main.CacheClearRequest()))
        self.assertEqual(res["deleted_files"], 3)
        self.assertEqual(res["freed_bytes"], 400)
        self.assertEqual(res["skipped_files"], 1)
        self.assertEqual(res["remaining_bytes"], 4)

        self.assertFalse(thumb_1.exists())
        self.assertFalse(seg_1.exists())
        self.assertFalse(tmp_1.exists())
        self.assertTrue(unexpected_file.is_file())
        self.assertTrue(orig_ref.is_file())
        self.assertEqual(orig_ref.read_bytes(), b"ORIG_REF_BYTES")
        self.assertTrue(orig_export.is_file())
        self.assertEqual(orig_export.read_bytes(), b"ORIG_FINAL_MP4")

    def test_cache_clear_blocked_409_when_job_active(self) -> None:
        proj_dir = self.projects_dir / "pd"
        thumbs_dir = proj_dir / "characters" / ".thumbs"
        thumbs_dir.mkdir(parents=True, exist_ok=True)
        thumb = thumbs_dir / "ref_w256.png"
        thumb.write_bytes(b"THUMB")

        database.create_job(
            job_id="job-active-1",
            project_id="pd",
            job_type="render_scene",
            target_key="scene:1",
            payload={},
        )
        info = asyncio.run(main.get_project_cache_info("pd"))
        self.assertEqual(info["active_jobs_count"], 1)

        with self.assertRaises(HTTPException) as ctx:
            asyncio.run(main.clear_project_cache("pd", main.CacheClearRequest()))
        self.assertEqual(ctx.exception.status_code, 409)
        self.assertTrue(thumb.is_file())


if __name__ == "__main__":
    unittest.main()
