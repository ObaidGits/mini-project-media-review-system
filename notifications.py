"""Observer-based review notifications persisted in SQLite."""

import sqlite3
from typing import Protocol

from models import Review


class ReviewObserver(Protocol):
    def on_review_submitted(self, connection: sqlite3.Connection, review: Review) -> None:
        ...


class ReviewEventSubject:
    def __init__(self) -> None:
        self._observers: list[ReviewObserver] = []

    def attach(self, observer: ReviewObserver) -> None:
        self._observers.append(observer)

    def notify(self, connection: sqlite3.Connection, review: Review) -> None:
        for observer in tuple(self._observers):
            observer.on_review_submitted(connection, review)


class FavoriteNotificationObserver:
    def on_review_submitted(self, connection: sqlite3.Connection, review: Review) -> None:
        media = connection.execute(
            "SELECT title FROM media WHERE id = ?", (review.media_id,)
        ).fetchone()
        favorites = connection.execute(
            "SELECT user_id FROM favorites WHERE media_id = ?", (review.media_id,)
        ).fetchall()
        message = f"New {review.rating}/5 review for {media['title']}."
        connection.executemany(
            "INSERT OR IGNORE INTO notifications (user_id, review_id, message) VALUES (?, ?, ?)",
            ((favorite["user_id"], review.id, message) for favorite in favorites),
        )
