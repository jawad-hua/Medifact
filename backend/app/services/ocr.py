"""OCR / text extraction adapter.

PDFs with an embedded text layer are read with PyMuPDF (no external binary needed).
Images and scanned PDFs use Tesseract through pytesseract when the Tesseract binary
is installed. When it is not installed the function reports that clearly instead of
failing silently - the patient can still paste/correct text manually.
"""
import io
import shutil
from pathlib import Path

from ..config import settings


def tesseract_command() -> str | None:
    if settings.tesseract_cmd and Path(settings.tesseract_cmd).exists():
        return settings.tesseract_cmd
    return shutil.which("tesseract")


def ocr_engine_available() -> bool:
    return tesseract_command() is not None


def _run_tesseract(image) -> str:
    import pytesseract

    cmd = tesseract_command()
    if not cmd:
        return ""
    pytesseract.pytesseract.tesseract_cmd = cmd
    try:
        return pytesseract.image_to_string(image, lang=settings.ocr_lang) or ""
    except Exception:
        # Configured language pack may be missing; retry with English.
        try:
            return pytesseract.image_to_string(image, lang="eng") or ""
        except Exception:
            return ""


def extract_text_from_file(path: Path | str, mime: str) -> dict:
    path = Path(path)
    result = {"text": "", "method": "none", "pages": None, "warning": None}
    ext = path.suffix.lower()
    if ext == ".pdf" or mime == "application/pdf":
        try:
            import fitz  # PyMuPDF

            doc = fitz.open(path)
            result["pages"] = doc.page_count
            parts = []
            for page in doc:
                parts.append(page.get_text("text") or "")
            text = "\n".join(parts).strip()
            if len(text) >= 20:
                result["text"] = text
                result["method"] = "pdf_text_layer"
                doc.close()
                return result
            # Scanned PDF: try OCR on rendered pages when Tesseract exists.
            if ocr_engine_available():
                ocr_parts = []
                for page in doc:
                    pix = page.get_pixmap(dpi=200)
                    from PIL import Image

                    img = Image.open(io.BytesIO(pix.tobytes("png")))
                    ocr_parts.append(_run_tesseract(img))
                doc.close()
                ocr_text = "\n".join(ocr_parts).strip()
                if ocr_text:
                    result["text"] = ocr_text
                    result["method"] = "pdf_tesseract_ocr"
                    return result
            doc.close()
            result["warning"] = (
                "This PDF appears to be a scanned image without a text layer and no OCR engine (Tesseract) "
                "is available. You can type or correct the extracted information manually."
            )
            return result
        except Exception as exc:  # corrupted PDF etc.
            result["warning"] = f"Could not read PDF text: {type(exc).__name__}."
            return result

    # Image files
    if ext in {".jpg", ".jpeg", ".png"} or mime.startswith("image/"):
        result["pages"] = 1
        if not ocr_engine_available():
            result["warning"] = (
                "OCR engine (Tesseract) is not installed on this server. The original image is stored safely; "
                "enter or correct the details manually."
            )
            return result
        try:
            from PIL import Image

            with Image.open(path) as img:
                if img.mode not in ("RGB", "L"):
                    img = img.convert("RGB")
                text = _run_tesseract(img).strip()
            if text:
                result["text"] = text
                result["method"] = "tesseract_ocr"
            else:
                result["warning"] = "OCR ran but no readable text was detected. Please review and enter details manually."
            return result
        except Exception as exc:
            result["warning"] = f"OCR failed: {type(exc).__name__}."
            return result

    result["warning"] = "Unsupported file type for text extraction."
    return result


def ocr_status() -> dict:
    return {
        "tesseract_available": ocr_engine_available(),
        "pdf_text_supported": True,
        "note": "Scanned images and scanned PDFs need the free Tesseract OCR binary on the server. "
                "PDFs with text layers work without it.",
    }
