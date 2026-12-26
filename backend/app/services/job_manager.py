import logging
import subprocess
import threading
import uuid
from typing import Any, Callable

from app.models import database

logger = logging.getLogger(__name__)

SUPPORTED_JOB_TYPES = (
    "generate_audio_batch",
    "generate_keyframes_batch",
    "render_scenes_batch",
    "render_episode",
    "render_scene",
    "export_video",
    "process_pdf",
)


class JobCancelledError(Exception):
    """Raised internally when a running job observes cancel_requested."""


# Executor signature:
# executor(job, ephemeral_keys, progress_cb, is_cancelled_cb, set_process_cb) -> dict
JobExecutor = Callable[
    [
        dict[str, Any],
        dict[str, str],
        Callable[[int, int, str], None],
        Callable[[], bool],
        Callable[[subprocess.Popen[str] | None], None],
    ],
    dict[str, Any],
]


class JobManager:
    """Single-worker persistent SQLite background job manager (max_workers=1).

    Designed for Windows 11 / 16 GB RAM CPU encoding safety:
    - Executes heavy FFmpeg/media jobs strictly sequentially.
    - Stores job metadata/progress in SQLite (WAL mode).
    - Holds optional BYOK API keys strictly in memory (_ephemeral_keys) and
      wipes them immediately on job exit. Never persists secrets to disk.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._wake_event = threading.Event()
        self._stop_event = threading.Event()
        self._worker: threading.Thread | None = None
        self._executor: JobExecutor | None = None
        self._ephemeral_keys: dict[str, dict[str, str]] = {}
        self._active_procs: dict[str, subprocess.Popen[str]] = {}

    def set_executor(self, executor: JobExecutor) -> None:
        with self._lock:
            self._executor = executor

    def start(self) -> None:
        with self._lock:
            if self._worker is not None and self._worker.is_alive():
                return
            self._stop_event.clear()
            recovered = database.recover_interrupted_jobs()
            if recovered:
                logger.warning("Recovered %d interrupted job(s) on startup.", recovered)
            self._worker = threading.Thread(
                target=self._run_loop,
                name="s2v-job-worker",
                daemon=True,
            )
            self._worker.start()
            self._wake_event.set()

    def stop(self, timeout: float = 5.0) -> None:
        self._stop_event.set()
        self._wake_event.set()
        with self._lock:
            procs = list(self._active_procs.values())
            worker = self._worker
            self._ephemeral_keys.clear()
        for proc in procs:
            try:
                if proc.poll() is None:
                    proc.terminate()
            except OSError:
                pass
        if worker is not None and worker.is_alive():
            worker.join(timeout=timeout)
        with self._lock:
            self._worker = None

    def enqueue(
        self,
        project_id: str,
        job_type: str,
        target_key: str = "",
        payload: dict[str, Any] | None = None,
        progress_total: int = 1,
        ephemeral_keys: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        """Persist a new queued job (without secrets) and wake the worker thread."""
        if job_type not in SUPPORTED_JOB_TYPES:
            raise ValueError(f"Unsupported job_type: {job_type}")

        # Defensively strip any key-like fields if a caller accidentally passes them.
        sanitized_payload = {
            k: v
            for k, v in (payload or {}).items()
            if "key" not in k.lower() and "secret" not in k.lower() and "token" not in k.lower()
        }

        job_id = str(uuid.uuid4())
        job = database.create_job(
            job_id=job_id,
            project_id=project_id,
            job_type=job_type,
            target_key=target_key,
            payload=sanitized_payload,
            progress_total=progress_total,
        )

        if ephemeral_keys:
            cleaned = {
                k: v.strip()
                for k, v in ephemeral_keys.items()
                if isinstance(v, str) and v.strip()
            }
            if cleaned:
                with self._lock:
                    self._ephemeral_keys[job_id] = cleaned

        self._wake_event.set()
        return job

    def cancel(self, job_id: str) -> dict[str, Any] | None:
        job = database.request_cancel_job(job_id)
        if job is None:
            return None
        with self._lock:
            proc = self._active_procs.get(job_id)
            if job.get("status") == "cancelled":
                self._ephemeral_keys.pop(job_id, None)
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
            except OSError:
                pass
        return job

    def retry(
        self,
        job_id: str,
        ephemeral_keys: dict[str, str] | None = None,
    ) -> dict[str, Any] | None:
        job = database.retry_job(job_id)
        if job is None:
            return None
        if ephemeral_keys:
            cleaned = {
                k: v.strip()
                for k, v in ephemeral_keys.items()
                if isinstance(v, str) and v.strip()
            }
            if cleaned:
                with self._lock:
                    self._ephemeral_keys[job_id] = cleaned
        self._wake_event.set()
        return job

    def _register_process(self, job_id: str, proc: subprocess.Popen[str] | None) -> None:
        with self._lock:
            if proc is None:
                self._active_procs.pop(job_id, None)
            else:
                self._active_procs[job_id] = proc

    def _run_loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                job = database.claim_next_job()
            except Exception as exc:
                logger.warning("Job worker failed claiming next job: %s", exc)
                self._wake_event.wait(timeout=1.0)
                self._wake_event.clear()
                continue

            if job is None:
                self._wake_event.wait(timeout=0.5)
                self._wake_event.clear()
                continue

            self._execute_one(job)

    def _execute_one(self, job: dict[str, Any]) -> None:
        job_id = str(job["job_id"])
        with self._lock:
            executor = self._executor
            keys = dict(self._ephemeral_keys.pop(job_id, {}))

        def progress_cb(cur: int, total: int, step: str) -> None:
            database.update_job_progress(job_id, cur, total, step)

        def is_cancelled_cb() -> bool:
            return self._stop_event.is_set() or database.is_job_cancel_requested(job_id)

        def set_process_cb(proc: subprocess.Popen[str] | None) -> None:
            self._register_process(job_id, proc)

        if is_cancelled_cb():
            database.finish_job(
                job_id,
                status="cancelled",
                current_step="Cancelled",
            )
            return

        if executor is None:
            database.finish_job(
                job_id,
                status="failed",
                error_message="No job executor registered on backend.",
                current_step="Failed",
            )
            return

        try:
            result = executor(job, keys, progress_cb, is_cancelled_cb, set_process_cb)
            if is_cancelled_cb():
                database.finish_job(
                    job_id,
                    status="cancelled",
                    result=result,
                    current_step="Cancelled",
                )
            else:
                database.finish_job(
                    job_id,
                    status="succeeded",
                    result=result,
                    current_step="Completed",
                )
        except JobCancelledError:
            database.finish_job(
                job_id,
                status="cancelled",
                current_step="Cancelled",
            )
        except Exception as exc:
            # Redact any ephemeral secret that might have appeared in an error message.
            err_text = str(exc)
            for secret in keys.values():
                if secret:
                    err_text = err_text.replace(secret, "[REDACTED]")
            if is_cancelled_cb():
                database.finish_job(
                    job_id,
                    status="cancelled",
                    current_step="Cancelled",
                )
            else:
                logger.warning("Background job %s (%s) failed: %s", job_id, job.get("job_type"), err_text)
                database.finish_job(
                    job_id,
                    status="failed",
                    error_message=err_text[:600],
                    current_step="Failed",
                )
        finally:
            keys.clear()
            with self._lock:
                self._active_procs.pop(job_id, None)
                self._ephemeral_keys.pop(job_id, None)


job_manager = JobManager()
