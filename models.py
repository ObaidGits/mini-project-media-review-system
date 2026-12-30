"""Data models and the media factory.

These immutable dataclasses are the common shape returned across database,
service, CLI, and API boundaries. ``MediaFactory`` turns the stored media
category into a concrete media model.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class User:
    """Represent a registered user returned from the database."""

    id: int
    name: str
    username: str
    created_at: str


@dataclass(frozen=True)
class Media:
    """Represent the shared fields of a movie, web show, or song.

    Concrete media subclasses are created by ``MediaFactory``; they currently
    share behavior but make category-specific application data explicit.
    """

    id: int
    title: str
    category: str
    description: str
    release_year: int
    poster_url: str = ""


@dataclass(frozen=True)
class Movie(Media):
    """Represent a movie media item."""

    pass


@dataclass(frozen=True)
class WebShow(Media):
    """Represent a web-show media item."""

    pass


@dataclass(frozen=True)
class Song(Media):
    """Represent a song media item."""

    pass


class MediaFactory:
    """Create the concrete media type from its stored category.

    Category normalization accepts common stored forms and maps them to the
    canonical category value represented in the database.
    """

    _media_types = {
        "movie": Movie,
        "web_show": WebShow,
        "webshow": WebShow,
        "song": Song,
    }

    @classmethod
    def create(
        cls,
        media_id: int,
        title: str,
        category: str,
        description: str,
        release_year: int,
        poster_url: str = "",
    ) -> Media:
        """Build the media subclass matching a normalized category name."""
        normalized_category = category.strip().lower().replace(" ", "_").replace("-", "_")
        media_type = cls._media_types.get(normalized_category)
        if media_type is None:
            raise ValueError(f"Unsupported media category: {category}")
        canonical_category = {
            Movie: "movie",
            WebShow: "web_show",
            Song: "song",
        }[media_type]
        return media_type(
            media_id,
            title,
            canonical_category,
            description,
            release_year,
            poster_url,
        )


@dataclass(frozen=True)
class Review:
    """Represent a user's rating and comment for one media item."""

    id: int
    user_id: int
    media_id: int
    rating: float
    comment: str
    created_at: str
    user_name: str | None = None


@dataclass(frozen=True)
class Notification:
    """Represent a saved notification about a review."""

    id: int
    user_id: int
    review_id: int
    message: str
    created_at: str
    is_read: bool
