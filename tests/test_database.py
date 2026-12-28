import sqlite3

import pytest

from database import Database, DuplicateReviewError
from models import Movie, Song, WebShow


def test_seeded_media_uses_factory_types(database):
    """Create the appropriate Python subclass for each seeded category."""
    media = {item.id: item for item in database.list_media()}

    assert isinstance(media[101], Movie)
    assert isinstance(media[201], WebShow)
    assert isinstance(media[301], Song)


def test_users_reviews_and_duplicate_constraint(database):
    """Trim user input and enforce one review per user/media pair."""
    user = database.register_user("  Sam  ", "sam-password")
    assert user.name == "Sam"
    assert database.get_user(user.id) == user

    review = database.submit_review(user.id, 101, 5, "  Loved it  ")
    assert review.comment == "Loved it"
    assert review.rating == 5.0
    assert database.get_rating_stats(101) == (5.0, 1)

    with pytest.raises(DuplicateReviewError):
        database.submit_review(user.id, 101, 4, "A second review")


def test_database_constraints_reject_invalid_ratings(database):
    """Reject out-of-range ratings in both service and direct SQL paths."""
    user = database.register_user("Ari", "ari-password")

    with pytest.raises(ValueError, match="number from 1 to 5"):
        database.submit_review(user.id, 101, 0, "Invalid")

    with database._connection() as connection:
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute(
                "INSERT INTO reviews (user_id, media_id, rating) VALUES (?, ?, ?)",
                (user.id, 101, 6),
            )


def test_database_rounds_fractional_ratings_before_persisting(database):
    """Store accepted fractional ratings rounded to one decimal place."""
    user = database.register_user("Rae", "rae-password")

    review = database.submit_review(user.id, 101, 4.25, "Fractional rating")

    assert review.rating == 4.3
    with database._connection() as connection:
        row = connection.execute(
            "SELECT rating, typeof(rating) AS rating_type FROM reviews WHERE id = ?",
            (review.id,),
        ).fetchone()
    assert row["rating"] == 4.3
    assert row["rating_type"] == "real"


def test_legacy_integer_rating_column_accepts_fractional_values(tmp_path):
    """Keep fractional ratings working in databases created before this change."""
    path = tmp_path / "legacy-ratings.db"
    with sqlite3.connect(path) as connection:
        connection.execute(
            """
            CREATE TABLE reviews (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL REFERENCES users(id),
                media_id INTEGER NOT NULL REFERENCES media(id),
                rating INTEGER NOT NULL CHECK (rating BETWEEN 1 AND 5),
                comment TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                UNIQUE (user_id, media_id)
            )
            """
        )

    database = Database(path)
    user = database.register_user("Legacy schema user", "legacy-password")

    review = database.submit_review(user.id, 101, 4.25, "Decimal in old schema")

    assert review.rating == 4.3
    with database._connection() as connection:
        row = connection.execute(
            "SELECT rating, typeof(rating) AS rating_type FROM reviews WHERE id = ?",
            (review.id,),
        ).fetchone()
    assert row["rating"] == 4.3
    assert row["rating_type"] == "real"


def test_media_search_and_user_listing(database):
    """Search media titles without case sensitivity and list users."""
    database.register_user("Lee", "lee-password")

    assert [media.id for media in database.search_media("clock")] == [101]
    assert [user.name for user in database.list_users()] == ["Lee"]


def test_database_can_be_reopened_for_persistent_data(tmp_path):
    """Keep saved user data when the same SQLite file is reopened."""
    path = tmp_path / "persistent.db"
    first = Database(path)
    user = first.register_user("Pat", "pat-password")

    reopened = Database(path)

    assert reopened.get_user(user.id) == user
