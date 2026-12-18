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


async def read_upload(file: UploadFile) -> tuple[bytes, str]:
    mime = (file.content_type or "").lower().split(";")[0].strip()
    ext = Path(file.filename or "").suffix.lower()
    if mime not in ALLOWED_MIME and ext not in ALLOWED_EXT:
        raise HTTPException(status_code=400, detail="Only JPG, JPEG, PNG and PDF files are supported.")
    if not mime:
        mime = {"jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png", "pdf": "application/pdf"}.get(
            ext.lstrip("."), "application/octet-stream"
        )
    data = await file.read()
    if not data:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")
    if len(data) > settings.max_upload_mb * 1024 * 1024:
        raise HTTPException(status_code=413, detail=f"File exceeds the {settings.max_upload_mb} MB upload limit.")
    return data, mime


def safe_filename(filename: Optional[str]) -> str:
    name = Path(filename or "document").name
    cleaned = "".join(ch for ch in name if ch.isalnum() or ch in " ._-()").strip()
    return cleaned[:200] or "document"
