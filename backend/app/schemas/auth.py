"""Authentication and user profile schemas."""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, EmailStr, Field


class RegisterRequest(BaseModel):
    """Payload to register a new user and organization workspace."""

    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    full_name: str = Field(min_length=2, max_length=120)
    organization_name: str | None = Field(default=None, min_length=2, max_length=120)


class LoginRequest(BaseModel):
    """Credentials payload for password authentication."""

    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class UserProfile(BaseModel):
    """Authenticated user and organization summary."""

    id: uuid.UUID
    email: str
    full_name: str
    role: str
    organization_id: uuid.UUID
    organization_name: str
    created_at: datetime


class TokenResponse(BaseModel):
    """Issued JWT bearer token and user profile."""

    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int
    user: UserProfile
