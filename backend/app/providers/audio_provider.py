import asyncio
import json
import logging
import math
import os
import re
import shutil
import struct
import subprocess
import tempfile
import urllib.error
import urllib.request
import wave
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any

from app.services.video_assembler import probe_media_duration

logger = logging.getLogger(__name__)

# Support Unicode character names while avoiding digits/URLs (requires whitespace after ':').
DIALOGUE_LINE_RE = re.compile(
    r"^\s*([^\W\d_][\w '\-]{0,28}):\s+(.+?)\s*$",
    re.UNICODE,
)
INLINE_DIALOGUE_SPLIT_RE = re.compile(
    r"(?<=[.!?])\s+(?=[^\W\d_][\w '\-]{0,24}:\s+)",
    re.UNICODE,
)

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
        duration_seconds = probe_media_duration(target)

        return {
            "status": "generated",
            "provider": "elevenlabs",
            "output_path": str(target),
            "voice_preset": (voice_preset or "").strip() or "default",
            "voice_id": voice_id,
            "duration_seconds": duration_seconds,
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
        duration_seconds = probe_media_duration(target)
        return {
            "status": "generated",
            "provider": "edge_tts",
            "output_path": str(target),
            "voice_preset": voice,
            "duration_seconds": duration_seconds,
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


def parse_dialogue_lines(text: str) -> list[dict[str, str | None]]:
    """Parse mixed narrator and 'Speaker: dialogue' lines into ordered segments."""
    normalized = (text or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    if not normalized:
        return []

    segments: list[dict[str, str | None]] = []
    for raw_line in normalized.split("\n"):
        line = raw_line.strip()
        if not line:
            continue
        chunks = [c.strip() for c in INLINE_DIALOGUE_SPLIT_RE.split(line) if c.strip()]
        for chunk in chunks:
            match = DIALOGUE_LINE_RE.match(chunk)
            if match:
                speaker = match.group(1).strip()
                spoken = match.group(2).strip()
                if spoken:
                    segments.append({"speaker": speaker, "line": spoken})
            else:
                segments.append({"speaker": None, "line": chunk})
    return segments


def resolve_voice_for_speaker(
    speaker: str | None,
    characters: list[dict[str, Any]],
    default_voice: str = DEFAULT_EDGE_TTS_VOICE,
) -> str:
    """Resolve a character's voice_preset case-insensitively, with clean fallbacks."""
    if speaker and speaker.strip():
        target = speaker.strip().lower()
        for char in characters:
            char_name = str(char.get("name") or "").strip().lower()
            preset = str(char.get("voice_preset") or "").strip()
            if char_name == target and preset:
                return preset
        return default_voice

    for char in characters:
        preset = str(char.get("voice_preset") or "").strip()
        if preset:
            return preset
    return default_voice


def _escape_concat_path(path: Path) -> str:
    return path.resolve().as_posix().replace("'", "'\\''")


def concat_audio_segments(
    segment_paths: list[str],
    output_path: str,
    pause_seconds: float = 0.25,
) -> bool:
    """Normalize and concatenate .mp3/.wav line segments into a 48kHz stereo MP3.

    Optionally inserts a short silent MP3 pause between speaker lines (never
    before the first or after the last). Never uses shell=True and writes atomically.
    """
    ffmpeg_bin = shutil.which("ffmpeg")
    if ffmpeg_bin is None:
        logger.warning("Cannot concatenate audio segments: ffmpeg is not on PATH.")
        return False

    valid_inputs = [
        Path(p)
        for p in segment_paths
        if p and Path(p).is_file() and Path(p).stat().st_size > 0
    ]
    if not valid_inputs:
        logger.warning("Cannot concatenate audio segments: no non-empty input segments.")
        return False

    target = Path(output_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp_dir = Path(tempfile.mkdtemp(prefix=".audio_concat_", dir=str(target.parent)))
    tmp_target = tmp_dir / "concat_output.mp3"
    normalized_segments: list[Path] = []
    clamped_pause = max(0.0, min(5.0, float(pause_seconds)))

    try:
        for index, source in enumerate(valid_inputs, start=1):
            norm_file = tmp_dir / f"seg_{index:04d}.mp3"
            norm_cmd = [
                ffmpeg_bin,
                "-y",
                "-i",
                str(source),
                "-vn",
                "-ar",
                "48000",
                "-ac",
                "2",
                "-c:a",
                "libmp3lame",
                "-b:a",
                "128k",
                str(norm_file),
            ]
            try:
                res = subprocess.run(
                    norm_cmd,
                    capture_output=True,
                    text=True,
                    check=False,
                    timeout=60,
                )
            except (subprocess.TimeoutExpired, OSError) as exc:
                logger.warning("Audio normalization failed for %s: %s", source.name, exc)
                return False

            if res.returncode != 0 or not norm_file.is_file() or norm_file.stat().st_size == 0:
                logger.warning("Audio normalization exited %s for %s", res.returncode, source.name)
                return False
            normalized_segments.append(norm_file)

        pause_file: Path | None = None
        if clamped_pause > 0.0 and len(normalized_segments) > 1:
            candidate_pause = tmp_dir / "pause.mp3"
            pause_cmd = [
                ffmpeg_bin,
                "-y",
                "-f",
                "lavfi",
                "-i",
                "anullsrc=channel_layout=stereo:sample_rate=48000",
                "-t",
                f"{clamped_pause:.3f}",
                "-ar",
                "48000",
                "-ac",
                "2",
                "-c:a",
                "libmp3lame",
                "-b:a",
                "128k",
                str(candidate_pause),
            ]
            try:
                pause_res = subprocess.run(
                    pause_cmd,
                    capture_output=True,
                    text=True,
                    check=False,
                    timeout=30,
                )
                if (
                    pause_res.returncode == 0
                    and candidate_pause.is_file()
                    and candidate_pause.stat().st_size > 0
                ):
                    pause_file = candidate_pause
                else:
                    logger.warning(
                        "Failed generating %.2fs inter-line pause (exit %s); continuing without pause.",
                        clamped_pause,
                        pause_res.returncode,
                    )
            except (subprocess.TimeoutExpired, OSError) as exc:
                logger.warning("Failed generating inter-line pause: %s", exc)

        concat_entries: list[Path] = []
        for idx, seg in enumerate(normalized_segments):
            if idx > 0 and pause_file is not None:
                concat_entries.append(pause_file)
            concat_entries.append(seg)

        concat_list = tmp_dir / "concat.txt"
        concat_list.write_text(
            "".join(f"file '{_escape_concat_path(seg)}'\n" for seg in concat_entries),
            encoding="utf-8",
        )

        concat_cmd = [
            ffmpeg_bin,
            "-y",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(concat_list),
            "-ar",
            "48000",
            "-ac",
            "2",
            "-c:a",
            "libmp3lame",
            "-b:a",
            "128k",
            str(tmp_target),
        ]
        try:
            final_res = subprocess.run(
                concat_cmd,
                capture_output=True,
                text=True,
                check=False,
                timeout=60,
            )
        except (subprocess.TimeoutExpired, OSError) as exc:
            logger.warning("Audio concat failed: %s", exc)
            return False

        if final_res.returncode == 0 and tmp_target.is_file() and tmp_target.stat().st_size > 0:
            try:
                os.replace(tmp_target, target)
            except PermissionError as exc:
                logger.warning("Audio output file locked (%s): %s", target.name, exc)
                return False
            return True

        logger.warning("Audio concat exited with code %s", final_res.returncode)
        return False
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


_ALL_EDGE_VOICES_CACHE: list[dict[str, str]] | None = None
DEFAULT_PREVIEW_SAMPLE_TEXT = "Hello! This is a quick voice preview for your story."


def _format_voice_label(short_name: str, friendly_name: str, gender: str, locale: str) -> str:
    # Friendly names from edge-tts look like "Microsoft Andrew Online (Natural) - English (United States)"
    display = short_name.split("-")[-1].replace("Neural", "")
    if "Microsoft " in friendly_name and " Online" in friendly_name:
        extracted = friendly_name.split("Microsoft ", 1)[1].split(" Online", 1)[0].strip()
        if extracted:
            display = extracted
    gender_text = gender.capitalize() if gender else "Neutral"
    return f"{display} — {gender_text}, {locale}"


async def list_all_edge_voices() -> list[dict[str, str]]:
    """Fetch and cache the full edge-tts voice library, falling back to curated list."""
    global _ALL_EDGE_VOICES_CACHE
    if _ALL_EDGE_VOICES_CACHE is not None:
        return list(_ALL_EDGE_VOICES_CACHE)

    try:
        import edge_tts  # type: ignore[import-not-found]

        raw_voices = await asyncio.wait_for(edge_tts.list_voices(), timeout=15.0)
        parsed: list[dict[str, str]] = []
        for entry in raw_voices:
            short_name = str(entry.get("ShortName") or "").strip()
            if not short_name:
                continue
            friendly_name = str(entry.get("FriendlyName") or short_name).strip()
            locale = str(entry.get("Locale") or "").strip()
            gender = str(entry.get("Gender") or "").strip()
            parsed.append(
                {
                    "id": short_name,
                    "label": _format_voice_label(short_name, friendly_name, gender, locale),
                    "name": friendly_name,
                    "gender": gender.lower(),
                    "locale": locale,
                }
            )
        if parsed:
            parsed.sort(key=lambda v: (v["locale"], v["label"]))
            _ALL_EDGE_VOICES_CACHE = parsed
            return list(parsed)
    except Exception as exc:
        logger.warning(
            "Unable to fetch full edge-tts voice list (%s); falling back to curated voices.",
            exc,
        )

    return [
        {
            **voice,
            "name": voice["label"],
        }
        for voice in DEFAULT_TTS_VOICES
    ]


async def synthesize_voice_preview(
    voice_preset: str,
    sample_text: str | None = None,
) -> bytes:
    """Synthesize a short MP3 voice preview into memory and clean up temp files."""
    text = (sample_text or "").strip() or DEFAULT_PREVIEW_SAMPLE_TEXT
    # Keep preview samples short (~3 seconds).
    text = text[:200]

    provider = EdgeTTSAudioProvider()
    with tempfile.TemporaryDirectory(prefix="tts_preview_") as tmp_dir:
        out_file = Path(tmp_dir) / "preview.mp3"
        await provider.generate_narration_async(
            text=text,
            output_path=str(out_file),
            voice_preset=voice_preset,
        )
        return out_file.read_bytes()
