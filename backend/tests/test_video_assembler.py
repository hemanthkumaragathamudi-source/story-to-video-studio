import math
import shutil
import struct
import subprocess
import tempfile
import unittest
import wave
from pathlib import Path

from app.services.video_assembler import (
    assemble_final_video,
    probe_media_duration,
    render_scene_clip,
)


def _write_test_wav(path: Path, duration_seconds: float, sample_rate: int = 16000) -> None:
    num_samples = int(duration_seconds * sample_rate)
    frames = bytearray(num_samples * 2)
    for i in range(num_samples):
        val = int(500 * math.sin(2.0 * math.pi * 440.0 * (i / sample_rate)))
        struct.pack_into("<h", frames, i * 2, val)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(frames)


def _write_test_mp4(path: Path, duration_seconds: float) -> None:
    ffmpeg_bin = shutil.which("ffmpeg")
    assert ffmpeg_bin is not None
    cmd = [
        ffmpeg_bin,
        "-y",
        "-f",
        "lavfi",
        "-i",
        f"color=c=#181818:s=320x180:r=24:d={duration_seconds:.3f}",
        "-c:v",
        "libx264",
        "-preset",
        "ultrafast",
        "-pix_fmt",
        "yuv420p",
        str(path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=False, timeout=30)
    assert res.returncode == 0, res.stderr


@unittest.skipUnless(
    shutil.which("ffmpeg") and shutil.which("ffprobe"),
    "FFmpeg/ffprobe required for video assembler tests",
)
class TestVideoAssembler(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_dir = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_probe_media_duration_edge_cases(self) -> None:
        self.assertIsNone(probe_media_duration(self.tmp_dir / "missing.mp4"))
        empty = self.tmp_dir / "empty.mp4"
        empty.write_bytes(b"")
        self.assertIsNone(probe_media_duration(empty))
        corrupt = self.tmp_dir / "corrupt.mp4"
        corrupt.write_bytes(b"not a real video file")
        self.assertIsNone(probe_media_duration(corrupt))

        wav = self.tmp_dir / "tone.wav"
        _write_test_wav(wav, 1.5)
        dur = probe_media_duration(wav)
        self.assertIsNotNone(dur)
        self.assertAlmostEqual(dur, 1.5, delta=0.1)

    def test_audio_shorter_than_video(self) -> None:
        clip = self.tmp_dir / "scene_1.mp4"
        audio = self.tmp_dir / "scene_1.wav"
        out = self.tmp_dir / "final.mp4"
        _write_test_mp4(clip, 3.0)
        _write_test_wav(audio, 1.2)

        res = assemble_final_video(
            [{"scene_number": 1, "clip_path": str(clip), "audio_path": str(audio)}],
            str(out),
        )
        self.assertTrue(res["assembled"], res)
        self.assertEqual(res["scenes_included"], 1)
        self.assertIsNotNone(res["duration_seconds"])
        self.assertAlmostEqual(res["duration_seconds"], 3.0, delta=0.25)
        self.assertEqual(res["segments"][0]["extended_by_seconds"], 0.0)

    def test_audio_equal_to_video(self) -> None:
        clip = self.tmp_dir / "scene_1.mp4"
        audio = self.tmp_dir / "scene_1.wav"
        out = self.tmp_dir / "final.mp4"
        _write_test_mp4(clip, 2.0)
        _write_test_wav(audio, 2.0)

        res = assemble_final_video(
            [{"scene_number": 1, "clip_path": str(clip), "audio_path": str(audio)}],
            str(out),
        )
        self.assertTrue(res["assembled"], res)
        self.assertAlmostEqual(res["duration_seconds"], 2.0, delta=0.25)
        self.assertEqual(res["segments"][0]["extended_by_seconds"], 0.0)

    def test_audio_longer_than_video_extends_without_truncation(self) -> None:
        clip = self.tmp_dir / "scene_1.mp4"
        audio = self.tmp_dir / "scene_1.wav"
        out = self.tmp_dir / "final.mp4"
        _write_test_mp4(clip, 1.5)
        _write_test_wav(audio, 3.5)

        res = assemble_final_video(
            [{"scene_number": 1, "clip_path": str(clip), "audio_path": str(audio)}],
            str(out),
        )
        self.assertTrue(res["assembled"], res)
        self.assertGreaterEqual(res["duration_seconds"], 3.5)
        self.assertGreater(res["segments"][0]["extended_by_seconds"], 1.5)

    def test_scene_without_audio_and_skipped_missing_clip(self) -> None:
        clip1 = self.tmp_dir / "scene_1.mp4"
        empty_clip = self.tmp_dir / "scene_3.mp4"
        out = self.tmp_dir / "final.mp4"
        _write_test_mp4(clip1, 1.5)
        empty_clip.write_bytes(b"")

        res = assemble_final_video(
            [
                {"scene_number": 1, "clip_path": str(clip1), "audio_path": None},
                {"scene_number": 2, "clip_path": str(self.tmp_dir / "missing.mp4")},
                {"scene_number": 3, "clip_path": str(empty_clip)},
            ],
            str(out),
        )
        self.assertTrue(res["assembled"], res)
        self.assertEqual(res["scenes_included"], 1)
        self.assertFalse(res["segments"][0]["used_audio"])
        self.assertEqual(len(res["skipped_scenes"]), 2)
        self.assertEqual(
            [s["scene_number"] for s in res["skipped_scenes"]],
            [2, 3],
        )

    def test_no_clips_reports_skipped_scenes(self) -> None:
        out = self.tmp_dir / "final.mp4"
        res = assemble_final_video(
            [{"scene_number": 4, "clip_path": str(self.tmp_dir / "ghost.mp4")}],
            str(out),
        )
        self.assertFalse(res["assembled"])
        self.assertEqual(res["status"], "no_clips")
        self.assertEqual(len(res["skipped_scenes"]), 1)

    def test_render_scene_clip_empty_file_rejected(self) -> None:
        empty = self.tmp_dir / "empty.png"
        empty.write_bytes(b"")
        res = render_scene_clip(str(empty), str(self.tmp_dir / "out.mp4"), 2)
        self.assertFalse(res["rendered"])
        self.assertEqual(res["status"], "invalid_image")


if __name__ == "__main__":
    unittest.main()
