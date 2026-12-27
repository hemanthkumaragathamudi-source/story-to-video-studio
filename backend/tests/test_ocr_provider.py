import tempfile
import unittest
from pathlib import Path
from unittest import mock

from app.models import database
from app.providers.ocr_provider import (
    ManualFallbackProvider,
    RapidOCRProvider,
    sort_ocr_regions,
)


class TestOcrProvider(unittest.TestCase):
    def test_sort_ocr_regions_ltr_and_rtl_vertical(self) -> None:
        regions = [
            {"id": "left_top", "text": "L1", "bbox": [20, 10, 80, 25]},
            {"id": "right_top", "text": "R1", "bbox": [320, 10, 80, 25]},
            {"id": "right_bot", "text": "R2", "bbox": [320, 140, 80, 25]},
        ]
        ltr = sort_ocr_regions(regions, reading_order="ltr")
        self.assertEqual([r["id"] for r in ltr], ["left_top", "right_top", "right_bot"])

        rtl = sort_ocr_regions(regions, reading_order="rtl_vertical")
        self.assertEqual([r["id"] for r in rtl], ["right_top", "right_bot", "left_top"])

    def test_manual_fallback_returns_editable_empty_result(self) -> None:
        res = ManualFallbackProvider().extract_regions(b"img", reading_order="ltr")
        self.assertEqual(res["provider"], "manual")
        self.assertEqual(res["regions"], [])
        self.assertEqual(res["full_text"], "")

    def test_rapidocr_missing_raises_clear_runtime_error(self) -> None:
        real_import = __import__

        def fake_import(name, *args, **kwargs):
            if name == "rapidocr_onnxruntime":
                raise ImportError("not installed")
            return real_import(name, *args, **kwargs)

        with (
            mock.patch("builtins.__import__", side_effect=fake_import),
            self.assertRaises(RuntimeError),
        ):
            RapidOCRProvider().extract_regions(b"img")

    def test_document_page_manual_correction_persists(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "ocr.db"
            with mock.patch.object(database, "DB_PATH", db_path):
                database.init_db()
                database.upsert_project("p1", "OCR Project", "anime")
                page = database.add_document_page("p1", "ch1.pdf", 1, "scanned", "pages/p1.png", "")
                updated = database.update_document_page(
                    "p1",
                    page["id"],
                    extracted_text="Hero: Fixed dialogue!",
                    reading_order="rtl_vertical",
                    ocr_provider="manual",
                )
                self.assertEqual(updated["extracted_text"], "Hero: Fixed dialogue!")
                self.assertEqual(updated["reading_order"], "rtl_vertical")


if __name__ == "__main__":
    unittest.main()
