from media_review import main


def test_cli_register_and_list_users(tmp_path, capsys):
    database_path = str(tmp_path / "cli.db")

    assert main(["--database", database_path, "--register", "Taylor"]) == 0
    assert "Registered user 1: Taylor" in capsys.readouterr().out

    assert main(["--database", database_path, "--users"]) == 0
    assert "1: Taylor" in capsys.readouterr().out


def test_cli_reports_missing_user_with_error_exit(tmp_path, capsys):
    result = main(["--database", str(tmp_path / "cli.db"), "--user", "99"])

    assert result == 1
    assert "User 99 was not found" in capsys.readouterr().err
    """Persist a registered user across separate CLI invocations."""
    """Return an error status and message when a requested user is absent."""
