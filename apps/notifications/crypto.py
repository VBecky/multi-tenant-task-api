import base64
import hashlib
import json

from cryptography.fernet import Fernet
from django.conf import settings


def _fernet():
    key = base64.urlsafe_b64encode(hashlib.sha256(settings.SECRET_KEY.encode()).digest())
    return Fernet(key)


def encrypt_payload(payload: dict) -> str:
    """Encrypt email payload so raw tokens never sit in Redis/Celery plaintext."""
    return _fernet().encrypt(json.dumps(payload).encode()).decode()


def decrypt_payload(ciphertext: str) -> dict:
    return json.loads(_fernet().decrypt(ciphertext.encode()).decode())
