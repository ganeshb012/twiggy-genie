"""Symmetric authenticated encryption for recoverable pending confirmation tokens.

Security design:
- Uses ``cryptography.fernet.Fernet`` (AES-128-CBC + HMAC-SHA256, timestamped, URL-safe).
- Requires a dedicated ``CONFIRMATION_ENCRYPTION_KEY`` secret that MUST be
  distinct from ``JWT_SECRET_KEY``.
- Fails closed on missing, weak, or invalid keys without ever echoing secrets
  or plaintext confirmation tokens in exceptions.
"""

import base64
import hashlib

from cryptography.fernet import Fernet, InvalidToken


class ConfirmationCryptoError(RuntimeError):
    """Raised when confirmation token encryption/decryption fails or key is invalid."""


def _build_fernet(secret: str, *, jwt_secret: str = "") -> Fernet:
    raw = (secret or "").strip()
    if not raw:
        raise ConfirmationCryptoError(
            "CONFIRMATION_ENCRYPTION_KEY is not configured. Set a separate server-side secret."
        )
    if jwt_secret and raw == jwt_secret.strip():
        raise ConfirmationCryptoError(
            "CONFIRMATION_ENCRYPTION_KEY must be distinct from JWT_SECRET_KEY."
        )

    # Accept a standard base64 Fernet key directly, or deterministically derive
    # one from a >=16-character passphrase via SHA-256.
    try:
        return Fernet(raw.encode("utf-8"))
    except (ValueError, TypeError):
        if len(raw) < 16:
            raise ConfirmationCryptoError(
                "CONFIRMATION_ENCRYPTION_KEY must be a valid Fernet key or at least 16 characters."
            )
        derived = base64.urlsafe_b64encode(hashlib.sha256(raw.encode("utf-8")).digest())
        return Fernet(derived)


def hash_confirmation_token(token: str) -> str:
    """Return a SHA-256 hex digest of a confirmation token (never reversible)."""
    if not token or not token.strip():
        raise ConfirmationCryptoError("Cannot hash an empty confirmation token.")
    return hashlib.sha256(token.strip().encode("utf-8")).hexdigest()


def encrypt_confirmation_token(
    token: str,
    encryption_key: str,
    *,
    jwt_secret: str = "",
) -> str:
    """Encrypt a raw confirmation token for safe storage at rest."""
    raw_token = (token or "").strip()
    if not raw_token:
        raise ConfirmationCryptoError("Cannot encrypt an empty confirmation token.")
    fernet = _build_fernet(encryption_key, jwt_secret=jwt_secret)
    return fernet.encrypt(raw_token.encode("utf-8")).decode("utf-8")


def decrypt_confirmation_token(
    ciphertext: str,
    encryption_key: str,
    *,
    jwt_secret: str = "",
) -> str:
    """Decrypt a stored confirmation ciphertext back to its raw token."""
    raw_ct = (ciphertext or "").strip()
    if not raw_ct:
        raise ConfirmationCryptoError("Stored confirmation ciphertext is empty.")
    fernet = _build_fernet(encryption_key, jwt_secret=jwt_secret)
    try:
        return fernet.decrypt(raw_ct.encode("utf-8")).decode("utf-8")
    except InvalidToken as exc:
        raise ConfirmationCryptoError(
            "Failed to decrypt stored confirmation token (invalid key or tampered ciphertext)."
        ) from exc
