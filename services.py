"""Application services that coordinate SQLite, observers, and Redis.

This layer is deliberately shared by the CLI and FastAPI. It contains
application workflows and dependency coordination, while ``Database`` owns
SQL and the interfaces translate application results for their users.
"""

from dataclasses import asdict

from cache import RedisCache
from database import Database
from models import Media, Notification, Review, User
from notifications import FavoriteNotificationObserver, ReviewEventSubject


class MediaReviewService:
    """Coordinate application workflows across database, cache, and observers.

    A caller supplies a database and may inject a cache for tests or alternate
    deployments. Otherwise the service creates the optional Redis cache.
    """

    def __init__(self, database: Database, cache: RedisCache | None = None) -> None:
        """Set up service dependencies and attach the favorite notifier."""
        self.database = database
        self.cache = cache or RedisCache()
        self.review_events = ReviewEventSubject()
        self.review_events.attach(FavoriteNotificationObserver())

    def register_user(self, name: str, password: str) -> User:
        """Register a password-protected user and return the saved record."""
        return self.database.register_user(name, password)

    def get_user(self, user_id: int) -> User | None:
        """Find one user by ID, or return None when it does not exist."""
        return self.database.get_user(user_id)

    def list_users(self) -> list[User]:
        """Return all registered users."""
        return self.database.list_users()

    def list_media(self) -> list[Media]:
        """Return all stored media items."""
        return self.database.list_media()

    def search_media(self, query: str) -> list[Media]:
        """Find media whose title contains the search text."""
        return self.database.search_media(query)

    def get_media(self, media_id: int) -> Media | None:
        """Find one media item by ID, or return None when it is absent."""
        return self.database.get_media(media_id)

    def submit_review(self, user_id: int, media_id: int, rating: float, comment: str) -> Review:
        """Save a review, trigger notifications, and invalidate related cache keys.

        Database submission includes observer notification work in the same
        transaction. Cache invalidation happens only after that transaction
        succeeds, preventing stale cached reads after a committed review.
        """
        review = self.database.submit_review(
            user_id, media_id, rating, comment, self.review_events.notify
        )
        self.cache.invalidate(
            f"media-review:reviews:{media_id}",
            f"media-review:rating:{media_id}",
            "media-review:top-rated",
        )
        return review

    def get_reviews_for_media(self, media_id: int) -> list[Review]:
        """Get a media item's reviews using cache-aside behavior.

        Cached JSON is reconstructed as ``Review`` objects to preserve the
        application's normal return type. A cache miss reads SQLite and stores
        the result for later calls.
        """
        key = f"media-review:reviews:{media_id}"
        cached = self.cache.get_json(key)
        if isinstance(cached, list):
            return [
                Review(**{**review, "rating": float(review["rating"])})
                for review in cached
            ]
        reviews = self.database.get_reviews_for_media(media_id)
        self.cache.set_json(key, [asdict(review) for review in reviews])
        return reviews

    def get_reviews_by_user(self, user_id: int) -> list[Review]:
        """Return the reviews submitted by one user."""
        return self.database.get_reviews_by_user(user_id)

    def get_media_rating(self, media_id: int) -> dict[str, float | int | None]:
        """Get cached or calculated average-rating and review-count statistics."""
        key = f"media-review:rating:{media_id}"
        cached = self.cache.get_json(key)
        if isinstance(cached, dict):
            return cached
        average, count = self.database.get_rating_stats(media_id)
        result: dict[str, float | int | None] = {
            "average_rating": average,
            "review_count": count,
        }
        self.cache.set_json(key, result)
        return result

    def get_top_rated(self) -> list[dict[str, object]]:
        """Get the cached top-rated list or calculate it from SQLite."""
        key = "media-review:top-rated"
        cached = self.cache.get_json(key)
        if isinstance(cached, list):
            return cached
        top_rated = self.database.get_top_rated()
        self.cache.set_json(key, top_rated)
        return top_rated

    def get_recommendations(self, user_id: int) -> list[dict[str, object]]:
        """Return rating-based recommendations for a user."""
        return self.database.get_recommendations(user_id)

    def add_favorite(self, user_id: int, media_id: int) -> bool:
        """Save a favorite, returning False if it was already saved."""
        return self.database.add_favorite(user_id, media_id)

    def get_notifications(self, user_id: int) -> list[Notification]:
        """Return notifications saved for one user."""
        return self.database.get_notifications(user_id)

    def mark_notification_read(self, notification_id: int, user_id: int) -> bool:
        """Mark one of the user's notifications read and report if it existed."""
        return self.database.mark_notification_read(notification_id, user_id)
