"""Password hashing helpers for local CLI and web accounts.

Passwords are never stored directly. A random salt is combined with the
password using PBKDF2-HMAC-SHA256, and verification uses constant-time
comparison of the derived digest.
"""

import hashlib
import hmac
import secrets

PASSWORD_ITERATIONS = 310_000
PASSWORD_MIN_LENGTH = 8
PASSWORD_MAX_LENGTH = 1024


def hash_password(password: str) -> tuple[str, str]:
    """Return a random salt and PBKDF2 hash for a password."""
    if not PASSWORD_MIN_LENGTH <= len(password) <= PASSWORD_MAX_LENGTH:
        raise ValueError(
            f"Password must be between {PASSWORD_MIN_LENGTH} and "
            f"{PASSWORD_MAX_LENGTH} characters."
        )
    salt = secrets.token_bytes(16)
    password_hash = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt, PASSWORD_ITERATIONS
    )
    return salt.hex(), password_hash.hex()


def verify_password(password: str, salt_hex: str, expected_hash: str) -> bool:
    """Compare a password's derived hash with the saved hash."""
    if not PASSWORD_MIN_LENGTH <= len(password) <= PASSWORD_MAX_LENGTH:
        return False
    try:
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(expected_hash)
    except ValueError:
        return False
    actual = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt, PASSWORD_ITERATIONS
    )
    return hmac.compare_digest(actual, expected)
