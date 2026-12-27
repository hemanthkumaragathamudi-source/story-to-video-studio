import logging
from abc import ABC, abstractmethod
from typing import Any

from app.services.vision_analyzer import analyze_manhwa_panel

logger = logging.getLogger(__name__)


def check_local_ocr_available() -> dict[str, Any]:
    try:
        import rapidocr_onnxruntime  # type: ignore[import-not-found] # noqa: F401
        return {"local_ocr_available": True, "engine": "rapidocr"}
    except ImportError:
        return {"local_ocr_available": False, "engine": None}


def sort_ocr_regions(
    regions: list[dict[str, Any]],
    reading_order: str = "ltr",
) -> list[dict[str, Any]]:
    """Sort OCR bounding boxes in 'ltr' (webtoon/manhwa) or 'rtl_vertical' (manga) order."""
    order = (reading_order or "ltr").strip().lower()
    if not regions:
        return []

    if order == "rtl_vertical":
        # Right-to-left columns grouped roughly by X center, top-to-bottom within column.
        def rtl_key(r: dict[str, Any]) -> tuple[int, float]:
            x, y, w, _h = r.get("bbox") or [0, 0, 0, 0]
            cx = float(x) + float(w) / 2.0
            col_bucket = -int(cx // 80)
            return (col_bucket, float(y))

        sorted_list = sorted(regions, key=rtl_key)
    else:
        # Left-to-right horizontal bands grouped roughly by Y center, left-to-right within band.
        def ltr_key(r: dict[str, Any]) -> tuple[int, float]:
            x, y, _w, h = r.get("bbox") or [0, 0, 0, 0]
            cy = float(y) + float(h) / 2.0
            row_bucket = int(cy // 40)
            return (row_bucket, float(x))

        sorted_list = sorted(regions, key=ltr_key)

    output: list[dict[str, Any]] = []
    for idx, region in enumerate(sorted_list, start=1):
        entry = dict(region)
        entry["order"] = idx
        if not entry.get("id"):
            entry["id"] = f"r{idx}"
        output.append(entry)
    return output


class OCRProvider(ABC):
    """Abstract base class for comic/manhwa/document OCR providers."""

    @abstractmethod
    def extract_regions(
        self,
        image_bytes: bytes,
        reading_order: str = "ltr",
    ) -> dict[str, Any]:
        raise NotImplementedError


class RapidOCRProvider(OCRProvider):
    """Optional lazy-imported local CPU OCR provider backed by rapidocr-onnxruntime."""

    def extract_regions(
        self,
        image_bytes: bytes,
        reading_order: str = "ltr",
    ) -> dict[str, Any]:
        try:
            from rapidocr_onnxruntime import RapidOCR  # type: ignore[import-not-found]
        except ImportError as exc:
            raise RuntimeError(
                "Optional package 'rapidocr-onnxruntime' is not installed."
            ) from exc

        engine = RapidOCR()
        result, _elapsed = engine(image_bytes)
        regions: list[dict[str, Any]] = []
        for idx, item in enumerate(result or [], start=1):
            pts, text, conf = item
            xs = [float(p[0]) for p in pts]
            ys = [float(p[1]) for p in pts]
            x0, x1 = min(xs), max(xs)
            y0, y1 = min(ys), max(ys)
            cleaned = str(text or "").strip()
            if not cleaned:
                continue
            regions.append(
                {
                    "id": f"r{idx}",
                    "text": cleaned,
                    "bbox": [round(x0, 1), round(y0, 1), round(x1 - x0, 1), round(y1 - y0, 1)],
                    "confidence": round(float(conf), 3),
                }
            )

        ordered = sort_ocr_regions(regions, reading_order=reading_order)
        full_text = "\n".join(r["text"] for r in ordered)
        return {
            "provider": "rapidocr",
            "reading_order": reading_order,
            "regions": ordered,
            "full_text": full_text,
            "message": f"Extracted {len(ordered)} text region(s) locally via RapidOCR.",
        }


class GeminiVisionOCRProvider(OCRProvider):
    """Optional BYOK OCR provider wrapping existing vision_analyzer.py."""

    def __init__(self, gemini_key: str, mime_type: str = "image/png", known_characters: list[str] | None = None) -> None:
        self._gemini_key = gemini_key
        self._mime_type = mime_type
        self._known_characters = known_characters

    def extract_regions(
        self,
        image_bytes: bytes,
        reading_order: str = "ltr",
    ) -> dict[str, Any]:
        analysis = analyze_manhwa_panel(
            image_bytes=image_bytes,
            mime_type=self._mime_type,
            gemini_key=self._gemini_key,
            known_characters=self._known_characters,
        )
        regions: list[dict[str, Any]] = []
        for idx, entry in enumerate(analysis.get("dialogue") or [], start=1):
            speaker = str(entry.get("speaker") or "Speaker").strip()
            line = str(entry.get("line") or "").strip()
            if line:
                regions.append(
                    {
                        "id": f"r{idx}",
                        "text": f"{speaker}: {line}",
                        "bbox": [0, idx * 40, 200, 32],
                        "confidence": 1.0,
                        "order": idx,
                    }
                )
        full_text = "\n".join(r["text"] for r in regions) or str(analysis.get("narration") or "")
        return {
            "provider": "gemini_vision",
            "reading_order": reading_order,
            "regions": regions,
            "full_text": full_text,
            "message": f"Extracted {len(regions)} dialogue line(s) via Gemini Vision.",
        }


class ManualFallbackProvider(OCRProvider):
    """Graceful offline fallback when neither RapidOCR nor Gemini key is available."""

    def extract_regions(
        self,
        image_bytes: bytes,
        reading_order: str = "ltr",
    ) -> dict[str, Any]:
        return {
            "provider": "manual",
            "reading_order": reading_order,
            "regions": [],
            "full_text": "",
            "message": (
                "No local OCR engine (rapidocr-onnxruntime) or Gemini API key is configured. "
                "Enter or correct the panel dialogue manually and click Save."
            ),
        }
