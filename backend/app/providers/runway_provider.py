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

from app.providers.base import (
    VideoGenerationRequest,
    VideoGenerationResult,
    VideoProvider,
)

RUNWAY_BASE_URL = "https://api.dev.runwayml.com/v1"
DEFAULT_RUNWAY_MODEL = "gen4.5"
DEFAULT_RUNWAY_VERSION = "2024-11-06"
RUNWAY_RATIO_MAP = {
    "16:9": "1280:720",
    "9:16": "720:1280",
    "1:1": "960:960",
}
RUNWAY_MODEL_EST_USD_PER_SEC: dict[str, float] = {
    "gen4.5": 0.12,
    "gen4_turbo": 0.05,
}
RUNWAY_SUPPORTED_MODELS: tuple[str, ...] = ("gen4_turbo", "gen4.5")
RUNWAY_SAFE_DEFAULT_MODEL = "gen4_turbo"
RUNWAY_MAX_PROMPT_BYTES = 2048
RUNWAY_EST_USD_PER_SEC = RUNWAY_MODEL_EST_USD_PER_SEC[DEFAULT_RUNWAY_MODEL]


def truncate_utf8_bytes(text: str, max_bytes: int = RUNWAY_MAX_PROMPT_BYTES) -> str:
    """Truncate text to at most max_bytes UTF-8 bytes without splitting multi-byte chars."""
    raw = str(text or "").encode("utf-8")
    if len(raw) <= max_bytes:
        return str(text or "")
    return raw[:max_bytes].decode("utf-8", errors="ignore")


def _redact(message: str, secret: str) -> str:
    if not secret:
        return message
    return message.replace(secret, "[REDACTED]")


class RunwayVideoProvider(VideoProvider):
    """BYOK Runway image-to-video provider (never logs or echoes the API key)."""

    @property
    def provider_id(self) -> str:
        return "runway"

    @property
    def is_paid(self) -> bool:
        return True

    @property
    def supported_durations(self) -> list[int]:
        return [5, 10]

    @property
    def supported_aspect_ratios(self) -> list[str]:
        return ["16:9", "9:16", "1:1"]

    def estimate_cost(
        self,
        duration_seconds: float,
        aspect_ratio: str = "16:9",
    ) -> dict[str, Any]:
        billable_dur = 10 if int(duration_seconds) >= 8 else 5
        rate = RUNWAY_MODEL_EST_USD_PER_SEC.get(
            (self.model or DEFAULT_RUNWAY_MODEL).strip().lower(),
            RUNWAY_EST_USD_PER_SEC,
        )
        est = round(billable_dur * rate, 2)
        return {
            "provider": self.provider_id,
            "model": self.model,
            "is_paid": True,
            "estimated_usd": est,
            "duration_seconds": billable_dur,
            "aspect_ratio": aspect_ratio,
            "ratio": RUNWAY_RATIO_MAP.get(aspect_ratio, "1280:720"),
            "unit": "per_second_estimate",
            "notes": f"Estimated at ${rate:.2f}/s for {self.model} (verify with provider dashboard).",
        }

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

    def cancel_task(self, task_id: str) -> dict[str, Any]:
        """Request cancellation/deletion of a remote Runway task (DELETE /v1/tasks/{id})."""
        clean_id = (task_id or "").strip()
        if not clean_id:
            return {
                "cancelled": False,
                "task_id": "",
                "status": "invalid_request",
                "message": "Task ID must not be empty.",
            }
        req = urllib.request.Request(
            f"{RUNWAY_BASE_URL}/tasks/{clean_id}",
            headers=self._headers(),
            method="DELETE",
        )
        try:
            with urllib.request.urlopen(req, timeout=20):
                return {
                    "cancelled": True,
                    "task_id": clean_id,
                    "status": "cancelled",
                    "message": f"Cancellation requested for Runway task {clean_id}.",
                }
        except urllib.error.HTTPError as exc:
            err_body = exc.read().decode("utf-8", errors="ignore")
            return {
                "cancelled": False,
                "task_id": clean_id,
                "status": "runway_error",
                "message": _redact(
                    f"Runway cancel error (HTTP {exc.code}): {err_body[:240]}",
                    self._api_key,
                ),
            }
        except (urllib.error.URLError, TimeoutError) as exc:
            return {
                "cancelled": False,
                "task_id": clean_id,
                "status": "runway_error",
                "message": _redact(f"Runway cancel request failed: {exc}", self._api_key),
            }

    def generate_clip(
        self,
        request: VideoGenerationRequest | None = None,
        *,
        keyframe_path: str | None = None,
        prompt_text: str | None = None,
        output_path: str | None = None,
        duration: int = 5,
        aspect_ratio: str = "16:9",
    ) -> Any:
        is_req_obj = request is not None
        kf_str = request.keyframe_path if is_req_obj else str(keyframe_path or "")
        prompt_str = request.prompt_text if is_req_obj else str(prompt_text or "")
        out_str = request.output_path if is_req_obj else str(output_path or "")
        raw_dur = request.duration_seconds if is_req_obj else duration
        ratio_key = request.aspect_ratio if is_req_obj else aspect_ratio
        ratio = RUNWAY_RATIO_MAP.get(ratio_key, "1280:720")

        result = self._generate_clip_dict(
            keyframe_path=kf_str,
            prompt_text=prompt_str,
            output_path=out_str,
            duration=int(raw_dur),
            ratio=ratio,
            aspect_ratio=ratio_key,
        )
        if is_req_obj:
            return VideoGenerationResult(
                status=str(result.get("status") or "runway_error"),
                rendered=bool(result.get("rendered")),
                provider="runway",
                output_path=result.get("output_path"),
                duration_seconds=result.get("duration_seconds"),
                aspect_ratio=ratio_key,
                is_paid=True,
                is_mock=False,
                task_id=result.get("task_id"),
                estimated_cost_usd=float(result.get("estimated_cost_usd") or 0.0),
                error_message=None if result.get("rendered") else str(result.get("message") or ""),
                message=str(result.get("message") or ""),
            )
        return result

    def _generate_clip_dict(
        self,
        keyframe_path: str,
        prompt_text: str,
        output_path: str,
        duration: int = 5,
        ratio: str = "1280:720",
        aspect_ratio: str = "16:9",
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
        prompt_trimmed = truncate_utf8_bytes(
            (prompt_text or "").strip(),
            RUNWAY_MAX_PROMPT_BYTES,
        )
        body: dict[str, Any] = {
            "model": self.model,
            "promptImage": self._to_data_uri(source),
            "promptText": prompt_trimmed or "Subtle cinematic motion",
            "duration": runway_duration,
        }
        # Runway Gen-4.5 image_to_video automatically inherits aspect ratio from
        # promptImage and rejects an explicit "ratio" field.
        if (self.model or "").strip().lower() != "gen4.5":
            body["ratio"] = ratio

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
                est = self.estimate_cost(runway_duration, aspect_ratio)
                return {
                    "status": "rendered",
                    "rendered": True,
                    "provider": "runway",
                    "output_path": str(target),
                    "task_id": task_id,
                    "duration_seconds": runway_duration,
                    "estimated_cost_usd": float(est["estimated_usd"]),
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
