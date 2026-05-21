"""
Alt Print – AES-256 Encryption Utility
Encrypts file data and filenames before storing in S3/R2.
Even if an attacker gains S3 access, files remain unreadable.

Uses AES in CBC mode with a random IV per encryption.
Key is loaded from AES_KEY env variable (32-byte hex string).
"""

import os
import hashlib
import secrets
from base64 import b64encode, b64decode
from Crypto.Cipher import AES
from Crypto.Util.Padding import pad, unpad
from app.config.settings import get_settings

settings = get_settings()


def _get_key() -> bytes:
    """Derive 32-byte AES key from the hex string in settings."""
    return bytes.fromhex(settings.AES_KEY)


def encrypt_bytes(data: bytes) -> bytes:
    """
    Encrypt raw bytes with AES-256-CBC.
    Output format: [16-byte IV] + [encrypted data]
    """
    key = _get_key()
    iv = secrets.token_bytes(16)
    cipher = AES.new(key, AES.MODE_CBC, iv)
    encrypted = cipher.encrypt(pad(data, AES.block_size))
    return iv + encrypted


def decrypt_bytes(data: bytes) -> bytes:
    """
    Decrypt AES-256-CBC encrypted bytes.
    Expects: [16-byte IV] + [encrypted data]
    """
    key = _get_key()
    iv = data[:16]
    encrypted = data[16:]
    cipher = AES.new(key, AES.MODE_CBC, iv)
    return unpad(cipher.decrypt(encrypted), AES.block_size)


def encrypt_string(text: str) -> str:
    """Encrypt a string and return base64-encoded ciphertext."""
    encrypted = encrypt_bytes(text.encode("utf-8"))
    return b64encode(encrypted).decode("utf-8")


def decrypt_string(ciphertext: str) -> str:
    """Decrypt a base64-encoded AES-256-CBC ciphertext string."""
    data = b64decode(ciphertext.encode("utf-8"))
    return decrypt_bytes(data).decode("utf-8")


def generate_secure_filename(original_filename: str, user_id: str) -> str:
    """
    Generate a hashed, non-guessable S3 key for storing files.
    Format: {sha256_hash}.enc
    The original filename is stored encrypted in MongoDB, not in S3.
    """
    random_salt = secrets.token_hex(16)
    raw = f"{user_id}:{original_filename}:{random_salt}"
    hashed = hashlib.sha256(raw.encode()).hexdigest()
    return f"{hashed}.enc"


def encrypt_metadata(metadata: dict) -> str:
    """Encrypt a dictionary as JSON string (for sensitive metadata storage)."""
    import json
    return encrypt_string(json.dumps(metadata))


def decrypt_metadata(ciphertext: str) -> dict:
    """Decrypt encrypted metadata back to a dictionary."""
    import json
    return json.loads(decrypt_string(ciphertext))
