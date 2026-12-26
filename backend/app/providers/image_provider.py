import html
import logging
import os
import shutil
import subprocess
import tempfile
import textwrap
from abc import ABC, abstractmethod
from pathlib import Path

logger = logging.getLogger(__name__)


def _escape_drawtext(value: str) -> str:
    return (
        value.replace("\\", "\\\\")
        .replace(":", "\\:")
        .replace("'", "\\'")
        .replace("%", "\\%")
        .replace("[", "\\[")
        .replace("]", "\\]")
    )


def _find_system_font() -> str | None:
    for candidate in (
        Path("C:/Windows/Fonts/segoeui.ttf"),
        Path("C:/Windows/Fonts/arial.ttf"),
        Path("C:/Windows/Fonts/consola.ttf"),
    ):
        if candidate.is_file():
            return candidate.as_posix().replace(":", "\\:")
    return None


class ImageProvider(ABC):
    """Abstract base class for scene keyframe image providers."""

    source_type: str = "unknown"
    provider_id: str = "unknown"
    is_ai_generated: bool = False

    @abstractmethod
    def generate_keyframe(
        self,
        prompt: str,
        output_path: str,
        character_descriptions: list[str] | None = None,
    ) -> str:
        """Generate a keyframe image for a scene and save it to output_path."""
        raise NotImplementedError

    def generate_with_metadata(
        self,
        prompt: str,
        output_path: str,
        character_descriptions: list[str] | None = None,
        style_label: str = "ANIME",
    ) -> dict[str, object]:
        path = self.generate_keyframe(
            prompt=prompt,
            output_path=output_path,
            character_descriptions=character_descriptions,
            style_label=style_label,  # type: ignore[call-arg]
        )
        return {
            "path": path,
            "source_type": self.source_type,
            "provider": self.provider_id,
            "is_ai_generated": self.is_ai_generated,
            "label": "MOCK PLACEHOLDER" if self.source_type == "mock_placeholder" else self.source_type.upper(),
        }


class MockImageProvider(ImageProvider):
    """Zero-cost local provider generating a 1280x720 PNG card via FFmpeg lavfi.

    Falls back to a monochrome SVG placeholder only if FFmpeg is unavailable
    or PNG generation fails. Always explicitly tagged as mock_placeholder.
    """

    source_type: str = "mock_placeholder"
    provider_id: str = "mock"
    is_ai_generated: bool = False

    def _generate_png_with_ffmpeg(
        self,
        target: Path,
        label: str,
        prompt_lines: list[str],
        characters_text: str,
        style_label: str,
    ) -> bool:
        ffmpeg_bin = shutil.which("ffmpeg")
        if ffmpeg_bin is None:
            return False

        target.parent.mkdir(parents=True, exist_ok=True)
        font_path = _find_system_font()
        font_opt = f"fontfile='{font_path}':" if font_path else ""

        filters = [
            "drawbox=x=36:y=36:w=1208:h=648:color=#141414:t=fill",
            "drawbox=x=36:y=36:w=1208:h=648:color=#2E2E2E:t=2",
            "drawbox=x=96:y=126:w=1088:h=2:color=#262626:t=fill",
            "drawbox=x=96:y=572:w=1088:h=2:color=#262626:t=fill",
            "drawbox=x=96:y=64:w=120:h=36:color=#FFFFFF:t=fill",
        ]

        if font_path:
            filters.append(
                f"drawtext={font_opt}text='{_escape_drawtext(style_label.upper()[:10])}':"
                "fontcolor=#0D0D0D:fontsize=18:x=114:y=73"
            )
            filters.append(
                f"drawtext={font_opt}text='{_escape_drawtext(label)}':"
                "fontcolor=#A6A6A6:fontsize=18:x=236:y=73"
            )
            filters.append(
                f"drawtext={font_opt}text='MOCK KEYFRAME  1280x720':"
                "fontcolor=#6E6E6E:fontsize=15:x=960:y=75"
            )
            filters.append(
                f"drawtext={font_opt}text='VISUAL PROMPT':"
                "fontcolor=#7A7A7A:fontsize=15:x=96:y=200"
            )
            for idx, line in enumerate(prompt_lines[:5]):
                y_pos = 240 + idx * 42
                filters.append(
                    f"drawtext={font_opt}text='{_escape_drawtext(line)}':"
                    f"fontcolor=#F0F0F0:fontsize=26:x=96:y={y_pos}"
                )
            filters.append(
                f"drawtext={font_opt}text='CHARACTERS\\: {_escape_drawtext(characters_text)}':"
                "fontcolor=#D4D4D4:fontsize=18:x=96:y=612"
            )

        with tempfile.TemporaryDirectory(
            prefix=".mock_kf_",
            dir=str(target.parent),
        ) as tmp_dir:
            tmp_png = Path(tmp_dir) / "keyframe.png"
            cmd = [
                ffmpeg_bin,
                "-y",
                "-f",
                "lavfi",
                "-i",
                "color=c=#0D0D0D:s=1280x720:d=1",
                "-vf",
                ",".join(filters),
                "-frames:v",
                "1",
                str(tmp_png),
            ]
            try:
                res = subprocess.run(
                    cmd,
                    capture_output=True,
                    text=True,
                    check=False,
                    timeout=30,
                )
            except (subprocess.TimeoutExpired, OSError) as exc:
                logger.warning("FFmpeg mock PNG generation failed: %s", exc)
                return False

            if res.returncode == 0 and tmp_png.is_file() and tmp_png.stat().st_size > 0:
                os.replace(tmp_png, target)
                return True

            # Retry with plain dark bordered card if drawtext failed on this build/font.
            if font_path:
                plain_cmd = [
                    ffmpeg_bin,
                    "-y",
                    "-f",
                    "lavfi",
                    "-i",
                    "color=c=#0D0D0D:s=1280x720:d=1",
                    "-vf",
                    ",".join(filters[:5]),
                    "-frames:v",
                    "1",
                    str(tmp_png),
                ]
                try:
                    plain_res = subprocess.run(
                        plain_cmd,
                        capture_output=True,
                        text=True,
                        check=False,
                        timeout=30,
                    )
                except (subprocess.TimeoutExpired, OSError):
                    return False
                if (
                    plain_res.returncode == 0
                    and tmp_png.is_file()
                    and tmp_png.stat().st_size > 0
                ):
                    os.replace(tmp_png, target)
                    return True

            return False

    def generate_keyframe(
        self,
        prompt: str,
        output_path: str,
        character_descriptions: list[str] | None = None,
        style_label: str = "ANIME",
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

        label = target.stem.replace("_", " ").upper()

        if target.suffix.lower() == ".png":
            if self._generate_png_with_ffmpeg(
                target=target,
                label=label,
                prompt_lines=prompt_lines,
                characters_text=characters_text,
                style_label=style_label or "ANIME",
            ):
                return str(target)
            # Fall back to SVG next to target if FFmpeg is missing or fails.
            target = target.with_suffix(".svg")

        prompt_tspan_svg = "\n".join(
            f'    <tspan x="96" dy="{"0" if i == 0 else "36"}">{html.escape(line)}</tspan>'
            for i, line in enumerate(prompt_lines)
        )
        escaped_chars = html.escape(characters_text)
        escaped_label = html.escape(label)
        escaped_style = html.escape((style_label or "ANIME").upper()[:12])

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
  <text x="150" y="88" text-anchor="middle" fill="#0D0D0D" font-family="Consolas, monospace" font-size="16" font-weight="700" letter-spacing="2">{escaped_style}</text>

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


IMAGE_PROVIDER_REGISTRY: dict[str, type[ImageProvider]] = {
    "mock": MockImageProvider,
}


def get_image_provider(provider_name: str = "mock") -> ImageProvider:
    key = (provider_name or "mock").strip().lower()
    cls = IMAGE_PROVIDER_REGISTRY.get(key)
    if cls is None:
        raise ValueError(f"Unknown image provider: {provider_name}")
    return cls()
