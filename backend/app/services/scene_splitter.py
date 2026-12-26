import json
import math
import re
import time
import urllib.error
import urllib.request
from typing import Any

HEADING_RE = re.compile(r"^\s*#{1,6}\s+(.+?)\s*$")
BLANK_LINE_SPLIT_RE = re.compile(r"\n\s*\n+")
CODE_FENCE_RE = re.compile(r"^```(?:json)?\s*|\s*```$", re.IGNORECASE)

GEMINI_MODEL = "gemini-3.5-flash-lite"
GEMINI_FALLBACK_MODELS = ("gemini-3.5-flash-lite", "gemini-3.8-flash", "gemini-helium")
RETRYABLE_STATUS_CODES = {429, 503}
MAX_ATTEMPTS_PER_MODEL = 2
RETRY_BACKOFF_SECONDS = 1.0
GROQ_MODEL = "openai/gpt-oss-120b"
GROQ_CHAT_URL = "https://api.groq.com/openai/v1/chat/completions"


def _redact(message: str, secret: str) -> str:
    if not secret:
        return message
    return message.replace(secret, "[REDACTED]")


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


def _build_ai_prompt(text: str, style: str) -> str:
    return (
        f"Split the following story into sequential video scenes in '{style}' style.\n"
        "Return ONLY valid JSON: an array of objects where each object has:\n"
        "- scene_number (integer starting at 1)\n"
        "- title (short string)\n"
        "- narration (string)\n"
        "- visual_prompt (detailed visual generation prompt in the requested style)\n"
        "- camera_angle (e.g. 'wide shot', 'medium shot', 'close-up')\n"
        "- duration_seconds (integer between 3 and 20)\n\n"
        "Story:\n"
        f"{text}"
    )


def _parse_ai_scenes(raw_content: str, style: str) -> list[dict[str, Any]]:
    cleaned = CODE_FENCE_RE.sub("", raw_content.strip()).strip()
    try:
        parsed = json.loads(cleaned)
    except json.JSONDecodeError as exc:
        # Attempt to locate a JSON array substring if wrapped in prose.
        start = cleaned.find("[")
        end = cleaned.rfind("]")
        if start == -1 or end <= start:
            raise ValueError("AI provider returned invalid JSON for scenes.") from exc
        try:
            parsed = json.loads(cleaned[start : end + 1])
        except json.JSONDecodeError as inner_exc:
            raise ValueError("AI provider returned invalid JSON for scenes.") from inner_exc

    if isinstance(parsed, dict):
        parsed = parsed.get("scenes")

    if not isinstance(parsed, list) or not parsed:
        raise ValueError("AI provider did not return a non-empty scene array.")

    normalized: list[dict[str, Any]] = []
    for index, item in enumerate(parsed, start=1):
        if not isinstance(item, dict):
            continue
        narration = str(item.get("narration") or "").strip()
        title = str(item.get("title") or _derive_title(narration, index)).strip()
        camera_angle = str(item.get("camera_angle") or "medium shot").strip()
        visual_prompt = str(
            item.get("visual_prompt")
            or _build_visual_prompt(narration, style, camera_angle)
        ).strip()
        raw_duration = item.get("duration_seconds")
        try:
            duration = int(raw_duration)
        except (TypeError, ValueError):
            duration = _estimate_duration_seconds(narration)
        duration = max(1, min(60, duration))

        normalized.append(
            {
                "scene_number": index,
                "title": title,
                "narration": narration,
                "visual_prompt": visual_prompt,
                "camera_angle": camera_angle,
                "duration_seconds": duration,
            }
        )

    if not normalized:
        raise ValueError("AI provider returned no usable scene objects.")
    return normalized


def _call_gemini(text: str, style: str, api_key: str) -> list[dict[str, Any]]:
    body_bytes = json.dumps(
        {
            "contents": [
                {
                    "parts": [{"text": _build_ai_prompt(text, style)}],
                }
            ],
            "generationConfig": {
                "responseMimeType": "application/json",
                "temperature": 0.4,
            },
        }
    ).encode("utf-8")

    last_error: str | None = None
    payload: dict[str, Any] | None = None

    for model_index, model in enumerate(GEMINI_FALLBACK_MODELS):
        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{model}:generateContent"
        )
        for attempt in range(1, MAX_ATTEMPTS_PER_MODEL + 1):
            req = urllib.request.Request(
                url,
                data=body_bytes,
                headers={
                    "Content-Type": "application/json",
                    "x-goog-api-key": api_key,
                },
                method="POST",
            )
            try:
                with urllib.request.urlopen(req, timeout=25) as resp:
                    payload = json.loads(resp.read().decode("utf-8"))
                break
            except urllib.error.HTTPError as exc:
                err_body = exc.read().decode("utf-8", errors="ignore")
                redacted = _redact(
                    f"Gemini API error ({model}, HTTP {exc.code}): {err_body[:240]}",
                    api_key,
                )
                if exc.code in RETRYABLE_STATUS_CODES:
                    last_error = redacted
                    if attempt < MAX_ATTEMPTS_PER_MODEL:
                        time.sleep(RETRY_BACKOFF_SECONDS)
                        continue
                    break
                if exc.code == 404 and model_index < len(GEMINI_FALLBACK_MODELS) - 1:
                    last_error = redacted
                    break
                raise ValueError(redacted) from exc
            except (urllib.error.URLError, TimeoutError) as exc:
                redacted = _redact(
                    f"Gemini API request failed ({model}): {exc}",
                    api_key,
                )
                last_error = redacted
                if model_index < len(GEMINI_FALLBACK_MODELS) - 1:
                    break
                raise ValueError(redacted) from exc
            except json.JSONDecodeError as exc:
                raise ValueError("Gemini API returned malformed JSON.") from exc

        if payload is not None:
            break

    if payload is None:
        raise ValueError(
            last_error or "Gemini API is temporarily unavailable across all models."
        )

    try:
        parts = payload["candidates"][0]["content"]["parts"]
        raw_text = "".join(str(part.get("text", "")) for part in parts)
    except (KeyError, IndexError, TypeError) as exc:
        raise ValueError("Gemini API response did not contain scene text.") from exc

    return _parse_ai_scenes(raw_text, style)


def _call_groq(text: str, style: str, api_key: str) -> list[dict[str, Any]]:
    body = {
        "model": GROQ_MODEL,
        "temperature": 0.4,
        "response_format": {"type": "json_object"},
        "messages": [
            {
                "role": "system",
                "content": (
                    "You are a storyboard assistant. Output ONLY a JSON object with a "
                    "'scenes' array of scene objects containing scene_number, title, "
                    "narration, visual_prompt, camera_angle, and duration_seconds."
                ),
            },
            {
                "role": "user",
                "content": _build_ai_prompt(text, style),
            },
        ],
    }
    req = urllib.request.Request(
        GROQ_CHAT_URL,
        data=json.dumps(body).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
            "User-Agent": "story-to-video-studio/1.0",
        },
        method="POST",
    )

    try:
        with urllib.request.urlopen(req, timeout=45) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        err_body = exc.read().decode("utf-8", errors="ignore")
        msg = _redact(f"Groq API error (HTTP {exc.code}): {err_body[:240]}", api_key)
        raise ValueError(msg) from exc
    except (urllib.error.URLError, TimeoutError) as exc:
        raise ValueError(_redact(f"Groq API request failed: {exc}", api_key)) from exc
    except json.JSONDecodeError as exc:
        raise ValueError("Groq API returned malformed JSON.") from exc

    try:
        raw_text = str(payload["choices"][0]["message"]["content"])
    except (KeyError, IndexError, TypeError) as exc:
        raise ValueError("Groq API response did not contain scene text.") from exc

    return _parse_ai_scenes(raw_text, style)


def split_story_with_ai(
    text: str,
    style: str = "anime",
    gemini_key: str | None = None,
    groq_key: str | None = None,
) -> tuple[list[dict], str]:
    """Split story text using BYOK Gemini/Groq when provided, else rule-based/script splitter."""
    clean_style = style.strip() or "anime"
    clean_gemini = (gemini_key or "").strip()
    clean_groq = (groq_key or "").strip()

    if clean_gemini:
        return _call_gemini(text, clean_style, clean_gemini), "gemini"
    if clean_groq:
        return _call_groq(text, clean_style, clean_groq), "groq"
    from app.services.document_parser import is_script_text, parse_script_into_scenes

    if is_script_text(text):
        return parse_script_into_scenes(text, style=clean_style), "script_parser"
    return split_story_into_scenes(text, style=clean_style), "rule_based"
