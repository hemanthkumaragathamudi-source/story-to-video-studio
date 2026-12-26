import math
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Callable

TAIL_PAD_SECONDS = 0.15
SUPPORTED_CAMERA_MOVEMENTS = ("static", "zoom_in", "zoom_out", "pan_left", "pan_right")
SUPPORTED_TRANSITIONS = ("cut", "fade")
ProcessCallback = Callable[[subprocess.Popen[str] | None], None]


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
) -> str:
    """Build a jitter-free 3840x2160-prescaled zoompan filter for a camera movement."""
    move = (movement or "zoom_in").strip().lower()
    total_frames = max(fps, int(math.ceil(max(0.5, duration) * fps)))
    denom = max(1, total_frames - 1)

    if move == "static":
        zp = f"zoompan=z='1.0':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={total_frames}:s=1280x720:fps={fps}"
    elif move == "zoom_out":
        zp = (
            f"zoompan=z='max(1.10-0.10*on/{denom},1.0)':"
            f"x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
            f"d={total_frames}:s=1280x720:fps={fps}"
        )
    elif move == "pan_left":
        zp = (
            f"zoompan=z='1.08':"
            f"x='(iw-iw/zoom)*(1-on/{denom})':y='ih/2-(ih/zoom/2)':"
            f"d={total_frames}:s=1280x720:fps={fps}"
        )
    elif move == "pan_right":
        zp = (
            f"zoompan=z='1.08':"
            f"x='(iw-iw/zoom)*(on/{denom})':y='ih/2-(ih/zoom/2)':"
            f"d={total_frames}:s=1280x720:fps={fps}"
        )
    else:
        zp = (
            f"zoompan=z='min(zoom+0.0008,1.10)':"
            f"x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
            f"d={total_frames}:s=1280x720:fps={fps}"
        )

    return (
        "scale=3840:2160:force_original_aspect_ratio=increase:flags=lanczos,"
        "crop=3840:2160,"
        f"{zp},"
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

    video_filter = _build_zoompan_filter(camera_movement, duration, fps=fps)
    if (transition or "cut").strip().lower() == "fade" and duration >= 0.8:
        fade_len = min(0.35, duration / 4.0)
        fade_out_start = max(0.0, duration - fade_len)
        video_filter = (
            f"{video_filter},"
            f"fade=t=in:st=0:d={fade_len:.3f},"
            f"fade=t=out:st={fade_out_start:.3f}:d={fade_len:.3f}"
        )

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


def assemble_final_video(
    scenes: list[dict[str, Any]],
    output_path: str,
    music_path: str | None = None,
    music_volume: float = 0.15,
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

            segment_paths.append(segment_file)
            segments_meta.append(
                {
                    "scene_number": scene_num,
                    "clip_duration": v_dur,
                    "audio_duration": a_dur,
                    "extended_by_seconds": round(extended_by, 3),
                    "used_audio": audio_file is not None,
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
            if music_path:
                music_file = Path(str(music_path))
                if music_file.is_file() and music_file.stat().st_size > 0:
                    vol = max(0.0, min(1.0, float(music_volume)))
                    tmp_with_music = tmp_dir / "final_with_music.mp4"
                    mix_cmd = [
                        ffmpeg_bin,
                        "-y",
                        "-i",
                        str(tmp_final),
                        "-stream_loop",
                        "-1",
                        "-i",
                        str(music_file),
                        "-filter_complex",
                        f"[1:a]volume={vol:.3f}[bg];[0:a][bg]amix=inputs=2:duration=first:dropout_transition=2[aout]",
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
                    try:
                        mix_res = _run_ffmpeg(mix_cmd, timeout=180, on_process=on_process)
                        if (
                            mix_res.returncode == 0
                            and tmp_with_music.is_file()
                            and tmp_with_music.stat().st_size > 0
                        ):
                            tmp_final = tmp_with_music
                            music_mixed = True
                    except (subprocess.TimeoutExpired, OSError):
                        pass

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
                msg = f"{msg} Mixed background music."
            if skipped_scenes:
                msg = f"{msg} Skipped {len(skipped_scenes)} missing/empty clip(s)."
            return {
                "status": "assembled",
                "assembled": True,
                "ffmpeg_available": True,
                "output_path": str(target),
                "scenes_included": len(segment_paths),
                "size_bytes": size_bytes,
                "duration_seconds": total_duration,
                "music_mixed": music_mixed,
                "segments": segments_meta,
                "skipped_scenes": skipped_scenes,
                "message": msg,
            }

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
