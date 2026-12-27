import logging
from pathlib import Path
from typing import Any, Callable

from app.services.document_parser import validate_pdf_bytes

logger = logging.getLogger(__name__)

SCANNED_CHAR_THRESHOLD = 20
DEFAULT_RENDER_DPI = 150


def check_pdf_capabilities() -> dict[str, bool]:
    pdf_text = False
    pdf_render = False
    try:
        import pypdf  # type: ignore[import-not-found] # noqa: F401
        pdf_text = True
    except ImportError:
        pass
    try:
        import pypdfium2  # type: ignore[import-not-found] # noqa: F401
        pdf_render = True
    except ImportError:
        pass
    return {
        "pdf_text_available": pdf_text,
        "pdf_render_available": pdf_render,
    }


def process_pdf_file(
    pdf_path: str | Path,
    pages_output_dir: str | Path,
    *,
    render_dpi: int = DEFAULT_RENDER_DPI,
    progress_cb: Callable[[int, int, str], None] | None = None,
    is_cancelled_cb: Callable[[], bool] | None = None,
) -> dict[str, Any]:
    """Extract per-page text with lazy pypdf and optionally render scanned pages via lazy pypdfium2."""
    source = Path(pdf_path)
    out_dir = Path(pages_output_dir)

    if not source.is_file():
        return {
            "status": "missing_file",
            "processed": False,
            "pages": [],
            "message": f"PDF file not found: {source.name}",
        }

    raw_bytes = source.read_bytes()
    ok, reason = validate_pdf_bytes(raw_bytes)
    if not ok:
        return {
            "status": "pdf_corrupt",
            "processed": False,
            "pages": [],
            "message": reason,
        }

    try:
        from pypdf import PdfReader  # type: ignore[import-not-found]
        from pypdf.errors import PdfReadError  # type: ignore[import-not-found]
    except ImportError:
        return {
            "status": "pdf_parser_unavailable",
            "processed": False,
            "pages": [],
            "message": "pypdf is not installed. Install pypdf to extract text from PDF documents.",
        }

    try:
        reader = PdfReader(str(source))
        if reader.is_encrypted:
            try:
                decrypted = reader.decrypt("")
            except Exception:
                decrypted = 0
            if not decrypted:
                return {
                    "status": "pdf_encrypted",
                    "processed": False,
                    "pages": [],
                    "message": "PDF is password-protected / encrypted and cannot be read.",
                }
        total_pages = len(reader.pages)
    except (PdfReadError, Exception) as exc:
        return {
            "status": "pdf_corrupt",
            "processed": False,
            "pages": [],
            "message": f"PDF appears corrupted or unreadable: {exc}",
        }

    # Optional lazy renderer (pypdfium2) — never required for startup or text PDFs.
    pdfium_doc = None
    renderer_available = False
    try:
        import pypdfium2 as pdfium  # type: ignore[import-not-found]
        pdfium_doc = pdfium.PdfDocument(str(source))
        renderer_available = True
    except ImportError:
        renderer_available = False
    except Exception as exc:
        logger.warning("pypdfium2 failed to open %s: %s", source.name, exc)

    dpi = max(72, min(150, int(render_dpi)))
    scale = dpi / 72.0
    out_dir.mkdir(parents=True, exist_ok=True)
    results: list[dict[str, Any]] = []
    scanned_count = 0
    rendered_count = 0

    try:
        for idx in range(total_pages):
            if is_cancelled_cb is not None and is_cancelled_cb():
                return {
                    "status": "cancelled",
                    "processed": False,
                    "pages": results,
                    "message": f"Cancelled after {idx}/{total_pages} page(s).",
                }

            page_num = idx + 1
            if progress_cb is not None:
                progress_cb(idx, max(1, total_pages), f"Processing PDF page {page_num}/{total_pages}")

            try:
                extracted = (reader.pages[idx].extract_text() or "").strip()
            except Exception as exc:
                logger.warning("Failed extracting text from %s page %d: %s", source.name, page_num, exc)
                extracted = ""

            non_ws = len("".join(extracted.split()))
            is_scanned = non_ws < SCANNED_CHAR_THRESHOLD
            page_type = "scanned" if is_scanned else "text"
            image_path_str: str | None = None

            if is_scanned:
                scanned_count += 1
                if pdfium_doc is not None and idx < len(pdfium_doc):
                    try:
                        page_obj = pdfium_doc[idx]
                        bitmap = page_obj.render(scale=scale)
                        pil_image = bitmap.to_pil()
                        img_file = out_dir / f"page_{page_num:03d}.png"
                        pil_image.save(str(img_file), format="PNG")
                        pil_image.close()
                        image_path_str = str(img_file)
                        rendered_count += 1
                    except Exception as exc:
                        logger.warning("Failed rendering PDF page %d to PNG: %s", page_num, exc)

            results.append(
                {
                    "page_number": page_num,
                    "page_type": page_type,
                    "extracted_text": extracted,
                    "image_path": image_path_str,
                }
            )

        if progress_cb is not None:
            progress_cb(max(1, total_pages), max(1, total_pages), f"Processed {total_pages} page(s)")
    finally:
        if pdfium_doc is not None:
            try:
                pdfium_doc.close()
            except Exception:
                pass

    status = "processed"
    msg = f"Processed {total_pages} page(s) ({scanned_count} scanned/visual, {rendered_count} rendered to PNG)."
    if scanned_count > 0 and not renderer_available:
        status = "processed_partial"
        msg = (
            f"Extracted text from {total_pages} page(s); {scanned_count} page(s) look scanned/visual, "
            "but optional pypdfium2 renderer is not installed."
        )

    return {
        "status": status,
        "processed": True,
        "total_pages": total_pages,
        "scanned_pages": scanned_count,
        "rendered_pages": rendered_count,
        "renderer_available": renderer_available,
        "pages": results,
        "message": msg,
    }
