"""Command-line entry point for the media review application."""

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
from services import MediaReviewService
from sessions import SessionManager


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


def build_parser() -> argparse.ArgumentParser:
    """Create the parser that defines all supported CLI commands."""
    parser = argparse.ArgumentParser(
        description="A small CLI for media reviews, recommendations, and notifications."
    )
    parser.add_argument(
        "--database",
        default=os.getenv("MEDIA_REVIEW_DB", str(DEFAULT_DATABASE)),
        help="SQLite database file (default: MEDIA_REVIEW_DB or project data folder)",
    )
    commands = parser.add_mutually_exclusive_group(required=True)
    commands.add_argument("--init-db", action="store_true", help="initialize SQLite and add sample media")
    commands.add_argument(
        "--status", action="store_true", help="check Python, dependencies, Redis, and database status"
    )
    commands.add_argument("--list", action="store_true", help="list all media")
    commands.add_argument("--search", metavar="TEXT", help="search media titles")
    commands.add_argument("--register", metavar="NAME", help="register a password-protected user")
    commands.add_argument("--login", type=positive_integer, metavar="USER_ID", help="log in as a user")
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
    """Print media records in the CLI's standard display format."""
    if not media_items:
        print("No media found.")
        return
    for media in media_items:
        print(
            f"{media.id}: {media.title} [{media.category}, {media.release_year}] "
            f"- {media.description}"
        )


def _print_reviews(reviews: list[Review]) -> None:
    """Print review records in the CLI's standard display format."""
    if not reviews:
        print("No reviews found.")
        return
    for review in reviews:
        print(
            f"Review {review.id} | user {review.user_id} | media {review.media_id} | "
            f"{review.rating}/5 | {review.comment} | {review.created_at}"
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
    if not redis_package_installed or not redis_ok or not pytest_installed or database_state == "WARN":
        print("Overall status: READY WITH WARNINGS")
    else:
        print("Overall status: READY")
    return 0


def _require_session(sessions: SessionManager) -> int:
    """Return the logged-in user ID or stop a protected command."""
    user_id = sessions.current_user_id()
    if user_id is None:
        raise ValueError("Log in first with --login USER_ID.")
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
                    print(f"{notification.id}: {notification.message} [{state}]")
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
        password = getpass.getpass("Password (8 characters minimum): ")
        confirmation = getpass.getpass("Confirm password: ")
        if password != confirmation:
            raise ValueError("Passwords do not match.")
        user = service.register_user(args.register, password)
        print(f"Registered user {user.id}: {user.name}")
    elif args.login is not None:
        password = getpass.getpass("Password: ")
        sessions.login(args.login, password)
        user = service.get_user(args.login)
        if user is None:
            raise ValueError(f"User {args.login} was not found.")
        print(f"Logged in as {user.name} (user {args.login}).")
    elif args.logout:
        sessions.logout()
        print("Logged out.")
    elif args.whoami:
        user_id = _require_session(sessions)
        user = service.get_user(user_id)
        if user is None:
            raise ValueError(f"User {user_id} was not found.")
        print(f"Logged in as {user.name} (user {user_id}).")
    elif args.user is not None:
        user = service.get_user(args.user)
        if user is None:
            raise ValueError(f"User {args.user} was not found.")
        print(f"User {user.id}: {user.name} (created {user.created_at})")
    elif args.users:
        users = service.list_users()
        if not users:
            print("No users registered.")
        for user in users:
            print(f"{user.id}: {user.name} (created {user.created_at})")
    elif args.review:
        user_id = _require_session(sessions)
        media_id, rating = (positive_integer(value) for value in args.review[:2])
        review = service.submit_review(user_id, media_id, rating, args.review[2])
        print(f"Review {review.id} submitted for media {review.media_id} ({review.rating}/5).")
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
        print(
            f"Average rating: {stats['average_rating'] if stats['average_rating'] is not None else 'N/A'} "
            f"({stats['review_count']} reviews)"
        )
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
                f"{item['average_rating']:.2f}/5 ({item['review_count']} reviews)"
            )
    elif args.recommend:
        user_id = _require_session(sessions)
        recommendations = service.get_recommendations(user_id)
        for item in recommendations:
            print(
                f"{item['title']} [{item['category']}] - score {item['score']:.2f}, "
                f"{item['review_count']} reviews"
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
            print(f"{notification.id}: {notification.message} [{state}]")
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


def main(argv: Sequence[str] | None = None) -> int:
    """Parse command-line arguments and run the selected application command."""
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if args.status:
            return _run_status(args.database)
        database = Database(args.database)
        service = MediaReviewService(database)
        return _run(args, service, SessionManager(database))
    except (ValueError, OSError, sqlite3.Error) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
