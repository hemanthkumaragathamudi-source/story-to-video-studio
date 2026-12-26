import asyncio
import math
import shutil
import struct
import tempfile
import unittest
import wave
from pathlib import Path
from unittest import mock

from app.providers.audio_provider import (
    DEFAULT_TTS_VOICES,
    concat_audio_segments,
    list_all_edge_voices,
    parse_dialogue_lines,
    resolve_voice_for_speaker,
)
from app.services.video_assembler import probe_media_duration


def _write_test_wav(path: Path, duration_seconds: float, sample_rate: int = 16000) -> None:
    num_samples = int(duration_seconds * sample_rate)
    frames = bytearray(num_samples * 2)
    for i in range(num_samples):
        val = int(400 * math.sin(2.0 * math.pi * 330.0 * (i / sample_rate)))
        struct.pack_into("<h", frames, i * 2, val)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(frames)


class TestAudioProvider(unittest.TestCase):
    def test_parse_multiline_and_narrator(self) -> None:
        script = (
            "The rain hammered the alley.\n"
            "Hero: We have to move now.\n"
            "Villain: Not so fast.\n"
        )
        parsed = parse_dialogue_lines(script)
        self.assertEqual(
            parsed,
            [
                {"speaker": None, "line": "The rain hammered the alley."},
                {"speaker": "Hero", "line": "We have to move now."},
                {"speaker": "Villain", "line": "Not so fast."},
            ],
        )

    def test_parse_single_line_and_voice_resolution(self) -> None:
        parsed = parse_dialogue_lines("Hero: I won't back down!")
        self.assertEqual(parsed, [{"speaker": "Hero", "line": "I won't back down!"}])

        chars = [
            {"name": "hero", "voice_preset": "en-US-BrianNeural"},
            {"name": "Mira", "voice_preset": "en-US-AvaNeural"},
        ]
        self.assertEqual(
            resolve_voice_for_speaker("Hero", chars),
            "en-US-BrianNeural",
        )
        self.assertEqual(
            resolve_voice_for_speaker("Unknown", chars),
            "en-US-AndrewNeural",
        )

    def test_parse_unicode_speakers(self) -> None:
        script = "René: Allons-y!\nさくら: 行くよ！\nАня: Пошли!"
        parsed = parse_dialogue_lines(script)
        self.assertEqual(
            parsed,
            [
                {"speaker": "René", "line": "Allons-y!"},
                {"speaker": "さくら", "line": "行くよ！"},
                {"speaker": "Аня", "line": "Пошли!"},
            ],
        )

    def test_non_dialogue_colons_not_misparsed(self) -> None:
        parsed = parse_dialogue_lines("Meet at 10:30 sharp.\nVisit https://example.com")
        self.assertEqual(
            parsed,
            [
                {"speaker": None, "line": "Meet at 10:30 sharp."},
                {"speaker": None, "line": "Visit https://example.com"},
            ],
        )

    @unittest.skipUnless(
        shutil.which("ffmpeg") and shutil.which("ffprobe"),
        "FFmpeg/ffprobe required for pause concatenation test",
    )
    def test_concat_audio_segments_inserts_interline_pauses(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            seg1 = tmp_dir / "s1.wav"
            seg2 = tmp_dir / "s2.wav"
            seg3 = tmp_dir / "s3.wav"
            _write_test_wav(seg1, 0.5)
            _write_test_wav(seg2, 0.5)
            _write_test_wav(seg3, 0.5)

            out_no_pause = tmp_dir / "no_pause.mp3"
            out_with_pause = tmp_dir / "with_pause.mp3"

            self.assertTrue(
                concat_audio_segments(
                    [str(seg1), str(seg2), str(seg3)],
                    str(out_no_pause),
                    pause_seconds=0.0,
                )
            )
            self.assertTrue(
                concat_audio_segments(
                    [str(seg1), str(seg2), str(seg3)],
                    str(out_with_pause),
                    pause_seconds=0.35,
                )
            )

            dur_no_pause = probe_media_duration(out_no_pause)
            dur_with_pause = probe_media_duration(out_with_pause)
            self.assertIsNotNone(dur_no_pause)
            self.assertIsNotNone(dur_with_pause)
            # 2 gaps * 0.35s = 0.70s extra
            self.assertGreater(dur_with_pause - dur_no_pause, 0.55)

    def test_list_all_edge_voices_logs_warning_on_failure(self) -> None:
        import app.providers.audio_provider as ap

        original_cache = ap._ALL_EDGE_VOICES_CACHE
        ap._ALL_EDGE_VOICES_CACHE = None
        try:
            with (
                mock.patch("edge_tts.list_voices", side_effect=RuntimeError("offline")),
                self.assertLogs("app.providers.audio_provider", level="WARNING") as cm,
            ):
                voices = asyncio.run(list_all_edge_voices())
            self.assertEqual(len(voices), len(DEFAULT_TTS_VOICES))
            self.assertTrue(any("offline" in msg for msg in cm.output))
        finally:
            ap._ALL_EDGE_VOICES_CACHE = original_cache


if __name__ == "__main__":
    unittest.main()
