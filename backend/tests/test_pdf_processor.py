import tempfile
import unittest
from pathlib import Path
from unittest import mock

from app.services import pdf_processor


def _write_minimal_text_pdf(path: Path, text: str) -> None:
    """Write a minimal valid single-page PDF with embedded Helvetica text."""
    stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode("latin-1")
    objs = [
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
        b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >> endobj\n",
        f"4 0 obj << /Length {len(stream)} >> stream\n".encode("ascii") + stream + b"\nendstream endobj\n",
        b"5 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objs:
        offsets.append(len(out))
        out.extend(obj)
    xref_pos = len(out)
    out.extend(f"xref\n0 {len(offsets)}\n".encode("ascii"))
    out.extend(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        out.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    out.extend(
        f"trailer << /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("ascii")
    )
    path.write_bytes(bytes(out))


class TestPdfProcessor(unittest.TestCase):
    def test_corrupt_and_missing_pdf_handled_cleanly(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            missing = pdf_processor.process_pdf_file(tmp_dir / "nope.pdf", tmp_dir / "pages")
            self.assertFalse(missing["processed"])
            self.assertEqual(missing["status"], "missing_file")

            fake = tmp_dir / "fake.pdf"
            fake.write_bytes(b"definitely not a pdf")
            res = pdf_processor.process_pdf_file(fake, tmp_dir / "pages")
            self.assertFalse(res["processed"])
            self.assertEqual(res["status"], "pdf_corrupt")

    def test_extract_real_text_pdf_with_pypdf(self) -> None:
        caps = pdf_processor.check_pdf_capabilities()
        if not caps["pdf_text_available"]:
            self.skipTest("pypdf not installed")
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            pdf_file = tmp_dir / "sample.pdf"
            _write_minimal_text_pdf(pdf_file, "Hello Story to Video Studio from a real PDF page!")
            steps: list[str] = []
            res = pdf_processor.process_pdf_file(
                pdf_file,
                tmp_dir / "pages",
                progress_cb=lambda _c, _t, s: steps.append(s),
            )
            self.assertTrue(res["processed"], res)
            self.assertEqual(res["total_pages"], 1)
            self.assertEqual(res["scanned_pages"], 0)
            self.assertIn("Hello Story to Video Studio", res["pages"][0]["extracted_text"])
            self.assertTrue(steps)

    def test_scanned_page_detected_when_text_sparse(self) -> None:
        caps = pdf_processor.check_pdf_capabilities()
        if not caps["pdf_text_available"]:
            self.skipTest("pypdf not installed")
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            pdf_file = tmp_dir / "blank.pdf"
            _write_minimal_text_pdf(pdf_file, "hi")
            res = pdf_processor.process_pdf_file(pdf_file, tmp_dir / "pages")
            self.assertTrue(res["processed"], res)
            self.assertEqual(res["scanned_pages"], 1)
            self.assertEqual(res["pages"][0]["page_type"], "scanned")

    def test_missing_pypdf_returns_graceful_status(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            pdf_file = tmp_dir / "sample.pdf"
            pdf_file.write_bytes(b"%PDF-1.4\n%%EOF\n")
            real_import = __import__

            def fake_import(name, *args, **kwargs):
                if name == "pypdf" or name.startswith("pypdf."):
                    raise ImportError("no pypdf")
                return real_import(name, *args, **kwargs)

            with mock.patch("builtins.__import__", side_effect=fake_import):
                res = pdf_processor.process_pdf_file(pdf_file, tmp_dir / "pages")
            self.assertFalse(res["processed"])
            self.assertEqual(res["status"], "pdf_parser_unavailable")


if __name__ == "__main__":
    unittest.main()
