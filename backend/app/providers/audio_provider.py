import asyncio
import json
import math
import re
import struct
import urllib.error
import urllib.request
import wave
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any

DEFAULT_ELEVENLABS_VOICE_ID = "21m00Tcm4TlvDq8ikWAM"
ELEVENLABS_MODEL_ID = "eleven_multilingual_v2"
VOICE_ID_RE = re.compile(r"^[A-Za-z0-9]{15,30}$")

DEFAULT_EDGE_TTS_VOICE = "en-US-AndrewNeural"
EDGE_TTS_VOICE_RE = re.compile(r"^[a-z]{2,3}-[A-Z]{2}-[A-Za-z0-9]+Neural$")

DEFAULT_TTS_VOICES: list[dict[str, str]] = [
    {
        "id": "en-US-AndrewNeural",
        "label": "Andrew — Male, US",
        "gender": "male",
        "locale": "en-US",
    },
    {
        "id": "en-US-AvaNeural",
        "label": "Ava — Female, US",
        "gender": "female",
        "locale": "en-US",
    },
    {
        "id": "en-US-BrianNeural",
        "label": "Brian — Male, US",
        "gender": "male",
        "locale": "en-US",
    },
    {
        "id": "en-US-EmmaNeural",
        "label": "Emma — Female, US",
        "gender": "female",
        "locale": "en-US",
    },
    {
        "id": "en-GB-RyanNeural",
        "label": "Ryan — Male, UK",
        "gender": "male",
        "locale": "en-GB",
    },
    {
        "id": "en-GB-SoniaNeural",
        "label": "Sonia — Female, UK",
        "gender": "female",
        "locale": "en-GB",
    },
    {
        "id": "en-IN-PrabhatNeural",
        "label": "Prabhat — Male, IN",
        "gender": "male",
        "locale": "en-IN",
    },
    {
        "id": "en-IN-NeerjaNeural",
        "label": "Neerja — Female, IN",
        "gender": "female",
        "locale": "en-IN",
    },
]


def _redact(message: str, secret: str) -> str:
    if not secret:
        return message
    return message.replace(secret, "[REDACTED]")


class AudioProvider(ABC):
    """Abstract base class for scene narration audio providers."""

    @abstractmethod
    def generate_narration(
        self,
        text: str,
        output_path: str,
        voice_preset: str | None = None,
    ) -> dict[str, Any]:
        """Generate narration audio for text and save it to output_path."""
        raise NotImplementedError


class MockAudioProvider(AudioProvider):
    """Zero-cost local provider generating a tiny valid WAV placeholder file."""

    def generate_narration(
        self,
        text: str,
        output_path: str,
        voice_preset: str | None = None,
    ) -> dict[str, Any]:
        target = Path(output_path)
        target.parent.mkdir(parents=True, exist_ok=True)

        word_count = len((text or "").split())
        # Keep mock WAV compact (2s–10s, 16 kHz mono 16-bit PCM).
        duration_seconds = max(2.0, min(10.0, word_count / 2.5 if word_count else 2.0))
        sample_rate = 16000
        num_samples = int(duration_seconds * sample_rate)
        frequency_hz = 220.0
        amplitude = 260  # Subtle low-volume tone (~-42 dBFS)

        fade_samples = min(sample_rate // 10, num_samples // 4)
        frames = bytearray(num_samples * 2)

        for i in range(num_samples):
            if i < fade_samples:
                envelope = i / fade_samples
            elif i > num_samples - fade_samples:
                envelope = (num_samples - i) / fade_samples
            else:
                envelope = 1.0
            sample = int(
                amplitude * envelope * math.sin(2.0 * math.pi * frequency_hz * (i / sample_rate))
            )
            struct.pack_into("<h", frames, i * 2, sample)

        with wave.open(str(target), "wb") as wav_file:
            wav_file.setnchannels(1)
            wav_file.setsampwidth(2)
            wav_file.setframerate(sample_rate)
            wav_file.writeframes(frames)

        size_bytes = target.stat().st_size
        return {
            "status": "generated",
            "provider": "mock",
            "output_path": str(target),
            "voice_preset": (voice_preset or "").strip() or "default",
            "duration_seconds": round(duration_seconds, 2),
            "sample_rate": sample_rate,
            "size_bytes": size_bytes,
            "message": "Generated local mock WAV narration placeholder.",
        }


class ElevenLabsAudioProvider(AudioProvider):
    """BYOK ElevenLabs REST TTS provider (never logs or echoes the API key)."""

    def __init__(self, api_key: str) -> None:
        cleaned = (api_key or "").strip()
        if not cleaned:
            raise ValueError("ElevenLabs API key must not be empty.")
        self._api_key = cleaned

    def _resolve_voice_id(self, voice_preset: str | None) -> str:
        candidate = (voice_preset or "").strip()
        if VOICE_ID_RE.match(candidate):
            return candidate
        return DEFAULT_ELEVENLABS_VOICE_ID

    def generate_narration(
        self,
        text: str,
        output_path: str,
        voice_preset: str | None = None,
    ) -> dict[str, Any]:
        clean_text = (text or "").strip()
        if not clean_text:
            raise ValueError("Narration text must not be empty.")

        target = Path(output_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        voice_id = self._resolve_voice_id(voice_preset)

        is_wav = target.suffix.lower() == ".wav"
        accept_header = "audio/wav" if is_wav else "audio/mpeg"
        url = f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id}"
        if is_wav:
            url = f"{url}?output_format=pcm_22050"

        payload = {
            "text": clean_text,
            "model_id": ELEVENLABS_MODEL_ID,
        }
        req = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "xi-api-key": self._api_key,
                "Content-Type": "application/json",
                "Accept": accept_header,
            },
            method="POST",
        )

        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                audio_bytes = resp.read()
        except urllib.error.HTTPError as exc:
            err_body = exc.read().decode("utf-8", errors="ignore")
            raise ValueError(
                _redact(
                    f"ElevenLabs API error (HTTP {exc.code}): {err_body[:240]}",
                    self._api_key,
                )
            ) from exc
        except (urllib.error.URLError, TimeoutError) as exc:
            raise ValueError(
                _redact(f"ElevenLabs API request failed: {exc}", self._api_key)
            ) from exc

        if not audio_bytes:
            raise ValueError("ElevenLabs API returned empty audio data.")

        target.write_bytes(audio_bytes)
        size_bytes = target.stat().st_size

        return {
            "status": "generated",
            "provider": "elevenlabs",
            "output_path": str(target),
            "voice_preset": (voice_preset or "").strip() or "default",
            "voice_id": voice_id,
            "size_bytes": size_bytes,
            "message": "Generated narration audio via ElevenLabs TTS.",
        }


class EdgeTTSAudioProvider(AudioProvider):
    """Free neural TTS provider backed by edge-tts (no API key required)."""

    def _resolve_voice(self, voice_preset: str | None) -> str:
        candidate = (voice_preset or "").strip()
        if EDGE_TTS_VOICE_RE.match(candidate):
            return candidate
        return DEFAULT_EDGE_TTS_VOICE

    async def generate_narration_async(
        self,
        text: str,
        output_path: str,
        voice_preset: str | None = None,
    ) -> dict[str, Any]:
        clean_text = (text or "").strip()
        if not clean_text:
            raise RuntimeError("Narration text must not be empty.")

        try:
            import edge_tts  # type: ignore[import-not-found]
        except ImportError as exc:
            raise RuntimeError("edge-tts package is not installed.") from exc

        target = Path(output_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        voice = self._resolve_voice(voice_preset)

        try:
            communicator = edge_tts.Communicate(clean_text, voice)
            await asyncio.wait_for(communicator.save(str(target)), timeout=45.0)
        except Exception as exc:
            if target.exists() and target.stat().st_size == 0:
                target.unlink()
            raise RuntimeError(f"edge-tts synthesis failed: {exc}") from exc

        if not target.is_file() or target.stat().st_size == 0:
            if target.exists():
                target.unlink()
            raise RuntimeError("edge-tts returned empty audio output.")

        size_bytes = target.stat().st_size
        return {
            "status": "generated",
            "provider": "edge_tts",
            "output_path": str(target),
            "voice_preset": voice,
            "size_bytes": size_bytes,
            "message": f"Generated neural narration audio via edge-tts ({voice}).",
        }

    def generate_narration(
        self,
        text: str,
        output_path: str,
        voice_preset: str | None = None,
    ) -> dict[str, Any]:
        return asyncio.run(
            self.generate_narration_async(
                text=text,
                output_path=output_path,
                voice_preset=voice_preset,
            )
        )
