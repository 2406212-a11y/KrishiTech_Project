"""Password hashing (argon2id), opaque tokens, phone/email normalisation, password policy."""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets
from functools import lru_cache
from pathlib import Path

import phonenumbers
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

_hasher = PasswordHasher()  # argon2id with library defaults (RFC 9106 low-memory profile)
# A real hash of a random string, used to equalise timing when no user matches.
_DUMMY_HASH = _hasher.hash(secrets.token_urlsafe(16))

PASSWORD_MIN = 8
PASSWORD_MAX = 128


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password_hash: str | None, password: str) -> bool:
    try:
        return _hasher.verify(password_hash or _DUMMY_HASH, password) and password_hash is not None
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def needs_rehash(password_hash: str) -> bool:
    return _hasher.check_needs_rehash(password_hash)


def new_token(nbytes: int = 32) -> str:
    return secrets.token_urlsafe(nbytes)


def new_numeric_code(digits: int = 6) -> str:
    return "".join(secrets.choice("0123456789") for _ in range(digits))


def token_hash(token: str) -> bytes:
    return hashlib.sha256(token.encode("utf-8")).digest()


def tokens_equal(a: bytes, b: bytes) -> bool:
    return hmac.compare_digest(a, b)


@lru_cache
def _common_passwords() -> frozenset[str]:
    path = Path(__file__).with_name("data") / "common_passwords_10k.txt"
    return frozenset(line.strip().lower() for line in path.read_text(encoding="utf-8").splitlines() if line)


def password_problems(password: str, *, personal: list[str | None] | None = None) -> list[str]:
    """Return human-readable reasons a password is not acceptable (empty list = OK)."""
    problems: list[str] = []
    if len(password) < PASSWORD_MIN:
        problems.append(f"Use at least {PASSWORD_MIN} characters.")
    if len(password) > PASSWORD_MAX:
        problems.append(f"Use at most {PASSWORD_MAX} characters.")
    lowered = password.lower()
    common = _common_passwords()
    # Also catch common words with digits/symbols tacked on ("password123", "mango@2024").
    base = re.sub(r"[\d\W_]+$", "", lowered)
    if lowered in common or (len(base) >= 4 and base in common):
        problems.append("This password is too common. Choose something harder to guess.")
    for item in _personal_fragments(personal or []):
        if item in lowered:
            problems.append("Don't include your phone number or email in your password.")
            break
    return problems


def _personal_fragments(items: list[str | None]) -> set[str]:
    out: set[str] = set()
    for item in items:
        if not item:
            continue
        value = item.lower()
        if "@" in value:
            local = value.split("@", 1)[0]
            if len(local) >= 4:
                out.add(local)
        else:
            digits = re.sub(r"\D", "", value)
            if len(digits) >= 10:
                out.add(digits[-10:])  # local mobile number without country code
    return out


class InvalidPhone(ValueError):
    pass


def normalise_phone(raw: str, default_region: str = "IN") -> str:
    """Return E.164 (+91XXXXXXXXXX). Raises InvalidPhone."""
    try:
        parsed = phonenumbers.parse(raw.strip(), default_region)
    except phonenumbers.NumberParseException as exc:
        raise InvalidPhone(str(exc)) from exc
    if not phonenumbers.is_valid_number(parsed):
        raise InvalidPhone("not a valid phone number")
    return phonenumbers.format_number(parsed, phonenumbers.PhoneNumberFormat.E164)


def looks_like_email(identifier: str) -> bool:
    return "@" in identifier


def mask_phone(e164: str | None) -> str | None:
    if not e164:
        return None
    return e164[:5] + "•" * max(0, len(e164) - 8) + e164[-3:]
