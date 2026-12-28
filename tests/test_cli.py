from media_review import main


def test_cli_register_and_list_users(tmp_path, capsys):
    """Persist a registered user across separate CLI invocations."""
    database_path = str(tmp_path / "cli.db")

    assert main(["--database", database_path, "--register", "Taylor"]) == 0
    assert "Registered user 1: Taylor" in capsys.readouterr().out

    assert main(["--database", database_path, "--users"]) == 0
    assert "1: Taylor" in capsys.readouterr().out


def test_cli_reports_missing_user_with_error_exit(tmp_path, capsys):
    """Return an error status and message when a requested user is absent."""
    result = main(["--database", str(tmp_path / "cli.db"), "--user", "99"])

    assert result == 1
    assert "User 99 was not found" in capsys.readouterr().err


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
        RedisCache, "check_connection", lambda self: (False, "connection refused")
    )

    result = main(["--database", str(database_path), "--status"])

    output = capsys.readouterr().out
    assert result == 0
    assert "[OK] Database" in output
    assert "media 9/9 seeded" in output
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
        RedisCache, "check_connection", lambda self: (True, "reachable")
    )

    result = main(["--database", str(database_path), "--status"])

    output = capsys.readouterr().out
    assert result == 0
    assert "[WARN] Database" in output
    assert "media 8/9 seeded" in output
    assert "missing seeded media IDs: 101" in output
    assert "Overall status: READY WITH WARNINGS" in output
