"""Observer-based review notifications persisted in SQLite.

The review subject calls observers from inside the review transaction.
This keeps notification creation tied to the review: if notification insertion
fails, the database transaction rolls back both the review and notifications.
"""

import sqlite3
from typing import Protocol

from models import Review


class ReviewObserver(Protocol):
    """Define the callback implemented by review-submission observers."""

    def on_review_submitted(self, connection: sqlite3.Connection, review: Review) -> None:
        """Handle a new review using the database transaction connection."""
        ...


class ReviewEventSubject:
    """Keep observers and notify them when a review is submitted."""

    def __init__(self) -> None:
        """Start with no observers attached."""
        self._observers: list[ReviewObserver] = []

    def attach(self, observer: ReviewObserver) -> None:
        """Register an observer to receive future review events."""
        self._observers.append(observer)

    def notify(self, connection: sqlite3.Connection, review: Review) -> None:
        """Send a review event to each registered observer."""
        for observer in tuple(self._observers):
            observer.on_review_submitted(connection, review)


class FavoriteNotificationObserver:
    """Save a notification for each user who favorited the reviewed media.

    ``INSERT OR IGNORE`` prevents duplicate notification rows for the same
    user/review pair, while the review transaction still provides atomicity.
    """

    def on_review_submitted(self, connection: sqlite3.Connection, review: Review) -> None:
        """Insert favorite users' notifications in the review transaction."""
        media = connection.execute(
            "SELECT title FROM media WHERE id = ?", (review.media_id,)
        ).fetchone()
        favorites = connection.execute(
            "SELECT user_id FROM favorites WHERE media_id = ?", (review.media_id,)
        ).fetchall()
        message = f"New {review.rating:.1f}/5 review for {media['title']}."
        connection.executemany(
            "INSERT OR IGNORE INTO notifications (user_id, review_id, message) VALUES (?, ?, ?)",
            ((favorite["user_id"], review.id, message) for favorite in favorites),
        )
