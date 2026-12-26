import base64
import json
import re
import time
import urllib.error
import urllib.request
from typing import Any

GEMINI_MODEL = "gemini-3.5-flash-lite"
GEMINI_FALLBACK_MODELS = ("gemini-3.5-flash-lite", "gemini-3.8-flash", "gemini-helium")
RETRYABLE_STATUS_CODES = {429, 503}
MAX_ATTEMPTS_PER_MODEL = 2
RETRY_BACKOFF_SECONDS = 1.0
CODE_FENCE_RE = re.compile(r"^```(?:json)?\s*|\s*```$", re.IGNORECASE)


def _redact(message: str, secret: str) -> str:
    if not secret:
        return message
    return message.replace(secret, "[REDACTED]")


def _build_panel_prompt(
    scene_number: int,
    known_characters: list[str] | None = None,
) -> str:
    characters_context = ""
    cleaned_chars = [c.strip() for c in (known_characters or []) if c and c.strip()]
    if cleaned_chars:
        characters_context = (
            "Known characters in this project (reuse exact names if they match):\n"
            + "\n".join(f"- {entry}" for entry in cleaned_chars)
            + "\n\n"
        )

    return (
        f"Analyze this anime/manhwa/comic panel as Scene {scene_number}.\n"
        f"{characters_context}"
        "Read all speech bubbles, captions, and sound cues visible in the panel.\n"
        "Return ONLY valid JSON (an object, no extra prose) with these exact keys:\n"
        "- title (short descriptive scene title string)\n"
        "- narration (concise narration or caption summary of the panel)\n"
        "- dialogue (array of {\"speaker\": \"...\", \"line\": \"...\"} objects from speech bubbles; empty array if none)\n"
        "- visual_prompt (detailed anime/manhwa description of characters, poses, expressions, lighting, and setting)\n"
        "- camera_angle (e.g., \"close-up\", \"medium shot\", \"wide shot\", \"low angle\")\n"
        "- duration_seconds (integer between 3 and 10)\n"
        "- detected_characters (array of character name/description strings seen in the panel)\n"
    )


def _parse_panel_json(raw_text: str, scene_number: int) -> dict[str, Any]:
    cleaned = CODE_FENCE_RE.sub("", raw_text.strip()).strip()
    try:
        parsed = json.loads(cleaned)
    except json.JSONDecodeError as exc:
        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start == -1 or end <= start:
            raise ValueError("Gemini Vision returned invalid JSON for panel analysis.") from exc
        try:
            parsed = json.loads(cleaned[start : end + 1])
        except json.JSONDecodeError as inner_exc:
            raise ValueError("Gemini Vision returned invalid JSON for panel analysis.") from inner_exc

    if not isinstance(parsed, dict):
        raise ValueError("Gemini Vision did not return a JSON object.")

    raw_dialogue = parsed.get("dialogue")
    dialogue: list[dict[str, str]] = []
    if isinstance(raw_dialogue, list):
        for item in raw_dialogue:
            if not isinstance(item, dict):
                continue
            line = str(item.get("line") or "").strip()
            speaker = str(item.get("speaker") or "Speaker").strip() or "Speaker"
            if line:
                dialogue.append({"speaker": speaker, "line": line})

    raw_chars = parsed.get("detected_characters")
    detected_characters: list[str] = []
    if isinstance(raw_chars, list):
        for item in raw_chars:
            entry = str(item).strip()
            if entry:
                detected_characters.append(entry)

    try:
        duration = int(parsed.get("duration_seconds", 5))
    except (TypeError, ValueError):
        duration = 5
    duration = max(3, min(10, duration))

    title = str(parsed.get("title") or f"Panel {scene_number}").strip() or f"Panel {scene_number}"
    narration = str(parsed.get("narration") or "").strip()
    visual_prompt = str(parsed.get("visual_prompt") or title).strip() or title
    camera_angle = str(parsed.get("camera_angle") or "medium shot").strip() or "medium shot"

    return {
        "title": title,
        "narration": narration,
        "dialogue": dialogue,
        "visual_prompt": visual_prompt,
        "camera_angle": camera_angle,
        "duration_seconds": duration,
        "detected_characters": detected_characters,
    }


def analyze_manhwa_panel(
    image_bytes: bytes,
    mime_type: str,
    gemini_key: str,
    scene_number: int = 1,
    known_characters: list[str] | None = None,
) -> dict[str, Any]:
    """Analyze a manhwa/comic panel via Gemini Vision REST API using standard library only."""
    clean_key = (gemini_key or "").strip()
    if not clean_key:
        raise ValueError("Gemini API key is required for panel analysis.")

    if not image_bytes:
        raise ValueError("Uploaded panel image is empty.")

    normalized_mime = (mime_type or "").strip().lower()
    if normalized_mime not in {"image/png", "image/jpeg"}:
        normalized_mime = "image/png"

    encoded_image = base64.b64encode(image_bytes).decode("ascii")
    prompt = _build_panel_prompt(scene_number=scene_number, known_characters=known_characters)

    body_bytes = json.dumps(
        {
            "contents": [
                {
                    "parts": [
                        {"text": prompt},
                        {
                            "inline_data": {
                                "mime_type": normalized_mime,
                                "data": encoded_image,
                            }
                        },
                    ],
                }
            ],
            "generationConfig": {
                "responseMimeType": "application/json",
                "temperature": 0.2,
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
                    "x-goog-api-key": clean_key,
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
                    f"Gemini Vision API error ({model}, HTTP {exc.code}): {err_body[:240]}",
                    clean_key,
                )
                if exc.code in RETRYABLE_STATUS_CODES:
                    last_error = redacted
                    if attempt < MAX_ATTEMPTS_PER_MODEL:
                        time.sleep(RETRY_BACKOFF_SECONDS)
                        continue
                    # Exhausted retries for this model; try next fallback model.
                    break
                if exc.code == 404 and model_index < len(GEMINI_FALLBACK_MODELS) - 1:
                    last_error = redacted
                    break
                raise ValueError(redacted) from exc
            except (urllib.error.URLError, TimeoutError) as exc:
                redacted = _redact(
                    f"Gemini Vision API request failed ({model}): {exc}",
                    clean_key,
                )
                last_error = redacted
                if model_index < len(GEMINI_FALLBACK_MODELS) - 1:
                    break
                raise ValueError(redacted) from exc
            except json.JSONDecodeError as exc:
                raise ValueError("Gemini Vision API returned malformed JSON.") from exc

        if payload is not None:
            break

    if payload is None:
        raise ValueError(
            last_error or "Gemini Vision API is temporarily unavailable across all models."
        )

    try:
        parts = payload["candidates"][0]["content"]["parts"]
        raw_text = "".join(str(part.get("text", "")) for part in parts)
    except (KeyError, IndexError, TypeError) as exc:
        raise ValueError("Gemini Vision API response did not contain analysis text.") from exc

    return _parse_panel_json(raw_text, scene_number=scene_number)
