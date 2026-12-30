"""Pure-stdlib Google Veo 3.1 video provider adapter via Gemini REST API.

Uses X-Gemini-Key only (never logs, prints, or persists secrets; always redacts errors).
Supports text-to-video, image-to-video, and 1-3 reference images ("ingredients").
Providing reference images forces duration to 8 seconds per Veo 3.1 API constraints.
"""

from __future__ import annotations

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

# NOTE: Google shut down `veo-3.1-generate-preview` (and fast/lite preview variants)
# on the Gemini Developer API on October 22, 2026 (live calls return HTTP 404).
# Set the `VEO_MODEL` environment variable (or pass `model=`) to an active GA /
# Vertex AI model ID before running live Veo generation.
VEO_BASE_URL = "https://generativelanguage.googleapis.com/v1beta"
DEPRECATED_VEO_PREVIEW_MODEL = "veo-3.1-generate-preview"
DEPRECATED_VEO_MODELS: frozenset[str] = frozenset(
    {
        "veo-3.1-generate-preview",
        "veo-3.1-fast-generate-preview",
        "veo-3.1-lite-generate-preview",
    }
)
DEFAULT_VEO_MODEL = os.getenv("VEO_MODEL", "").strip() or DEPRECATED_VEO_PREVIEW_MODEL
VEO_EST_USD_PER_SEC = 0.40
VEO_MAX_REFERENCE_IMAGES = 3
VEO_FORCED_REF_DURATION = 8
VEO_SUPPORTED_DURATIONS = (4, 6, 8)
VEO_SUPPORTED_ASPECT_RATIOS = ("16:9", "9:16")


def resolve_veo_model(model: str | None = None) -> tuple[str, bool, str | None]:
    """Return (model_id, needs_configuration, warning_message)."""
    explicit = (model or "").strip()
    env_val = os.getenv("VEO_MODEL", "").strip()
    chosen = explicit or env_val
    if not chosen:
        return (
            DEPRECATED_VEO_PREVIEW_MODEL,
            True,
            (
                "Veo model is unconfigured: 'veo-3.1-generate-preview' was sunset on Oct 22, 2026. "
                "Set VEO_MODEL to an active Gemini Developer API replacement or Vertex AI GA model ID "
                "before running live Veo generation."
            ),
        )
    if chosen in DEPRECATED_VEO_MODELS:
        return (
            chosen,
            True,
            (
                f"Configured Veo model '{chosen}' is deprecated/sunset (Oct 22, 2026) and returns HTTP 404. "
                "Configure an active replacement model via VEO_MODEL (or Vertex AI GA) before live generation."
            ),
        )
    return chosen, False, None


def _redact(message: str, secret: str) -> str:
    if not secret:
        return message
    return message.replace(secret, "[REDACTED]")


class VeoVideoProvider(VideoProvider):
    """BYOK Google Veo 3.1 provider using pure-stdlib urllib.request."""

    def __init__(
        self,
        api_key: str,
        model: str = DEFAULT_VEO_MODEL,
        poll_interval_seconds: float = 10.0,
        max_wait_seconds: float = 180.0,
    ) -> None:
        cleaned = (api_key or "").strip()
        if not cleaned:
            raise ValueError("Gemini API key must not be empty for Veo.")
        self._api_key = cleaned
        resolved_model, needs_cfg, model_warn = resolve_veo_model(model)
        self.model = resolved_model
        self.needs_model_configuration = needs_cfg
        self.model_warning = model_warn
        self.poll_interval_seconds = max(0.5, poll_interval_seconds)
        self.max_wait_seconds = max(5.0, max_wait_seconds)

    @property
    def provider_id(self) -> str:
        return "veo"

    @property
    def is_paid(self) -> bool:
        return True

    @property
    def supported_durations(self) -> list[int]:
        return list(VEO_SUPPORTED_DURATIONS)

    @property
    def supported_aspect_ratios(self) -> list[str]:
        return list(VEO_SUPPORTED_ASPECT_RATIOS)

    def estimate_cost(
        self,
        duration_seconds: float,
        aspect_ratio: str = "16:9",
        *,
        has_references: bool = False,
    ) -> dict[str, Any]:
        if has_references:
            billable_dur = VEO_FORCED_REF_DURATION
        else:
            raw = int(round(float(duration_seconds or 8)))
            billable_dur = min(VEO_SUPPORTED_DURATIONS, key=lambda d: abs(d - raw))
        est = round(billable_dur * VEO_EST_USD_PER_SEC, 2)
        ratio = aspect_ratio if aspect_ratio in VEO_SUPPORTED_ASPECT_RATIOS else "16:9"
        return {
            "provider": self.provider_id,
            "model": self.model,
            "is_paid": True,
            "estimated_usd": est,
            "duration_seconds": billable_dur,
            "aspect_ratio": ratio,
            "unit": "per_second_estimate",
            "notes": "Estimated Veo 3.1 standard rate (verify with Google Cloud / Gemini pricing).",
        }

    def _headers(self, *, content_type: str | None = None) -> dict[str, str]:
        headers = {"x-goog-api-key": self._api_key}
        if content_type:
            headers["Content-Type"] = content_type
        return headers

    def _encode_image_part(self, image_path: Path) -> dict[str, str]:
        guessed, _ = mimetypes.guess_type(str(image_path))
        mime = guessed if guessed in {"image/png", "image/jpeg"} else "image/png"
        return {
            "bytesBase64Encoded": base64.b64encode(image_path.read_bytes()).decode("ascii"),
            "mimeType": mime,
        }

    def _build_payload(self, request: VideoGenerationRequest) -> tuple[dict[str, Any], int, list[str]]:
        warnings: list[str] = []
        if self.model_warning:
            warnings.append(self.model_warning)
        raw_refs = [Path(p) for p in (request.reference_image_paths or []) if str(p).strip()]
        if len(raw_refs) > VEO_MAX_REFERENCE_IMAGES:
            raise ValueError(
                f"Veo 3.1 supports at most {VEO_MAX_REFERENCE_IMAGES} reference images "
                f"(got {len(raw_refs)})."
            )

        existing_refs: list[Path] = []
        for rp in raw_refs:
            if not rp.is_file():
                raise ValueError(f"Reference image not found: {rp.name}")
            existing_refs.append(rp)

        if existing_refs:
            effective_duration = VEO_FORCED_REF_DURATION
            if int(round(float(request.duration_seconds or 0))) != VEO_FORCED_REF_DURATION:
                warnings.append(
                    f"Veo 3.1 forces duration to {VEO_FORCED_REF_DURATION}s when reference images are attached."
                )
        else:
            raw = int(round(float(request.duration_seconds or 8)))
            effective_duration = min(VEO_SUPPORTED_DURATIONS, key=lambda d: abs(d - raw))

        ratio = request.aspect_ratio if request.aspect_ratio in VEO_SUPPORTED_ASPECT_RATIOS else "16:9"
        if request.aspect_ratio not in VEO_SUPPORTED_ASPECT_RATIOS:
            warnings.append(
                f"Aspect ratio '{request.aspect_ratio}' is unsupported by Veo 3.1; using '{ratio}'."
            )

        instance: dict[str, Any] = {
            "prompt": (request.prompt_text or "").strip()[:1000] or "Subtle cinematic anime motion",
        }
        kf_raw = (request.keyframe_path or "").strip()
        if kf_raw:
            kf_path = Path(kf_raw)
            if kf_path.is_file():
                instance["image"] = self._encode_image_part(kf_path)
        if existing_refs:
            instance["referenceImages"] = [
                {"image": self._encode_image_part(rp), "referenceType": "asset"}
                for rp in existing_refs
            ]

        payload = {
            "instances": [instance],
            "parameters": {
                "aspectRatio": ratio,
                "durationSeconds": effective_duration,
                "sampleCount": 1,
            },
        }
        return payload, effective_duration, warnings

    def generate_clip(self, request: VideoGenerationRequest) -> VideoGenerationResult:
        try:
            payload, effective_duration, warnings = self._build_payload(request)
        except ValueError as exc:
            return VideoGenerationResult(
                status="invalid_request",
                rendered=False,
                provider=self.provider_id,
                aspect_ratio=request.aspect_ratio,
                is_paid=True,
                error_message=_redact(str(exc), self._api_key),
                message=_redact(str(exc), self._api_key),
            )

        target = Path(request.output_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        url = f"{VEO_BASE_URL}/models/{self.model}:predictLongRunning"
        create_req = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers=self._headers(content_type="application/json"),
            method="POST",
        )

        try:
            with urllib.request.urlopen(create_req, timeout=45) as resp:
                created = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            err_body = exc.read().decode("utf-8", errors="ignore")
            msg = _redact(f"Veo API error (HTTP {exc.code}): {err_body[:240]}", self._api_key)
            return VideoGenerationResult(
                status="veo_error",
                rendered=False,
                provider=self.provider_id,
                is_paid=True,
                error_message=msg,
                message=msg,
                extra={"warnings": warnings},
            )
        except (urllib.error.URLError, TimeoutError) as exc:
            msg = _redact(f"Veo API request failed: {exc}", self._api_key)
            return VideoGenerationResult(
                status="veo_error",
                rendered=False,
                provider=self.provider_id,
                is_paid=True,
                error_message=msg,
                message=msg,
                extra={"warnings": warnings},
            )
        except json.JSONDecodeError:
            msg = "Veo API returned malformed JSON when starting operation."
            return VideoGenerationResult(
                status="veo_error",
                rendered=False,
                provider=self.provider_id,
                is_paid=True,
                error_message=msg,
                message=msg,
            )

        op_name = str(created.get("name") or "").strip()
        if not op_name:
            msg = "Veo API response did not include an operation name."
            return VideoGenerationResult(
                status="veo_error",
                rendered=False,
                provider=self.provider_id,
                is_paid=True,
                error_message=msg,
                message=msg,
            )

        deadline = time.monotonic() + self.max_wait_seconds
        poll_url = f"{VEO_BASE_URL}/{op_name.lstrip('/')}"
        while time.monotonic() < deadline:
            poll_req = urllib.request.Request(poll_url, headers=self._headers(), method="GET")
            try:
                with urllib.request.urlopen(poll_req, timeout=30) as resp:
                    op_state = json.loads(resp.read().decode("utf-8"))
            except urllib.error.HTTPError as exc:
                err_body = exc.read().decode("utf-8", errors="ignore")
                msg = _redact(f"Veo poll error (HTTP {exc.code}): {err_body[:240]}", self._api_key)
                return VideoGenerationResult(
                    status="veo_error",
                    rendered=False,
                    provider=self.provider_id,
                    task_id=op_name,
                    is_paid=True,
                    error_message=msg,
                    message=msg,
                )
            except (urllib.error.URLError, TimeoutError) as exc:
                msg = _redact(f"Veo status poll failed: {exc}", self._api_key)
                return VideoGenerationResult(
                    status="veo_error",
                    rendered=False,
                    provider=self.provider_id,
                    task_id=op_name,
                    is_paid=True,
                    error_message=msg,
                    message=msg,
                )

            if op_state.get("done"):
                if op_state.get("error"):
                    err_txt = _redact(str(op_state["error"])[:240], self._api_key)
                    return VideoGenerationResult(
                        status="veo_failed",
                        rendered=False,
                        provider=self.provider_id,
                        task_id=op_name,
                        is_paid=True,
                        error_message=f"Veo generation failed: {err_txt}",
                        message=f"Veo generation failed: {err_txt}",
                    )
                samples = (
                    ((op_state.get("response") or {}).get("generateVideoResponse") or {}).get("generatedSamples")
                    or []
                )
                video_uri = str(((samples[0] or {}).get("video") or {}).get("uri") or "").strip() if samples else ""
                if not video_uri:
                    msg = "Veo operation completed but returned no video URI."
                    return VideoGenerationResult(
                        status="veo_error",
                        rendered=False,
                        provider=self.provider_id,
                        task_id=op_name,
                        is_paid=True,
                        error_message=msg,
                        message=msg,
                    )
                try:
                    dl_req = urllib.request.Request(video_uri, headers=self._headers(), method="GET")
                    with urllib.request.urlopen(dl_req, timeout=60) as dl_resp:
                        video_bytes = dl_resp.read()
                except (urllib.error.URLError, TimeoutError) as exc:
                    msg = _redact(f"Failed downloading Veo output video: {exc}", self._api_key)
                    return VideoGenerationResult(
                        status="veo_error",
                        rendered=False,
                        provider=self.provider_id,
                        task_id=op_name,
                        is_paid=True,
                        error_message=msg,
                        message=msg,
                    )
                if not video_bytes:
                    msg = "Veo output video download was empty."
                    return VideoGenerationResult(
                        status="veo_error",
                        rendered=False,
                        provider=self.provider_id,
                        task_id=op_name,
                        is_paid=True,
                        error_message=msg,
                        message=msg,
                    )
                with tempfile.NamedTemporaryFile(
                    prefix=".veo_",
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
                    msg = f"Cannot overwrite {target.name} because another app holds it open."
                    return VideoGenerationResult(
                        status="file_locked",
                        rendered=False,
                        provider=self.provider_id,
                        task_id=op_name,
                        is_paid=True,
                        error_message=msg,
                        message=msg,
                    )
                est = self.estimate_cost(
                    effective_duration,
                    request.aspect_ratio,
                    has_references=bool(request.reference_image_paths),
                )
                return VideoGenerationResult(
                    status="rendered",
                    rendered=True,
                    provider=self.provider_id,
                    output_path=str(target),
                    duration_seconds=float(effective_duration),
                    aspect_ratio=est["aspect_ratio"],
                    is_paid=True,
                    is_mock=False,
                    task_id=op_name,
                    estimated_cost_usd=float(est["estimated_usd"]),
                    message="Rendered video clip via Google Veo 3.1 API.",
                    extra={"warnings": warnings},
                )

            time.sleep(self.poll_interval_seconds)

        msg = f"Veo operation {op_name} timed out after {int(self.max_wait_seconds)} seconds."
        return VideoGenerationResult(
            status="timeout",
            rendered=False,
            provider=self.provider_id,
            task_id=op_name,
            is_paid=True,
            error_message=msg,
            message=msg,
            extra={"warnings": warnings},
        )
