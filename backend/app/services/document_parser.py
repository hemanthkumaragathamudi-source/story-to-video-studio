import io
import re
import zipfile
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

MAX_DOCX_XML_BYTES = 50 * 1024 * 1024  # 50 MB zip-bomb guard
ZIP_MAGIC = b"PK\x03\x04"
PDF_MAGIC = b"%PDF-"

WORD_NS = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
SCRIPT_HEADER_RE = re.compile(r"^\s*(?:INT\.|EXT\.|INT/EXT\.|SCENE\s+\d+[:.\-]?)\s*(.*)$", re.IGNORECASE)
DIALOGUE_CUE_RE = re.compile(r"^\s*([^\W\d_][\w '\-]{0,28}):\s+.+", re.UNICODE)


def validate_pdf_bytes(data: bytes) -> tuple[bool, str]:
    if not data:
        return False, "Uploaded PDF file is empty (0 bytes)."
    if not data.startswith(PDF_MAGIC):
        return False, "Uploaded file is not a valid PDF (missing %PDF- header)."
    return True, ""


def validate_docx_bytes(data: bytes) -> tuple[bool, str]:
    if not data:
        return False, "Uploaded DOCX file is empty (0 bytes)."
    if not data.startswith(ZIP_MAGIC):
        return False, "Uploaded file is not a valid DOCX archive (invalid ZIP header)."
    try:
        with zipfile.ZipFile(io.BytesIO(data), "r") as zf:
            if "word/document.xml" not in zf.namelist():
                return False, "Uploaded DOCX archive is missing word/document.xml."
            info = zf.getinfo("word/document.xml")
            if info.file_size > MAX_DOCX_XML_BYTES:
                return (
                    False,
                    f"DOCX document.xml exceeds safety limit ({MAX_DOCX_XML_BYTES // (1024 * 1024)} MB).",
                )
    except zipfile.BadZipFile:
        return False, "Uploaded DOCX file is corrupted or unreadable."
    return True, ""


def read_text_with_fallback(path: str | Path) -> str:
    data = Path(path).read_bytes()
    for encoding in ("utf-8", "utf-8-sig", "cp1252"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise ValueError(f"Unable to decode '{Path(path).name}' as UTF-8, UTF-8-SIG, or CP1252.")


def extract_docx_text(path: str | Path) -> str:
    """Extract headings and paragraphs from a .docx using Python stdlib only."""
    data = Path(path).read_bytes()
    ok, reason = validate_docx_bytes(data)
    if not ok:
        raise ValueError(reason)

    with zipfile.ZipFile(io.BytesIO(data), "r") as zf:
        raw_xml = zf.read("word/document.xml")
        if len(raw_xml) > MAX_DOCX_XML_BYTES:
            raise ValueError("DOCX document.xml exceeds safety limit (50 MB).")

    try:
        root = ET.fromstring(raw_xml)
    except ET.ParseError as exc:
        raise ValueError(f"Corrupted DOCX XML structure: {exc}") from exc

    lines: list[str] = []
    for p in root.findall(".//w:body/w:p", WORD_NS):
        text_parts = [t.text or "" for t in p.findall(".//w:t", WORD_NS)]
        paragraph = "".join(text_parts).strip()
        if not paragraph:
            lines.append("")
            continue
        style_el = p.find("./w:pPr/w:pStyle", WORD_NS)
        style_val = style_el.attrib.get(f"{{{WORD_NS['w']}}}val", "") if style_el is not None else ""
        if style_val.lower().startswith("heading"):
            lines.append(f"# {paragraph}")
        else:
            lines.append(paragraph)

    return "\n".join(lines).strip()


def is_script_text(text: str) -> bool:
    """Return True if text looks like a screenplay or 'Speaker: line' script."""
    lines = [ln.strip() for ln in (text or "").splitlines() if ln.strip()]
    if not lines:
        return False
    header_hits = sum(1 for ln in lines if SCRIPT_HEADER_RE.match(ln))
    dialogue_hits = sum(1 for ln in lines if DIALOGUE_CUE_RE.match(ln))
    return header_hits >= 1 or dialogue_hits >= 2


def parse_script_into_scenes(text: str, style: str = "anime") -> list[dict[str, Any]]:
    """Split a script into scenes while preserving '\\n' inside narration for multi-speaker TTS."""
    normalized = (text or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    if not normalized:
        return []

    blocks: list[tuple[str | None, list[str]]] = []
    current_title: str | None = None
    current_lines: list[str] = []

    def flush() -> None:
        nonlocal current_title, current_lines
        body = [ln for ln in current_lines if ln.strip()]
        if body:
            blocks.append((current_title, body))
        current_title = None
        current_lines = []

    for raw in normalized.split("\n"):
        stripped = raw.strip()
        hdr = SCRIPT_HEADER_RE.match(stripped)
        if hdr:
            flush()
            current_title = stripped
            continue
        if stripped.startswith("#"):
            flush()
            current_title = stripped.lstrip("#").strip() or None
            continue
        if not stripped:
            # Blank line ends paragraph only if we don't have a multi-line script header block
            if current_lines and current_title is None:
                flush()
            continue
        current_lines.append(stripped)
    flush()

    clean_style = (style or "anime").strip() or "anime"
    scenes: list[dict[str, Any]] = []
    for idx, (title_hint, body_lines) in enumerate(blocks, start=1):
        narration = "\n".join(body_lines)
        words = len(narration.split())
        duration = max(3, min(45, int((words / 2.5) + 0.999) + max(0, len(body_lines) - 1) // 2))
        title = title_hint or " ".join(body_lines[0].split()[:6]).rstrip(".,;:!?") or f"Scene {idx}"
        lowered = narration.lower()
        if "close-up" in lowered or "close up" in lowered:
            angle = "close-up"
        elif "wide shot" in lowered or "establishing" in lowered or "ext." in (title_hint or "").lower():
            angle = "wide shot"
        else:
            angle = "medium shot"
        excerpt = " ".join(narration.split())[:220]
        scenes.append(
            {
                "scene_number": idx,
                "title": title,
                "narration": narration,
                "visual_prompt": f"{clean_style} style, {angle}, cinematic lighting, {excerpt}",
                "camera_angle": angle,
                "duration_seconds": duration,
            }
        )
    return scenes


def extract_document_text(path: str | Path) -> str:
    """Unified text loader for .txt, .md, and .docx files."""
    target = Path(path)
    ext = target.suffix.lower()
    if ext == ".docx":
        return extract_docx_text(target)
    if ext in {".txt", ".md"}:
        return read_text_with_fallback(target)
    raise ValueError(f"Unsupported document extension for text extraction: {ext}")
