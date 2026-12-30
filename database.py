"""SQLite schema and explicit database operations.

Each public operation opens a separate configured connection. SQLite is the
source of truth for users, media, reviews, favorites, sessions, and
notifications; callers should use these methods instead of embedding SQL in
CLI or web presentation code.
"""

import json
import re
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Callable, Generator

from models import Media, MediaFactory, Notification, Review, User
from passwords import hash_password, verify_password
from ratings import normalize_rating

DEFAULT_DATABASE = Path(__file__).parent / "data" / "media_reviews.db"
SEED_MEDIA_JSON = Path(__file__).parent / "data" / "medias.json"
DEFAULT_SONG_POSTER = (
    "https://encrypted-tbn0.gstatic.com/images?q=tbn:"
    "ANd9GcStttmtLEOLTaLJYjHAlnInkghBn181DBNHADLXGbre9dE_Rb9f1wYsr0c&s=10"
)

_CATEGORY_MAP = {
    "movie": "movie",
    "series": "web_show",
    "web_show": "web_show",
    "webshow": "web_show",
    "song": "song",
}
_CATEGORY_ID_BASE = {"movie": 100, "web_show": 200, "song": 300}
USERNAME_PATTERN = re.compile(r"[a-z][a-z0-9._-]{2,31}\Z")


def normalize_username(value: str) -> str:
    """Validate a username and return its case-insensitive canonical form."""
    username = value.strip().lower()
    if not USERNAME_PATTERN.fullmatch(username):
        raise ValueError(
            "Username must be 3–32 characters, start with a letter, and contain "
            "only letters, numbers, dots, underscores, or hyphens."
        )
    return username


def _username_base(name: str) -> str:
    """Create a valid readable username base from a display name."""
    base = re.sub(r"[^a-z0-9._-]+", "-", name.casefold()).strip("._-")
    if not base or not base[0].isalpha():
        base = f"user-{base}" if base else "user"
    if len(base) < 3:
        base = f"{base}-user"
    return base[:32]


def _username_with_suffix(base: str, suffix: str) -> str:
    """Add a uniqueness suffix without exceeding the username length limit."""
    suffix_text = f"-{suffix}"
    return f"{base[: 32 - len(suffix_text)]}{suffix_text}"


def load_seed_media(path: str | Path = SEED_MEDIA_JSON) -> list[tuple]:
    """Load and normalize project-compatible media records from JSON."""
    seed_path = Path(path)
    with seed_path.open("r", encoding="utf-8") as file:
        raw_items = json.load(file)

    if not isinstance(raw_items, list):
        raise ValueError(f"Seed media JSON must contain a list: {seed_path}")

    normalized: list[tuple] = []
    category_counts: dict[str, int] = {}
    seen_ids: set[str] = set()

    for raw_item in raw_items:
        if not isinstance(raw_item, dict):
            continue

        raw_category = str(
            raw_item.get("category", raw_item.get("Type", ""))
        ).strip().lower()
        category = _CATEGORY_MAP.get(raw_category)
        title = str(raw_item.get("title", raw_item.get("Title", ""))).strip()
        raw_year = raw_item.get(
            "release_year", raw_item.get("Year", raw_item.get("year"))
        )
        description = str(
            raw_item.get("description", raw_item.get("Plot", ""))
        ).strip()
        poster_url = str(
            raw_item.get("poster", raw_item.get("Poster", ""))
        ).strip()
        external_id = str(
            raw_item.get("imdb_id", raw_item.get("imdbID", ""))
        ).strip()

        if category is None or not title:
            continue
        if external_id and external_id in seen_ids:
            continue

        try:
            release_year = int(str(raw_year).strip().split("-", 1)[0])
        except (TypeError, ValueError):
            continue

        if release_year <= 0:
            continue
        if description in {"", "N/A"}:
            description = "No description available."
        if poster_url == "N/A":
            poster_url = ""
        if category == "song" and not poster_url:
            poster_url = DEFAULT_SONG_POSTER

        category_counts[category] = category_counts.get(category, 0) + 1
        media_id = _CATEGORY_ID_BASE[category] + category_counts[category]
        normalized.append(
            (media_id, title, category, description, release_year, poster_url)
        )
        if external_id:
            seen_ids.add(external_id)

    return normalized


SEED_MEDIA = load_seed_media()


class DuplicateReviewError(ValueError):
    """Raised when a user already reviewed the same media item."""


class Database:
    """Create and query the application's SQLite database.

    Initialization is idempotent: it creates missing tables and indexes and
    inserts seed media only when those IDs do not already exist.
    """

    def __init__(self, path: str | Path = DEFAULT_DATABASE) -> None:
        """Select the SQLite file and ensure its schema and sample media exist."""
        self.path = Path(path)
        self.initialize()

    @contextmanager
    def _connection(self) -> Generator[sqlite3.Connection, None, None]:
        """Open a configured SQLite connection and close it after the operation."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(self.path, timeout=10)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA busy_timeout = 10000")
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    def initialize(self) -> None:
        """Create tables and indexes, then insert any missing sample media.

        WAL mode improves concurrent CLI/API reads and writes, while foreign-key
        enforcement and per-operation transactions keep related records valid.
        """
        with self._connection() as connection:
            connection.execute("PRAGMA journal_mode = WAL")
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL CHECK (length(trim(name)) > 0),
                    username TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
                );

                CREATE TABLE IF NOT EXISTS user_credentials (
                    user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
                    password_salt TEXT NOT NULL,
                    password_hash TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS sessions (
                    token_hash TEXT PRIMARY KEY,
                    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    expires_at INTEGER NOT NULL
                );

                CREATE TABLE IF NOT EXISTS media (
                    id INTEGER PRIMARY KEY,
                    title TEXT NOT NULL,
                    category TEXT NOT NULL CHECK (category IN ('movie', 'web_show', 'song')),
                    description TEXT NOT NULL,
                    release_year INTEGER NOT NULL CHECK (release_year > 0),
                    poster_url TEXT NOT NULL DEFAULT ''
                );

                CREATE TABLE IF NOT EXISTS reviews (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    media_id INTEGER NOT NULL REFERENCES media(id) ON DELETE CASCADE,
                    rating REAL NOT NULL CHECK (rating BETWEEN 1 AND 5),
                    comment TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
                    UNIQUE (user_id, media_id)
                );

                CREATE TABLE IF NOT EXISTS favorites (
                    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    media_id INTEGER NOT NULL REFERENCES media(id) ON DELETE CASCADE,
                    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
                    PRIMARY KEY (user_id, media_id)
                );

                CREATE TABLE IF NOT EXISTS notifications (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    review_id INTEGER NOT NULL REFERENCES reviews(id) ON DELETE CASCADE,
                    message TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
                    is_read INTEGER NOT NULL DEFAULT 0 CHECK (is_read IN (0, 1)),
                    UNIQUE (user_id, review_id)
                );

                CREATE INDEX IF NOT EXISTS idx_reviews_media_id ON reviews(media_id);
                CREATE INDEX IF NOT EXISTS idx_reviews_user_id ON reviews(user_id);
                CREATE INDEX IF NOT EXISTS idx_notifications_user_read
                    ON notifications(user_id, is_read);
                CREATE INDEX IF NOT EXISTS idx_sessions_user_id ON sessions(user_id);
                """
            )
            user_columns = {
                row["name"]
                for row in connection.execute("PRAGMA table_info(users)").fetchall()
            }
            if "username" not in user_columns:
                connection.execute("ALTER TABLE users ADD COLUMN username TEXT")
            used_usernames: set[str] = set()
            for user_row in connection.execute(
                "SELECT id, name, username FROM users ORDER BY id"
            ).fetchall():
                username = user_row["username"]
                try:
                    username = normalize_username(username) if username else ""
                except ValueError:
                    username = ""
                if not username or username.casefold() in used_usernames:
                    base = _username_base(user_row["name"])
                    username = base
                    suffix = user_row["id"]
                    while username.casefold() in used_usernames:
                        username = _username_with_suffix(base, suffix)
                        suffix += 1
                connection.execute(
                    "UPDATE users SET username = ? WHERE id = ?",
                    (username, user_row["id"]),
                )
                used_usernames.add(username.casefold())
            connection.execute(
                "CREATE UNIQUE INDEX IF NOT EXISTS idx_users_username "
                "ON users(username COLLATE NOCASE)"
            )
            connection.executescript(
                """
                CREATE TRIGGER IF NOT EXISTS users_username_required_insert
                BEFORE INSERT ON users
                WHEN NEW.username IS NULL OR length(trim(NEW.username)) = 0
                BEGIN
                    SELECT RAISE(ABORT, 'username is required');
                END;

                CREATE TRIGGER IF NOT EXISTS users_username_required_update
                BEFORE UPDATE OF username ON users
                WHEN NEW.username IS NULL OR length(trim(NEW.username)) = 0
                BEGIN
                    SELECT RAISE(ABORT, 'username is required');
                END;
                """
            )
            media_columns = {
                row["name"]
                for row in connection.execute("PRAGMA table_info(media)").fetchall()
            }
            if "poster_url" not in media_columns:
                connection.execute(
                    "ALTER TABLE media ADD COLUMN poster_url TEXT NOT NULL DEFAULT ''"
                )
            connection.executemany(
                """
                INSERT INTO media (
                    id, title, category, description, release_year, poster_url
                )
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    title = excluded.title,
                    category = excluded.category,
                    description = excluded.description,
                    release_year = excluded.release_year,
                    poster_url = excluded.poster_url
                """,
                SEED_MEDIA,
            )

    @staticmethod
    def _media_from_row(row: sqlite3.Row) -> Media:
        """Convert a media database row into its category-specific model."""
        return MediaFactory.create(
            row["id"],
            row["title"],
            row["category"],
            row["description"],
            row["release_year"],
            row["poster_url"] if "poster_url" in row.keys() else "",
        )

    @staticmethod
    def _user_from_row(row: sqlite3.Row) -> User:
        """Convert a user database row into a User model."""
        return User(row["id"], row["name"], row["username"], row["created_at"])

    @staticmethod
    def _review_from_row(row: sqlite3.Row) -> Review:
        """Convert a review database row into a Review model."""
        return Review(
            row["id"], row["user_id"], row["media_id"], float(row["rating"]),
            row["comment"], row["created_at"],
            row["user_name"] if "user_name" in row.keys() else None,
        )

    def register_user(
        self, name: str, password: str, username: str | None = None
    ) -> User:
        """Store a unique username and salted password hash for a new user."""
        clean_name = name.strip()
        if not clean_name:
            raise ValueError("User name cannot be empty.")
        clean_username = (
            normalize_username(username) if username is not None else None
        )
        password_salt, password_digest = hash_password(password)
        with self._connection() as connection:
            base = _username_base(clean_name)
            suffix = 1
            while True:
                candidate = clean_username or (
                    base if suffix == 1 else _username_with_suffix(base, suffix)
                )
                try:
                    cursor = connection.execute(
                        "INSERT INTO users (name, username) VALUES (?, ?)",
                        (clean_name, candidate),
                    )
                    break
                except sqlite3.IntegrityError as error:
                    if "users.username" not in str(error):
                        raise
                    if clean_username is not None:
                        raise ValueError(
                            f"Username '{clean_username}' is already in use."
                        ) from error
                    suffix += 1
            connection.execute(
                """
                INSERT INTO user_credentials (user_id, password_salt, password_hash)
                VALUES (?, ?, ?)
                """,
                (cursor.lastrowid, password_salt, password_digest),
            )
            row = connection.execute("SELECT * FROM users WHERE id = ?", (cursor.lastrowid,)).fetchone()
            return self._user_from_row(row)

    def verify_password(self, user_id: int, password: str) -> bool:
        """Check a password without exposing stored password hashes."""
        with self._connection() as connection:
            row = connection.execute(
                "SELECT password_salt, password_hash FROM user_credentials WHERE user_id = ?",
                (user_id,),
            ).fetchone()
            return bool(
                row
                and verify_password(password, row["password_salt"], row["password_hash"])
            )

    def create_session(self, user_id: int, token_hash: str, expires_at: int) -> None:
        """Save a hashed session token and remove expired sessions."""
        with self._connection() as connection:
            connection.execute("DELETE FROM sessions WHERE expires_at <= ?", (int(time.time()),))
            cursor = connection.execute(
                """
                INSERT INTO sessions (token_hash, user_id, expires_at)
                SELECT ?, id, ? FROM users
                WHERE id = ? AND EXISTS (
                    SELECT 1 FROM user_credentials WHERE user_id = users.id
                )
                """,
                (token_hash, expires_at, user_id),
            )
            if cursor.rowcount != 1:
                raise ValueError(f"User {user_id} has no password-enabled account.")

    def get_session_user(self, token_hash: str, current_time: int) -> int | None:
        """Return the user for an unexpired session token."""
        with self._connection() as connection:
            row = connection.execute(
                "SELECT user_id FROM sessions WHERE token_hash = ? AND expires_at > ?",
                (token_hash, current_time),
            ).fetchone()
            return row["user_id"] if row else None

    def delete_session(self, token_hash: str) -> None:
        """Revoke a session token by its stored hash."""
        with self._connection() as connection:
            connection.execute("DELETE FROM sessions WHERE token_hash = ?", (token_hash,))

    def get_user(self, user_id: int) -> User | None:
        """Find a user by ID, returning None when no matching row exists."""
        with self._connection() as connection:
            row = connection.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
            return self._user_from_row(row) if row else None

    def get_user_by_username(self, username: str) -> User | None:
        """Find a user by their case-insensitive username."""
        clean_username = normalize_username(username)
        with self._connection() as connection:
            row = connection.execute(
                "SELECT * FROM users WHERE username = ? COLLATE NOCASE",
                (clean_username,),
            ).fetchone()
            return self._user_from_row(row) if row else None

    def list_users(self) -> list[User]:
        """Return all users ordered by their database IDs."""
        with self._connection() as connection:
            rows = connection.execute("SELECT * FROM users ORDER BY id").fetchall()
            return [self._user_from_row(row) for row in rows]

    def list_media(self) -> list[Media]:
        """Return all media items ordered by their IDs."""
        with self._connection() as connection:
            rows = connection.execute("SELECT * FROM media ORDER BY id").fetchall()
            return [self._media_from_row(row) for row in rows]

    def search_media(self, query: str) -> list[Media]:
        """Find media with a case-insensitive partial match in its title."""
        with self._connection() as connection:
            rows = connection.execute(
                "SELECT * FROM media WHERE title LIKE ? COLLATE NOCASE ORDER BY id",
                (f"%{query}%",),
            ).fetchall()
            return [self._media_from_row(row) for row in rows]

    def get_media(self, media_id: int) -> Media | None:
        """Find a media item by ID, returning None when it is absent."""
        with self._connection() as connection:
            row = connection.execute("SELECT * FROM media WHERE id = ?", (media_id,)).fetchone()
            return self._media_from_row(row) if row else None

    def submit_review(
        self,
        user_id: int,
        media_id: int,
        rating: float,
        comment: str,
        notification_handler: Callable[[sqlite3.Connection, Review], None] | None = None,
    ) -> Review:
        """Validate and save one review, invoking its observer before commit.

        The review and observer-generated notifications share one SQLite
        transaction. If an observer fails, the review insert is rolled back too.
        """
        clean_rating = normalize_rating(rating)
        clean_comment = comment.strip()
        with self._connection() as connection:
            if connection.execute("SELECT 1 FROM users WHERE id = ?", (user_id,)).fetchone() is None:
                raise ValueError(f"User {user_id} was not found.")
            if connection.execute("SELECT 1 FROM media WHERE id = ?", (media_id,)).fetchone() is None:
                raise ValueError(f"Media item {media_id} was not found.")
            try:
                cursor = connection.execute(
                    "INSERT INTO reviews (user_id, media_id, rating, comment) VALUES (?, ?, ?, ?)",
                    (user_id, media_id, clean_rating, clean_comment),
                )
            except sqlite3.IntegrityError as error:
                if "UNIQUE constraint failed: reviews.user_id, reviews.media_id" in str(error):
                    raise DuplicateReviewError(
                        f"User {user_id} has already reviewed media item {media_id}."
                    ) from error
                raise
            row = connection.execute(
                """
                SELECT r.*, u.name AS user_name
                FROM reviews AS r
                JOIN users AS u ON u.id = r.user_id
                WHERE r.id = ?
                """,
                (cursor.lastrowid,),
            ).fetchone()
            review = self._review_from_row(row)
            if notification_handler is not None:
                notification_handler(connection, review)
            return review

    def get_reviews_for_media(self, media_id: int) -> list[Review]:
        """Return a media item's reviews, newest first."""
        with self._connection() as connection:
            rows = connection.execute(
                """
                SELECT r.*, u.name AS user_name
                FROM reviews AS r
                JOIN users AS u ON u.id = r.user_id
                WHERE r.media_id = ?
                ORDER BY r.created_at DESC, r.id DESC
                """,
                (media_id,),
            ).fetchall()
            return [self._review_from_row(row) for row in rows]

    def get_reviews_by_user(self, user_id: int) -> list[Review]:
        """Return one user's reviews, newest first."""
        with self._connection() as connection:
            rows = connection.execute(
                "SELECT * FROM reviews WHERE user_id = ? ORDER BY created_at DESC, id DESC",
                (user_id,),
            ).fetchall()
            return [self._review_from_row(row) for row in rows]

    def get_rating_stats(self, media_id: int) -> tuple[float | None, int]:
        """Return the average rating and review count for one media item."""
        with self._connection() as connection:
            row = connection.execute(
                "SELECT AVG(rating) AS average_rating, COUNT(*) AS review_count "
                "FROM reviews WHERE media_id = ?",
                (media_id,),
            ).fetchone()
            return row["average_rating"], row["review_count"]

    def get_top_rated(self) -> list[dict[str, object]]:
        """Return reviewed media ranked by average rating and review count."""
        with self._connection() as connection:
            rows = connection.execute(
                """
                SELECT m.id, m.title, m.category, m.release_year, m.poster_url,
                       AVG(r.rating) AS average_rating, COUNT(r.id) AS review_count
                FROM media AS m
                JOIN reviews AS r ON r.media_id = m.id
                GROUP BY m.id
                ORDER BY average_rating DESC, review_count DESC, m.title
                """
            ).fetchall()
            return [dict(row) for row in rows]

    def get_recommendations(self, user_id: int) -> list[dict[str, object]]:
        """Rank eligible unreviewed media using user preferences and weighted ratings."""
        with self._connection() as connection:
            if connection.execute("SELECT 1 FROM users WHERE id = ?", (user_id,)).fetchone() is None:
                raise ValueError(f"User {user_id} was not found.")
            category_rows = connection.execute(
                """
                SELECT m.category, AVG(r.rating) AS average_rating,
                       COUNT(r.id) AS review_count
                FROM reviews AS r
                JOIN media AS m ON m.id = r.media_id
                WHERE r.user_id = ?
                GROUP BY m.category
                """,
                (user_id,),
            ).fetchall()
            category_preferences = {
                row["category"]: {
                    "average_rating": row["average_rating"],
                    "review_count": row["review_count"],
                }
                for row in category_rows
            }
            prior_row = connection.execute("SELECT AVG(rating) AS average FROM reviews").fetchone()
            prior = prior_row["average"] or 0
            candidate_rows = connection.execute(
                """
                SELECT m.id, m.title, m.category, m.release_year, m.poster_url,
                       AVG(r.rating) AS average_rating, COUNT(r.id) AS review_count
                FROM media AS m
                JOIN reviews AS r ON r.media_id = m.id
                WHERE NOT EXISTS (
                    SELECT 1 FROM reviews AS own
                    WHERE own.user_id = ? AND own.media_id = m.id
                )
                GROUP BY m.id
                HAVING COUNT(r.id) >= 2 AND AVG(r.rating) >= 3
                """,
                (user_id,),
            ).fetchall()

        recommendations: list[dict[str, object]] = []
        prior_strength = 2
        for row in candidate_rows:
            count = row["review_count"]
            average = row["average_rating"]
            community_score = (count / (count + prior_strength)) * average + (
                prior_strength / (count + prior_strength)
            ) * prior
            preference = category_preferences.get(row["category"])
            category_average = (
                preference["average_rating"] if preference is not None else prior
            )
            category_review_count = (
                preference["review_count"] if preference is not None else 0
            )
            category_affinity = (
                (category_review_count / (category_review_count + 2)) * category_average
                + (2 / (category_review_count + 2)) * prior
                if preference is not None
                else prior
            )
            score = community_score + (category_affinity - prior) * 0.35
            recommendations.append(
                {
                    **dict(row),
                    "score": score,
                    "preferred_category": (
                        preference is not None and category_affinity >= 4
                    ),
                    "category_average_rating": category_average,
                    "category_review_count": category_review_count,
                }
            )
        recommendations.sort(
            key=lambda item: (
                item["preferred_category"],
                item["score"],
                item["review_count"],
            ),
            reverse=True,
        )
        return recommendations

    def add_favorite(self, user_id: int, media_id: int) -> bool:
        """Save a user's favorite media item; return False if it already exists."""
        with self._connection() as connection:
            if connection.execute("SELECT 1 FROM users WHERE id = ?", (user_id,)).fetchone() is None:
                raise ValueError(f"User {user_id} was not found.")
            if connection.execute("SELECT 1 FROM media WHERE id = ?", (media_id,)).fetchone() is None:
                raise ValueError(f"Media item {media_id} was not found.")
            cursor = connection.execute(
                "INSERT OR IGNORE INTO favorites (user_id, media_id) VALUES (?, ?)",
                (user_id, media_id),
            )
            return cursor.rowcount == 1

    def get_notifications(self, user_id: int) -> list[Notification]:
        """Return a user's saved notifications, newest first."""
        with self._connection() as connection:
            rows = connection.execute(
                "SELECT * FROM notifications WHERE user_id = ? ORDER BY created_at DESC, id DESC",
                (user_id,),
            ).fetchall()
            return [
                Notification(
                    row["id"], row["user_id"], row["review_id"], row["message"],
                    row["created_at"], bool(row["is_read"])
                )
                for row in rows
            ]

    def mark_notification_read(self, notification_id: int, user_id: int) -> bool:
        """Mark a user's notification read and report whether it belonged to them."""
        with self._connection() as connection:
            cursor = connection.execute(
                "UPDATE notifications SET is_read = 1 WHERE id = ? AND user_id = ?",
                (notification_id, user_id),
            )
            return cursor.rowcount == 1
