"""Request and response models for the FastAPI endpoints.

Pydantic performs HTTP payload validation before route handlers run, keeping
invalid input from reaching application or database code.
"""

from pydantic import BaseModel, Field


class RegisterRequest(BaseModel):
    """Fields required to create a password-enabled account."""

    name: str = Field(min_length=1, max_length=100)
    username: str | None = Field(default=None, min_length=3, max_length=32)
    password: str = Field(min_length=8, max_length=1024)


class LoginRequest(BaseModel):
    """Credentials used to create an API session by username or legacy ID."""

    user_id: int | None = Field(default=None, gt=0)
    username: str | None = Field(default=None, min_length=3, max_length=32)
    password: str = Field(min_length=1, max_length=1024)


class SessionResponse(BaseModel):
    """Bearer token returned after registration or login."""

    user_id: int
    name: str
    username: str
    access_token: str
    token_type: str = "bearer"
    expires_in: int


class ReviewRequest(BaseModel):
    """Review fields supplied by the frontend."""

    rating: float = Field(ge=1, le=5)
    comment: str = ""
