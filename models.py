"""Data models and the media factory."""

from dataclasses import dataclass


@dataclass(frozen=True)
class User:
    id: int
    name: str
    created_at: str


@dataclass(frozen=True)
class Media:
    id: int
    title: str
    category: str
    description: str
    release_year: int


@dataclass(frozen=True)
class Movie(Media):
    pass


@dataclass(frozen=True)
class WebShow(Media):
    pass


@dataclass(frozen=True)
class Song(Media):
    pass


class MediaFactory:
    """Create the concrete media type from its stored category."""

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
    ) -> Media:
        normalized_category = category.strip().lower().replace(" ", "_").replace("-", "_")
        media_type = cls._media_types.get(normalized_category)
        if media_type is None:
            raise ValueError(f"Unsupported media category: {category}")
        canonical_category = {
            Movie: "movie",
            WebShow: "web_show",
            Song: "song",
        }[media_type]
        return media_type(media_id, title, canonical_category, description, release_year)


@dataclass(frozen=True)
class Review:
    id: int
    user_id: int
    media_id: int
    rating: int
    comment: str
    created_at: str


@dataclass(frozen=True)
class Notification:
    id: int
    user_id: int
    review_id: int
    message: str
    created_at: str
    is_read: bool
