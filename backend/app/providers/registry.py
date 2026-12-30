"""Unified provider registry, shared secret redaction, and safe metadata pings."""

from __future__ import annotations

import json
import shutil
import time
import urllib.error
import urllib.request
from dataclasses import asdict, dataclass
from typing import Any, Iterable

from app.providers.base import VIDEO_PROVIDER_CAPABILITIES
from app.providers.audio_provider import KokoroONNXAudioProvider, PiperTTSAudioProvider
from app.providers.ocr_provider import check_local_ocr_available


def redact_secrets(text: str, secrets: Iterable[str | None]) -> str:
    """Replace any non-empty secret substring with [REDACTED]."""
    out = str(text or "")
    for secret in secrets:
        clean = (secret or "").strip()
        if clean:
            out = out.replace(clean, "[REDACTED]")
    return out


@dataclass(frozen=True)
class ProviderDescriptor:
    id: str
    domain: str  # llm | vision | ocr | image | video | audio
    label: str
    is_paid: bool
    is_local: bool
    available: bool
    requires_key: bool
    fallback_id: str | None
    notes: str = ""
    capabilities: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        if data.get("capabilities") is None:
            data.pop("capabilities", None)
        return data


def _is_module_installed(name: str) -> bool:
    import importlib.util

    try:
        return importlib.util.find_spec(name) is not None
    except Exception:
        return False


def list_all_providers() -> list[dict[str, Any]]:
    """Return canonical ProviderDescriptor list across all 6 domains."""
    ffmpeg_ok = shutil.which("ffmpeg") is not None
    edge_ok = _is_module_installed("edge_tts")
    rapid_ok = bool(check_local_ocr_available().get("local_ocr_available"))
    piper_ok = PiperTTSAudioProvider.is_installed()
    kokoro_ok = KokoroONNXAudioProvider.is_installed()

    descriptors = [
        # LLM / Story
        ProviderDescriptor(
            id="rule_based",
            domain="llm",
            label="Rule-Based Story Splitter & Analyzer",
            is_paid=False,
            is_local=True,
            available=True,
            requires_key=False,
            fallback_id=None,
            notes="Zero-cost offline default.",
        ),
        ProviderDescriptor(
            id="gemini",
            domain="llm",
            label="Google Gemini (BYOK)",
            is_paid=True,
            is_local=False,
            available=True,
            requires_key=True,
            fallback_id="rule_based",
            notes="Requires X-Gemini-Key header.",
        ),
        ProviderDescriptor(
            id="groq",
            domain="llm",
            label="Groq Llama/OSS (BYOK)",
            is_paid=True,
            is_local=False,
            available=True,
            requires_key=True,
            fallback_id="rule_based",
            notes="Requires X-Groq-Key header.",
        ),
        # Vision
        ProviderDescriptor(
            id="gemini_vision",
            domain="vision",
            label="Google Gemini Vision (BYOK)",
            is_paid=True,
            is_local=False,
            available=True,
            requires_key=True,
            fallback_id="manual",
            notes="Manhwa/comic panel analysis; requires X-Gemini-Key.",
        ),
        # OCR
        ProviderDescriptor(
            id="rapidocr",
            domain="ocr",
            label="RapidOCR ONNX (Optional Local)",
            is_paid=False,
            is_local=True,
            available=rapid_ok,
            requires_key=False,
            fallback_id="manual",
            notes="Optional local OCR engine." if not rapid_ok else "Local OCR ready.",
        ),
        ProviderDescriptor(
            id="manual",
            domain="ocr",
            label="Manual Text Entry (Offline Fallback)",
            is_paid=False,
            is_local=True,
            available=True,
            requires_key=False,
            fallback_id=None,
            notes="Zero-cost offline fallback.",
        ),
        # Image
        ProviderDescriptor(
            id="mock_image",
            domain="image",
            label="Mock Placeholder Card",
            is_paid=False,
            is_local=True,
            available=True,
            requires_key=False,
            fallback_id=None,
            notes="Placeholder card only (not AI-generated).",
        ),
        # Video
        ProviderDescriptor(
            id="ffmpeg",
            domain="video",
            label="FFmpeg Local Ken Burns & VFX",
            is_paid=False,
            is_local=True,
            available=ffmpeg_ok,
            requires_key=False,
            fallback_id=None,
            notes="Zero-cost CPU rendering on Windows." if ffmpeg_ok else "FFmpeg not found on PATH.",
            capabilities=dict(VIDEO_PROVIDER_CAPABILITIES["ffmpeg"]),
        ),
        ProviderDescriptor(
            id="runway",
            domain="video",
            label="Runway Gen-4.5 (BYOK Paid)",
            is_paid=True,
            is_local=False,
            available=True,
            requires_key=True,
            fallback_id="ffmpeg",
            notes="Requires Premium mode + X-Runway-Key + explicit approval (~$0.12/s Gen-4.5).",
            capabilities=dict(VIDEO_PROVIDER_CAPABILITIES["runway"]),
        ),
        ProviderDescriptor(
            id="veo",
            domain="video",
            label="Google Veo 3.1 (BYOK Gemini Paid)",
            is_paid=True,
            is_local=False,
            available=True,
            requires_key=True,
            fallback_id="ffmpeg",
            notes="1-3 reference images (forces 8s); requires Premium mode + X-Gemini-Key + explicit approval (~$0.40/s est.).",
            capabilities=dict(VIDEO_PROVIDER_CAPABILITIES["veo"]),
        ),
        ProviderDescriptor(
            id="mock_video",
            domain="video",
            label="Mock Video Stub",
            is_paid=False,
            is_local=True,
            available=True,
            requires_key=False,
            fallback_id="ffmpeg",
            notes="Dry-run test stub (writes no MP4).",
            capabilities=dict(VIDEO_PROVIDER_CAPABILITIES["mock"]),
        ),
        # Audio / TTS
        ProviderDescriptor(
            id="edge_tts",
            domain="audio",
            label="Edge TTS (Free Online Neural)",
            is_paid=False,
            is_local=False,
            available=edge_ok,
            requires_key=False,
            fallback_id="mock_audio",
            notes="Free neural voices (requires internet).",
        ),
        ProviderDescriptor(
            id="mock_audio",
            domain="audio",
            label="Mock WAV Placeholder (Offline)",
            is_paid=False,
            is_local=True,
            available=True,
            requires_key=False,
            fallback_id=None,
            notes="Zero-cost offline fallback.",
        ),
        ProviderDescriptor(
            id="elevenlabs",
            domain="audio",
            label="ElevenLabs TTS (BYOK Paid)",
            is_paid=True,
            is_local=False,
            available=True,
            requires_key=True,
            fallback_id="edge_tts",
            notes="Requires Premium mode + X-ElevenLabs-Key.",
        ),
        ProviderDescriptor(
            id="piper",
            domain="audio",
            label="Piper TTS (Optional Local ONNX)",
            is_paid=False,
            is_local=True,
            available=piper_ok,
            requires_key=False,
            fallback_id="mock_audio",
            notes="Optional local offline TTS." if not piper_ok else "Installed (configure PIPER_MODEL_PATH).",
        ),
        ProviderDescriptor(
            id="kokoro_onnx",
            domain="audio",
            label="Kokoro ONNX (Optional Local ONNX)",
            is_paid=False,
            is_local=True,
            available=kokoro_ok,
            requires_key=False,
            fallback_id="mock_audio",
            notes="Optional local offline TTS." if not kokoro_ok else "Installed (configure KOKORO_MODEL_PATH).",
        ),
    ]
    return [d.to_dict() for d in descriptors]


def ping_provider(
    provider_id: str,
    *,
    gemini_key: str | None = None,
    groq_key: str | None = None,
    elevenlabs_key: str | None = None,
    runway_key: str | None = None,
    offline_mode: bool = False,
) -> dict[str, Any]:
    """Perform a safe, read-only availability check without calling paid generation."""
    pid = (provider_id or "").strip().lower()
    t0 = time.monotonic()

    def _result(available: bool, status: str, message: str) -> dict[str, Any]:
        return {
            "provider_id": pid,
            "available": available,
            "status": status,
            "latency_ms": round((time.monotonic() - t0) * 1000.0, 1),
            "message": redact_secrets(message, [gemini_key, groq_key, elevenlabs_key, runway_key]),
        }

    # Local / zero-cost checks
    if pid in {"rule_based", "manual", "mock_image", "mock_video", "mock_audio", "mock"}:
        return _result(True, "ready", "Local offline provider is ready.")
    if pid == "ffmpeg":
        ok = shutil.which("ffmpeg") is not None
        return _result(ok, "ready" if ok else "missing", "FFmpeg found on PATH." if ok else "FFmpeg not installed on PATH.")
    if pid == "rapidocr":
        ok = bool(check_local_ocr_available().get("local_ocr_available"))
        return _result(ok, "ready" if ok else "not_installed", "RapidOCR ready." if ok else "Optional rapidocr-onnxruntime not installed.")
    if pid == "piper":
        ok = PiperTTSAudioProvider.is_installed()
        return _result(ok, "ready" if ok else "not_installed", "Piper installed." if ok else "Optional piper-tts not installed.")
    if pid == "kokoro_onnx":
        ok = KokoroONNXAudioProvider.is_installed()
        return _result(ok, "ready" if ok else "not_installed", "Kokoro ONNX installed." if ok else "Optional kokoro-onnx not installed.")

    if offline_mode:
        return _result(False, "offline_blocked", "Offline mode is enabled; outbound provider check skipped.")

    if pid == "edge_tts":
        ok = _is_module_installed("edge_tts")
        return _result(ok, "ready" if ok else "missing", "edge-tts package installed (online service)." if ok else "edge-tts not installed.")

    # Safe read-only metadata endpoints for BYOK providers (never bill generation).
    def _http_get(url: str, headers: dict[str, str]) -> dict[str, Any]:
        req = urllib.request.Request(url, headers=headers, method="GET")
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                resp.read(256)
                return _result(True, "ready", f"Reachable (HTTP {resp.status}).")
        except urllib.error.HTTPError as exc:
            err_body = exc.read().decode("utf-8", errors="ignore")[:160]
            if exc.code in {401, 403}:
                return _result(False, "invalid_key", f"Authentication rejected (HTTP {exc.code}).")
            return _result(False, "error", f"HTTP {exc.code}: {err_body}")
        except (urllib.error.URLError, TimeoutError) as exc:
            return _result(False, "unreachable", f"Network check failed: {exc}")

    if pid in {"gemini", "gemini_vision"}:
        key = (gemini_key or "").strip()
        if not key:
            return _result(False, "missing_key", "X-Gemini-Key header not provided.")
        return _http_get("https://generativelanguage.googleapis.com/v1beta/models", {"x-goog-api-key": key})

    if pid == "groq":
        key = (groq_key or "").strip()
        if not key:
            return _result(False, "missing_key", "X-Groq-Key header not provided.")
        return _http_get("https://api.groq.com/openai/v1/models", {"Authorization": f"Bearer {key}"})

    if pid == "elevenlabs":
        key = (elevenlabs_key or "").strip()
        if not key:
            return _result(False, "missing_key", "X-ElevenLabs-Key header not provided.")
        return _http_get("https://api.elevenlabs.io/v1/user", {"xi-api-key": key})

    if pid == "runway":
        key = (runway_key or "").strip()
        if not key:
            return _result(False, "missing_key", "X-Runway-Key header not provided.")
        return _result(True, "key_present", "Runway key supplied (no free ping endpoint; verified on render).")

    return _result(False, "unknown_provider", f"Unknown provider '{pid}'.")
