import io
import tempfile
import unittest
import zipfile
from pathlib import Path

from app.services.document_parser import (
    extract_docx_text,
    is_script_text,
    parse_script_into_scenes,
    read_text_with_fallback,
    validate_docx_bytes,
    validate_pdf_bytes,
)


def _make_docx_bytes(xml_content: str) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("word/document.xml", xml_content.encode("utf-8"))
    return buf.getvalue()


class TestDocumentParser(unittest.TestCase):
    def test_validate_pdf_and_docx_magic(self) -> None:
        self.assertTrue(validate_pdf_bytes(b"%PDF-1.7\n")[0])
        self.assertFalse(validate_pdf_bytes(b"")[0])
        self.assertFalse(validate_pdf_bytes(b"not a pdf")[0])

        self.assertFalse(validate_docx_bytes(b"")[0])
        self.assertFalse(validate_docx_bytes(b"not a zip")[0])
        bad_zip = io.BytesIO()
        with zipfile.ZipFile(bad_zip, "w") as zf:
            zf.writestr("other.xml", b"<x/>")
        self.assertFalse(validate_docx_bytes(bad_zip.getvalue())[0])

    def test_extract_docx_headings_and_paragraphs(self) -> None:
        xml = """<?xml version="1.0" encoding="UTF-8"?>
        <w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
          <w:body>
            <w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr><w:r><w:t>Chapter One</w:t></w:r></w:p>
            <w:p><w:r><w:t>Hero: We must leave now.</w:t></w:r></w:p>
            <w:p><w:r><w:t>Mira: Right behind you.</w:t></w:r></w:p>
          </w:body>
        </w:document>"""
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "story.docx"
            p.write_bytes(_make_docx_bytes(xml))
            text = extract_docx_text(p)
        self.assertIn("# Chapter One", text)
        self.assertIn("Hero: We must leave now.", text)
        self.assertIn("Mira: Right behind you.", text)

    def test_read_text_with_cp1252_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "win.txt"
            p.write_bytes("Café — morning".encode("cp1252"))
            self.assertEqual(read_text_with_fallback(p), "Café — morning")

    def test_script_detection_preserves_dialogue_newlines(self) -> None:
        script = (
            "INT. ROOFTOP - NIGHT\n"
            "Hero: Watch out!\n"
            "Villain: Too late.\n"
            "EXT. ALLEY - DAWN\n"
            "Mira: Did we make it?\n"
        )
        self.assertTrue(is_script_text(script))
        scenes = parse_script_into_scenes(script, style="manhwa")
        self.assertEqual(len(scenes), 2)
        self.assertEqual(scenes[0]["title"], "INT. ROOFTOP - NIGHT")
        self.assertIn("\n", scenes[0]["narration"])
        self.assertIn("Hero: Watch out!", scenes[0]["narration"])
        self.assertIn("Villain: Too late.", scenes[0]["narration"])
        self.assertEqual(scenes[1]["camera_angle"], "wide shot")


if __name__ == "__main__":
    unittest.main()
