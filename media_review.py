"""Command-line entry point for the media review application.

This module owns argument parsing, interactive-menu presentation, and
one-operation command dispatch. Application workflows live in
``MediaReviewService``; persistence lives in ``Database``.
"""

import argparse
import getpass
import importlib.util
import math
import os
import sqlite3
import sys
import time
from pathlib import Path
from typing import Sequence

from bulk_processor import BulkReviewProcessor
from cache import RedisCache
from database import DEFAULT_DATABASE, SEED_MEDIA, Database
from models import Media, Review
from ratings import normalize_rating
from services import MediaReviewService
from sessions import (
    DEFAULT_SESSION_PROFILE,
    SessionManager,
    normalize_session_profile,
)
from time_utils import format_timestamp


def positive_integer(value: str) -> int:
    """Parse a positive integer or raise an argparse-friendly validation error."""
    try:
        parsed = int(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError("must be an integer") from error
    if parsed < 1:
        raise argparse.ArgumentTypeError("must be a positive integer")
    return parsed


def positive_seconds(value: str) -> float:
    """Parse a positive number of seconds for notification polling."""
    try:
        parsed = float(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError("must be a number") from error
    if not math.isfinite(parsed) or parsed <= 0:
        raise argparse.ArgumentTypeError("must be greater than zero")
    return parsed


def session_profile(value: str) -> str:
    """Validate a CLI session profile for argparse."""
    try:
        return normalize_session_profile(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError(str(error)) from error


def build_parser() -> argparse.ArgumentParser:
    """Create the parser that defines all supported CLI commands."""
    parser = argparse.ArgumentParser(
        description=(
            "A CLI for media reviews, recommendations, and notifications. "
            "Run without a command to open the interactive menu."
        )
    )
    parser.add_argument(
        "--database",
        default=os.getenv("MEDIA_REVIEW_DB", str(DEFAULT_DATABASE)),
        help="SQLite database file (default: MEDIA_REVIEW_DB or project data folder)",
    )
    parser.add_argument(
        "--session-profile",
        type=session_profile,
        default=os.getenv(
            "MEDIA_REVIEW_SESSION_PROFILE", DEFAULT_SESSION_PROFILE
        ),
        metavar="NAME",
        help=(
            "use an isolated CLI login profile (default: "
            "MEDIA_REVIEW_SESSION_PROFILE or 'default')"
        ),
    )
    commands = parser.add_mutually_exclusive_group()
    commands.add_argument(
        "--interactive", action="store_true", help="open the interactive menu"
    )
    commands.add_argument("--init-db", action="store_true", help="initialize SQLite and add sample media")
    commands.add_argument(
        "--status", action="store_true", help="check Python, dependencies, Redis, and database status"
    )
    commands.add_argument("--list", action="store_true", help="list all media")
    commands.add_argument("--search", metavar="TEXT", help="search media titles")
    commands.add_argument("--register", metavar="NAME", help="register a password-protected user")
    commands.add_argument(
        "--login",
        metavar="USER_ID_OR_USERNAME",
        help="log in using a user ID or username",
    )
    commands.add_argument("--logout", action="store_true", help="end the current CLI session")
    commands.add_argument("--whoami", action="store_true", help="show the logged-in user")
    commands.add_argument("--user", type=positive_integer, metavar="USER_ID", help="view a user")
    commands.add_argument("--users", action="store_true", help="list registered users")
    commands.add_argument(
        "--review", nargs=3, metavar=("MEDIA_ID", "RATING", "COMMENT"),
        help="submit a review"
    )
    commands.add_argument("--bulk-review", metavar="CSV_FILE", help="submit reviews from CSV")
    commands.add_argument("--reviews", type=positive_integer, metavar="MEDIA_ID", help="view media reviews")
    commands.add_argument(
        "--details", type=positive_integer, metavar="MEDIA_ID",
        help="show full details and rating summary for one title"
    )
    commands.add_argument(
        "--user-reviews", action="store_true", help="view the logged-in user's reviews"
    )
    commands.add_argument("--top-rated", action="store_true", help="show media ranked by rating")
    commands.add_argument("--recommend", action="store_true", help="recommend media for the logged-in user")
    commands.add_argument(
        "--favorite", type=positive_integer, metavar="MEDIA_ID",
        help="mark media as a favorite"
    )
    commands.add_argument("--notification", action="store_true", help="list the logged-in user's notifications")
    commands.add_argument(
        "--watch-notifications", action="store_true",
        help="watch for new notifications until interrupted"
    )
    parser.add_argument(
        "--poll-interval", type=positive_seconds, default=2.0,
        help="notification watcher interval in seconds (default: 2)"
    )
    commands.add_argument(
        "--read-notification", type=positive_integer, metavar="NOTIFICATION_ID",
        help="mark a notification as read"
    )
    return parser


def _print_media(media_items: list[Media]) -> None:
    """Print a compact, aligned catalogue without descriptions or poster URLs."""
    if not media_items:
        print("No media found.")
        return
    print(f"{'ID':>5}  {'TYPE':<8}  {'YEAR':>4}  TITLE")
    print("-" * 76)
    for media in media_items:
        title = media.title if len(media.title) <= 52 else f"{media.title[:49]}..."
        print(f"{media.id:>5}  {media.category:<8}  {media.release_year:>4}  {title}")


def _print_media_details(
    media: Media, rating: dict[str, float | int | None]
) -> None:
    """Print full information for one selected title and its rating summary."""
    average_rating = rating["average_rating"]
    average_text = f"{average_rating:.1f}/5" if average_rating is not None else "Not rated"
    print(f"Media {media.id}: {media.title}")
    print(f"Type: {media.category}")
    print(f"Year: {media.release_year}")
    print(f"Description: {media.description}")
    print(f"Average rating: {average_text} ({rating['review_count']} reviews)")
    if media.poster_url:
        print(f"Poster URL: {media.poster_url}")


def _print_reviews(reviews: list[Review]) -> None:
    """Print review records in the CLI's standard display format."""
    if not reviews:
        print("No reviews found.")
        return
    for review in reviews:
        print(
            f"Review {review.id} | user {review.user_id} | media {review.media_id} | "
            f"{review.rating:.1f}/5 | {review.comment} | "
            f"{format_timestamp(review.created_at)}"
        )


def _inspect_database(path: Path) -> tuple[str, str]:
    """Check database integrity, schema, record counts, and seeded media read-only."""
    if not path.is_file():
        return "FAIL", f"database file does not exist: {path} (run --init-db)"

    connection: sqlite3.Connection | None = None
    try:
        connection = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
        integrity = connection.execute("PRAGMA quick_check").fetchone()[0]
        if integrity != "ok":
            return "FAIL", f"SQLite integrity check failed: {integrity}"

        tables = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }
        required_tables = {
            "users", "user_credentials", "sessions", "media",
            "reviews", "favorites", "notifications",
        }
        missing_tables = sorted(required_tables - tables)
        if missing_tables:
            return "FAIL", f"missing tables: {', '.join(missing_tables)}"

        counts = {
            table: connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            for table in sorted(required_tables)
        }
        active_sessions = connection.execute(
            "SELECT COUNT(*) FROM sessions WHERE expires_at > ?", (int(time.time()),)
        ).fetchone()[0]
        category_counts = {
            row[0]: row[1]
            for row in connection.execute(
                "SELECT category, COUNT(*) FROM media GROUP BY category"
            )
        }
        seeded_ids = {item[0] for item in SEED_MEDIA}
        present_seeded_ids = {
            row[0]
            for row in connection.execute(
                "SELECT id FROM media WHERE id IN ({})".format(
                    ",".join("?" for _ in seeded_ids)
                ),
                tuple(sorted(seeded_ids)),
            )
        }
        missing_seeded_ids = sorted(seeded_ids - present_seeded_ids)
        state = "WARN" if missing_seeded_ids else "OK"
        detail = (
            f"integrity ok; tables complete; media {len(present_seeded_ids)}/"
            f"{len(seeded_ids)} seeded "
            f"(movie={category_counts.get('movie', 0)}, "
            f"web_show={category_counts.get('web_show', 0)}, "
            f"song={category_counts.get('song', 0)}); "
            f"users={counts['users']} ({counts['user_credentials']} with passwords), "
            f"reviews={counts['reviews']}, "
            f"favorites={counts['favorites']}, notifications={counts['notifications']}, "
            f"active sessions={active_sessions}"
        )
        if missing_seeded_ids:
            detail += f"; missing seeded media IDs: {', '.join(map(str, missing_seeded_ids))}"
        return state, detail
    except (OSError, sqlite3.Error, ValueError) as error:
        return "FAIL", f"cannot read database: {error}"
    finally:
        if connection is not None:
            connection.close()


def _run_status(database_path: str) -> int:
    """Print runtime, dependency, Redis, and database checks with an exit status."""
    python_ok = sys.version_info >= (3, 10)
    print(
        f"[{'OK' if python_ok else 'FAIL'}] Python: "
        f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
        f"{' (requires 3.10+)' if not python_ok else ''}"
    )
    print(f"[OK] SQLite runtime: {sqlite3.sqlite_version}")

    redis_package_installed = importlib.util.find_spec("redis") is not None
    print(
        f"[{'OK' if redis_package_installed else 'OPTIONAL'}] redis-py: "
        f"{'installed' if redis_package_installed else 'not installed; caching disabled'}"
    )
    pytest_installed = importlib.util.find_spec("pytest") is not None
    print(
        f"[{'OK' if pytest_installed else 'OPTIONAL'}] pytest: "
        f"{'installed' if pytest_installed else 'not installed; tests cannot run'}"
    )
    web_dependencies = ("fastapi", "uvicorn", "httpx", "streamlit")
    web_dependencies_installed = True
    for package in web_dependencies:
        installed = importlib.util.find_spec(package) is not None
        web_dependencies_installed = web_dependencies_installed and installed
        print(
            f"[{'OK' if installed else 'OPTIONAL'}] {package}: "
            f"{'installed' if installed else 'not installed; web app unavailable'}"
        )

    redis_ok, redis_detail = RedisCache().check_connection()
    print(
        f"[{'OK' if redis_ok else 'OPTIONAL'}] Redis server: "
        f"{redis_detail if redis_ok else redis_detail + '; SQLite fallback remains available'}"
    )

    database_state, database_detail = _inspect_database(Path(database_path))
    print(f"[{database_state}] Database ({database_path}): {database_detail}")

    required_checks_ok = python_ok and database_state != "FAIL"
    if not required_checks_ok:
        print("Overall status: NOT READY")
        return 1
    if (
        not redis_package_installed
        or not redis_ok
        or not pytest_installed
        or not web_dependencies_installed
        or database_state == "WARN"
    ):
        print("Overall status: READY WITH WARNINGS")
    else:
        print("Overall status: READY")
    return 0


def _require_session(sessions: SessionManager) -> int:
    """Return the logged-in user ID or stop a protected command."""
    user_id = sessions.current_user_id()
    if user_id is None:
        raise ValueError("Log in first with --login USER_ID_OR_USERNAME.")
    return user_id


def _watch_notifications(
    service: MediaReviewService, user_id: int, poll_interval: float
) -> int:
    """Print new notifications as they arrive until the user presses Ctrl+C."""
    current = service.get_notifications(user_id)
    last_seen_id = max((notification.id for notification in current), default=0)
    print(f"Watching for new notifications every {poll_interval:g} seconds. Press Ctrl+C to stop.")
    try:
        while True:
            time.sleep(poll_interval)
            for notification in reversed(service.get_notifications(user_id)):
                if notification.id > last_seen_id:
                    state = "read" if notification.is_read else "unread"
                    print(
                        f"{notification.id}: {notification.message} [{state}] | "
                        f"{format_timestamp(notification.created_at)}"
                    )
                    last_seen_id = notification.id
    except KeyboardInterrupt:
        print("Notification watcher stopped.")
    return 0


def _run(args: argparse.Namespace, service: MediaReviewService, sessions: SessionManager) -> int:
    """Dispatch the selected CLI operation and print its result."""
    if args.init_db:
        print(f"Database initialized at {Path(args.database)} with sample media.")
    elif args.list:
        _print_media(service.list_media())
    elif args.search is not None:
        _print_media(service.search_media(args.search))
    elif args.register is not None:
        username = input("Username (3-32 characters): ").strip()
        password = getpass.getpass("Password (8 characters minimum): ")
        confirmation = getpass.getpass("Confirm password: ")
        if password != confirmation:
            raise ValueError("Passwords do not match.")
        user = service.register_user(args.register, password, username)
        print(f"Registered user {user.id}: {user.name} (@{user.username})")
    elif args.login is not None:
        identifier = args.login.strip()
        if not identifier:
            raise ValueError("Enter a user ID or username.")
        if identifier.isascii() and identifier.isdigit():
            user = service.get_user(int(identifier))
        else:
            user = service.get_user_by_username(identifier)
        if user is None:
            raise ValueError(f"Account '{identifier}' was not found.")
        password = getpass.getpass("Password: ")
        sessions.login(user.id, password)
        print(f"Logged in as {user.name} (@{user.username}, user {user.id}).")
    elif args.logout:
        sessions.logout()
        print("Logged out.")
    elif args.whoami:
        user_id = _require_session(sessions)
        user = service.get_user(user_id)
        if user is None:
            raise ValueError(f"User {user_id} was not found.")
        print(f"Logged in as {user.name} (@{user.username}, user {user_id}).")
    elif args.user is not None:
        user = service.get_user(args.user)
        if user is None:
            raise ValueError(f"User {args.user} was not found.")
        print(
            f"User {user.id}: {user.name} (@{user.username}) "
            f"(created {format_timestamp(user.created_at)})"
        )
    elif args.users:
        users = service.list_users()
        if not users:
            print("No users registered.")
        for user in users:
            print(
                f"{user.id}: {user.name} (@{user.username}) "
                f"(created {format_timestamp(user.created_at)})"
            )
    elif args.review:
        user_id = _require_session(sessions)
        media_id = positive_integer(args.review[0])
        rating = normalize_rating(args.review[1])
        review = service.submit_review(user_id, media_id, rating, args.review[2])
        print(
            f"Review {review.id} submitted for media {review.media_id} "
            f"({review.rating:.1f}/5)."
        )
    elif args.bulk_review:
        user_id = _require_session(sessions)
        result = BulkReviewProcessor(service).process_file(args.bulk_review, user_id)
        print(
            f"Bulk review summary: {result.successful} successful, "
            f"{result.failed} failed, {result.skipped} skipped."
        )
        for failure in result.failures:
            print(f"Row {failure.row_number}: {failure.reason}", file=sys.stderr)
        return 1 if result.failed else 0
    elif args.reviews is not None:
        if service.get_media(args.reviews) is None:
            raise ValueError(f"Media item {args.reviews} was not found.")
        _print_reviews(service.get_reviews_for_media(args.reviews))
        stats = service.get_media_rating(args.reviews)
        average_rating = stats["average_rating"]
        average_text = f"{average_rating:.1f}" if average_rating is not None else "N/A"
        print(
            f"Average rating: {average_text} ({stats['review_count']} reviews)"
        )
    elif args.details is not None:
        media = service.get_media(args.details)
        if media is None:
            raise ValueError(f"Media item {args.details} was not found.")
        _print_media_details(media, service.get_media_rating(args.details))
    elif args.user_reviews:
        user_id = _require_session(sessions)
        _print_reviews(service.get_reviews_by_user(user_id))
    elif args.top_rated:
        items = service.get_top_rated()
        if not items:
            print("No rated media found.")
        for item in items:
            print(
                f"{item['title']} [{item['category']}] - "
                f"{item['average_rating']:.1f}/5 ({item['review_count']} reviews)"
            )
    elif args.recommend:
        user_id = _require_session(sessions)
        recommendations = service.get_recommendations(user_id)
        for item in recommendations:
            poster_text = (
                f" | Poster: {item['poster_url']}" if item.get("poster_url") else ""
            )
            print(
                f"{item['title']} [{item['category']}] - score {item['score']:.1f}, "
                f"{item['review_count']} reviews{poster_text}"
            )
        if not recommendations:
            print("No recommendations yet; more reviews may be needed.")
    elif args.favorite:
        user_id = _require_session(sessions)
        added = service.add_favorite(user_id, args.favorite)
        print("Favorite saved." if added else "Media was already a favorite.")
    elif args.notification:
        user_id = _require_session(sessions)
        notifications = service.get_notifications(user_id)
        if not notifications:
            print("No notifications found.")
        for notification in notifications:
            state = "read" if notification.is_read else "unread"
            print(
                f"{notification.id}: {notification.message} [{state}] | "
                f"{format_timestamp(notification.created_at)}"
            )
    elif args.watch_notifications:
        user_id = _require_session(sessions)
        return _watch_notifications(service, user_id, args.poll_interval)
    elif args.read_notification is not None:
        user_id = _require_session(sessions)
        if service.mark_notification_read(args.read_notification, user_id):
            print(f"Notification {args.read_notification} marked as read.")
        else:
            raise ValueError(f"Notification {args.read_notification} was not found.")
    return 0


def _read_menu_integer(prompt: str) -> int:
    """Keep prompting until the user enters a positive integer."""
    while True:
        try:
            return positive_integer(input(prompt))
        except argparse.ArgumentTypeError as error:
            print(f"Please enter a positive integer: {error}")


def _read_menu_rating() -> float:
    """Keep prompting until a rating in range can be rounded to one decimal."""
    while True:
        try:
            return normalize_rating(input("Rating (1–5): ").strip())
        except ValueError as error:
            print(error)


def _run_menu_command(
    parser: argparse.ArgumentParser,
    database_path: str,
    poll_interval: float,
    service: MediaReviewService,
    sessions: SessionManager,
    **options: object,
) -> int:
    """Run one menu-selected operation through the normal CLI dispatcher."""
    args = parser.parse_args(["--database", database_path])
    args.poll_interval = poll_interval
    for name, value in options.items():
        setattr(args, name, value)
    try:
        if args.status:
            return _run_status(args.database)
        return _run(args, service, sessions)
    except (ValueError, OSError, sqlite3.Error) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1


def _run_account_menu(
    parser: argparse.ArgumentParser,
    database_path: str,
    poll_interval: float,
    service: MediaReviewService,
    sessions: SessionManager,
) -> None:
    """Show login, registration, and logout actions inside interactive mode."""
    while True:
        print("\nAccount")
        print("  1. Log in or switch account")
        print("  2. Register account")
        print("  3. Show current account")
        print("  4. List accounts")
        print("  5. Log out")
        print("  0. Back to main menu")
        choice = input("Choose an account option: ").strip().lower()
        if choice == "0":
            return
        if choice == "1":
            identifier = input("User ID or username: ").strip()
            _run_menu_command(
                parser,
                database_path,
                poll_interval,
                service,
                sessions,
                login=identifier,
            )
        elif choice == "2":
            name = input("Name for the new account: ").strip()
            _run_menu_command(
                parser, database_path, poll_interval, service, sessions, register=name
            )
        elif choice == "3":
            _run_menu_command(
                parser, database_path, poll_interval, service, sessions, whoami=True
            )
        elif choice == "4":
            _run_menu_command(
                parser, database_path, poll_interval, service, sessions, users=True
            )
        elif choice == "5":
            _run_menu_command(
                parser, database_path, poll_interval, service, sessions, logout=True
            )
        else:
            print("Choose 1–5 or 0.")


def _run_interactive(
    database_path: str,
    service: MediaReviewService,
    sessions: SessionManager,
    poll_interval: float,
) -> int:
    """Keep the CLI open and return to the menu after each selected action."""
    parser = build_parser()
    print(f"Media Review System (session profile: {sessions.profile})")
    while True:
        try:
            user_id = sessions.current_user_id()
            user = service.get_user(user_id) if user_id is not None else None
            if user is None:
                print("\nNot logged in")
            else:
                print(f"\nLogged in as {user.name} (@{user.username}, user {user.id})")

            print("  1. Browse all media")
            print("  2. Search titles")
            print("  3. Submit a review")
            print("  4. Import reviews from CSV")
            print("  5. View reviews for a title")
            print("  6. View my reviews")
            print("  7. View top-rated media")
            print("  8. Get recommendations")
            print("  9. Add a favorite")
            print(" 10. View notifications")
            print(" 11. Mark a notification as read")
            print(" 12. Watch notifications")
            print(" 13. View media details")
            print("  A. Account options")
            print("  S. Project status")
            print("  0. Quit")
            choice = input("Choose an option: ").strip().lower()

            if choice == "0":
                print("Goodbye.")
                return 0
            if (
                choice in {"3", "4", "6", "8", "9", "10", "11", "12"}
                and sessions.current_user_id() is None
            ):
                print("Log in through Account options to use that feature.")
                continue
            if choice == "a":
                _run_account_menu(
                    parser, database_path, poll_interval, service, sessions
                )
            elif choice == "s":
                _run_menu_command(
                    parser, database_path, poll_interval, service, sessions, status=True
                )
            elif choice == "1":
                _run_menu_command(
                    parser, database_path, poll_interval, service, sessions, list=True
                )
            elif choice == "2":
                query = input("Title search: ").strip()
                if query:
                    _run_menu_command(
                        parser, database_path, poll_interval, service, sessions,
                        search=query,
                    )
                else:
                    print("Enter a title or part of a title to search.")
            elif choice == "3":
                _run_menu_command(
                    parser, database_path, poll_interval, service, sessions, list=True
                )
                media_id = _read_menu_integer("Media ID: ")
                media = service.get_media(media_id)
                if media is None:
                    print(f"Media item {media_id} was not found.")
                    continue
                print(f"Selected: {media.title} [{media.category}, {media.release_year}]")
                confirmation = input("Continue with this title? [Y/n]: ").strip().lower()
                if confirmation in {"", "y", "yes"}:
                    rating = _read_menu_rating()
                    comment = input("Comment: ")
                    _run_menu_command(
                        parser, database_path, poll_interval, service, sessions,
                        review=[str(media_id), str(rating), comment],
                    )
                elif confirmation not in {"n", "no"}:
                    print("Enter Y or N; review cancelled.")
            elif choice == "4":
                file_path = input("CSV file path: ").strip()
                if file_path:
                    _run_menu_command(
                        parser, database_path, poll_interval, service, sessions,
                        bulk_review=file_path,
                    )
                else:
                    print("Enter a CSV file path.")
            elif choice == "5":
                media_id = _read_menu_integer("Media ID: ")
                _run_menu_command(
                    parser, database_path, poll_interval, service, sessions,
                    reviews=media_id,
                )
            elif choice == "6":
                _run_menu_command(
                    parser, database_path, poll_interval, service, sessions,
                    user_reviews=True,
                )
            elif choice == "7":
                _run_menu_command(
                    parser, database_path, poll_interval, service, sessions,
                    top_rated=True,
                )
            elif choice == "8":
                _run_menu_command(
                    parser, database_path, poll_interval, service, sessions,
                    recommend=True,
                )
            elif choice == "9":
                media_id = _read_menu_integer("Media ID to favorite: ")
                _run_menu_command(
                    parser, database_path, poll_interval, service, sessions,
                    favorite=media_id,
                )
            elif choice == "10":
                _run_menu_command(
                    parser, database_path, poll_interval, service, sessions,
                    notification=True,
                )
            elif choice == "11":
                notification_id = _read_menu_integer("Notification ID: ")
                _run_menu_command(
                    parser, database_path, poll_interval, service, sessions,
                    read_notification=notification_id,
                )
            elif choice == "12":
                _run_menu_command(
                    parser, database_path, poll_interval, service, sessions,
                    watch_notifications=True,
                )
            elif choice == "13":
                media_id = _read_menu_integer("Media ID: ")
                _run_menu_command(
                    parser, database_path, poll_interval, service, sessions,
                    details=media_id,
                )
            else:
                print("Choose an option from the menu.")
        except KeyboardInterrupt:
            print("\nAction cancelled; returning to the menu.")
        except EOFError:
            print("\nGoodbye.")
            return 0
        except (ValueError, OSError, sqlite3.Error) as error:
            print(f"Error: {error}", file=sys.stderr)
            return 1


def _has_operation(args: argparse.Namespace) -> bool:
    """Return whether the user selected a one-shot CLI operation."""
    return any(
        (
            args.init_db,
            args.status,
            args.list,
            args.search is not None,
            args.register is not None,
            args.login is not None,
            args.logout,
            args.whoami,
            args.user is not None,
            args.users,
            args.review is not None,
            args.bulk_review is not None,
            args.reviews is not None,
            args.details is not None,
            args.user_reviews,
            args.top_rated,
            args.recommend,
            args.favorite is not None,
            args.notification,
            args.watch_notifications,
            args.read_notification is not None,
        )
    )


def main(argv: Sequence[str] | None = None) -> int:
    """Parse arguments and run one selected command or the interactive menu.

    One-shot flags construct the application and perform exactly one requested
    operation. With no operation flag, the interactive menu stays open until
    the user chooses Exit.
    """
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if args.status:
            return _run_status(args.database)
        database = Database(args.database)
        service = MediaReviewService(database)
        sessions = SessionManager(database, args.session_profile)
        if args.interactive or not _has_operation(args):
            return _run_interactive(
                args.database, service, sessions, args.poll_interval
            )
        return _run(args, service, sessions)
    except (ValueError, OSError, sqlite3.Error) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
