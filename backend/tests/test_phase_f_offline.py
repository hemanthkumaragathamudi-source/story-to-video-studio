"""Phase F (F1+F2) verification: pypdfium2+Pillow scanned PDF rasterization and RapidOCR offline OCR."""

from __future__ import annotations

import asyncio
import io
import tempfile
import unittest
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from app import main
from app.providers.ocr_provider import RapidOCRProvider, check_local_ocr_available
from app.providers.registry import list_all_providers
from app.services.pdf_processor import check_pdf_capabilities, process_pdf_file


def _make_text_png_bytes(text: str = "HELLO WORLD") -> bytes:
    img = Image.new("RGB", (600, 180), color=(255, 255, 255))
    draw = ImageDraw.Draw(img)
    font = None
    for candidate in (
        r"C:\Windows\Fonts\arial.ttf",
        r"C:\Windows\Fonts\consola.ttf",
        r"C:\Windows\Fonts\segoeui.ttf",
    ):
        if Path(candidate).is_file():
            try:
                font = ImageFont.truetype(candidate, 52)
                break
            except OSError:
                continue
    if font is None:
        font = ImageFont.load_default(size=44)
    draw.text((40, 56), text, fill=(0, 0, 0), font=font)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


class TestPhaseFOffline(unittest.TestCase):
    def test_pdf_processor_rasterizes_scanned_pdf_page_to_png(self) -> None:
        caps = check_pdf_capabilities()
        self.assertTrue(caps["pdf_text_available"])
        self.assertTrue(caps["pdf_render_available"])

        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            pdf_path = tmp_dir / "scanned.pdf"
            pages_dir = tmp_dir / "pages"

            # Image-only PDF (zero embedded text -> triggers scanned branch)
            page_img = Image.new("RGB", (400, 200), color=(255, 255, 255))
            draw = ImageDraw.Draw(page_img)
            draw.rectangle((40, 40, 360, 160), outline=(0, 0, 0), width=4)
            page_img.save(str(pdf_path), format="PDF")

            res = process_pdf_file(pdf_path, pages_dir, render_dpi=100)
            self.assertTrue(res["processed"])
            self.assertEqual(res["status"], "processed")
            self.assertEqual(len(res["pages"]), 1)
            page = res["pages"][0]
            self.assertEqual(page["page_type"], "scanned")
            rendered_png = page["image_path"]
            self.assertIsNotNone(rendered_png)
            png_path = Path(rendered_png)
            self.assertTrue(png_path.is_file())
            self.assertTrue(png_path.read_bytes().startswith(b"\x89PNG\r\n\x1a\n"))

    def test_rapidocr_available_and_extracts_text_offline(self) -> None:
        avail = check_local_ocr_available()
        self.assertIs(avail["local_ocr_available"], True)
        self.assertEqual(avail["engine"], "rapidocr")

        png_bytes = _make_text_png_bytes("HELLO STUDIO")
        result = RapidOCRProvider().extract_regions(png_bytes, reading_order="ltr")
        self.assertEqual(result["provider"], "rapidocr")
        self.assertGreaterEqual(len(result["regions"]), 1)
        upper = result["full_text"].upper()
        self.assertTrue("HELLO" in upper or "STUDIO" in upper, f"Unexpected OCR output: {result['full_text']!r}")

    def test_system_providers_endpoint_reports_rapidocr_true(self) -> None:
        providers = list_all_providers()
        rapid = next(p for p in providers if p["id"] == "rapidocr")
        self.assertIs(rapid["available"], True)

        api_resp = asyncio.run(main.get_all_system_providers())
        api_rapid = next(p for p in api_resp["providers"] if p["id"] == "rapidocr")
        self.assertIs(api_rapid["available"], True)


if __name__ == "__main__":
    unittest.main()
