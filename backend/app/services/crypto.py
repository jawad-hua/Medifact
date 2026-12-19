"""Field/at-rest encryption helpers derived from the application SECRET_KEY.

The same key material already protects signed sessions; encryption keys are derived
with a domain-separated SHA-256 so the JWT secret is never used directly as a cipher key.
AES (Fernet) authenticates ciphertext, so tampering is detected on decryption.
"""
from __future__ import annotations

import base64
import hashlib
import os

from cryptography.fernet import Fernet, InvalidToken

from ..config import settings

PREFIX = "enc:v1:"


def _key() -> bytes:
    material = (settings.secret_key + "|medifact-field-encryption-v1").encode("utf-8")
    digest = hashlib.sha256(material).digest()
    return base64.urlsafe_b64encode(digest)


def encrypt_text(value: str) -> str:
    if value is None:
        return value
    if value.startswith(PREFIX):
        return value
    token = Fernet(_key()).encrypt(value.encode("utf-8")).decode("ascii")
    return PREFIX + token


def decrypt_text(value: str) -> str:
    if value is None:
        return value
    if not value.startswith(PREFIX):
        return value
    try:
        return Fernet(_key()).decrypt(value[len(PREFIX):].encode("ascii")).decode("utf-8")
    except InvalidToken:
        return ""


def is_encrypted(value: str | None) -> bool:
    return bool(value and value.startswith(PREFIX))


def content_hash(value: str) -> str:
    return hashlib.sha256((value or "").encode("utf-8")).hexdigest()


def file_sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()
