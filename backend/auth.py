"""Bearer-token authentication helpers for the FastAPI application.

The raw random token is sent to the browser only once. FastAPI hashes it for
lookup in SQLite and never relies on a user ID supplied by the frontend.
"""

from dataclasses import dataclass
import hashlib
import secrets
import time

from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from database import Database
from sessions import SESSION_LIFETIME_SECONDS

bearer_scheme = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class AuthenticatedSession:
    """Identify the signed-in user and the token hash to revoke on logout.

    Keeping the hash instead of the raw token means logout can invalidate the
    exact database session while avoiding a second copy of the bearer secret.
    """

    user_id: int
    token_hash: str


def create_api_session(database: Database, user_id: int) -> tuple[str, int]:
    """Save a hashed random token and return its raw token and lifetime.

    The raw token is returned only to the authenticated frontend flow; SQLite
    receives and stores only its SHA-256 digest.
    """
    token = secrets.token_urlsafe(32)
    token_hash = hashlib.sha256(token.encode("ascii")).hexdigest()
    database.create_session(
        user_id, token_hash, int(time.time()) + SESSION_LIFETIME_SECONDS
    )
    return token, SESSION_LIFETIME_SECONDS


def get_authenticated_session(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> AuthenticatedSession:
    """Resolve a live bearer token to its user or return HTTP 401."""
    if credentials is None:
        raise HTTPException(
            status_code=401,
            detail="Log in to use this feature.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        token_hash = hashlib.sha256(
            credentials.credentials.encode("ascii")
        ).hexdigest()
    except UnicodeEncodeError:
        raise HTTPException(
            status_code=401,
            detail="Your session token is invalid. Please log in again.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from None
    user_id = request.app.state.database.get_session_user(token_hash, int(time.time()))
    if user_id is None:
        raise HTTPException(
            status_code=401,
            detail="Your session expired. Please log in again.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return AuthenticatedSession(user_id, token_hash)
