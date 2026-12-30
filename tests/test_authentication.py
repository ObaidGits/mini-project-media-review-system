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


def test_usernames_are_unique_case_insensitively_and_support_lookup(tmp_path):
    """Keep handles unique while allowing case-insensitive authentication."""
    database = Database(tmp_path / "usernames.db")
    user = database.register_user(
        "Display Name", "display-password", "Display_Handle"
    )

    assert user.username == "display_handle"
    assert database.get_user_by_username("DISPLAY_HANDLE") == user
    with pytest.raises(ValueError, match="already in use"):
        database.register_user("Another Name", "another-password", "display_handle")
    with pytest.raises(ValueError, match="Username must be"):
        database.register_user("Invalid", "invalid-password", "bad handle")


def test_existing_users_receive_unique_usernames_during_migration(tmp_path):
    """Backfill deterministic, collision-safe usernames into an older database."""
    path = tmp_path / "pre-username.db"
    with sqlite3.connect(path) as connection:
        connection.execute(
            """
            CREATE TABLE users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT '2025-01-01T00:00:00Z'
            )
            """
        )
        connection.executemany(
            "INSERT INTO users (name) VALUES (?)",
            [("Sam Lee",), ("Sam Lee",), ("123",)],
        )

    users = Database(path).list_users()

    assert [user.username for user in users] == [
        "sam-lee",
        "sam-lee-2",
        "user-123",
    ]
    assert [user.id for user in users] == [1, 2, 3]


def test_legacy_user_without_credentials_cannot_start_a_session(tmp_path):
    """Keep pre-authentication user records but refuse passwordless login."""
    path = tmp_path / "legacy.db"
    database = Database(path)
    with sqlite3.connect(path) as connection:
        connection.execute(
            "INSERT INTO users (name, username) VALUES (?, ?)",
            ("Legacy", "legacy"),
        )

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


def test_named_cli_profiles_keep_multiple_user_sessions_independent(
    tmp_path, monkeypatch
):
    """Keep separate CLI profiles logged in and revoke only the selected one."""
    database = Database(tmp_path / "profile-sessions.db")
    first_user = database.register_user("First profile", "first-password")
    second_user = database.register_user("Second profile", "second-password")
    monkeypatch.setattr(
        Path, "home", staticmethod(lambda: tmp_path / "profile-home")
    )

    first = SessionManager(database, "terminal-a")
    second = SessionManager(database, "terminal-b")
    first.login(first_user.id, "first-password")
    second.login(second_user.id, "second-password")

    assert first.session_file != second.session_file
    assert first.current_user_id() == first_user.id
    assert second.current_user_id() == second_user.id

    first.logout()

    assert first.current_user_id() is None
    assert second.current_user_id() == second_user.id


def test_cli_session_profile_is_normalized_and_rejects_path_values(
    tmp_path, monkeypatch
):
    """Normalize profile names without allowing them to control file paths."""
    database = Database(tmp_path / "profile-validation.db")
    monkeypatch.setattr(
        Path, "home", staticmethod(lambda: tmp_path / "profile-home")
    )

    assert SessionManager(database, " Work-Terminal ").profile == "work-terminal"
    with pytest.raises(ValueError, match="Session profile"):
        SessionManager(database, "../other-session")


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
