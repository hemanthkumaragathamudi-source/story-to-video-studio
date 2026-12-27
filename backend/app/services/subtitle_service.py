"""Pure-Python subtitle generation, SRT/ASS serialization, and Windows-safe escaping."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from app.providers.audio_provider import parse_dialogue_lines

DEFAULT_SUBTITLE_STYLE: dict[str, Any] = {
    "font_family": "Segoe UI",
    "font_size": 40,
    "primary_color": "#FFFFFF",
    "outline_color": "#000000",
    "outline_width": 2,
    "box_enabled": False,
    "box_color": "#000000",
    "box_opacity": 0.65,
    "position": "bottom",  # bottom | middle | top
    "margin_v": 42,
    "include_speaker_prefix": False,
    "speaker_colors": {},
}

_ALIGNMENT_MAP = {
    "bottom": 2,
    "middle": 5,
    "top": 8,
}

_HEX_COLOR_RE = re.compile(r"^#?([0-9A-Fa-f]{6})$")


def escape_ffmpeg_sub_path(path: str | Path) -> str:
    """Escape a path for FFmpeg subtitles=/ass= filter on Windows/POSIX."""
    text = str(path).replace("\\", "/")
    text = text.replace(":", "\\:")
    text = text.replace("'", "\\'")
    text = text.replace(",", "\\,")
    return text


def hex_to_ass_color(hex_color: str | None, alpha: float = 0.0) -> str:
    """Convert #RRGGBB (+ opacity 0.0 opaque .. 1.0 transparent) to &HAABBGGRR."""
    raw = (hex_color or "#FFFFFF").strip()
    match = _HEX_COLOR_RE.match(raw)
    rgb = match.group(1) if match else "FFFFFF"
    rr, gg, bb = rgb[0:2], rgb[2:4], rgb[4:6]
    aa = max(0, min(255, int(round(alpha * 255.0))))
    return f"&H{aa:02X}{bb.upper()}{gg.upper()}{rr.upper()}"


def normalize_subtitle_style(raw: dict[str, Any] | None) -> dict[str, Any]:
    style = dict(DEFAULT_SUBTITLE_STYLE)
    if not isinstance(raw, dict):
        return style
    if raw.get("font_family"):
        style["font_family"] = str(raw["font_family"]).strip()[:64] or "Segoe UI"
    if raw.get("font_size") is not None:
        try:
            style["font_size"] = max(14, min(96, int(raw["font_size"])))
        except (ValueError, TypeError):
            pass
    for ck in ("primary_color", "outline_color", "box_color"):
        if raw.get(ck) and _HEX_COLOR_RE.match(str(raw[ck]).strip()):
            c = str(raw[ck]).strip()
            style[ck] = c if c.startswith("#") else f"#{c}"
    if raw.get("outline_width") is not None:
        try:
            style["outline_width"] = max(0, min(8, int(raw["outline_width"])))
        except (ValueError, TypeError):
            pass
    if raw.get("box_enabled") is not None:
        style["box_enabled"] = bool(raw["box_enabled"])
    if raw.get("box_opacity") is not None:
        try:
            style["box_opacity"] = max(0.0, min(1.0, float(raw["box_opacity"])))
        except (ValueError, TypeError):
            pass
    pos = str(raw.get("position") or style["position"]).strip().lower()
    if pos in _ALIGNMENT_MAP:
        style["position"] = pos
    if raw.get("margin_v") is not None:
        try:
            style["margin_v"] = max(8, min(240, int(raw["margin_v"])))
        except (ValueError, TypeError):
            pass
    if raw.get("include_speaker_prefix") is not None:
        style["include_speaker_prefix"] = bool(raw["include_speaker_prefix"])
    if isinstance(raw.get("speaker_colors"), dict):
        clean_colors: dict[str, str] = {}
        for k, v in raw["speaker_colors"].items():
            name = str(k).strip()
            val = str(v).strip()
            if name and _HEX_COLOR_RE.match(val):
                clean_colors[name] = val if val.startswith("#") else f"#{val}"
        style["speaker_colors"] = clean_colors
    return style


def _format_srt_timestamp(seconds: float) -> str:
    ms_total = max(0, int(round(float(seconds) * 1000.0)))
    hours, rem = divmod(ms_total, 3600000)
    minutes, rem = divmod(rem, 60000)
    secs, ms = divmod(rem, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{ms:03d}"


def _format_ass_timestamp(seconds: float) -> str:
    cs_total = max(0, int(round(float(seconds) * 100.0)))
    hours, rem = divmod(cs_total, 360000)
    minutes, rem = divmod(rem, 6000)
    secs, cs = divmod(rem, 100)
    return f"{hours}:{minutes:02d}:{secs:02d}.{cs:02d}"


def _sanitize_ass_text(text: str) -> str:
    return (
        str(text or "")
        .replace("\r\n", "\n")
        .replace("\r", "\n")
        .replace("{", "(")
        .replace("}", ")")
        .replace("\n", "\\N")
        .strip()
    )


def _scene_effective_duration(scene: dict[str, Any]) -> float:
    planned = float(scene.get("duration_seconds") or 5.0)
    clip_dur = scene.get("clip_duration_seconds")
    audio_dur = scene.get("audio_duration_seconds")
    dur = planned
    if clip_dur is not None:
        try:
            dur = max(dur, float(clip_dur))
        except (ValueError, TypeError):
            pass
    if audio_dur is not None:
        try:
            dur = max(dur, float(audio_dur) + 0.15)
        except (ValueError, TypeError):
            pass
    return max(0.5, dur)


def generate_subtitles_for_project(
    scenes: list[dict[str, Any]],
    characters: list[dict[str, Any]] | None = None,
    pause_seconds: float | None = None,
) -> list[dict[str, Any]]:
    """Generate ordered subtitle cues across all scenes using probed durations."""
    ordered = sorted(scenes, key=lambda s: int(s.get("scene_number") or 0))
    cues: list[dict[str, Any]] = []
    cursor = 0.0

    for scene in ordered:
        scene_num = int(scene.get("scene_number") or 1)
        scene_dur = _scene_effective_duration(scene)
        narration = str(scene.get("narration") or "").strip()
        if not narration:
            cursor += scene_dur
            continue

        lines = parse_dialogue_lines(narration)
        if not lines:
            cursor += scene_dur
            continue

        scene_pause = (
            float(pause_seconds)
            if pause_seconds is not None
            else float(scene.get("dialogue_pause_seconds") if scene.get("dialogue_pause_seconds") is not None else 0.25)
        )
        scene_pause = max(0.0, min(2.0, scene_pause))

        # Keep spoken window inside the audio duration if probed, else full scene duration.
        raw_audio = scene.get("audio_duration_seconds")
        spoken_window = (
            min(scene_dur, max(0.5, float(raw_audio)))
            if raw_audio is not None
            else max(0.5, scene_dur - 0.15)
        )
        total_pause = scene_pause * max(0, len(lines) - 1)
        if total_pause >= spoken_window * 0.5:
            scene_pause = (spoken_window * 0.3) / max(1, len(lines) - 1) if len(lines) > 1 else 0.0
            total_pause = scene_pause * max(0, len(lines) - 1)

        usable = max(0.3, spoken_window - total_pause)
        weights = [max(1, len(str(entry.get("line") or "").strip())) for entry in lines]
        total_weight = float(sum(weights))

        local_t = 0.0
        for idx, (entry, weight) in enumerate(zip(lines, weights), start=1):
            line_text = str(entry.get("line") or "").strip()
            if not line_text:
                continue
            seg_dur = usable * (weight / total_weight)
            start_s = cursor + local_t
            end_s = min(cursor + scene_dur, start_s + max(0.25, seg_dur))
            if end_s <= start_s:
                end_s = start_s + 0.25
            cues.append(
                {
                    "scene_number": scene_num,
                    "cue_index": idx,
                    "start_seconds": round(start_s, 3),
                    "end_seconds": round(end_s, 3),
                    "speaker": (str(entry["speaker"]).strip() if entry.get("speaker") else None),
                    "text": line_text,
                    "position": "bottom",
                }
            )
            local_t += seg_dur + scene_pause

        cursor += scene_dur

    return cues


def export_srt(cues: list[dict[str, Any]], *, include_speaker_prefix: bool = False) -> str:
    """Serialize ordered subtitle cues to UTF-8 SRT."""
    ordered = sorted(cues, key=lambda c: (float(c.get("start_seconds") or 0.0), int(c.get("cue_index") or 0)))
    blocks: list[str] = []
    for idx, cue in enumerate(ordered, start=1):
        start = _format_srt_timestamp(float(cue.get("start_seconds") or 0.0))
        end = _format_srt_timestamp(float(cue.get("end_seconds") or 0.5))
        text = str(cue.get("text") or "").strip()
        speaker = (str(cue.get("speaker") or "")).strip()
        if include_speaker_prefix and speaker:
            text = f"{speaker}: {text}"
        blocks.append(f"{idx}\n{start} --> {end}\n{text}\n")
    return "\n".join(blocks)


def _safe_style_name(name: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_]+", "_", name.strip()).strip("_")
    return f"Spk_{cleaned}" if cleaned else "Default"


def export_ass(
    cues: list[dict[str, Any]],
    style: dict[str, Any] | None = None,
    *,
    speaker_colors: dict[str, str] | None = None,
    play_res_x: int = 1280,
    play_res_y: int = 720,
    include_speaker_prefix: bool | None = None,
) -> str:
    """Serialize cues to ASS v4+ with styling, optional box, positioning & speaker colors."""
    cfg = normalize_subtitle_style(style)
    merged_colors = dict(cfg.get("speaker_colors") or {})
    if speaker_colors:
        for k, v in speaker_colors.items():
            if k and v and _HEX_COLOR_RE.match(str(v).strip()):
                c = str(v).strip()
                merged_colors[str(k).strip()] = c if c.startswith("#") else f"#{c}"

    show_prefix = cfg["include_speaker_prefix"] if include_speaker_prefix is None else bool(include_speaker_prefix)
    font = cfg["font_family"].replace(",", " ")
    font_size = int(cfg["font_size"])
    primary = hex_to_ass_color(cfg["primary_color"], 0.0)
    outline = hex_to_ass_color(cfg["outline_color"], 0.0)
    back_alpha = max(0.0, min(1.0, 1.0 - float(cfg["box_opacity"])))
    back_color = hex_to_ass_color(cfg["box_color"], back_alpha if cfg["box_enabled"] else 0.5)
    border_style = 3 if cfg["box_enabled"] else 1
    outline_w = int(cfg["outline_width"])
    shadow = 0 if cfg["box_enabled"] else 1
    alignment = _ALIGNMENT_MAP.get(cfg["position"], 2)
    margin_v = int(cfg["margin_v"])

    header = [
        "[Script Info]",
        "Title: Story-to-Video Studio Subtitles",
        "ScriptType: v4.00+",
        f"PlayResX: {int(play_res_x)}",
        f"PlayResY: {int(play_res_y)}",
        "ScaledBorderAndShadow: yes",
        "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
        "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
        "Alignment, MarginL, MarginR, MarginV, Encoding",
        f"Style: Default,{font},{font_size},{primary},{primary},{outline},{back_color},"
        f"0,0,0,0,100,100,0,0,{border_style},{outline_w},{shadow},{alignment},36,36,{margin_v},1",
    ]

    speaker_style_map: dict[str, str] = {}
    for spk_name, hex_val in merged_colors.items():
        s_name = _safe_style_name(spk_name)
        s_color = hex_to_ass_color(hex_val, 0.0)
        speaker_style_map[spk_name.strip().lower()] = s_name
        header.append(
            f"Style: {s_name},{font},{font_size},{s_color},{s_color},{outline},{back_color},"
            f"0,0,0,0,100,100,0,0,{border_style},{outline_w},{shadow},{alignment},36,36,{margin_v},1"
        )

    header.extend(
        [
            "",
            "[Events]",
            "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
        ]
    )

    ordered = sorted(cues, key=lambda c: (float(c.get("start_seconds") or 0.0), int(c.get("cue_index") or 0)))
    for cue in ordered:
        start = _format_ass_timestamp(float(cue.get("start_seconds") or 0.0))
        end = _format_ass_timestamp(float(cue.get("end_seconds") or 0.5))
        speaker = (str(cue.get("speaker") or "")).strip()
        style_name = speaker_style_map.get(speaker.lower(), "Default") if speaker else "Default"
        raw_text = str(cue.get("text") or "").strip()
        if show_prefix and speaker:
            raw_text = f"{speaker}: {raw_text}"
        pos = str(cue.get("position") or cfg["position"]).strip().lower()
        align_override = f"{{\\an{_ALIGNMENT_MAP[pos]}}}" if (pos in _ALIGNMENT_MAP and pos != cfg["position"]) else ""
        text = f"{align_override}{_sanitize_ass_text(raw_text)}"
        safe_speaker = speaker.replace(",", " ")
        header.append(f"Dialogue: 0,{start},{end},{style_name},{safe_speaker},0,0,0,,{text}")

    return "\n".join(header) + "\n"


def rebase_cues_for_scene(
    cues: list[dict[str, Any]],
    scene_number: int,
    scene_offset_seconds: float,
    scene_duration_seconds: float,
) -> list[dict[str, Any]]:
    """Return cues belonging to scene_number shifted to local segment time [0..dur]."""
    local: list[dict[str, Any]] = []
    for cue in cues:
        if int(cue.get("scene_number") or 0) != int(scene_number):
            continue
        start = max(0.0, float(cue.get("start_seconds") or 0.0) - scene_offset_seconds)
        end = min(float(scene_duration_seconds), float(cue.get("end_seconds") or 0.5) - scene_offset_seconds)
        if end <= start:
            continue
        copy_cue = dict(cue)
        copy_cue["start_seconds"] = round(start, 3)
        copy_cue["end_seconds"] = round(end, 3)
        local.append(copy_cue)
    return local
