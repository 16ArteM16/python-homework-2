"""Password and bearer token helpers."""

import hashlib
import hmac
import secrets


def hash_password(password: str, salt: str | None = None):
    """Hash a password with scrypt and a random salt."""
    salt = salt or secrets.token_hex(16)
    digest = hashlib.scrypt(
        password.encode(), salt=bytes.fromhex(salt), n=16384, r=8, p=1
    ).hex()
    return f"{salt}${digest}"


def verify_password(password: str, stored: str):
    """Check a password without exposing timing differences."""
    salt, _ = stored.split("$", 1)
    return hmac.compare_digest(hash_password(password, salt), stored)


def hash_token(token: str):
    """Hash a bearer token before database storage."""
    return hashlib.sha256(token.encode()).hexdigest()
