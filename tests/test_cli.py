from pathlib import Path

from media_review import format_timestamp, main


def test_cli_register_and_list_users(tmp_path, capsys, monkeypatch):
    """Persist a registered user across separate CLI invocations."""
    database_path = str(tmp_path / "cli.db")
    monkeypatch.setattr("builtins.input", lambda _prompt="": "taylor")
    monkeypatch.setattr("media_review.getpass.getpass", lambda _prompt: "taylor-password")

    assert main(["--database", database_path, "--register", "Taylor"]) == 0
    assert "Registered user 1: Taylor" in capsys.readouterr().out

    assert main(["--database", database_path, "--users"]) == 0
    assert "1: Taylor" in capsys.readouterr().out


def test_cli_without_command_keeps_menu_open_after_login(
    tmp_path, capsys, monkeypatch
):
    """Log in once from the menu, submit a review, and return to the menu."""
    from database import Database

    database_path = str(tmp_path / "interactive.db")
    home = tmp_path / "home"
    monkeypatch.setattr(Path, "home", staticmethod(lambda: home))
    monkeypatch.setattr(
        "media_review.getpass.getpass", lambda _prompt: "menu-password"
    )
    Database(database_path).register_user("Menu user", "menu-password")
    choices = iter(
        ["a", "1", "1", "0", "3", "101", "", "0", "4.5", "Nice review", "0"]
    )
    monkeypatch.setattr("builtins.input", lambda _prompt="": next(choices))

    assert main(["--database", database_path]) == 0

    output = capsys.readouterr().out
    selected_media = Database(database_path).get_media(101)
    assert selected_media is not None
    assert "Logged in as Menu user (@menu-user" in output
    assert (
        f"Selected: {selected_media.title} "
        f"[{selected_media.category}, {selected_media.release_year}]"
    ) in output
    assert "Rating must be a number from 1 to 5." in output
    assert "Review 1 submitted for media 101 (4.5/5)." in output
    assert "Goodbye." in output


def test_timestamp_displays_utc_values_as_ist():
    """Convert both Z-suffixed and older naive UTC timestamps to IST."""
    assert format_timestamp("2026-12-28T10:00:00.000Z") == (
        "28 Dec 2026, 03:30 PM IST"
    )
    assert format_timestamp("2026-12-28 10:00:00") == (
        "28 Dec 2026, 03:30 PM IST"
    )


def test_cli_reports_missing_user_with_error_exit(tmp_path, capsys):
    """Return an error status and message when a requested user is absent."""
    result = main(["--database", str(tmp_path / "cli.db"), "--user", "99"])

    assert result == 1
    assert "User 99 was not found" in capsys.readouterr().err


def test_cli_requires_login_for_reviews_and_uses_logged_in_user(
    tmp_path, capsys, monkeypatch
):
    """Require a session before reviews and attribute reviews to that session."""
    from database import Database

    database_path = str(tmp_path / "auth.db")
    home = tmp_path / "home"
    monkeypatch.setattr(Path, "home", staticmethod(lambda: home))
    monkeypatch.setattr("builtins.input", lambda _prompt="": "alex")
    monkeypatch.setattr("media_review.getpass.getpass", lambda _prompt: "alex-password")

    assert main(["--database", database_path, "--register", "Alex"]) == 0
    result = main(["--database", database_path, "--review", "101", "5", "Great"])
    assert result == 1
    assert "Log in first" in capsys.readouterr().err

    assert main(["--database", database_path, "--login", "alex"]) == 0
    assert "Logged in as Alex (@alex" in capsys.readouterr().out
    assert main(["--database", database_path, "--review", "101", "4.56", "Great"]) == 0
    assert "(4.6/5)" in capsys.readouterr().out
    assert Database(database_path).get_reviews_for_media(101)[0].rating == 4.6

    assert main(["--database", database_path, "--reviews", "101"]) == 0
    reviews_output = capsys.readouterr().out
    assert "4.6/5 | Great" in reviews_output
    assert "Average rating: 4.6 (1 reviews)" in reviews_output

    assert main(["--database", database_path, "--top-rated"]) == 0
    top_media = Database(database_path).get_media(101)
    assert top_media is not None
    assert f"{top_media.title} [movie] - 4.6/5" in capsys.readouterr().out

    assert main(["--database", database_path, "--logout"]) == 0
    assert main(["--database", database_path, "--login", "1"]) == 0
    assert "Logged in as Alex (@alex" in capsys.readouterr().out
    assert main(["--database", database_path, "--logout"]) == 0
    assert main(["--database", database_path, "--favorite", "102"]) == 1
    assert "Log in first" in capsys.readouterr().err


def test_cli_rejects_mismatched_registration_passwords(tmp_path, capsys, monkeypatch):
    """Do not create an account when password confirmation does not match."""
    from database import Database

    responses = iter(("first-password", "second-password"))
    monkeypatch.setattr("builtins.input", lambda _prompt="": "riley")
    monkeypatch.setattr("media_review.getpass.getpass", lambda _prompt: next(responses))
    database_path = str(tmp_path / "mismatch.db")

    assert main(["--database", database_path, "--register", "Riley"]) == 1
    assert "Passwords do not match" in capsys.readouterr().err
    assert Database(database_path).list_users() == []


def test_cli_catalogue_is_compact_and_details_show_full_information(
    tmp_path, capsys
):
    """Keep list output short and expose long-form details only on request."""
    from database import Database

    database_path = str(tmp_path / "catalogue.db")
    media = Database(database_path).get_media(101)
    assert media is not None

    assert main(["--database", database_path, "--list"]) == 0
    listing = capsys.readouterr().out
    assert "ID" in listing and "TYPE" in listing and "TITLE" in listing
    assert media.title in listing
    assert "Description:" not in listing
    assert "Poster URL:" not in listing

    assert main(["--database", database_path, "--details", "101"]) == 0
    details = capsys.readouterr().out
    assert f"Media 101: {media.title}" in details
    assert "Description:" in details
    assert "Average rating: Not rated (0 reviews)" in details


def test_cli_watch_prints_new_notifications_until_interrupted(
    tmp_path, capsys, monkeypatch
):
    """Show arriving notifications in the foreground watcher."""
    from database import Database
    from services import MediaReviewService

    database_path = str(tmp_path / "watch.db")
    home = tmp_path / "home"
    monkeypatch.setattr(Path, "home", staticmethod(lambda: home))
    database = Database(database_path)
    favorite_user = database.register_user("Watcher", "watcher-password")
    reviewer = database.register_user("Reviewer", "reviewer-password")
    service = MediaReviewService(database)
    service.add_favorite(favorite_user.id, 101)
    from sessions import SessionManager

    SessionManager(database).login(favorite_user.id, "watcher-password")
    waits = 0

    def wait_for_review(interval):
        """Create a review on the first poll, then stop the watcher."""
        nonlocal waits
        assert interval > 0
        waits += 1
        if waits == 1:
            service.submit_review(reviewer.id, 101, 5, "New review")
        else:
            raise KeyboardInterrupt

    monkeypatch.setattr("media_review.time.sleep", wait_for_review)

    assert main(["--database", database_path, "--watch-notifications"]) == 0
    output = capsys.readouterr().out
    watched_media = database.get_media(101)
    assert watched_media is not None
    assert f"New 5.0/5 review for {watched_media.title}." in output
    assert "Notification watcher stopped." in output


def test_cli_status_reports_missing_database_without_creating_it(tmp_path, capsys):
    """Report a missing database without creating or initializing the file."""
    database_path = tmp_path / "missing.db"

    result = main(["--database", str(database_path), "--status"])

    output = capsys.readouterr().out
    assert result == 1
    assert "database file does not exist" in output
    assert "Overall status: NOT READY" in output
    assert not database_path.exists()


def test_cli_status_checks_database_and_reports_optional_redis(
    tmp_path, capsys, monkeypatch
):
    """Report a healthy database while treating Redis downtime as optional."""
    from cache import RedisCache
    from database import Database

    database_path = tmp_path / "status.db"
    Database(database_path)
    monkeypatch.setattr(
        RedisCache,
        "check_connection",
        lambda cache: (not isinstance(cache, RedisCache), "connection refused"),
    )

    result = main(["--database", str(database_path), "--status"])

    output = capsys.readouterr().out
    assert result == 0
    assert "[OK] Database" in output
    assert "media 58/58 seeded" in output
    assert "[OPTIONAL] Redis server: connection refused" in output
    assert "Overall status: READY WITH WARNINGS" in output


def test_cli_status_reports_missing_seeded_media(tmp_path, capsys, monkeypatch):
    """Warn when an initialized database is missing a seeded media record."""
    import sqlite3

    from cache import RedisCache
    from database import Database

    database_path = tmp_path / "incomplete.db"
    Database(database_path)
    with sqlite3.connect(database_path) as connection:
        connection.execute("DELETE FROM media WHERE id = 101")
    monkeypatch.setattr(
        RedisCache,
        "check_connection",
        lambda cache: (isinstance(cache, RedisCache), "reachable"),
    )

    result = main(["--database", str(database_path), "--status"])

    output = capsys.readouterr().out
    assert result == 0
    assert "[WARN] Database" in output
    assert "media 57/58 seeded" in output
    assert "missing seeded media IDs: 101" in output
    assert "Overall status: READY WITH WARNINGS" in output


def test_cli_session_profile_selects_the_matching_login(
    tmp_path, capsys, monkeypatch
):
    """Route one-shot CLI commands through the selected session profile."""
    from database import Database
    from sessions import SessionManager

    database_path = tmp_path / "named-profile.db"
    monkeypatch.setattr(
        Path, "home", staticmethod(lambda: tmp_path / "named-profile-home")
    )
    database = Database(database_path)
    user = database.register_user("Profile user", "profile-password")
    SessionManager(database, "work-terminal").login(
        user.id, "profile-password"
    )

    result = main(
        [
            "--database",
            str(database_path),
            "--session-profile",
            "WORK-Terminal",
            "--whoami",
        ]
    )

    assert result == 0
    assert f"Logged in as {user.name}" in capsys.readouterr().out
