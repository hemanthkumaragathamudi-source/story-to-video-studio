import base64
import json
import mimetypes
import os
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

RUNWAY_BASE_URL = "https://api.dev.runwayml.com/v1"
DEFAULT_RUNWAY_MODEL = "gen4.5"
DEFAULT_RUNWAY_VERSION = "2024-11-06"


def _redact(message: str, secret: str) -> str:
    if not secret:
        return message
    return message.replace(secret, "[REDACTED]")


class RunwayVideoProvider:
    """BYOK Runway image-to-video provider (never logs or echoes the API key)."""

    def __init__(
        self,
        api_key: str,
        model: str = DEFAULT_RUNWAY_MODEL,
        api_version: str = DEFAULT_RUNWAY_VERSION,
        poll_interval_seconds: float = 3.0,
        max_wait_seconds: float = 90.0,
    ) -> None:
        cleaned = (api_key or "").strip()
        if not cleaned:
            raise ValueError("Runway API key must not be empty.")
        self._api_key = cleaned
        self.model = (model or DEFAULT_RUNWAY_MODEL).strip()
        self.api_version = (api_version or DEFAULT_RUNWAY_VERSION).strip()
        self.poll_interval_seconds = max(0.5, poll_interval_seconds)
        self.max_wait_seconds = max(5.0, max_wait_seconds)

    def _headers(self, *, content_type: str | None = None) -> dict[str, str]:
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "X-Runway-Version": self.api_version,
        }
        if content_type:
            headers["Content-Type"] = content_type
        return headers

    def _to_data_uri(self, keyframe_path: Path) -> str:
        guessed, _ = mimetypes.guess_type(str(keyframe_path))
        mime = guessed if guessed in {"image/png", "image/jpeg"} else "image/png"
        encoded = base64.b64encode(keyframe_path.read_bytes()).decode("ascii")
        return f"data:{mime};base64,{encoded}"

    def generate_clip(
        self,
        keyframe_path: str,
        prompt_text: str,
        output_path: str,
        duration: int = 5,
    ) -> dict[str, Any]:
        source = Path(keyframe_path)
        target = Path(output_path)

        if not source.is_file():
            return {
                "status": "missing_keyframe",
                "rendered": False,
                "provider": "runway",
                "output_path": None,
                "message": f"Keyframe file not found: {source.name}",
            }

        target.parent.mkdir(parents=True, exist_ok=True)
        runway_duration = 10 if int(duration) >= 8 else 5
        body = {
            "model": self.model,
            "promptImage": self._to_data_uri(source),
            "promptText": (prompt_text or "").strip()[:1000] or "Subtle cinematic motion",
            "duration": runway_duration,
            "ratio": "1280:720",
        }

        create_req = urllib.request.Request(
            f"{RUNWAY_BASE_URL}/image_to_video",
            data=json.dumps(body).encode("utf-8"),
            headers=self._headers(content_type="application/json"),
            method="POST",
        )

        try:
            with urllib.request.urlopen(create_req, timeout=45) as resp:
                created = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            err_body = exc.read().decode("utf-8", errors="ignore")
            return {
                "status": "runway_error",
                "rendered": False,
                "provider": "runway",
                "output_path": None,
                "message": _redact(
                    f"Runway API error (HTTP {exc.code}): {err_body[:240]}",
                    self._api_key,
                ),
            }
        except (urllib.error.URLError, TimeoutError) as exc:
            return {
                "status": "runway_error",
                "rendered": False,
                "provider": "runway",
                "output_path": None,
                "message": _redact(f"Runway API request failed: {exc}", self._api_key),
            }
        except json.JSONDecodeError:
            return {
                "status": "runway_error",
                "rendered": False,
                "provider": "runway",
                "output_path": None,
                "message": "Runway API returned malformed JSON when starting task.",
            }

        task_id = str(created.get("id") or "").strip()
        if not task_id:
            return {
                "status": "runway_error",
                "rendered": False,
                "provider": "runway",
                "output_path": None,
                "message": "Runway API response did not include a task ID.",
            }

        deadline = time.monotonic() + self.max_wait_seconds
        while time.monotonic() < deadline:
            poll_req = urllib.request.Request(
                f"{RUNWAY_BASE_URL}/tasks/{task_id}",
                headers=self._headers(),
                method="GET",
            )
            try:
                with urllib.request.urlopen(poll_req, timeout=30) as resp:
                    task = json.loads(resp.read().decode("utf-8"))
            except urllib.error.HTTPError as exc:
                err_body = exc.read().decode("utf-8", errors="ignore")
                return {
                    "status": "runway_error",
                    "rendered": False,
                    "provider": "runway",
                    "output_path": None,
                    "message": _redact(
                        f"Runway status error (HTTP {exc.code}): {err_body[:240]}",
                        self._api_key,
                    ),
                }
            except (urllib.error.URLError, TimeoutError) as exc:
                return {
                    "status": "runway_error",
                    "rendered": False,
                    "provider": "runway",
                    "output_path": None,
                    "message": _redact(
                        f"Runway status poll failed: {exc}", self._api_key
                    ),
                }

            state = str(task.get("status") or "").upper()
            if state == "SUCCEEDED":
                outputs = task.get("output") or []
                video_url = str(outputs[0]) if outputs else ""
                if not video_url:
                    return {
                        "status": "runway_error",
                        "rendered": False,
                        "provider": "runway",
                        "output_path": None,
                        "message": "Runway task succeeded but returned no output URL.",
                    }
                try:
                    dl_req = urllib.request.Request(video_url, method="GET")
                    with urllib.request.urlopen(dl_req, timeout=60) as dl_resp:
                        video_bytes = dl_resp.read()
                except (urllib.error.URLError, TimeoutError) as exc:
                    return {
                        "status": "runway_error",
                        "rendered": False,
                        "provider": "runway",
                        "output_path": None,
                        "message": _redact(
                            f"Failed downloading Runway output video: {exc}",
                            self._api_key,
                        ),
                    }
                if not video_bytes:
                    return {
                        "status": "runway_error",
                        "rendered": False,
                        "provider": "runway",
                        "output_path": None,
                        "message": "Runway output video download was empty.",
                    }
                with tempfile.NamedTemporaryFile(
                    prefix=".runway_",
                    suffix=".mp4",
                    dir=str(target.parent),
                    delete=False,
                ) as tmp_file:
                    tmp_path = Path(tmp_file.name)
                    tmp_file.write(video_bytes)
                try:
                    os.replace(tmp_path, target)
                except PermissionError:
                    try:
                        tmp_path.unlink()
                    except OSError:
                        pass
                    return {
                        "status": "file_locked",
                        "rendered": False,
                        "provider": "runway",
                        "output_path": None,
                        "message": (
                            f"Cannot overwrite {target.name} because another app holds it open. "
                            "Close any video player using this clip and retry."
                        ),
                    }
                return {
                    "status": "rendered",
                    "rendered": True,
                    "provider": "runway",
                    "output_path": str(target),
                    "task_id": task_id,
                    "duration_seconds": runway_duration,
                    "message": "Rendered video clip via Runway API.",
                }

            if state in {"FAILED", "CANCELLED"}:
                failure = str(task.get("failure") or task.get("error") or state)
                return {
                    "status": "runway_failed",
                    "rendered": False,
                    "provider": "runway",
                    "output_path": None,
                    "message": _redact(f"Runway task {state.lower()}: {failure[:240]}", self._api_key),
                }

            time.sleep(self.poll_interval_seconds)

        return {
            "status": "timeout",
            "rendered": False,
            "provider": "runway",
            "output_path": None,
            "message": f"Runway task {task_id} timed out after {int(self.max_wait_seconds)} seconds.",
        }
