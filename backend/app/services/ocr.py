"""OCR / text extraction adapter with preprocessing, dual verification and vision fallback.

Pipeline:
  * PDFs with an embedded text layer are read locally with PyMuPDF (no external binary).
  * Images and scanned PDFs run OpenCV preprocessing (grayscale, resize, denoise,
    deskew, adaptive threshold) and Tesseract OCR on both the original and processed
    images (dual OCR verification). The higher-confidence transcription is selected.
  * When OCR confidence is below 55% (configurable) or the extracted text is
    insufficient, the configured vision model is used as a fallback (Groq -> Gemini).
  * When no OCR binary and no AI provider is configured, the upload is still stored
    safely and reported clearly so the patient can enter details manually.
"""
from __future__ import annotations

import io
import shutil
from difflib import SequenceMatcher
from pathlib import Path
from typing import Optional

from ..config import settings
from . import ai_providers

MAX_VISION_PAGES = 8
VISION_PROMPT = """Transcribe all readable text from this medical document image.
Return only the transcribed text, preserving line breaks, medicine names, strengths, dates, units and numbers exactly.
Do not summarize, diagnose, prescribe, explain or invent anything. If part of the image is unreadable, omit it."""


def tesseract_command() -> str | None:
    if settings.tesseract_cmd and Path(settings.tesseract_cmd).exists():
        return settings.tesseract_cmd
    return shutil.which("tesseract")


def ocr_engine_available() -> bool:
    return tesseract_command() is not None


def opencv_available() -> bool:
    try:
        import cv2  # noqa: F401
        import numpy  # noqa: F401

        return True
    except Exception:
        return False


def preprocessing_available() -> bool:
    """Image preprocessing is always available: OpenCV when installed, Pillow fallback otherwise."""
    try:
        from PIL import Image  # noqa: F401

        return True
    except Exception:
        return opencv_available()


def preprocessing_engine() -> str:
    return "opencv" if opencv_available() else "pillow_fallback"


def groq_vision_available() -> bool:
    # Backwards compatible name: vision is available through the provider chain.
    return ai_providers.ai_available()


def _run_tesseract(image) -> str:
    import pytesseract

    cmd = tesseract_command()
    if not cmd:
        return ""
    pytesseract.pytesseract.tesseract_cmd = cmd
    try:
        return pytesseract.image_to_string(image, lang=settings.ocr_lang) or ""
    except Exception:
        try:
            return pytesseract.image_to_string(image, lang="eng") or ""
        except Exception:
            return ""


def _ocr_with_confidence(image) -> tuple[str, Optional[float]]:
    """Run Tesseract and return (text, confidence 0..1). Reconstructs lines from word data."""
    import pytesseract
    from pytesseract import Output

    cmd = tesseract_command()
    if not cmd:
        return "", None
    pytesseract.pytesseract.tesseract_cmd = cmd
    lang = settings.ocr_lang or "eng"
    try:
        data = pytesseract.image_to_data(image, lang=lang, output_type=Output.DICT)
    except Exception:
        try:
            data = pytesseract.image_to_data(image, lang="eng", output_type=Output.DICT)
        except Exception:
            text = _run_tesseract(image)
            return text.strip(), None

    n = len(data.get("text", []))
    lines: dict[tuple[int, int, int], list[str]] = {}
    weighted_sum = 0.0
    weight = 0.0
    for i in range(n):
        raw = (data["text"][i] or "").strip()
        if not raw:
            continue
        try:
            conf = float(data["conf"][i])
        except (TypeError, ValueError):
            conf = -1.0
        key = (int(data.get("block_num", [0] * n)[i]), int(data.get("par_num", [0] * n)[i]),
               int(data.get("line_num", [0] * n)[i]))
        lines.setdefault(key, []).append(raw)
        if conf >= 0:
            weighted_sum += (conf / 100.0) * max(1, len(raw))
            weight += max(1, len(raw))
    text = "\n".join(" ".join(words) for _, words in sorted(lines.items())).strip()
    confidence = round(weighted_sum / weight, 4) if weight else None
    return text, confidence


def _estimate_skew_pillow(gray) -> float:
    """Lightweight deskew angle estimate using row-projection variance with Pillow only."""
    try:
        from PIL import Image, ImageOps

        small = ImageOps.grayscale(gray)
        small.thumbnail((320, 320))
        best_angle = 0.0
        best_score = -1.0
        for angle in range(-6, 7, 2):
            rot = small.rotate(angle, resample=Image.BILINEAR, fillcolor=255) if angle else small
            # Collapse horizontally: each row mean gives darkness profile.
            profile = list(rot.resize((1, max(1, rot.height)), Image.BOX).getdata())
            n = len(profile)
            if not n:
                continue
            mean = sum(profile) / n
            score = sum((p - mean) ** 2 for p in profile) / n
            if score > best_score:
                best_score = score
                best_angle = float(angle)
        return best_angle
    except Exception:
        return 0.0


def _preprocess_with_pillow(image) -> tuple[object, list[str]]:
    """Pillow-based fallback for the same preprocessing steps when OpenCV is not installed.

    This keeps the Vercel serverless bundle small while still providing grayscale,
    resize, denoise, deskew and thresholding. OpenCV is used automatically when available.
    """
    steps: list[str] = []
    try:
        from PIL import Image, ImageFilter, ImageOps

        gray = ImageOps.grayscale(image.convert("RGB"))
        steps.append("grayscale")

        w, h = gray.size
        max_dim = 2600
        if w < 1500:
            scale = 1500.0 / max(1, w)
            new_size = (int(w * scale), int(h * scale))
            if max(new_size) <= max_dim:
                gray = gray.resize(new_size, Image.LANCZOS)
                steps.append("resize")
        elif max(w, h) > max_dim:
            scale = max_dim / float(max(w, h))
            gray = gray.resize((int(w * scale), int(h * scale)), Image.LANCZOS)
            steps.append("resize")

        gray = gray.filter(ImageFilter.MedianFilter(3))
        steps.append("denoise_pillow")

        angle = _estimate_skew_pillow(gray)
        if abs(angle) >= 1.0:
            gray = gray.rotate(angle, resample=Image.BICUBIC, expand=False, fillcolor=255)
            steps.append("deskew")

        gray = ImageOps.autocontrast(gray)
        hist = gray.histogram()
        total = sum(hist) or 1
        mean_lum = sum(i * c for i, c in enumerate(hist)) / total
        threshold = min(210, max(70, mean_lum * 0.92))
        processed = gray.point(lambda p: 255 if p > threshold else 0)
        steps.append("adaptive_threshold_pillow")
        return processed, steps
    except Exception:
        return image, steps


def preprocess_image_for_ocr(image) -> tuple[object, list[str]]:
    """Image preprocessing: grayscale, resize, denoise, deskew, adaptive threshold.

    Uses OpenCV when installed (full fastNlMeansDenoising / minAreaRect deskew /
    Gaussian adaptive threshold) and automatically falls back to a Pillow-only
    implementation so serverless deployments without OpenCV keep the feature.
    """
    steps: list[str] = []
    try:
        import cv2
        import numpy as np
        from PIL import Image
    except Exception:
        return _preprocess_with_pillow(image)

    try:
        rgb = image.convert("RGB") if image.mode != "RGB" else image
        arr = np.array(rgb)
        gray = cv2.cvtColor(arr, cv2.COLOR_RGB2GRAY)
        steps.append("grayscale")

        h, w = gray.shape[:2]
        max_dim = 2600
        if w < 1500:
            scale = 1500.0 / max(1, w)
            new_w, new_h = int(w * scale), int(h * scale)
            if max(new_w, new_h) <= max_dim:
                gray = cv2.resize(gray, (new_w, new_h), interpolation=cv2.INTER_CUBIC)
                steps.append("resize")
        elif max(h, w) > max_dim:
            scale = max_dim / float(max(h, w))
            gray = cv2.resize(gray, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA)
            steps.append("resize")

        try:
            denoised = cv2.fastNlMeansDenoising(gray, None, h=10, templateWindowSize=7, searchWindowSize=21)
            gray = denoised
            steps.append("denoise")
        except Exception:
            gray = cv2.GaussianBlur(gray, (3, 3), 0)
            steps.append("denoise_blur")

        try:
            # Deskew using the minimum-area rectangle around dark text pixels.
            _, inv = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
            coords = np.column_stack(np.where(inv > 0))
            if coords.size:
                angle = cv2.minAreaRect(coords)[-1]
                if angle < -45:
                    angle = -(90 + angle)
                else:
                    angle = -angle
                # minAreaRect angle can be near 90 for upright text; normalise to small skew.
                if angle > 45:
                    angle -= 90
                elif angle < -45:
                    angle += 90
                if 0.4 <= abs(angle) <= 15:
                    ch, cw = gray.shape[:2]
                    matrix = cv2.getRotationMatrix2D((cw / 2.0, ch / 2.0), angle, 1.0)
                    gray = cv2.warpAffine(gray, matrix, (cw, ch), flags=cv2.INTER_CUBIC,
                                          borderMode=cv2.BORDER_REPLICATE)
                    steps.append("deskew")
        except Exception:
            pass

        try:
            # Light denoise before threshold to improve binarisation quality.
            gray = cv2.medianBlur(gray, 3)
            thresholded = cv2.adaptiveThreshold(
                gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 31, 15
            )
            steps.append("adaptive_threshold")
            processed = thresholded
        except Exception:
            processed = gray
            steps.append("threshold_fallback")

        return Image.fromarray(processed), steps
    except Exception:
        return _preprocess_with_pillow(image)


def _jpeg_bytes(image) -> bytes:
    from PIL import Image

    if image.mode not in ("RGB", "L"):
        image = image.convert("RGB")
    image = image.copy()
    image.thumbnail((1800, 1800))
    out = io.BytesIO()
    image.save(out, format="JPEG", quality=85, optimize=True)
    return out.getvalue()


def _image_jpeg(path: Path) -> bytes:
    from PIL import Image

    with Image.open(path) as img:
        return _jpeg_bytes(img)


def _pdf_page_images(doc) -> tuple[list, int]:
    from PIL import Image

    images = []
    total_pages = doc.page_count
    for index, page in enumerate(doc):
        if index >= MAX_VISION_PAGES:
            break
        pix = page.get_pixmap(dpi=200)
        images.append(Image.open(io.BytesIO(pix.tobytes("png"))).convert("RGB"))
    return images, total_pages


def _vision_text(images_jpeg: list[bytes], *, db=None, user_id: Optional[str] = None,
                 prompt_name: str = "ocr_vision") -> dict:
    if not images_jpeg:
        return {"text": "", "provider": None, "model": None, "error": "No image data to read.", "meta": {}}
    if not ai_providers.ai_available():
        return {"text": "", "provider": None, "model": None, "error": "No vision provider is configured.", "meta": {}}
    result = ai_providers.generate(
        "vision",
        VISION_PROMPT,
        "Transcribe the attached medical document image exactly as written.",
        images=images_jpeg, json_mode=False, prompt_name=prompt_name, db=db, user_id=user_id,
    )
    if result.ok:
        return {"text": result.text, "provider": result.provider, "model": result.model, "error": None,
                "meta": result.meta()}
    return {"text": "", "provider": result.provider, "model": result.model,
            "error": result.error_type or "vision_failed", "meta": result.meta()}


def _dual_ocr(image) -> dict:
    """Compare OCR on original vs preprocessed images."""
    original_text, original_conf = _ocr_with_confidence(image)
    processed_img, steps = preprocess_image_for_ocr(image)
    processed_text, processed_conf = _ocr_with_confidence(processed_img)

    def norm(s: str) -> str:
        return " ".join((s or "").split()).lower()

    similarity = None
    if original_text and processed_text:
        similarity = round(SequenceMatcher(None, norm(original_text), norm(processed_text)).ratio(), 3)
    if similarity is None:
        agreement = "insufficient_text"
    elif similarity >= 0.9:
        agreement = "high"
    elif similarity >= 0.7:
        agreement = "moderate"
    else:
        agreement = "low"

    def _rank(text: str, conf: Optional[float]) -> tuple[int, float, int]:
        return (1 if (text or "").strip() else 0, conf if conf is not None else 0.0, len(text or ""))

    if _rank(processed_text, processed_conf) >= _rank(original_text, original_conf) and processed_text.strip():
        selected_text, selected_conf, selected_source = processed_text, processed_conf, "processed"
    elif original_text.strip():
        selected_text, selected_conf, selected_source = original_text, original_conf, "original"
    else:
        selected_text, selected_conf, selected_source = "", None, "none"

    return {
        "text": selected_text.strip(),
        "confidence": selected_conf,
        "similarity": similarity,
        "agreement": agreement,
        "selected": selected_source,
        "preprocessing": steps,
        "original": {"confidence": original_conf, "char_count": len(original_text.strip()),
                     "text": original_text.strip()[:4000]},
        "processed": {"confidence": processed_conf, "char_count": len(processed_text.strip()),
                      "text": processed_text.strip()[:4000]},
        "verified_by_dual_ocr": bool(original_text.strip() and processed_text.strip() and agreement in ("high", "moderate")),
    }


def _confidence_insufficient(confidence: Optional[float], text: str) -> bool:
    if len((text or "").strip()) < settings.ocr_min_text_chars:
        return True
    if confidence is not None and confidence < settings.ocr_min_confidence:
        return True
    return False


def extract_text_from_file(path: Path | str, mime: str, *, db=None, user_id: Optional[str] = None) -> dict:
    path = Path(path)
    result: dict = {"text": "", "method": "none", "pages": None, "warning": None,
                    "confidence": None, "ocr_meta": {}}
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
                result["confidence"] = None
                result["ocr_meta"] = {"method": "pdf_text_layer", "pages": doc.page_count,
                                      "text_layer": True}
                doc.close()
                return result

            page_images, total_pages = _pdf_page_images(doc)
            doc.close()
            result["method"] = "pdf_no_text"

            ocr_meta: dict = {"pages": total_pages, "rendered_pages": len(page_images)}
            best_text = ""
            confidences: list[float] = []
            dual_pages: list[dict] = []
            if ocr_engine_available() and page_images:
                for img in page_images:
                    dual = _dual_ocr(img)
                    dual_pages.append({
                        "selected": dual["selected"], "confidence": dual["confidence"],
                        "similarity": dual["similarity"], "agreement": dual["agreement"],
                        "preprocessing": dual["preprocessing"],
                    })
                    if dual["text"]:
                        best_text += ("\n" if best_text else "") + dual["text"]
                    if dual["confidence"] is not None:
                        confidences.append(dual["confidence"])
                avg_conf = round(sum(confidences) / len(confidences), 4) if confidences else None
                ocr_meta["dual_ocr"] = {
                    "pages": dual_pages,
                    "average_confidence": avg_conf,
                    "verified_by_dual_ocr": any(p.get("agreement") in ("high", "moderate") for p in dual_pages),
                }
                if best_text.strip():
                    result["text"] = best_text.strip()
                    result["method"] = "pdf_tesseract_dual_ocr"
                    result["confidence"] = avg_conf
                result["ocr_meta"] = ocr_meta

            if _confidence_insufficient(result["confidence"], result["text"]) and ai_providers.ai_available() and page_images:
                jpegs = [_jpeg_bytes(img) for img in page_images]
                vision = _vision_text(jpegs, db=db, user_id=user_id, prompt_name="ocr_pdf_vision_fallback")
                if vision["text"]:
                    ocr_meta["vision_fallback"] = {
                        "used": True, "reason": "low_ocr_confidence_or_insufficient_text",
                        "provider": vision["provider"], "model": vision["model"],
                        "meta": vision.get("meta"),
                    }
                    result["text"] = vision["text"]
                    result["method"] = f"pdf_{vision['provider']}_vision_fallback"
                    result["confidence"] = None
                    result["ocr_meta"] = ocr_meta
                    if total_pages > len(page_images):
                        result["warning"] = f"Read the first {len(page_images)} of {total_pages} pages with vision."
                    return result

            if result["text"].strip():
                if _confidence_insufficient(result["confidence"], result["text"]):
                    result["warning"] = (
                        "OCR confidence was low and no vision model was available. "
                        "Please check the extracted text carefully or enter details manually."
                    )
                if total_pages > len(page_images):
                    result["warning"] = (
                        f"Read the first {len(page_images)} of {total_pages} pages."
                    )
                result["ocr_meta"] = ocr_meta
                return result

            result["warning"] = (
                "This PDF appears to be a scanned image without a readable text layer. "
                "You can enter or correct the details manually."
            )
            result["ocr_meta"] = ocr_meta
            return result
        except Exception:
            result["warning"] = (
                "This PDF could not be read automatically. You can enter or correct the details manually."
            )
            return result

    if ext in {".jpg", ".jpeg", ".png"} or mime.startswith("image/"):
        result["pages"] = 1
        try:
            from PIL import Image

            with Image.open(path) as img:
                img.load()
                pil = img.convert("RGB") if img.mode not in ("RGB", "L") else img.copy()
        except Exception:
            result["warning"] = "This image could not be opened. You can enter or correct the details manually."
            return result

        ocr_meta: dict = {}
        if ocr_engine_available():
            dual = _dual_ocr(pil)
            ocr_meta["dual_ocr"] = {
                "selected": dual["selected"], "confidence": dual["confidence"],
                "similarity": dual["similarity"], "agreement": dual["agreement"],
                "preprocessing": dual["preprocessing"],
                "verified_by_dual_ocr": dual["verified_by_dual_ocr"],
                "original": {"confidence": dual["original"]["confidence"], "char_count": dual["original"]["char_count"]},
                "processed": {"confidence": dual["processed"]["confidence"], "char_count": dual["processed"]["char_count"]},
            }
            if dual["text"]:
                result["text"] = dual["text"]
                result["method"] = "tesseract_dual_ocr"
                result["confidence"] = dual["confidence"]
            result["ocr_meta"] = ocr_meta

        if _confidence_insufficient(result["confidence"], result["text"]) and ai_providers.ai_available():
            try:
                vision = _vision_text([_jpeg_bytes(pil)], db=db, user_id=user_id, prompt_name="ocr_image_vision_fallback")
                if vision["text"]:
                    ocr_meta["vision_fallback"] = {
                        "used": True, "reason": "low_ocr_confidence_or_insufficient_text",
                        "provider": vision["provider"], "model": vision["model"], "meta": vision.get("meta"),
                        "ocr_confidence": result["confidence"],
                    }
                    result["text"] = vision["text"]
                    result["method"] = f"{vision['provider']}_vision_fallback"
                    result["confidence"] = None
                    result["ocr_meta"] = ocr_meta
                    return result
            except Exception:
                pass

        if result["text"].strip():
            if _confidence_insufficient(result["confidence"], result["text"]):
                result["warning"] = (
                    "OCR confidence was low and no vision model was available. "
                    "Please verify the extracted text against the original image."
                )
            result["ocr_meta"] = ocr_meta
            return result

        result["warning"] = (
            "This image could not be read automatically. You can enter or correct the details manually."
        )
        result["ocr_meta"] = ocr_meta
        return result

    result["warning"] = "Unsupported file type for text extraction."
    return result


def ocr_status() -> dict:
    status = ai_providers.ai_status()
    return {
        "groq_vision_available": ai_providers.ai_available(),
        "gemini_vision_available": ai_providers.gemini_configured() or ai_providers.groq_configured() or ai_providers.mock_enabled(),
        "tesseract_available": ocr_engine_available(),
        "opencv_preprocessing_available": opencv_available(),
        "pillow_preprocessing_fallback_available": True,
        "preprocessing_engine": preprocessing_engine(),
        "dual_ocr_verification": True,
        "min_confidence_threshold": settings.ocr_min_confidence,
        "vision_fallback_enabled": ai_providers.ai_available(),
        "ai_provider_mode": status["ai_mode"],
        "pdf_text_supported": True,
        "note": "PDF text layers are read locally. Images and scanned PDFs use image preprocessing (OpenCV when installed, "
                "Pillow fallback otherwise) + dual Tesseract OCR (when installed), with Groq/Gemini vision fallback when OCR confidence is below "
                f"{int(settings.ocr_min_confidence * 100)}% or text is insufficient.",
    }
