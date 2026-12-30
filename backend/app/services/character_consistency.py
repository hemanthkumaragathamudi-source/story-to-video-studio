"""Pure-stdlib helper for building character consistency guidance blocks.

Produces concise, honest prompt guidance honoring `consistency_mode`:
- locked: preserves core identity traits + selected outfit (or default outfit).
- unlocked: concise character + outfit note allowing broader visual interpretation.
- custom: uses `consistency_instructions` verbatim alongside selected outfit.
"""

from __future__ import annotations

from typing import Any


def _clean(value: Any) -> str:
    return str(value or "").strip()


def build_character_consistency_block(
    character: dict[str, Any],
    outfit: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Return structured consistency guidance for a character and optional outfit."""
    name = _clean(character.get("name")) or "Character"
    mode = _clean(character.get("consistency_mode")).lower()
    if mode not in {"locked", "unlocked", "custom"}:
        mode = "locked"

    outfit_name = _clean(outfit.get("name")) if outfit else ""
    outfit_desc = (
        _clean(outfit.get("description")) if outfit else _clean(character.get("outfit"))
    )
    outfit_label = ""
    if outfit_name and outfit_desc:
        outfit_label = f"{outfit_name} ({outfit_desc})"
    elif outfit_desc:
        outfit_label = outfit_desc
    elif outfit_name:
        outfit_label = outfit_name

    if mode == "unlocked":
        parts = [f"{name}"]
        role = _clean(character.get("character_role"))
        if role:
            parts.append(f"({role})")
        desc = _clean(character.get("description"))
        if desc:
            parts.append(f"— {desc}")
        if outfit_label:
            parts.append(f"Outfit: {outfit_label}.")
        parts.append("Allow flexible visual interpretation.")
        prompt_block = " ".join(parts)
    elif mode == "custom":
        instructions = _clean(character.get("consistency_instructions"))
        parts = [f"{name}:"]
        if instructions:
            parts.append(instructions)
        else:
            desc = _clean(character.get("description"))
            if desc:
                parts.append(desc)
        if outfit_label:
            parts.append(f"Outfit: {outfit_label}.")
        prompt_block = " ".join(parts)
    else:
        # locked (default): emphasize core identity traits honestly without guaranteeing perfection.
        identity_parts: list[str] = []
        for field, label in (
            ("character_role", "role"),
            ("facial_features", "face"),
            ("eye_color", "eyes"),
            ("hair", "hair"),
            ("body_type", "build"),
            ("height", "height"),
            ("accessories", "accessories"),
            ("art_style", "style"),
        ):
            val = _clean(character.get(field))
            if val:
                identity_parts.append(f"{label}: {val}")
        desc = _clean(character.get("description"))
        if desc and not identity_parts:
            identity_parts.append(desc)

        clauses = [
            f"Keep {name}'s identity traits consistent ({', '.join(identity_parts)})."
            if identity_parts
            else f"Keep {name}'s appearance consistent with provided references."
        ]
        if outfit_label:
            clauses.append(f"Outfit: {outfit_label}.")
        custom_note = _clean(character.get("consistency_instructions"))
        if custom_note:
            clauses.append(custom_note)
        prompt_block = " ".join(clauses)

    return {
        "character_id": character.get("id"),
        "name": name,
        "consistency_mode": mode,
        "outfit_id": outfit.get("id") if outfit else None,
        "outfit_name": outfit_name or None,
        "outfit_description": outfit_desc or None,
        "prompt_block": prompt_block,
        "note": "Guidance only; actual visual fidelity depends on the selected rendering provider.",
    }
