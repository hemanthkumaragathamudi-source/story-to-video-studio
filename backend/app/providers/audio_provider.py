import math
import struct
import wave
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any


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
