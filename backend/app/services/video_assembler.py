import math
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Callable

TAIL_PAD_SECONDS = 0.15
SUPPORTED_CAMERA_MOVEMENTS = (
    "static",
    "zoom_in",
    "zoom_out",
    "pan_left",
    "pan_right",
    "pan_up",
    "pan_down",
    "focus_zoom_top",
    "focus_zoom_bottom",
    "focus_zoom_left",
    "focus_zoom_right",
    "subtle_tilt",
    "dramatic_shake",
    "impact_zoom",
)
SUPPORTED_TRANSITIONS = ("cut", "fade", "crossfade", "flash_white")
SUPPORTED_VFX_KEYS = (
    "vignette",
    "dramatic_lighting",
    "glow",
    "impact_flash",
    "screen_shake",
    "speed_lines",
    "rain",
    "fog",
    "dust_particles",
    "film_grain",
)
ASPECT_RATIO_DIMENSIONS = {
    "16:9": (1280, 720),
    "9:16": (720, 1280),
    "1:1": (960, 960),
}
ProcessCallback = Callable[[subprocess.Popen[str] | None], None]


def validate_vfx_effects(effects: dict[str, Any] | None) -> tuple[bool, str]:
    if not effects:
        return True, ""
    if not isinstance(effects, dict):
        return False, "effects must be a JSON object."
    unknown = [k for k in effects.keys() if k not in SUPPORTED_VFX_KEYS]
    if unknown:
        return (
            False,
            f"Unsupported VFX key(s): {', '.join(unknown)}. Allowed: {', '.join(SUPPORTED_VFX_KEYS)}.",
        )
    return True, ""


def probe_image_dimensions(path: str | Path) -> tuple[int | None, int | None]:
    ffprobe_bin = shutil.which("ffprobe")
    target = Path(path)
    if ffprobe_bin is None or not target.is_file() or target.stat().st_size == 0:
        return None, None
    cmd = [
        ffprobe_bin,
        "-v",
        "error",
        "-select_streams",
        "v:0",
        "-show_entries",
        "stream=width,height",
        "-of",
        "csv=s=x:p=0",
        str(target),
    ]
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, check=False, timeout=10)
        if res.returncode == 0 and "x" in (res.stdout or ""):
            w_str, h_str = res.stdout.strip().splitlines()[0].split("x", 1)
            return int(w_str), int(h_str)
    except (subprocess.TimeoutExpired, OSError, ValueError):
        pass
    return None, None


def _build_vfx_filters(
    effects: dict[str, Any] | None,
    duration: float,
    width: int = 1280,
    height: int = 720,
) -> list[str]:
    """Build lightweight built-in FFmpeg 9.0.2 VFX filters applied AFTER zoompan."""
    if not effects:
        return []
    filters: list[str] = []
    dur = max(0.5, float(duration))

    if effects.get("dramatic_lighting"):
        filters.append("eq=contrast=1.18:brightness=-0.04:saturation=1.08")
        filters.append("vignette=PI/4")
    elif effects.get("vignette"):
        filters.append("vignette=PI/4")

    if effects.get("glow"):
        filters.append("unsharp=5:5:0.9:5:5:0.0")
        filters.append("eq=brightness=0.03:contrast=1.04")

    if effects.get("fog"):
        fog_h = max(40, int(height * 0.28))
        filters.append(f"drawbox=x=0:y={height - fog_h}:w={width}:h={fog_h}:color=white@0.12:t=fill")

    if effects.get("speed_lines"):
        # Subtle monochrome kinetic border bars representing anime speed lines.
        filters.append(f"drawbox=x=0:y=0:w=22:h={height}:color=white@0.16:t=fill")
        filters.append(f"drawbox=x={width - 22}:y=0:w=22:h={height}:color=white@0.16:t=fill")
        filters.append(f"drawbox=x=0:y=0:w={width}:h=12:color=white@0.10:t=fill")
        filters.append(f"drawbox=x=0:y={height - 12}:w={width}:h=12:color=white@0.10:t=fill")

    if effects.get("rain"):
        filters.append("noise=alls=14:allf=t")
        filters.append("eq=saturation=0.82:contrast=1.06")

    if effects.get("dust_particles"):
        filters.append("noise=alls=6:allf=t+u")

    if effects.get("film_grain"):
        filters.append("noise=alls=9:allf=t+u")

    if effects.get("screen_shake"):
        filters.append(
            f"crop=w={width - 16}:h={height - 10}:"
            "x='8+6*sin(n*1.9)':y='5+4*cos(n*2.3)',"
            f"scale={width}:{height}"
        )

    if effects.get("impact_flash") and dur >= 0.3:
        filters.append("fade=t=in:st=0:d=0.14:color=white")

    return filters


def _run_ffmpeg(
    cmd: list[str],
    timeout: int,
    on_process: ProcessCallback | None = None,
) -> subprocess.CompletedProcess[str]:
    """Run FFmpeg via subprocess.run (or cancellable Popen when on_process is supplied)."""
    if on_process is None:
        return subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            check=False,
            timeout=timeout,
        )

    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    on_process(proc)
    try:
        stdout, stderr = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.communicate()
        raise
    finally:
        on_process(None)
    return subprocess.CompletedProcess(cmd, proc.returncode, stdout, stderr)


def _build_zoompan_filter(
    movement: str,
    duration: float,
    fps: int = 24,
    out_width: int = 1280,
    out_height: int = 720,
) -> str:
    """Build a jitter-free 3x-prescaled zoompan filter for cinematic camera movements."""
    move = (movement or "zoom_in").strip().lower()
    total_frames = max(fps, int(math.ceil(max(0.5, duration) * fps)))
    denom = max(1, total_frames - 1)
    pre_w = out_width * 3
    pre_h = out_height * 3
    size_str = f"{out_width}x{out_height}"
    extra_after = ""

    if move == "static":
        zp = f"zoompan=z='1.0':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={total_frames}:s={size_str}:fps={fps}"
    elif move == "zoom_out":
        zp = (
            f"zoompan=z='max(1.12-0.12*on/{denom},1.0)':"
            f"x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
            f"d={total_frames}:s={size_str}:fps={fps}"
        )
    elif move == "pan_left":
        zp = (
            f"zoompan=z='1.08':"
            f"x='(iw-iw/zoom)*(1-on/{denom})':y='ih/2-(ih/zoom/2)':"
            f"d={total_frames}:s={size_str}:fps={fps}"
        )
    elif move == "pan_right":
        zp = (
            f"zoompan=z='1.08':"
            f"x='(iw-iw/zoom)*(on/{denom})':y='ih/2-(ih/zoom/2)':"
            f"d={total_frames}:s={size_str}:fps={fps}"
        )
    elif move == "pan_up":
        zp = (
            f"zoompan=z='1.12':"
            f"x='iw/2-(iw/zoom/2)':y='(ih-ih/zoom)*(1-on/{denom})':"
            f"d={total_frames}:s={size_str}:fps={fps}"
        )
    elif move == "pan_down":
        zp = (
            f"zoompan=z='1.12':"
            f"x='iw/2-(iw/zoom/2)':y='(ih-ih/zoom)*(on/{denom})':"
            f"d={total_frames}:s={size_str}:fps={fps}"
        )
    elif move == "focus_zoom_top":
        zp = (
            f"zoompan=z='min(1.0+0.16*on/{denom},1.16)':"
            f"x='iw/2-(iw/zoom/2)':y='0':"
            f"d={total_frames}:s={size_str}:fps={fps}"
        )
    elif move == "focus_zoom_bottom":
        zp = (
            f"zoompan=z='min(1.0+0.16*on/{denom},1.16)':"
            f"x='iw/2-(iw/zoom/2)':y='ih-ih/zoom':"
            f"d={total_frames}:s={size_str}:fps={fps}"
        )
    elif move == "focus_zoom_left":
        zp = (
            f"zoompan=z='min(1.0+0.16*on/{denom},1.16)':"
            f"x='0':y='ih/2-(ih/zoom/2)':"
            f"d={total_frames}:s={size_str}:fps={fps}"
        )
    elif move == "focus_zoom_right":
        zp = (
            f"zoompan=z='min(1.0+0.16*on/{denom},1.16)':"
            f"x='iw-iw/zoom':y='ih/2-(ih/zoom/2)':"
            f"d={total_frames}:s={size_str}:fps={fps}"
        )
    elif move == "subtle_tilt":
        zp = (
            f"zoompan=z='1.08':"
            f"x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
            f"d={total_frames}:s={size_str}:fps={fps}"
        )
        extra_after = (
            f",rotate='0.025*sin(2*PI*t/{max(1.0, duration):.2f})':ow={out_width}:oh={out_height}:fillcolor=black"
        )
    elif move == "dramatic_shake":
        zp = (
            f"zoompan=z='1.08':"
            f"x='iw/2-(iw/zoom/2)+18*sin(on*1.7)':y='ih/2-(ih/zoom/2)+10*cos(on*2.3)':"
            f"d={total_frames}:s={size_str}:fps={fps}"
        )
    elif move == "impact_zoom":
        zp = (
            f"zoompan=z='1.0+0.20*min(on/{max(1, fps // 2)},1)':"
            f"x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
            f"d={total_frames}:s={size_str}:fps={fps}"
        )
    else:
        zp = (
            f"zoompan=z='min(zoom+0.0008,1.10)':"
            f"x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
            f"d={total_frames}:s={size_str}:fps={fps}"
        )

    return (
        f"scale={pre_w}:{pre_h}:force_original_aspect_ratio=increase:flags=lanczos,"
        f"crop={pre_w}:{pre_h},"
        f"{zp}"
        f"{extra_after},"
        "setsar=1,"
        "format=yuv420p"
    )


def check_ffmpeg_available() -> bool:
    """Return True if ffmpeg is available on PATH."""
    return shutil.which("ffmpeg") is not None


def probe_media_duration(path: str | Path) -> float | None:
    """Probe media file duration in seconds via ffprobe (no shell=True)."""
    ffprobe_bin = shutil.which("ffprobe")
    if ffprobe_bin is None:
        return None
    target = Path(path)
    if not target.is_file() or target.stat().st_size == 0:
        return None

    cmd = [
        ffprobe_bin,
        "-v",
        "error",
        "-show_entries",
        "format=duration",
        "-of",
        "default=noprint_wrappers=1:nokey=1",
        str(target),
    ]
    try:
        completed = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            check=False,
            timeout=15,
        )
    except (subprocess.TimeoutExpired, OSError):
        return None

    if completed.returncode != 0:
        return None

    raw = (completed.stdout or "").strip()
    if not raw:
        return None
    try:
        duration = float(raw.splitlines()[0].strip())
    except ValueError:
        return None
    if not math.isfinite(duration) or duration <= 0:
        return None
    return round(duration, 3)


def _stderr_tail(stderr: str | None) -> str:
    lines = [line.strip() for line in (stderr or "").splitlines() if line.strip()]
    return " | ".join(lines[-4:]) if lines else "Unknown FFmpeg error."


def _escape_concat_path(path: Path) -> str:
    return path.resolve().as_posix().replace("'", "'\\''")


def _safe_unlink(path: Path) -> None:
    try:
        if path.exists():
            path.unlink()
    except OSError:
        pass


def render_scene_clip(
    keyframe_path: str,
    output_path: str,
    duration_seconds: int | float = 5,
    camera_movement: str = "zoom_in",
    sfx_path: str | None = None,
    transition: str = "cut",
    effects: dict[str, Any] | None = None,
    aspect_ratio: str = "16:9",
    on_process: ProcessCallback | None = None,
) -> dict[str, Any]:
    """Render a 1280x720 24fps H.264 MP4 with smooth camera movement and optional SFX.

    Never uses shell=True, writes atomically via a temp file, and returns
    structured status dicts on missing FFmpeg, invalid input, or unsupported SVG.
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

    if source.stat().st_size == 0:
        return {
            "status": "invalid_image",
            "rendered": False,
            "ffmpeg_available": ffmpeg_bin is not None,
            "output_path": None,
            "message": f"Keyframe file is empty: {source.name}",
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

    duration = max(0.5, min(60.0, float(duration_seconds)))
    fps = 24
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp_dir = Path(tempfile.mkdtemp(prefix=".render_", dir=str(target.parent)))
    tmp_target = tmp_dir / target.name

    out_w, out_h = ASPECT_RATIO_DIMENSIONS.get(aspect_ratio, (1280, 720))
    video_filter = _build_zoompan_filter(
        camera_movement,
        duration,
        fps=fps,
        out_width=out_w,
        out_height=out_h,
    )
    # Apply optional anime/manhwa VFX AFTER zoompan at output resolution for CPU efficiency.
    vfx_list = _build_vfx_filters(effects, duration, width=out_w, height=out_h)
    if vfx_list:
        video_filter = f"{video_filter},{','.join(vfx_list)}"
    trans = (transition or "cut").strip().lower()
    if trans == "fade" and duration >= 0.8:
        fade_len = min(0.35, duration / 4.0)
        fade_out_start = max(0.0, duration - fade_len)
        video_filter = (
            f"{video_filter},"
            f"fade=t=in:st=0:d={fade_len:.3f},"
            f"fade=t=out:st={fade_out_start:.3f}:d={fade_len:.3f}"
        )
    elif trans == "flash_white" and duration >= 0.4:
        video_filter = f"{video_filter},fade=t=in:st=0:d=0.14:color=white"

    sfx_file: Path | None = None
    if sfx_path:
        candidate = Path(str(sfx_path))
        if candidate.is_file() and candidate.stat().st_size > 0:
            sfx_file = candidate

    cmd = [
        ffmpeg_bin,
        "-y",
        "-loop",
        "1",
        "-i",
        str(source),
    ]
    if sfx_file is not None:
        cmd.extend(["-i", str(sfx_file)])
    cmd.extend(
        [
            "-vf",
            video_filter,
            "-t",
            f"{duration:.3f}",
            "-r",
            str(fps),
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
        ]
    )
    if sfx_file is not None:
        cmd.extend(
            [
                "-c:a",
                "aac",
                "-ar",
                "48000",
                "-ac",
                "2",
                "-b:a",
                "128k",
                "-af",
                f"apad=whole_dur={duration:.3f}",
            ]
        )
    cmd.extend(["-movflags", "+faststart", str(tmp_target)])

    try:
        try:
            completed = _run_ffmpeg(cmd, timeout=120, on_process=on_process)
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

        if completed.returncode == 0 and tmp_target.is_file() and tmp_target.stat().st_size > 0:
            try:
                os.replace(tmp_target, target)
            except PermissionError:
                return {
                    "status": "file_locked",
                    "rendered": False,
                    "ffmpeg_available": True,
                    "output_path": None,
                    "message": (
                        f"Cannot overwrite {target.name} because another app holds it open. "
                        "Close any video player using this clip and retry."
                    ),
                }
            probed_duration = probe_media_duration(target)
            return {
                "status": "rendered",
                "rendered": True,
                "ffmpeg_available": True,
                "output_path": str(target),
                "duration_seconds": probed_duration if probed_duration is not None else round(duration, 3),
                "camera_movement": (camera_movement or "zoom_in").strip().lower(),
                "message": "Rendered 1280x720 24fps H.264 MP4 clip with smooth motion.",
            }

        _safe_unlink(tmp_target)
        tail = _stderr_tail(completed.stderr)

        if source.suffix.lower() == ".svg":
            return {
                "status": "svg_not_supported",
                "rendered": False,
                "ffmpeg_available": True,
                "output_path": None,
                "message": (
                    "This FFmpeg build could not decode the SVG placeholder keyframe directly. "
                    "Regenerate the keyframe (PNG) or upload a PNG/JPG keyframe to render an MP4 clip."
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
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def render_shots_to_scene_clip(
    shots: list[dict[str, Any]],
    output_path: str,
    aspect_ratio: str = "16:9",
    on_process: ProcessCallback | None = None,
) -> dict[str, Any]:
    """Render 1+ ordered shots into a single normalized scene MP4 clip."""
    ffmpeg_bin = shutil.which("ffmpeg")
    target = Path(output_path)

    if ffmpeg_bin is None:
        return {
            "status": "ffmpeg_missing",
            "rendered": False,
            "ffmpeg_available": False,
            "output_path": None,
            "message": "FFmpeg is not installed or not available on PATH.",
        }

    ordered_shots = sorted(shots, key=lambda s: int(s.get("shot_number") or 0))
    if not ordered_shots:
        return {
            "status": "no_shots",
            "rendered": False,
            "ffmpeg_available": True,
            "output_path": None,
            "message": "No shots to render.",
        }

    target.parent.mkdir(parents=True, exist_ok=True)
    tmp_dir = Path(tempfile.mkdtemp(prefix=".shots_", dir=str(target.parent)))
    tmp_final = tmp_dir / target.name
    shot_clips: list[Path] = []

    try:
        for idx, shot in enumerate(ordered_shots, start=1):
            shot_kf = shot.get("keyframe_path")
            if not shot_kf or not Path(str(shot_kf)).is_file():
                return {
                    "status": "missing_keyframe",
                    "rendered": False,
                    "ffmpeg_available": True,
                    "output_path": None,
                    "message": f"Shot {shot.get('shot_number', idx)} is missing a keyframe image.",
                }

            shot_out = tmp_dir / f"shot_{idx:04d}.mp4"
            res = render_scene_clip(
                keyframe_path=str(shot_kf),
                output_path=str(shot_out),
                duration_seconds=float(shot.get("duration_seconds") or 3.0),
                camera_movement=str(shot.get("camera_movement") or "zoom_in"),
                sfx_path=shot.get("sfx_path"),
                transition=str(shot.get("transition") or "cut"),
                effects=shot.get("effects") if isinstance(shot.get("effects"), dict) else None,
                aspect_ratio=aspect_ratio,
                on_process=on_process,
            )
            if not res.get("rendered"):
                return res

            # Normalize every shot clip to 48kHz stereo AAC so concat copy works
            # seamlessly whether or not a shot has an SFX track.
            norm_out = tmp_dir / f"norm_{idx:04d}.mp4"
            s_dur = probe_media_duration(shot_out) or float(shot.get("duration_seconds") or 3.0)
            has_sfx = bool(shot.get("sfx_path") and Path(str(shot["sfx_path"])).is_file())
            if has_sfx:
                norm_cmd = [
                    ffmpeg_bin, "-y", "-i", str(shot_out),
                    "-c:v", "copy", "-c:a", "aac", "-ar", "48000", "-ac", "2", "-b:a", "128k",
                    "-movflags", "+faststart", str(norm_out),
                ]
            else:
                norm_cmd = [
                    ffmpeg_bin, "-y", "-i", str(shot_out),
                    "-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=48000",
                    "-c:v", "copy", "-c:a", "aac", "-ar", "48000", "-ac", "2", "-b:a", "128k",
                    "-t", f"{s_dur:.3f}", "-movflags", "+faststart", str(norm_out),
                ]
            norm_res = _run_ffmpeg(norm_cmd, timeout=120, on_process=on_process)
            if norm_res.returncode != 0 or not norm_out.is_file() or norm_out.stat().st_size == 0:
                return {
                    "status": "render_failed",
                    "rendered": False,
                    "ffmpeg_available": True,
                    "output_path": None,
                    "message": f"Failed normalizing shot {shot.get('shot_number', idx)}.",
                    "details": _stderr_tail(norm_res.stderr),
                }
            shot_clips.append(norm_out)

        # Real FFmpeg xfade crossfade when any shot after the first requests 'crossfade'.
        use_xfade = len(shot_clips) >= 2 and any(
            str(s.get("transition") or "cut").strip().lower() == "crossfade"
            for s in ordered_shots[1:]
        )
        if use_xfade:
            durations = [probe_media_duration(p) or 2.0 for p in shot_clips]
            fade_dur = min(0.35, min(durations) / 3.0)
            inputs: list[str] = []
            for p in shot_clips:
                inputs.extend(["-i", str(p)])
            v_chains: list[str] = []
            a_chains: list[str] = []
            prev_v = "[0:v]"
            prev_a = "[0:a]"
            running_dur = durations[0]
            for i in range(1, len(shot_clips)):
                offset = max(0.05, running_dur - fade_dur)
                next_v = f"[v{i}]"
                next_a = f"[a{i}]"
                v_chains.append(
                    f"{prev_v}[{i}:v]xfade=transition=fade:duration={fade_dur:.3f}:offset={offset:.3f}{next_v}"
                )
                a_chains.append(f"{prev_a}[{i}:a]acrossfade=d={fade_dur:.3f}{next_a}")
                prev_v = next_v
                prev_a = next_a
                running_dur = offset + durations[i]
            fc = ";".join(v_chains + a_chains)
            concat_cmd = [
                ffmpeg_bin,
                "-y",
                *inputs,
                "-filter_complex",
                fc,
                "-map",
                prev_v,
                "-map",
                prev_a,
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
                "-movflags",
                "+faststart",
                str(tmp_final),
            ]
        else:
            concat_list = tmp_dir / "shots_concat.txt"
            concat_list.write_text(
                "".join(f"file '{_escape_concat_path(seg)}'\n" for seg in shot_clips),
                encoding="utf-8",
            )
            concat_cmd = [
                ffmpeg_bin, "-y", "-f", "concat", "-safe", "0", "-i", str(concat_list),
                "-c", "copy", "-movflags", "+faststart", str(tmp_final),
            ]
        concat_res = _run_ffmpeg(concat_cmd, timeout=120, on_process=on_process)
        if concat_res.returncode != 0 or not tmp_final.is_file() or tmp_final.stat().st_size == 0:
            return {
                "status": "render_failed",
                "rendered": False,
                "ffmpeg_available": True,
                "output_path": None,
                "message": "Failed concatenating shot clips into scene clip.",
                "details": _stderr_tail(concat_res.stderr),
            }

        try:
            os.replace(tmp_final, target)
        except PermissionError:
            return {
                "status": "file_locked",
                "rendered": False,
                "ffmpeg_available": True,
                "output_path": None,
                "message": (
                    f"Cannot overwrite {target.name} because another app holds it open. "
                    "Close any video player using this clip and retry."
                ),
            }

        probed_duration = probe_media_duration(target)
        return {
            "status": "rendered",
            "rendered": True,
            "ffmpeg_available": True,
            "output_path": str(target),
            "duration_seconds": probed_duration,
            "shots_included": len(shot_clips),
            "message": f"Rendered {len(shot_clips)} shot(s) into scene clip.",
        }
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def build_music_filter_graph(
    *,
    total_duration: float,
    music_volume: float = 0.15,
    music_start_sec: float = 0.0,
    music_end_sec: float | None = None,
    music_fade_in_sec: float = 0.5,
    music_fade_out_sec: float = 1.5,
    ducking_enabled: bool = True,
    duck_amount: float = 0.65,
) -> str:
    """Build FFmpeg filter_complex for trimmed/faded/optionally ducked background music."""
    vol = max(0.0, min(1.0, float(music_volume)))
    start = max(0.0, float(music_start_sec))
    trim_parts: list[str] = ["aformat=sample_rates=48000:channel_layouts=stereo"]
    if music_end_sec is not None and float(music_end_sec) > start:
        trim_parts.append(f"atrim=start={start:.3f}:end={float(music_end_sec):.3f}")
        trim_parts.append("asetpts=PTS-STARTPTS")
    elif start > 0.0:
        trim_parts.append(f"atrim=start={start:.3f}")
        trim_parts.append("asetpts=PTS-STARTPTS")

    trim_parts.append(f"volume={vol:.3f}")
    dur = max(0.5, float(total_duration))
    fi = max(0.0, min(float(music_fade_in_sec), dur / 2.0))
    fo = max(0.0, min(float(music_fade_out_sec), dur / 2.0))
    if fi > 0.0:
        trim_parts.append(f"afade=t=in:st=0:d={fi:.3f}")
    if fo > 0.0 and dur > fo:
        trim_parts.append(f"afade=t=out:st={max(0.0, dur - fo):.3f}:d={fo:.3f}")

    bg_chain = f"[1:a]{','.join(trim_parts)}[bg]"
    if ducking_enabled:
        amt = max(0.1, min(0.95, float(duck_amount)))
        ratio = round(2.0 + amt * 8.0, 2)  # 2.8 .. 9.6
        threshold = round(max(0.015, 0.06 - amt * 0.04), 3)
        return (
            f"[0:a]aformat=sample_rates=48000:channel_layouts=stereo,asplit=2[dlg][sc];"
            f"{bg_chain};"
            f"[bg][sc]sidechaincompress=threshold={threshold:.3f}:ratio={ratio:.2f}:attack=80:release=450[bgduck];"
            f"[dlg][bgduck]amix=inputs=2:duration=first:dropout_transition=2:normalize=0[aout]"
        )
    return (
        f"[0:a]aformat=sample_rates=48000:channel_layouts=stereo[dlg];"
        f"{bg_chain};"
        f"[dlg][bg]amix=inputs=2:duration=first:dropout_transition=2:normalize=0[aout]"
    )


def mix_sfx_events_into_segment(
    ffmpeg_bin: str,
    segment_path: Path,
    sfx_events: list[dict[str, Any]],
    output_path: Path,
    *,
    segment_duration: float,
    on_process: ProcessCallback | None = None,
) -> tuple[bool, str | None]:
    """Mix one or more timed scene SFX events onto a normalized segment using adelay + amix."""
    valid_events: list[tuple[dict[str, Any], Path]] = []
    for ev in sfx_events:
        raw_path = ev.get("file_path")
        if not raw_path:
            continue
        p = Path(str(raw_path))
        if p.is_file() and p.stat().st_size > 0:
            valid_events.append((ev, p))
    if not valid_events:
        return False, None

    cmd = [ffmpeg_bin, "-y", "-i", str(segment_path)]
    chains: list[str] = ["[0:a]aformat=sample_rates=48000:channel_layouts=stereo[base]"]
    mix_labels: list[str] = ["[base]"]

    for idx, (ev, p) in enumerate(valid_events, start=1):
        cmd.extend(["-i", str(p)])
        delay_ms = max(0, int(round(float(ev.get("start_seconds") or 0.0) * 1000.0)))
        vol = max(0.0, min(1.5, float(ev.get("volume") if ev.get("volume") is not None else 0.6)))
        fi = max(0.0, float(ev.get("fade_in_sec") or 0.0))
        fo = max(0.0, float(ev.get("fade_out_sec") or 0.0))
        parts = [f"aformat=sample_rates=48000:channel_layouts=stereo", f"volume={vol:.3f}"]
        if fi > 0.0:
            parts.append(f"afade=t=in:st=0:d={fi:.3f}")
        if fo > 0.0:
            ev_dur = probe_media_duration(p) or segment_duration
            if ev_dur > fo:
                parts.append(f"afade=t=out:st={max(0.0, ev_dur - fo):.3f}:d={fo:.3f}")
        if delay_ms > 0:
            parts.append(f"adelay={delay_ms}|{delay_ms}")
        label = f"[sfx{idx}]"
        chains.append(f"[{idx}:a]{','.join(parts)}{label}")
        mix_labels.append(label)

    chains.append(
        f"{''.join(mix_labels)}amix=inputs={len(mix_labels)}:duration=first:dropout_transition=2:normalize=0[aout]"
    )
    cmd.extend(
        [
            "-filter_complex",
            ";".join(chains),
            "-map",
            "0:v",
            "-map",
            "[aout]",
            "-c:v",
            "copy",
            "-c:a",
            "aac",
            "-ar",
            "48000",
            "-ac",
            "2",
            "-b:a",
            "128k",
            "-movflags",
            "+faststart",
            str(output_path),
        ]
    )
    try:
        res = _run_ffmpeg(cmd, timeout=120, on_process=on_process)
        if res.returncode == 0 and output_path.is_file() and output_path.stat().st_size > 0:
            return True, None
        return False, f"SFX mix exited {res.returncode}: {_stderr_tail(res.stderr)}"
    except (subprocess.TimeoutExpired, OSError) as exc:
        return False, f"SFX mix failed: {exc}"


def assemble_final_video(
    scenes: list[dict[str, Any]],
    output_path: str,
    music_path: str | None = None,
    music_volume: float = 0.15,
    music_start_sec: float = 0.0,
    music_end_sec: float | None = None,
    music_fade_in_sec: float = 0.5,
    music_fade_out_sec: float = 1.5,
    music_loop: bool = True,
    music_ducking_enabled: bool = True,
    music_duck_amount: float = 0.65,
    on_process: ProcessCallback | None = None,
) -> dict[str, Any]:
    """Normalize and concatenate rendered scene clips (plus optional audio) into one MP4.

    Extends video via freeze-frame (tpad) when audio is longer than the clip so
    dialogue is never truncated. Writes output atomically and cleans up temp files.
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
            "duration_seconds": None,
            "segments": [],
            "skipped_scenes": [],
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
    skipped_scenes: list[dict[str, Any]] = []
    for scene in ordered_scenes:
        scene_num = int(scene.get("scene_number") or 0)
        raw_clip = scene.get("clip_path")
        if not raw_clip:
            continue
        clip_file = Path(str(raw_clip))
        if not clip_file.is_file():
            skipped_scenes.append(
                {
                    "scene_number": scene_num,
                    "reason": f"Clip file missing on disk: {clip_file.name}",
                }
            )
            continue
        if clip_file.stat().st_size == 0:
            skipped_scenes.append(
                {
                    "scene_number": scene_num,
                    "reason": f"Clip file is empty (0 bytes): {clip_file.name}",
                }
            )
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
            "duration_seconds": None,
            "segments": [],
            "skipped_scenes": skipped_scenes,
            "message": "No rendered MP4 scene clips found. Render at least one scene clip first.",
        }

    target.parent.mkdir(parents=True, exist_ok=True)
    tmp_dir = Path(tempfile.mkdtemp(prefix=".assemble_", dir=str(target.parent)))
    tmp_final = tmp_dir / "final_export.mp4"
    segment_paths: list[Path] = []
    segments_meta: list[dict[str, Any]] = []
    norm_video_filter = (
        "scale=1280:720:force_original_aspect_ratio=decrease,"
        "pad=1280:720:(ow-iw)/2:(oh-ih)/2,"
        "fps=24,"
        "format=yuv420p"
    )

    try:
        for index, (scene, clip_file, audio_file) in enumerate(valid_scenes, start=1):
            scene_num = int(scene.get("scene_number") or index)
            segment_file = tmp_dir / f"segment_{index:04d}.mp4"
            v_dur = probe_media_duration(clip_file)
            a_dur = probe_media_duration(audio_file) if audio_file is not None else None
            extended_by = 0.0

            if audio_file is not None:
                vf_expr = norm_video_filter
                target_dur: float | None = None
                if v_dur is not None and a_dur is not None:
                    if a_dur > v_dur + 0.05:
                        target_dur = a_dur + TAIL_PAD_SECONDS
                        extended_by = max(0.0, target_dur - v_dur)
                        vf_expr = (
                            f"{norm_video_filter},"
                            f"tpad=stop_mode=clone:stop_duration={extended_by:.3f}"
                        )
                    else:
                        target_dur = v_dur
                elif a_dur is not None:
                    target_dur = a_dur + TAIL_PAD_SECONDS
                elif v_dur is not None:
                    target_dur = v_dur

                af_expr = (
                    f"apad=whole_dur={target_dur:.3f}"
                    if target_dur is not None
                    else "apad"
                )
                seg_cmd = [
                    ffmpeg_bin,
                    "-y",
                    "-i",
                    str(clip_file),
                    "-i",
                    str(audio_file),
                    "-vf",
                    vf_expr,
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
                    af_expr,
                ]
                if target_dur is not None:
                    seg_cmd.extend(["-t", f"{target_dur:.3f}"])
                else:
                    seg_cmd.append("-shortest")
                seg_cmd.extend(["-movflags", "+faststart", str(segment_file)])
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
                ]
                if v_dur is not None:
                    seg_cmd.extend(["-t", f"{v_dur:.3f}"])
                else:
                    seg_cmd.append("-shortest")
                seg_cmd.extend(["-movflags", "+faststart", str(segment_file)])

            try:
                seg_result = _run_ffmpeg(seg_cmd, timeout=180, on_process=on_process)
            except subprocess.TimeoutExpired:
                return {
                    "status": "timeout",
                    "assembled": False,
                    "ffmpeg_available": True,
                    "output_path": None,
                    "scenes_included": 0,
                    "size_bytes": 0,
                    "duration_seconds": None,
                    "segments": segments_meta,
                    "skipped_scenes": skipped_scenes,
                    "message": f"Timed out preparing scene {scene_num}.",
                }
            except OSError as exc:
                return {
                    "status": "assembly_failed",
                    "assembled": False,
                    "ffmpeg_available": True,
                    "output_path": None,
                    "scenes_included": 0,
                    "size_bytes": 0,
                    "duration_seconds": None,
                    "segments": segments_meta,
                    "skipped_scenes": skipped_scenes,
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
                    "duration_seconds": None,
                    "segments": segments_meta,
                    "skipped_scenes": skipped_scenes,
                    "message": f"Failed preparing scene {scene_num}.",
                    "details": _stderr_tail(seg_result.stderr),
                }

            scene_sfx_events = scene.get("sfx_events") or []
            sfx_mixed = False
            if isinstance(scene_sfx_events, list) and scene_sfx_events:
                sfx_out = tmp_dir / f"segment_{index:04d}_sfx.mp4"
                seg_dur = probe_media_duration(segment_file) or float(v_dur or 3.0)
                ok_sfx, sfx_err = mix_sfx_events_into_segment(
                    ffmpeg_bin,
                    segment_file,
                    scene_sfx_events,
                    sfx_out,
                    segment_duration=seg_dur,
                    on_process=on_process,
                )
                if ok_sfx:
                    segment_file = sfx_out
                    sfx_mixed = True
                elif sfx_err:
                    logger.warning("Scene %s SFX mix skipped: %s", scene_num, sfx_err)

            segment_paths.append(segment_file)
            segments_meta.append(
                {
                    "scene_number": scene_num,
                    "clip_duration": v_dur,
                    "audio_duration": a_dur,
                    "extended_by_seconds": round(extended_by, 3),
                    "used_audio": audio_file is not None,
                    "sfx_mixed": sfx_mixed,
                }
            )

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
            str(tmp_final),
        ]

        try:
            concat_result = _run_ffmpeg(concat_cmd, timeout=180, on_process=on_process)
        except subprocess.TimeoutExpired:
            return {
                "status": "timeout",
                "assembled": False,
                "ffmpeg_available": True,
                "output_path": None,
                "scenes_included": 0,
                "size_bytes": 0,
                "duration_seconds": None,
                "segments": segments_meta,
                "skipped_scenes": skipped_scenes,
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
                "duration_seconds": None,
                "segments": segments_meta,
                "skipped_scenes": skipped_scenes,
                "message": f"Failed to launch FFmpeg concat: {exc}",
            }

        if (
            concat_result.returncode == 0
            and tmp_final.is_file()
            and tmp_final.stat().st_size > 0
        ):
            music_mixed = False
            music_warning: str | None = None
            if music_path:
                music_file = Path(str(music_path))
                if not music_file.is_file() or music_file.stat().st_size == 0:
                    music_warning = f"Background music file missing or empty: {music_file.name}"
                else:
                    total_dur_for_mix = probe_media_duration(tmp_final) or 5.0
                    fc = build_music_filter_graph(
                        total_duration=total_dur_for_mix,
                        music_volume=music_volume,
                        music_start_sec=music_start_sec,
                        music_end_sec=music_end_sec,
                        music_fade_in_sec=music_fade_in_sec,
                        music_fade_out_sec=music_fade_out_sec,
                        ducking_enabled=music_ducking_enabled,
                        duck_amount=music_duck_amount,
                    )
                    tmp_with_music = tmp_dir / "final_with_music.mp4"
                    mix_cmd = [
                        ffmpeg_bin,
                        "-y",
                        "-i",
                        str(tmp_final),
                    ]
                    if music_loop:
                        mix_cmd.extend(["-stream_loop", "-1"])
                    mix_cmd.extend(
                        [
                            "-i",
                            str(music_file),
                            "-filter_complex",
                            fc,
                            "-map",
                            "0:v",
                            "-map",
                            "[aout]",
                            "-c:v",
                            "copy",
                            "-c:a",
                            "aac",
                            "-ar",
                            "48000",
                            "-ac",
                            "2",
                            "-b:a",
                            "128k",
                            "-movflags",
                            "+faststart",
                            str(tmp_with_music),
                        ]
                    )
                    try:
                        mix_res = _run_ffmpeg(mix_cmd, timeout=180, on_process=on_process)
                        if (
                            mix_res.returncode == 0
                            and tmp_with_music.is_file()
                            and tmp_with_music.stat().st_size > 0
                        ):
                            tmp_final = tmp_with_music
                            music_mixed = True
                        else:
                            music_warning = (
                                f"Background music mix failed (exit {mix_res.returncode}): "
                                f"{_stderr_tail(mix_res.stderr)}"
                            )
                            logger.warning("%s", music_warning)
                    except (subprocess.TimeoutExpired, OSError) as exc:
                        music_warning = f"Background music mix failed: {exc}"
                        logger.warning("%s", music_warning)

            try:
                os.replace(tmp_final, target)
            except PermissionError:
                return {
                    "status": "file_locked",
                    "assembled": False,
                    "ffmpeg_available": True,
                    "output_path": None,
                    "scenes_included": 0,
                    "size_bytes": 0,
                    "duration_seconds": None,
                    "segments": segments_meta,
                    "skipped_scenes": skipped_scenes,
                    "message": (
                        f"Cannot overwrite {target.name} because another app holds it open. "
                        "Close any video player using the exported file and retry."
                    ),
                }
            size_bytes = target.stat().st_size
            total_duration = probe_media_duration(target)
            msg = f"Assembled {len(segment_paths)} scene clip(s) into final MP4 video."
            if music_mixed:
                msg = (
                    f"{msg} Mixed background music"
                    f"{' (ducked under dialogue).' if music_ducking_enabled else '.'}"
                )
            elif music_warning:
                msg = f"{msg} Music warning: {music_warning}"
            if skipped_scenes:
                msg = f"{msg} Skipped {len(skipped_scenes)} missing/empty clip(s)."
            result_dict: dict[str, Any] = {
                "status": "assembled",
                "assembled": True,
                "ffmpeg_available": True,
                "output_path": str(target),
                "scenes_included": len(segment_paths),
                "size_bytes": size_bytes,
                "duration_seconds": total_duration,
                "music_mixed": music_mixed,
                "music_ducking_enabled": bool(music_mixed and music_ducking_enabled),
                "segments": segments_meta,
                "skipped_scenes": skipped_scenes,
                "message": msg,
            }
            if music_warning:
                result_dict["music_warning"] = music_warning
            return result_dict

        _safe_unlink(tmp_final)
        return {
            "status": "assembly_failed",
            "assembled": False,
            "ffmpeg_available": True,
            "output_path": None,
            "scenes_included": 0,
            "size_bytes": 0,
            "duration_seconds": None,
            "segments": segments_meta,
            "skipped_scenes": skipped_scenes,
            "message": f"FFmpeg concat exited with code {concat_result.returncode}.",
            "details": _stderr_tail(concat_result.stderr),
        }
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)
