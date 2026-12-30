import sqlite3

import pytest

from database import Database, DuplicateReviewError, SEED_MEDIA
from models import Movie, WebShow


def test_seeded_media_uses_factory_types(database):
    """Create the appropriate Python subclass for each seeded category."""
    media = {item.id: item for item in database.list_media()}

    assert isinstance(media[101], Movie)
    assert isinstance(media[201], WebShow)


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

    matching_media = database.search_media("action jackson")
    assert matching_media
    assert all("action jackson" in media.title.lower() for media in matching_media)
    assert [user.name for user in database.list_users()] == ["Lee"]


def test_media_and_top_rated_include_poster_url(database):
    """Expose poster URLs through catalogue and top-rated queries."""
    media = database.get_media(101)

    assert media is not None
    assert media.poster_url

    user = database.register_user("Poster User", "poster-password")
    database.submit_review(user.id, 101, 5, "Poster test")

    assert database.get_top_rated()[0]["poster_url"] == media.poster_url


def test_existing_media_is_updated_from_seed_json(tmp_path):
    """Refresh seeded fields, including poster URLs, on database reopening."""
    path = tmp_path / "seed-refresh.db"
    database = Database(path)
    with database._connection() as connection:
        connection.execute(
            "UPDATE media SET title = 'Old title', poster_url = '' WHERE id = 101"
        )

    refreshed = Database(path)
    media = refreshed.get_media(101)
    seed_media = next(item for item in SEED_MEDIA if item[0] == 101)

    assert media is not None
    assert media.title == seed_media[1]
    assert media.poster_url


def test_database_can_be_reopened_for_persistent_data(tmp_path):
    """Keep saved user data when the same SQLite file is reopened."""
    path = tmp_path / "persistent.db"
    first = Database(path)
    user = first.register_user("Pat", "pat-password")

    reopened = Database(path)

    assert reopened.get_user(user.id) == user
