import math
import re

HEADING_RE = re.compile(r"^\s*#{1,6}\s+(.+?)\s*$")
BLANK_LINE_SPLIT_RE = re.compile(r"\n\s*\n+")


def _estimate_duration_seconds(text: str) -> int:
    """Estimate clip duration in seconds from narration word count (~2.5 words/sec)."""
    word_count = len(text.split())
    if word_count == 0:
        return 3
    return max(3, min(30, math.ceil(word_count / 2.5)))


def _infer_camera_angle(text: str) -> str:
    """Rule-based camera angle picker defaulting to 'medium shot'."""
    lowered = text.lower()
    if any(cue in lowered for cue in ("extreme close-up", "extreme close up")):
        return "extreme close-up"
    if any(cue in lowered for cue in ("close-up", "close up", "eyes widen", "tears")):
        return "close-up"
    if any(cue in lowered for cue in ("wide shot", "panoramic", "horizon", "skyline")):
        return "wide shot"
    return "medium shot"


def _derive_title(narration: str, scene_number: int) -> str:
    words = narration.split()
    if not words:
        return f"Scene {scene_number}"
    snippet = " ".join(words[:6]).rstrip(".,;:!?")
    if len(words) > 6:
        return f"{snippet}..."
    return snippet


def _build_visual_prompt(
    narration: str,
    style: str,
    camera_angle: str,
) -> str:
    cleaned = " ".join(narration.split())
    excerpt = cleaned[:220].rstrip()
    if len(cleaned) > 220:
        excerpt = f"{excerpt}..."
    return f"{style} style, {camera_angle}, cinematic lighting, expressive composition, {excerpt}"


def split_story_into_scenes(text: str, style: str = "anime") -> list[dict]:
    """Split a .txt or .md story by headings and blank lines into numbered scenes."""
    normalized = text.replace("\r\n", "\n").replace("\r", "\n").strip()
    if not normalized:
        return []

    raw_sections: list[tuple[str | None, str]] = []
    current_heading: str | None = None
    body_lines: list[str] = []

    def flush_body() -> None:
        nonlocal current_heading, body_lines
        body_text = "\n".join(body_lines).strip()
        body_lines = []
        if not body_text:
            return
        paragraphs = [p.strip() for p in BLANK_LINE_SPLIT_RE.split(body_text) if p.strip()]
        for idx, paragraph in enumerate(paragraphs):
            title = current_heading if (idx == 0 and current_heading) else None
            raw_sections.append((title, paragraph))
        current_heading = None

    for line in normalized.split("\n"):
        heading_match = HEADING_RE.match(line)
        if heading_match:
            flush_body()
            current_heading = heading_match.group(1).strip()
        else:
            body_lines.append(line)

    flush_body()

    # Handle a file that consists solely of headings with no body paragraphs.
    if not raw_sections:
        for line in normalized.split("\n"):
            heading_match = HEADING_RE.match(line)
            if heading_match:
                heading_text = heading_match.group(1).strip()
                raw_sections.append((heading_text, heading_text))

    scenes: list[dict] = []
    clean_style = style.strip() or "anime"

    for number, (explicit_title, narration) in enumerate(raw_sections, start=1):
        single_line_narration = " ".join(narration.split())
        title = explicit_title or _derive_title(single_line_narration, number)
        camera_angle = _infer_camera_angle(single_line_narration)
        duration_seconds = _estimate_duration_seconds(single_line_narration)
        visual_prompt = _build_visual_prompt(
            narration=single_line_narration,
            style=clean_style,
            camera_angle=camera_angle,
        )
        scenes.append(
            {
                "scene_number": number,
                "title": title,
                "narration": single_line_narration,
                "visual_prompt": visual_prompt,
                "camera_angle": camera_angle,
                "duration_seconds": duration_seconds,
            }
        )

    return scenes
