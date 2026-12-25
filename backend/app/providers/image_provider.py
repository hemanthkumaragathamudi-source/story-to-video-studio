import html
import textwrap
from abc import ABC, abstractmethod
from pathlib import Path


class ImageProvider(ABC):
    """Abstract base class for scene keyframe image providers."""

    @abstractmethod
    def generate_keyframe(
        self,
        prompt: str,
        output_path: str,
        character_descriptions: list[str] | None = None,
    ) -> str:
        """Generate a keyframe image for a scene and save it to output_path."""
        raise NotImplementedError


class MockImageProvider(ImageProvider):
    """Zero-cost local provider that writes a monochrome SVG placeholder card."""

    def generate_keyframe(
        self,
        prompt: str,
        output_path: str,
        character_descriptions: list[str] | None = None,
    ) -> str:
        target = Path(output_path)
        target.parent.mkdir(parents=True, exist_ok=True)

        clean_prompt = " ".join((prompt or "").split())
        prompt_lines = textwrap.wrap(clean_prompt, width=68)[:5]
        if not prompt_lines:
            prompt_lines = ["(No visual prompt provided)"]

        raw_chars = [c.strip() for c in (character_descriptions or []) if c.strip()]
        char_names: list[str] = []
        for entry in raw_chars:
            name = entry.split(":", 1)[0].strip() if ":" in entry else entry
            if name:
                char_names.append(name[:28])
        characters_text = (
            ", ".join(char_names[:6])
            if char_names
            else "None attached"
        )
        if len(char_names) > 6:
            characters_text = f"{characters_text} (+{len(char_names) - 6} more)"

        prompt_tspan_svg = "\n".join(
            f'    <tspan x="96" dy="{"0" if i == 0 else "36"}">{html.escape(line)}</tspan>'
            for i, line in enumerate(prompt_lines)
        )
        escaped_chars = html.escape(characters_text)
        escaped_label = html.escape(target.stem.replace("_", " ").upper())

        svg = f"""<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" width="1280" height="720" viewBox="0 0 1280 720" role="img" aria-label="{escaped_label} keyframe placeholder">
  <rect width="1280" height="720" fill="#0D0D0D"/>
  <rect x="36" y="36" width="1208" height="648" rx="10" fill="#141414" stroke="#2E2E2E" stroke-width="2"/>
  <line x1="96" y1="126" x2="1184" y2="126" stroke="#262626" stroke-width="1"/>
  <line x1="96" y1="572" x2="1184" y2="572" stroke="#262626" stroke-width="1"/>

  <g opacity="0.18" stroke="#FFFFFF" stroke-width="1">
    <line x1="426" y1="156" x2="426" y2="542"/>
    <line x1="854" y1="156" x2="854" y2="542"/>
    <line x1="96" y1="284" x2="1184" y2="284"/>
    <line x1="96" y1="414" x2="1184" y2="414"/>
  </g>

  <rect x="96" y="64" width="108" height="36" rx="4" fill="#FFFFFF"/>
  <text x="150" y="88" text-anchor="middle" fill="#0D0D0D" font-family="Consolas, monospace" font-size="16" font-weight="700" letter-spacing="2">ANIME</text>

  <text x="224" y="88" fill="#A6A6A6" font-family="Consolas, monospace" font-size="16" font-weight="700" letter-spacing="2">{escaped_label}</text>
  <text x="1184" y="88" text-anchor="end" fill="#6E6E6E" font-family="Consolas, monospace" font-size="14" letter-spacing="1">MOCK KEYFRAME · 1280×720</text>

  <text x="96" y="218" fill="#7A7A7A" font-family="Consolas, monospace" font-size="14" font-weight="700" letter-spacing="2">VISUAL PROMPT</text>
  <text x="96" y="264" fill="#F0F0F0" font-family="Segoe UI, Arial, sans-serif" font-size="26" font-weight="500">
{prompt_tspan_svg}
  </text>

  <text x="96" y="612" fill="#7A7A7A" font-family="Consolas, monospace" font-size="13" font-weight="700" letter-spacing="2">CHARACTERS</text>
  <text x="96" y="642" fill="#D4D4D4" font-family="Consolas, monospace" font-size="18">{escaped_chars}</text>
  <text x="1184" y="642" text-anchor="end" fill="#666666" font-family="Consolas, monospace" font-size="14">FREE / LOCAL PLACEHOLDER</text>
</svg>
"""
        target.write_text(svg, encoding="utf-8")
        return str(target)
