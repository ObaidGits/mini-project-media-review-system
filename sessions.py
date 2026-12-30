"""Local persistent CLI sessions backed by expiring SQLite tokens.

Only the raw token is written to the operating-system user's session file.
SQLite stores only the token's SHA-256 hash, user ID, and expiration time.
"""

import hashlib
import re
import secrets
import sqlite3
import time
from pathlib import Path

from database import Database

SESSION_LIFETIME_SECONDS = 30 * 24 * 60 * 60
DEFAULT_SESSION_PROFILE = "default"
_SESSION_PROFILE_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}\Z")


def normalize_session_profile(profile: str) -> str:
    """Validate a CLI session profile and return its canonical lowercase name."""
    normalized = profile.strip().lower()
    if not _SESSION_PROFILE_PATTERN.fullmatch(normalized):
        raise ValueError(
            "Session profile must start with a letter or number and contain "
            "only letters, numbers, '.', '_' or '-'; maximum length is 64."
        )
    return normalized


class SessionManager:
    """Create, find, and end one named local CLI session."""

    def __init__(
        self, database: Database, profile: str = DEFAULT_SESSION_PROFILE
    ) -> None:
        """Bind a CLI session profile to one database and current OS user.

        The default profile keeps using the original token-file path. Named
        profiles get separate files, allowing multiple CLI accounts to stay
        logged in for the same database without replacing one another.
        """
        self.database = database
        self.profile = normalize_session_profile(profile)
        database_key = hashlib.sha256(
            str(database.path.resolve()).encode("utf-8")
        ).hexdigest()
        session_directory = Path.home() / ".media_review" / "sessions"
        if self.profile == DEFAULT_SESSION_PROFILE:
            session_name = f"{database_key}.token"
        else:
            # Keep the profile suffix short enough for Windows path limits.
            profile_key = hashlib.sha256(self.profile.encode("utf-8")).hexdigest()[:16]
            session_name = f"{database_key}-{profile_key}.token"
        self.session_file = session_directory / session_name

    def login(self, user_id: int, password: str) -> None:
        """Verify credentials and save a new 30-day local session.

        Any prior login for this profile is revoked first. Other profiles and
        API sessions remain active.
        """
        if not self.database.verify_password(user_id, password):
            raise ValueError("Invalid user ID or password.")

        self.logout()
        token = secrets.token_urlsafe(32)
        token_hash = hashlib.sha256(token.encode("ascii")).hexdigest()
        try:
            self.session_file.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            self.session_file.write_text(token, encoding="ascii")
            self.session_file.chmod(0o600)
            self.database.create_session(
                user_id, token_hash, int(time.time()) + SESSION_LIFETIME_SECONDS
            )
        except (OSError, sqlite3.Error, ValueError):
            self.session_file.unlink(missing_ok=True)
            raise

    def current_user_id(self) -> int | None:
        """Return the logged-in user ID, clearing missing or expired sessions.

        SQLite is authoritative for validity. Removing the local token file when
        SQLite has no matching, unexpired row avoids repeatedly trying stale
        credentials.
        """
        try:
            token = self.session_file.read_text(encoding="ascii").strip()
        except FileNotFoundError:
            return None
        except UnicodeError:
            self.session_file.unlink(missing_ok=True)
            return None
        if not token:
            self.session_file.unlink(missing_ok=True)
            return None

        token_hash = hashlib.sha256(token.encode("ascii")).hexdigest()
        user_id = self.database.get_session_user(token_hash, int(time.time()))
        if user_id is None:
            self.session_file.unlink(missing_ok=True)
        return user_id

    def logout(self) -> None:
        """Revoke the current database token and remove its local session file."""
        try:
            token = self.session_file.read_text(encoding="ascii").strip()
        except FileNotFoundError:
            return
        except UnicodeError:
            self.session_file.unlink(missing_ok=True)
            return
        if token:
            token_hash = hashlib.sha256(token.encode("ascii")).hexdigest()
            self.database.delete_session(token_hash)
        self.session_file.unlink(missing_ok=True)
