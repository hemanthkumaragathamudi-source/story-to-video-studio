import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any


def check_ffmpeg_available() -> bool:
    """Return True if ffmpeg is available on PATH."""
    return shutil.which("ffmpeg") is not None


def _stderr_tail(stderr: str | None) -> str:
    lines = [line.strip() for line in (stderr or "").splitlines() if line.strip()]
    return " | ".join(lines[-4:]) if lines else "Unknown FFmpeg error."


def _escape_concat_path(path: Path) -> str:
    return path.resolve().as_posix().replace("'", "'\\''")


def render_scene_clip(
    keyframe_path: str,
    output_path: str,
    duration_seconds: int = 5,
) -> dict[str, Any]:
    """Render a 1280x720 24fps H.264 MP4 with a subtle Ken Burns zoompan effect.

    Never uses shell=True and returns structured status dicts on missing FFmpeg
    or unsupported input formats (such as SVG on FFmpeg builds without librsvg).
    """
    ffmpeg_bin = shutil.which("ffmpeg")
    source = Path(keyframe_path)
    target = Path(output_path)

    if not source.is_file():
        return {
            "status": "missing_keyframe",
            "rendered": False,
            "ffmpeg_available": ffmpeg_bin is not None,
            "output_path": None,
            "message": f"Keyframe file not found: {source.name}",
        }

    if ffmpeg_bin is None:
        return {
            "status": "ffmpeg_missing",
            "rendered": False,
            "ffmpeg_available": False,
            "output_path": None,
            "message": (
                "FFmpeg is not installed or not available on PATH. "
                "Install FFmpeg (e.g. 'winget install Gyan.FFmpeg') and restart the backend "
                "to render local MP4 scene clips."
            ),
        }

    duration = max(1, min(60, int(duration_seconds)))
    fps = 24
    total_frames = duration * fps
    target.parent.mkdir(parents=True, exist_ok=True)

    # Pre-scale to 3840x2160 (3x) before zoompan for sub-pixel smoothness,
    # then apply a gentle centered Ken Burns zoom from 1.0x up to 1.10x at 1280x720.
    video_filter = (
        "scale=3840:2160:force_original_aspect_ratio=increase:flags=lanczos,"
        "crop=3840:2160,"
        f"zoompan=z='min(zoom+0.0008,1.10)':"
        f"x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
        f"d={total_frames}:s=1280x720:fps={fps},"
        "setsar=1,"
        "format=yuv420p"
    )

    cmd = [
        ffmpeg_bin,
        "-y",
        "-loop",
        "1",
        "-i",
        str(source),
        "-vf",
        video_filter,
        "-t",
        str(duration),
        "-r",
        str(fps),
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-movflags",
        "+faststart",
        str(target),
    ]

    try:
        completed = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            check=False,
            timeout=120,
        )
    except subprocess.TimeoutExpired:
        return {
            "status": "timeout",
            "rendered": False,
            "ffmpeg_available": True,
            "output_path": None,
            "message": "FFmpeg rendering timed out after 120 seconds.",
        }
    except OSError as exc:
        return {
            "status": "render_failed",
            "rendered": False,
            "ffmpeg_available": True,
            "output_path": None,
            "message": f"Failed to launch FFmpeg: {exc}",
        }

    if completed.returncode == 0 and target.is_file() and target.stat().st_size > 0:
        return {
            "status": "rendered",
            "rendered": True,
            "ffmpeg_available": True,
            "output_path": str(target),
            "duration_seconds": duration,
            "message": "Rendered 1280x720 24fps H.264 MP4 clip with Ken Burns motion.",
        }

    if target.exists() and target.stat().st_size == 0:
        target.unlink()

    tail = _stderr_tail(completed.stderr)

    if source.suffix.lower() == ".svg":
        return {
            "status": "svg_not_supported",
            "rendered": False,
            "ffmpeg_available": True,
            "output_path": None,
            "message": (
                "This FFmpeg build could not decode the SVG placeholder keyframe directly. "
                "Provide a PNG/JPG keyframe (or an FFmpeg build with librsvg enabled) to render an MP4 clip."
            ),
            "details": tail,
        }

    return {
        "status": "render_failed",
        "rendered": False,
        "ffmpeg_available": True,
        "output_path": None,
        "message": f"FFmpeg exited with code {completed.returncode}.",
        "details": tail,
    }


def assemble_final_video(
    scenes: list[dict[str, Any]],
    output_path: str,
) -> dict[str, Any]:
    """Normalize and concatenate rendered scene clips (plus optional audio) into one MP4.

    Never uses shell=True and cleans up all temporary segment files afterward.
    """
    ffmpeg_bin = shutil.which("ffmpeg")
    target = Path(output_path)

    if ffmpeg_bin is None:
        return {
            "status": "ffmpeg_missing",
            "assembled": False,
            "ffmpeg_available": False,
            "output_path": None,
            "scenes_included": 0,
            "size_bytes": 0,
            "message": (
                "FFmpeg is not installed or not available on PATH. "
                "Install FFmpeg (e.g. 'winget install Gyan.FFmpeg') to export a final MP4 video."
            ),
        }

    ordered_scenes = sorted(
        scenes,
        key=lambda s: int(s.get("scene_number") or 0),
    )

    valid_scenes: list[tuple[dict[str, Any], Path, Path | None]] = []
    for scene in ordered_scenes:
        raw_clip = scene.get("clip_path")
        if not raw_clip:
            continue
        clip_file = Path(str(raw_clip))
        if not clip_file.is_file() or clip_file.stat().st_size == 0:
            continue

        audio_file: Path | None = None
        raw_audio = scene.get("audio_path")
        if raw_audio:
            candidate = Path(str(raw_audio))
            if candidate.is_file() and candidate.stat().st_size > 0:
                audio_file = candidate

        valid_scenes.append((scene, clip_file, audio_file))

    if not valid_scenes:
        return {
            "status": "no_clips",
            "assembled": False,
            "ffmpeg_available": True,
            "output_path": None,
            "scenes_included": 0,
            "size_bytes": 0,
            "message": "No rendered MP4 scene clips found. Render at least one scene clip first.",
        }

    target.parent.mkdir(parents=True, exist_ok=True)
    tmp_dir = Path(tempfile.mkdtemp(prefix=".assemble_", dir=str(target.parent)))
    segment_paths: list[Path] = []
    norm_video_filter = (
        "scale=1280:720:force_original_aspect_ratio=decrease,"
        "pad=1280:720:(ow-iw)/2:(oh-ih)/2,"
        "fps=24,"
        "format=yuv420p"
    )

    try:
        for index, (scene, clip_file, audio_file) in enumerate(valid_scenes, start=1):
            segment_file = tmp_dir / f"segment_{index:04d}.mp4"
            if audio_file is not None:
                seg_cmd = [
                    ffmpeg_bin,
                    "-y",
                    "-i",
                    str(clip_file),
                    "-i",
                    str(audio_file),
                    "-vf",
                    norm_video_filter,
                    "-c:v",
                    "libx264",
                    "-preset",
                    "veryfast",
                    "-c:a",
                    "aac",
                    "-ar",
                    "48000",
                    "-ac",
                    "2",
                    "-b:a",
                    "128k",
                    "-af",
                    "apad",
                    "-shortest",
                    "-movflags",
                    "+faststart",
                    str(segment_file),
                ]
            else:
                seg_cmd = [
                    ffmpeg_bin,
                    "-y",
                    "-i",
                    str(clip_file),
                    "-f",
                    "lavfi",
                    "-i",
                    "anullsrc=channel_layout=stereo:sample_rate=48000",
                    "-vf",
                    norm_video_filter,
                    "-c:v",
                    "libx264",
                    "-preset",
                    "veryfast",
                    "-c:a",
                    "aac",
                    "-ar",
                    "48000",
                    "-ac",
                    "2",
                    "-b:a",
                    "128k",
                    "-shortest",
                    "-movflags",
                    "+faststart",
                    str(segment_file),
                ]

            try:
                seg_result = subprocess.run(
                    seg_cmd,
                    capture_output=True,
                    text=True,
                    check=False,
                    timeout=180,
                )
            except subprocess.TimeoutExpired:
                return {
                    "status": "timeout",
                    "assembled": False,
                    "ffmpeg_available": True,
                    "output_path": None,
                    "scenes_included": 0,
                    "size_bytes": 0,
                    "message": f"Timed out preparing scene {scene.get('scene_number', index)}.",
                }
            except OSError as exc:
                return {
                    "status": "assembly_failed",
                    "assembled": False,
                    "ffmpeg_available": True,
                    "output_path": None,
                    "scenes_included": 0,
                    "size_bytes": 0,
                    "message": f"Failed to launch FFmpeg: {exc}",
                }

            if (
                seg_result.returncode != 0
                or not segment_file.is_file()
                or segment_file.stat().st_size == 0
            ):
                return {
                    "status": "assembly_failed",
                    "assembled": False,
                    "ffmpeg_available": True,
                    "output_path": None,
                    "scenes_included": 0,
                    "size_bytes": 0,
                    "message": f"Failed preparing scene {scene.get('scene_number', index)}.",
                    "details": _stderr_tail(seg_result.stderr),
                }

            segment_paths.append(segment_file)

        concat_list = tmp_dir / "concat.txt"
        concat_list.write_text(
            "".join(f"file '{_escape_concat_path(seg)}'\n" for seg in segment_paths),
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
            "-c",
            "copy",
            "-movflags",
            "+faststart",
            str(target),
        ]

        try:
            concat_result = subprocess.run(
                concat_cmd,
                capture_output=True,
                text=True,
                check=False,
                timeout=180,
            )
        except subprocess.TimeoutExpired:
            return {
                "status": "timeout",
                "assembled": False,
                "ffmpeg_available": True,
                "output_path": None,
                "scenes_included": 0,
                "size_bytes": 0,
                "message": "FFmpeg final concatenation timed out after 180 seconds.",
            }
        except OSError as exc:
            return {
                "status": "assembly_failed",
                "assembled": False,
                "ffmpeg_available": True,
                "output_path": None,
                "scenes_included": 0,
                "size_bytes": 0,
                "message": f"Failed to launch FFmpeg concat: {exc}",
            }

        if (
            concat_result.returncode == 0
            and target.is_file()
            and target.stat().st_size > 0
        ):
            size_bytes = target.stat().st_size
            return {
                "status": "assembled",
                "assembled": True,
                "ffmpeg_available": True,
                "output_path": str(target),
                "scenes_included": len(segment_paths),
                "size_bytes": size_bytes,
                "message": f"Assembled {len(segment_paths)} scene clip(s) into final MP4 video.",
            }

        if target.exists() and target.stat().st_size == 0:
            target.unlink()

        return {
            "status": "assembly_failed",
            "assembled": False,
            "ffmpeg_available": True,
            "output_path": None,
            "scenes_included": 0,
            "size_bytes": 0,
            "message": f"FFmpeg concat exited with code {concat_result.returncode}.",
            "details": _stderr_tail(concat_result.stderr),
        }
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)
