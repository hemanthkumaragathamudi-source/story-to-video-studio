"""Pure-stdlib deterministic compiler for scene character memory & reference bundles.

Builds a structured prompt + ordered reference-image list from:
- scene metadata (title, visual_prompt, narration, camera_angle)
- scene_character_assignments (ordered by sort_order, id)
- characters, character_outfits, and character_references

Does NOT call external APIs and never claims pixel-perfect visual identity.
"""

from __future__ import annotations

import re
from typing import Any

from app.services.character_consistency import build_character_consistency_block


def _clean(value: Any) -> str:
    return str(value or "").strip()


def _order_references_for_assignment(
    refs: list[dict[str, Any]],
    resolved_outfit_id: int | None,
) -> list[dict[str, Any]]:
    """Order references deterministically: primary first, outfit-matching next, then sort_order."""
    def sort_key(ref: dict[str, Any]) -> tuple[int, int, int, int]:
        is_primary = 0 if ref.get("is_primary") else 1
        ref_oid = ref.get("outfit_id")
        if resolved_outfit_id is not None and ref_oid is not None and int(ref_oid) == int(resolved_outfit_id):
            outfit_rank = 0
        elif ref_oid is None:
            outfit_rank = 1
        else:
            outfit_rank = 2
        return (is_primary, outfit_rank, int(ref.get("sort_order") or 0), int(ref.get("id") or 0))

    return sorted(refs, key=sort_key)


def suggest_characters_in_scene_text(
    scene: dict[str, Any],
    characters: list[dict[str, Any]],
    assigned_character_ids: set[int] | None = None,
) -> list[dict[str, Any]]:
    """Read-only heuristic matcher finding existing character names in scene text."""
    assigned = assigned_character_ids or set()
    haystack = " ".join(
        _clean(scene.get(k))
        for k in ("title", "narration", "visual_prompt")
    )
    if not haystack:
        return []

    suggestions: list[dict[str, Any]] = []
    for char in characters:
        cid = char.get("id")
        name = _clean(char.get("name"))
        if cid is None or not name:
            continue
        pattern = re.compile(rf"(?<!\w){re.escape(name)}(?!\w)", re.IGNORECASE)
        matches = pattern.findall(haystack)
        if matches:
            suggestions.append(
                {
                    "character_id": int(cid),
                    "name": name,
                    "character_role": char.get("character_role"),
                    "match_count": len(matches),
                    "already_assigned": int(cid) in assigned,
                    "reason": f"Matched '{name}' {len(matches)} time(s) in scene text.",
                }
            )
    return suggestions


def build_scene_reference_bundle(
    scene: dict[str, Any],
    assignments: list[dict[str, Any]],
    characters_by_id: dict[int, dict[str, Any]],
    outfits_by_id: dict[int, dict[str, Any]],
    refs_by_char_id: dict[int, list[dict[str, Any]]],
    *,
    default_outfits_by_char_id: dict[int, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Compile deterministic scene prompt text, resolved characters, ordered refs, and warnings."""
    warnings: list[str] = []
    resolved_characters: list[dict[str, Any]] = []
    reference_images: list[dict[str, Any]] = []
    prompt_sections: list[str] = []

    base_visual = _clean(scene.get("visual_prompt")) or _clean(scene.get("title"))
    camera_angle = _clean(scene.get("camera_angle"))
    if base_visual:
        header = f"Scene: {base_visual}"
        if camera_angle:
            header += f" (camera: {camera_angle})"
        prompt_sections.append(header)

    # Pre-compute default outfit lookup if caller omitted it.
    defaults_map = dict(default_outfits_by_char_id or {})
    if not defaults_map:
        for outfit in outfits_by_id.values():
            if outfit.get("is_default") and outfit.get("character_id") is not None:
                defaults_map.setdefault(int(outfit["character_id"]), outfit)

    ordered_assignments = sorted(
        assignments,
        key=lambda a: (int(a.get("sort_order") or 0), int(a.get("id") or 0)),
    )

    for assign in ordered_assignments:
        cid_raw = assign.get("character_id")
        if cid_raw is None:
            continue
        cid = int(cid_raw)
        char = characters_by_id.get(cid)
        if char is None:
            warnings.append(f"Assignment references missing character_id={cid}.")
            continue

        # Resolve outfit: explicit assignment -> character default -> None (helper falls back to characters.outfit).
        assigned_oid = assign.get("outfit_id")
        resolved_outfit: dict[str, Any] | None = None
        if assigned_oid is not None:
            resolved_outfit = outfits_by_id.get(int(assigned_oid))
            if resolved_outfit is None:
                warnings.append(
                    f"Character '{char.get('name')}' has missing outfit_id={assigned_oid}; falling back to default."
                )
        if resolved_outfit is None:
            resolved_outfit = defaults_map.get(cid)

        # Apply optional scene-level consistency_override without mutating original dict.
        effective_char = dict(char)
        override_mode = _clean(assign.get("consistency_override")).lower()
        if override_mode in {"locked", "unlocked", "custom"}:
            effective_char["consistency_mode"] = override_mode

        block = build_character_consistency_block(effective_char, resolved_outfit)
        char_prompt = block["prompt_block"]
        appearance_override = _clean(assign.get("appearance_override"))
        if appearance_override:
            char_prompt = f"{char_prompt} Scene appearance override: {appearance_override}."

        resolved_oid = int(resolved_outfit["id"]) if resolved_outfit and resolved_outfit.get("id") is not None else None
        raw_refs = list(refs_by_char_id.get(cid) or [])
        ordered_refs = _order_references_for_assignment(raw_refs, resolved_oid)

        if not ordered_refs and not _clean(char.get("reference_image_path")):
            warnings.append(f"Character '{char.get('name')}' has no uploaded reference images.")

        for ref in ordered_refs:
            reference_images.append(
                {
                    "character_id": cid,
                    "character_name": char.get("name"),
                    "ref_id": ref.get("id"),
                    "image_path": ref.get("image_path"),
                    "label": ref.get("label"),
                    "category": ref.get("category") or "custom",
                    "is_primary": bool(ref.get("is_primary")),
                    "outfit_id": ref.get("outfit_id"),
                    "matches_assigned_outfit": (
                        resolved_oid is not None
                        and ref.get("outfit_id") is not None
                        and int(ref["outfit_id"]) == resolved_oid
                    ),
                    "sort_order": int(ref.get("sort_order") or 0),
                }
            )

        resolved_characters.append(
            {
                "assignment_id": assign.get("id"),
                "character_id": cid,
                "name": char.get("name"),
                "consistency_mode": block["consistency_mode"],
                "consistency_override": override_mode or None,
                "outfit_id": resolved_oid,
                "outfit_name": block["outfit_name"],
                "outfit_description": block["outfit_description"],
                "appearance_override": appearance_override or None,
                "prompt_block": char_prompt,
                "reference_count": len(ordered_refs),
            }
        )
        prompt_sections.append(char_prompt)

    return {
        "scene_id": scene.get("id"),
        "scene_number": scene.get("scene_number"),
        "prompt_text": "\n".join(prompt_sections),
        "characters": resolved_characters,
        "reference_images": reference_images,
        "warnings": warnings,
        "note": (
            "Deterministic local compilation only. Actual reference-image usage depends on "
            "the selected video provider's capabilities (Stage 4)."
        ),
    }
