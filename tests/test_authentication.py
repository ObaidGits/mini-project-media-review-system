import sqlite3
from pathlib import Path

import pytest

from database import Database
from sessions import SessionManager


def test_registration_stores_password_hash_not_plaintext(tmp_path):
    """Save salted password data and verify only the correct password."""
    database = Database(tmp_path / "accounts.db")
    user = database.register_user("Morgan", "morgan-password")

    assert database.verify_password(user.id, "morgan-password")
    assert not database.verify_password(user.id, "wrong-password")
    with database._connection() as connection:
        row = connection.execute(
            "SELECT password_salt, password_hash FROM user_credentials WHERE user_id = ?",
            (user.id,),
        ).fetchone()
    assert row["password_hash"] != "morgan-password"
    assert row["password_salt"]


def test_registration_rejects_short_password(tmp_path):
    """Require a minimum password length when creating an account."""
    database = Database(tmp_path / "short-password.db")

    with pytest.raises(ValueError, match="between 8"):
        database.register_user("Morgan", "short")

    assert database.list_users() == []


def test_legacy_user_without_credentials_cannot_start_a_session(tmp_path):
    """Keep pre-authentication user records but refuse passwordless login."""
    path = tmp_path / "legacy.db"
    database = Database(path)
    with sqlite3.connect(path) as connection:
        connection.execute("INSERT INTO users (name) VALUES (?)", ("Legacy",))

    user = database.list_users()[0]
    assert not database.verify_password(user.id, "any-password")
    with pytest.raises(ValueError, match="no password-enabled account"):
        database.create_session(user.id, "token-hash", 9999999999)


def test_session_persists_until_logout_and_is_bound_to_database(
    tmp_path, monkeypatch
):
    """Reuse a login across manager instances and revoke it on logout."""
    database = Database(tmp_path / "sessions.db")
    user = database.register_user("Jamie", "jamie-password")
    home = tmp_path / "home"
    monkeypatch.setattr(Path, "home", staticmethod(lambda: home))

    first = SessionManager(database)
    first.login(user.id, "jamie-password")
    assert first.current_user_id() == user.id
    assert SessionManager(database).current_user_id() == user.id

    first.logout()
    assert first.current_user_id() is None


def test_login_rejects_wrong_password(tmp_path, monkeypatch):
    """Do not create a session when the supplied password is incorrect."""
    database = Database(tmp_path / "wrong-password.db")
    user = database.register_user("Jordan", "jordan-password")
    monkeypatch.setattr(
        Path, "home", staticmethod(lambda: tmp_path / "home")
    )
    manager = SessionManager(database)

    with pytest.raises(ValueError, match="Invalid user ID or password"):
        manager.login(user.id, "incorrect-password")

    assert manager.current_user_id() is None


def test_expired_session_is_removed(tmp_path, monkeypatch):
    """Clear the local token after its matching database session expires."""
    database = Database(tmp_path / "expired.db")
    user = database.register_user("Casey", "casey-password")
    monkeypatch.setattr(
        Path, "home", staticmethod(lambda: tmp_path / "home")
    )
    manager = SessionManager(database)
    manager.login(user.id, "casey-password")
    with database._connection() as connection:
        connection.execute("UPDATE sessions SET expires_at = 0")

    assert manager.current_user_id() is None
    assert not manager.session_file.exists()
