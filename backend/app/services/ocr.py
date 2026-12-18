"""OCR / text extraction adapter.

PDFs with an embedded text layer are read with PyMuPDF (no external binary needed).
Images and scanned PDFs use Tesseract through pytesseract when the Tesseract binary
is installed. When it is not installed the function reports that clearly instead of
failing silently - the patient can still paste/correct text manually.
"""
import base64
import io
import shutil
from pathlib import Path

from ..config import settings

MAX_VISION_PAGES = 8
GROQ_VISION_PROMPT = """Transcribe all readable text from this medical document image.
Return only the transcribed text, preserving line breaks, medicine names, strengths, dates, units and numbers exactly.
Do not summarize, diagnose, prescribe, explain or invent anything. If part of the image is unreadable, omit it."""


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


def groq_vision_available() -> bool:
    return bool(settings.groq_api_key)


def _jpeg_bytes(image) -> bytes:
    from PIL import Image

    if image.mode not in ("RGB", "L"):
        image = image.convert("RGB")
    image.thumbnail((1800, 1800))
    out = io.BytesIO()
    image.save(out, format="JPEG", quality=85, optimize=True)
    return out.getvalue()


def _image_jpeg(path: Path) -> bytes:
    from PIL import Image

    with Image.open(path) as img:
        return _jpeg_bytes(img)


def _pdf_page_jpegs(doc) -> tuple[list[bytes], int]:
    from PIL import Image

    images: list[bytes] = []
    total_pages = doc.page_count
    for index, page in enumerate(doc):
        if index >= MAX_VISION_PAGES:
            break
        pix = page.get_pixmap(dpi=160)
        with Image.open(io.BytesIO(pix.tobytes("png"))) as img:
            images.append(_jpeg_bytes(img))
    return images, total_pages


def _groq_vision_text(images: list[bytes]) -> tuple[str, str | None]:
    if not images:
        return "", "No image data to read."
    if not groq_vision_available():
        return "", "GROQ_API_KEY is not configured."
    try:
        from groq import Groq

        client = Groq(api_key=settings.groq_api_key, timeout=settings.groq_timeout_seconds)
        content: list[dict] = [{"type": "text", "text": GROQ_VISION_PROMPT}]
        for image_bytes in images[:3]:
            encoded = base64.b64encode(image_bytes).decode("ascii")
            content.append({
                "type": "image_url",
                "image_url": {"url": f"data:image/jpeg;base64,{encoded}"},
            })
        resp = client.chat.completions.create(
            model=settings.groq_vision_model,
            messages=[{"role": "user", "content": content}],
            temperature=0,
            max_completion_tokens=4096,
        )
        text = (resp.choices[0].message.content or "").strip()
        if not text:
            return "", "Groq vision returned no readable text."
        return text, None
    except Exception as exc:
        return "", f"Groq vision failed: {type(exc).__name__}"


def _groq_vision_pages(images: list[bytes]) -> tuple[str, list[str]]:
    parts: list[str] = []
    errors: list[str] = []
    for offset in range(0, len(images), 3):
        text, error = _groq_vision_text(images[offset:offset + 3])
        if text:
            parts.append(text)
        elif error:
            errors.append(error)
    return "\n\n".join(parts).strip(), errors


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
            # Scanned PDF: use Groq vision first, then local Tesseract OCR.
            if groq_vision_available():
                page_images, total_pages = _pdf_page_jpegs(doc)
                vision_text, _ = _groq_vision_pages(page_images)
                if vision_text:
                    result["text"] = vision_text
                    result["method"] = "pdf_groq_vision"
                    doc.close()
                    if total_pages > len(page_images):
                        result["warning"] = (
                            f"Read the first {len(page_images)} of {total_pages} pages with Groq vision."
                        )
                    return result
            if ocr_engine_available():
                ocr_parts = []
                for page in doc:
                    pix = page.get_pixmap(dpi=200)
                    from PIL import Image

                    img = Image.open(io.BytesIO(pix.tobytes("png")))
                    ocr_parts.append(_run_tesseract(img))
                ocr_text = "\n".join(ocr_parts).strip()
                if ocr_text:
                    result["text"] = ocr_text
                    result["method"] = "pdf_tesseract_ocr"
                    doc.close()
                    return result
            doc.close()
            result["warning"] = (
                "This PDF appears to be a scanned image without a readable text layer. "
                "You can enter or correct the details manually."
            )
            return result
        except Exception:  # corrupted PDF etc.
            result["warning"] = (
                "This PDF could not be read automatically. You can enter or correct the details manually."
            )
            return result

    # Image files
    if ext in {".jpg", ".jpeg", ".png"} or mime.startswith("image/"):
        result["pages"] = 1
        if groq_vision_available():
            try:
                jpeg = _image_jpeg(path)
                text, _ = _groq_vision_text([jpeg])
                if text:
                    result["text"] = text
                    result["method"] = "groq_vision"
                    return result
            except Exception:
                pass
        if ocr_engine_available():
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
                    result["warning"] = (
                        "No readable text was detected. Please review and enter the details manually."
                    )
                return result
            except Exception:
                result["warning"] = (
                    "This image could not be read automatically. You can enter or correct the details manually."
                )
                return result
        result["warning"] = (
            "This image could not be read automatically. You can enter or correct the details manually."
        )
        return result

    result["warning"] = "Unsupported file type for text extraction."
    return result


def ocr_status() -> dict:
    return {
        "groq_vision_available": groq_vision_available(),
        "tesseract_available": ocr_engine_available(),
        "pdf_text_supported": True,
        "note": "PDF text layers are read locally. Images and scanned PDFs use Groq vision when configured, "
                "with Tesseract OCR as a fallback.",
    }
