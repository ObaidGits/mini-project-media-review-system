"""Command-line entry point for the media review application."""

import argparse
import os
import sqlite3
import sys
from pathlib import Path
from typing import Sequence

from bulk_processor import BulkReviewProcessor
from database import DEFAULT_DATABASE, Database
from models import Media, Review
from services import MediaReviewService


def positive_integer(value: str) -> int:
    try:
        parsed = int(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError("must be an integer") from error
    if parsed < 1:
        raise argparse.ArgumentTypeError("must be a positive integer")
    return parsed


def build_parser() -> argparse.ArgumentParser:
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
    commands.add_argument("--list", action="store_true", help="list all media")
    commands.add_argument("--search", metavar="TEXT", help="search media titles")
    commands.add_argument("--register", metavar="NAME", help="register a user")
    commands.add_argument("--user", type=positive_integer, metavar="USER_ID", help="view a user")
    commands.add_argument("--users", action="store_true", help="list registered users")
    commands.add_argument(
        "--review", nargs=4, metavar=("USER_ID", "MEDIA_ID", "RATING", "COMMENT"),
        help="submit a review"
    )
    commands.add_argument("--bulk-review", metavar="CSV_FILE", help="submit reviews from CSV")
    commands.add_argument("--reviews", type=positive_integer, metavar="MEDIA_ID", help="view media reviews")
    commands.add_argument(
        "--user-reviews", type=positive_integer, metavar="USER_ID", help="view a user's reviews"
    )
    commands.add_argument("--top-rated", action="store_true", help="show media ranked by rating")
    commands.add_argument(
        "--recommend", type=positive_integer, metavar="USER_ID", help="recommend media for a user"
    )
    commands.add_argument(
        "--favorite", nargs=2, type=positive_integer, metavar=("USER_ID", "MEDIA_ID"),
        help="mark media as a favorite"
    )
    commands.add_argument(
        "--notification", type=positive_integer, metavar="USER_ID", help="list a user's notifications"
    )
    commands.add_argument(
        "--read-notification", type=positive_integer, metavar="NOTIFICATION_ID",
        help="mark a notification as read"
    )
    return parser


def _print_media(media_items: list[Media]) -> None:
    if not media_items:
        print("No media found.")
        return
    for media in media_items:
        print(
            f"{media.id}: {media.title} [{media.category}, {media.release_year}] "
            f"- {media.description}"
        )


def _print_reviews(reviews: list[Review]) -> None:
    if not reviews:
        print("No reviews found.")
        return
    for review in reviews:
        print(
            f"Review {review.id} | user {review.user_id} | media {review.media_id} | "
            f"{review.rating}/5 | {review.comment} | {review.created_at}"
        )


def _run(args: argparse.Namespace, service: MediaReviewService) -> int:
    if args.init_db:
        print(f"Database initialized at {Path(args.database)} with sample media.")
    elif args.list:
        _print_media(service.list_media())
    elif args.search is not None:
        _print_media(service.search_media(args.search))
    elif args.register is not None:
        user = service.register_user(args.register)
        print(f"Registered user {user.id}: {user.name}")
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
        user_id, media_id, rating = (positive_integer(value) for value in args.review[:3])
        review = service.submit_review(user_id, media_id, rating, args.review[3])
        print(f"Review {review.id} submitted for media {review.media_id} ({review.rating}/5).")
    elif args.bulk_review:
        result = BulkReviewProcessor(service).process_file(args.bulk_review)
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
    elif args.user_reviews is not None:
        if service.get_user(args.user_reviews) is None:
            raise ValueError(f"User {args.user_reviews} was not found.")
        _print_reviews(service.get_reviews_by_user(args.user_reviews))
    elif args.top_rated:
        items = service.get_top_rated()
        if not items:
            print("No rated media found.")
        for item in items:
            print(
                f"{item['title']} [{item['category']}] - "
                f"{item['average_rating']:.2f}/5 ({item['review_count']} reviews)"
            )
    elif args.recommend is not None:
        recommendations = service.get_recommendations(args.recommend)
        for item in recommendations:
            print(
                f"{item['title']} [{item['category']}] - score {item['score']:.2f}, "
                f"{item['review_count']} reviews"
            )
        if not recommendations:
            print("No recommendations yet; more reviews may be needed.")
    elif args.favorite:
        added = service.add_favorite(*args.favorite)
        print("Favorite saved." if added else "Media was already a favorite.")
    elif args.notification is not None:
        notifications = service.get_notifications(args.notification)
        if not notifications:
            print("No notifications found.")
        for notification in notifications:
            state = "read" if notification.is_read else "unread"
            print(f"{notification.id}: {notification.message} [{state}]")
    elif args.read_notification is not None:
        if service.mark_notification_read(args.read_notification):
            print(f"Notification {args.read_notification} marked as read.")
        else:
            raise ValueError(f"Notification {args.read_notification} was not found.")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        database = Database(args.database)
        return _run(args, MediaReviewService(database))
    except (ValueError, OSError, sqlite3.Error) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
    """Parse a positive integer or raise an argparse-friendly validation error."""
    """Create the parser that defines all supported CLI commands."""
    """Print media records in the CLI's standard display format."""
    """Print review records in the CLI's standard display format."""
    """Dispatch the selected CLI operation and print its result."""
    """Parse command-line arguments and run the selected application command."""
