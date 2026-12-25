import shutil
import subprocess
from pathlib import Path
from typing import Any


def check_ffmpeg_available() -> bool:
    """Return True if ffmpeg is available on PATH."""
    return shutil.which("ffmpeg") is not None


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

    # Subtle centered Ken Burns zoom from 1.0x up to 1.12x.
    video_filter = (
        "scale=1280:720:force_original_aspect_ratio=increase,"
        "crop=1280:720,"
        f"zoompan=z='min(zoom+0.001,1.12)':"
        f"x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
        f"d={total_frames}:s=1280x720:fps={fps},"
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

    # Remove empty/partial output file if FFmpeg exited with an error.
    if target.exists() and target.stat().st_size == 0:
        target.unlink()

    stderr_lines = [line.strip() for line in (completed.stderr or "").splitlines() if line.strip()]
    stderr_tail = " | ".join(stderr_lines[-4:]) if stderr_lines else "Unknown FFmpeg error."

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
            "details": stderr_tail,
        }

    return {
        "status": "render_failed",
        "rendered": False,
        "ffmpeg_available": True,
        "output_path": None,
        "message": f"FFmpeg exited with code {completed.returncode}.",
        "details": stderr_tail,
    }
