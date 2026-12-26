import json
import re
import time
import urllib.error
import urllib.request
from collections import Counter
from typing import Any

from app.services.scene_splitter import (
    CODE_FENCE_RE,
    GEMINI_FALLBACK_MODELS,
    GROQ_CHAT_URL,
    GROQ_MODEL,
    MAX_ATTEMPTS_PER_MODEL,
    RETRY_BACKOFF_SECONDS,
    RETRYABLE_STATUS_CODES,
    _redact,
)

SPEAKER_RE = re.compile(r"^\s*([^\W\d_][\w '\-]{0,28}):\s+(.+)$", re.UNICODE | re.MULTILINE)
LOCATION_HEADER_RE = re.compile(r"^\s*(?:INT\.|EXT\.|INT/EXT\.)\s+([A-Za-z0-9 ,'\-/]+)", re.IGNORECASE | re.MULTILINE)
LOCATION_CUE_RE = re.compile(r"\b(?:in|at|inside|outside|through)\s+(?:the|a|an)\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)\b")

EMOTION_KEYWORDS: dict[str, tuple[str, ...]] = {
    "fear": ("terrified", "afraid", "fear", "trembl", "panic", "dread", "scream"),
    "anger": ("angry", "furious", "rage", "shout", "yell", "glare", "clenched"),
    "sadness": ("tears", "cry", "sob", "grief", "sorrow", "broken", "lonely"),
    "joy": ("smile", "laugh", "happy", "joy", "relief", "grin", "cheer"),
    "tension": ("silence", "stared", "frozen", "shadow", "blade", "suddenly", "heartbeat"),
    "determination": ("never", "swear", "promise", "rise", "stand", "fight", "must"),
}


def analyze_story_rule_based(text: str) -> dict[str, Any]:
    """Zero-cost offline rule-based story analyzer extracting plot, cast, locations, and mood."""
    normalized = (text or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    if not normalized:
        return {
            "plot_summary": "",
            "subplots": [],
            "characters": [],
            "relationships": [],
            "locations": [],
            "events": [],
            "actions": [],
            "emotional_moments": [],
            "dialogue_count": 0,
        }

    paragraphs = [p.strip() for p in re.split(r"\n\s*\n+", normalized) if p.strip()]
    plot_summary = " ".join(paragraphs[0].split())[:360] if paragraphs else ""

    # Speakers from "Name: line" cues
    speaker_matches = SPEAKER_RE.findall(normalized)
    speaker_counts = Counter(name.strip() for name, _ in speaker_matches)
    characters: list[dict[str, str]] = [
        {"name": name, "description": f"Detected speaker ({count} line{'s' if count != 1 else ''}).", "role": "speaker"}
        for name, count in speaker_counts.most_common(12)
    ]

    # Locations from screenplay headers or capitalized location phrases
    loc_set: list[str] = []
    for match in LOCATION_HEADER_RE.findall(normalized):
        loc = re.sub(r"\s*-\s*(?:DAY|NIGHT|DAWN|DUSK|EVENING|MORNING|CONTINUOUS|LATER)\s*$", "", match, flags=re.IGNORECASE).strip(" .-")
        if loc and loc not in loc_set:
            loc_set.append(loc)
    for match in LOCATION_CUE_RE.findall(normalized):
        loc = match.strip(" .-")
        if loc and loc not in loc_set:
            loc_set.append(loc)

    # Emotional moments
    emotions: list[dict[str, str]] = []
    for para in paragraphs[:30]:
        lowered = para.lower()
        for mood, cues in EMOTION_KEYWORDS.items():
            if any(c in lowered for c in cues):
                emotions.append(
                    {
                        "emotion": mood,
                        "excerpt": " ".join(para.split())[:140],
                    }
                )
                break

    events = [
        " ".join(p.split())[:140]
        for p in paragraphs[:8]
    ]

    return {
        "plot_summary": plot_summary,
        "subplots": [],
        "characters": characters,
        "relationships": [],
        "locations": loc_set[:12],
        "events": events,
        "actions": [],
        "emotional_moments": emotions[:12],
        "dialogue_count": len(speaker_matches),
    }


def _build_story_prompt(text: str) -> str:
    return (
        "Analyze the following story/script and return ONLY valid JSON with these exact keys:\n"
        "- plot_summary (concise string)\n"
        "- subplots (array of short strings)\n"
        "- characters (array of {\"name\", \"description\", \"personality\", \"appearance\", \"role\"})\n"
        "- relationships (array of short strings like \"Hero -> Rival\")\n"
        "- locations (array of location name strings)\n"
        "- events (array of key plot event strings)\n"
        "- actions (array of notable physical action strings)\n"
        "- emotional_moments (array of {\"emotion\", \"excerpt\"})\n\n"
        f"Story:\n{text[:12000]}"
    )


def _parse_analysis_json(raw: str) -> dict[str, Any]:
    cleaned = CODE_FENCE_RE.sub("", (raw or "").strip()).strip()
    try:
        parsed = json.loads(cleaned)
    except json.JSONDecodeError as exc:
        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start == -1 or end <= start:
            raise ValueError("AI provider returned invalid JSON for story analysis.") from exc
        try:
            parsed = json.loads(cleaned[start : end + 1])
        except json.JSONDecodeError as inner_exc:
            raise ValueError("AI provider returned invalid JSON for story analysis.") from inner_exc
    if not isinstance(parsed, dict):
        raise ValueError("AI provider did not return a JSON object for story analysis.")
    return {
        "plot_summary": str(parsed.get("plot_summary") or "").strip(),
        "subplots": [str(x).strip() for x in (parsed.get("subplots") or []) if str(x).strip()],
        "characters": [x for x in (parsed.get("characters") or []) if isinstance(x, dict) and str(x.get("name") or "").strip()],
        "relationships": [str(x).strip() for x in (parsed.get("relationships") or []) if str(x).strip()],
        "locations": [str(x).strip() for x in (parsed.get("locations") or []) if str(x).strip()],
        "events": [str(x).strip() for x in (parsed.get("events") or []) if str(x).strip()],
        "actions": [str(x).strip() for x in (parsed.get("actions") or []) if str(x).strip()],
        "emotional_moments": [x for x in (parsed.get("emotional_moments") or []) if isinstance(x, dict)],
    }


def _call_gemini_story(text: str, api_key: str) -> dict[str, Any]:
    body_bytes = json.dumps(
        {
            "contents": [{"parts": [{"text": _build_story_prompt(text)}]}],
            "generationConfig": {"responseMimeType": "application/json", "temperature": 0.3},
        }
    ).encode("utf-8")

    last_error: str | None = None
    payload: dict[str, Any] | None = None
    for idx, model in enumerate(GEMINI_FALLBACK_MODELS):
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        for attempt in range(1, MAX_ATTEMPTS_PER_MODEL + 1):
            req = urllib.request.Request(
                url,
                data=body_bytes,
                headers={"Content-Type": "application/json", "x-goog-api-key": api_key},
                method="POST",
            )
            try:
                with urllib.request.urlopen(req, timeout=25) as resp:
                    payload = json.loads(resp.read().decode("utf-8"))
                break
            except urllib.error.HTTPError as exc:
                err_body = exc.read().decode("utf-8", errors="ignore")
                redacted = _redact(f"Gemini API error ({model}, HTTP {exc.code}): {err_body[:240]}", api_key)
                if exc.code in RETRYABLE_STATUS_CODES:
                    last_error = redacted
                    if attempt < MAX_ATTEMPTS_PER_MODEL:
                        time.sleep(RETRY_BACKOFF_SECONDS)
                        continue
                    break
                if exc.code == 404 and idx < len(GEMINI_FALLBACK_MODELS) - 1:
                    last_error = redacted
                    break
                raise ValueError(redacted) from exc
            except (urllib.error.URLError, TimeoutError) as exc:
                redacted = _redact(f"Gemini API request failed ({model}): {exc}", api_key)
                last_error = redacted
                if idx < len(GEMINI_FALLBACK_MODELS) - 1:
                    break
                raise ValueError(redacted) from exc
        if payload is not None:
            break

    if payload is None:
        raise ValueError(last_error or "Gemini API unavailable for story analysis.")
    try:
        parts = payload["candidates"][0]["content"]["parts"]
        raw_text = "".join(str(p.get("text", "")) for p in parts)
    except (KeyError, IndexError, TypeError) as exc:
        raise ValueError("Gemini API response did not contain analysis text.") from exc
    return _parse_analysis_json(raw_text)


def _call_groq_story(text: str, api_key: str) -> dict[str, Any]:
    body = {
        "model": GROQ_MODEL,
        "temperature": 0.3,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": "You are a story analyst. Output ONLY valid JSON."},
            {"role": "user", "content": _build_story_prompt(text)},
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
        raise ValueError(_redact(f"Groq API error (HTTP {exc.code}): {err_body[:240]}", api_key)) from exc
    except (urllib.error.URLError, TimeoutError) as exc:
        raise ValueError(_redact(f"Groq API request failed: {exc}", api_key)) from exc

    try:
        raw_text = str(payload["choices"][0]["message"]["content"])
    except (KeyError, IndexError, TypeError) as exc:
        raise ValueError("Groq API response did not contain analysis text.") from exc
    return _parse_analysis_json(raw_text)


def analyze_story(
    text: str,
    gemini_key: str | None = None,
    groq_key: str | None = None,
) -> tuple[dict[str, Any], str]:
    clean_gemini = (gemini_key or "").strip()
    clean_groq = (groq_key or "").strip()
    if clean_gemini:
        return _call_gemini_story(text, clean_gemini), "gemini"
    if clean_groq:
        return _call_groq_story(text, clean_groq), "groq"
    return analyze_story_rule_based(text), "rule_based"
