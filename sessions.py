"""Local persistent CLI sessions backed by expiring SQLite tokens.

Only the raw token is written to the operating-system user's session file.
SQLite stores only the token's SHA-256 hash, user ID, and expiration time.
"""

import hashlib
import secrets
import sqlite3
import time
from pathlib import Path

from database import Database

SESSION_LIFETIME_SECONDS = 30 * 24 * 60 * 60


class SessionManager:
    """Create, find, and end the current user's local CLI session."""

    def __init__(self, database: Database) -> None:
        """Bind this session store to one database and current OS user."""
        self.database = database
        database_key = hashlib.sha256(
            str(database.path.resolve()).encode("utf-8")
        ).hexdigest()
        self.session_file = (
            Path.home() / ".media_review" / "sessions" / f"{database_key}.token"
        )

    def login(self, user_id: int, password: str) -> None:
        """Verify credentials and save a new 30-day local session.

        The existing session is revoked first, so a database supports one active
        CLI login for the current operating-system user at a time.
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
