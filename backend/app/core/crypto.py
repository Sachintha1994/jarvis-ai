import base64
import binascii
import os

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.core.errors import PermanentJobError

KEY_BYTES = 32
NONCE_BYTES = 12


class EncryptionKeyError(PermanentJobError):
    """The keys are missing or malformed, or do not fit the stored data."""

    code = "encryption_key"


def generate_key() -> str:
    return base64.b64encode(os.urandom(KEY_BYTES)).decode()


class TokenCipher:
    """AES-256-GCM. `purpose` is bound to the result, so a value copied to another row or
    column does not decrypt."""

    def __init__(self, keys: str) -> None:
        self._keys: dict[int, AESGCM] = {}
        for entry in keys.split(","):
            version, separator, encoded = entry.strip().partition(":")
            try:
                key = base64.b64decode(encoded, validate=True)
                if not separator or len(key) != KEY_BYTES or int(version) in self._keys:
                    raise ValueError
                self._keys[int(version)] = AESGCM(key)
            except (ValueError, binascii.Error):
                raise EncryptionKeyError(
                    "TOKEN_ENCRYPTION_KEYS must look like 1:<key>. "
                    "Create a key with: python -m app.cli generate-key"
                ) from None
        self.current_version = max(self._keys)

    def encrypt(self, value: str, purpose: str) -> bytes:
        nonce = os.urandom(NONCE_BYTES)
        key = self._keys[self.current_version]
        return nonce + key.encrypt(nonce, value.encode(), purpose.encode())

    def decrypt(self, value: bytes, purpose: str, version: int) -> str:
        if version not in self._keys:
            raise EncryptionKeyError(f"Encryption key {version} is missing")
        try:
            plain = self._keys[version].decrypt(
                value[:NONCE_BYTES], value[NONCE_BYTES:], purpose.encode()
            )
        except InvalidTag:
            raise EncryptionKeyError("The stored token does not fit this key") from None
        return plain.decode()
