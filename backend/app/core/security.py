"""Password hashing (Argon2) and JWT token creation/verification utilities."""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import jwt
from pwdlib import PasswordHash

from app.core.config import Settings
from app.core.exceptions import UnauthorizedError

_password_hash = PasswordHash.recommended()


@dataclass(frozen=True, slots=True)
class TokenPayload:
    """Validated claims extracted from an access JWT."""

    user_id: uuid.UUID
    organization_id: uuid.UUID
    role: str
    expires_at: datetime


def hash_password(password: str) -> str:
    """Hash a plaintext password using Argon2."""
    return _password_hash.hash(password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify a plaintext password against a stored Argon2 hash."""
    return _password_hash.verify(plain_password, hashed_password)


def create_access_token(
    *,
    user_id: uuid.UUID,
    organization_id: uuid.UUID,
    role: str,
    settings: Settings,
) -> tuple[str, int]:
    """Create a signed JWT access token and return `(token, expires_in_seconds)`."""
    expires_delta = timedelta(minutes=settings.jwt_access_token_expire_minutes)
    now = datetime.now(UTC)
    expires_at = now + expires_delta

    payload = {
        "sub": str(user_id),
        "org_id": str(organization_id),
        "role": role,
        "iat": int(now.timestamp()),
        "exp": int(expires_at.timestamp()),
        "type": "access",
    }
    token = jwt.encode(payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)
    return token, int(expires_delta.total_seconds())


def decode_access_token(token: str, settings: Settings) -> TokenPayload:
    """Decode and validate an access JWT token."""
    try:
        decoded = jwt.decode(
            token,
            settings.jwt_secret_key,
            algorithms=[settings.jwt_algorithm],
            options={"require": ["sub", "org_id", "exp"]},
        )
    except jwt.ExpiredSignatureError as exc:
        raise UnauthorizedError("Access token has expired") from exc
    except jwt.InvalidTokenError as exc:
        raise UnauthorizedError("Invalid authentication token") from exc

    if decoded.get("type") != "access":
        raise UnauthorizedError("Invalid token type")

    try:
        user_id = uuid.UUID(str(decoded["sub"]))
        organization_id = uuid.UUID(str(decoded["org_id"]))
        expires_at = datetime.fromtimestamp(int(decoded["exp"]), tz=UTC)
    except (KeyError, ValueError, TypeError) as exc:
        raise UnauthorizedError("Malformed authentication token claims") from exc

    return TokenPayload(
        user_id=user_id,
        organization_id=organization_id,
        role=str(decoded.get("role", "member")),
        expires_at=expires_at,
    )
