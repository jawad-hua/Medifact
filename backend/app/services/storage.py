from pathlib import Path
from typing import Optional

from fastapi import HTTPException, UploadFile

from ..config import settings

ALLOWED_MIME = {
    "image/jpeg": ".jpg",
    "image/jpg": ".jpg",
    "image/png": ".png",
    "application/pdf": ".pdf",
}
ALLOWED_EXT = {".jpg", ".jpeg", ".png", ".pdf"}


class LocalStorageAdapter:
    """Private local storage. Paths are opaque and never exposed as public URLs.

    Swap this class for an S3/GCS adapter later without touching routers.
    """

    def __init__(self, root: Path) -> None:
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)

    def _safe_path(self, key: str) -> Path:
        candidate = (self.root / key).resolve()
        root = self.root.resolve()
        if root not in candidate.parents and candidate != root:
            raise HTTPException(status_code=400, detail="Invalid storage key.")
        return candidate

    def save_bytes(self, record_id: str, filename: str, data: bytes, mime: str, doc_id: str) -> str:
        ext = Path(filename).suffix.lower()
        if ext not in ALLOWED_EXT:
            ext = ALLOWED_MIME.get(mime, ".bin")
        key = f"records/{record_id}/{doc_id}{ext}"
        path = self._safe_path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "wb") as fh:
            fh.write(data)
        return key

    def read_bytes(self, key: str) -> bytes:
        path = self._safe_path(key)
        if not path.exists():
            raise HTTPException(status_code=404, detail="Stored document not found.")
        return path.read_bytes()

    def path(self, key: str) -> Path:
        path = self._safe_path(key)
        if not path.exists():
            raise HTTPException(status_code=404, detail="Stored document not found.")
        return path

    def delete(self, key: str) -> None:
        try:
            path = self._safe_path(key)
        except HTTPException:
            return
        if path.exists():
            path.unlink()

    def delete_record_dir(self, record_id: str) -> None:
        path = self._safe_path(f"records/{record_id}")
        if path.exists() and path.is_dir():
            for child in path.iterdir():
                if child.is_file():
                    child.unlink()
            path.rmdir()


storage = LocalStorageAdapter(settings.storage_dir)


def detect_magic_mime(data: bytes) -> str | None:
    """Detect JPG, PNG or PDF from file magic bytes, never trusting the client header."""
    if not data:
        return None
    if data.startswith(b"%PDF-") or b"%PDF-" in data[:1024]:
        return "application/pdf"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    return None


EXT_FOR_MAGIC = {
    "application/pdf": {".pdf"},
    "image/jpeg": {".jpg", ".jpeg"},
    "image/png": {".png"},
}


async def read_upload(file: UploadFile) -> tuple[bytes, str]:
    declared_mime = (file.content_type or "").lower().split(";")[0].strip()
    ext = Path(file.filename or "").suffix.lower()
    if declared_mime not in ALLOWED_MIME and ext not in ALLOWED_EXT:
        raise HTTPException(status_code=400, detail="Only JPG, JPEG, PNG and PDF files are supported.")
    data = await file.read()
    if not data:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")
    max_bytes = settings.max_upload_mb * 1024 * 1024
    if len(data) > max_bytes:
        raise HTTPException(status_code=413, detail=f"File exceeds the {settings.max_upload_mb} MB upload limit.")
    magic = detect_magic_mime(data)
    if not magic:
        raise HTTPException(status_code=400, detail="File integrity check failed: content is not a valid JPG, PNG or PDF file.")
    if ext and Path(ext) not in {Path(e) for e in EXT_FOR_MAGIC[magic]}:
        raise HTTPException(status_code=400, detail="File integrity check failed: file extension does not match its actual content.")
    if declared_mime in ALLOWED_MIME and declared_mime not in ("image/jpg",) and declared_mime != magic:
        raise HTTPException(status_code=400, detail="File integrity check failed: declared file type does not match its actual content.")
    return data, magic


def safe_filename(filename: Optional[str]) -> str:
    name = Path(filename or "document").name
    cleaned = "".join(ch for ch in name if ch.isalnum() or ch in " ._-()").strip()
    return cleaned[:200] or "document"
