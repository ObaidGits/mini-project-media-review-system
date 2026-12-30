from cache import RedisCache


def test_review_cache_is_populated_used_and_invalidated(service, memory_redis, monkeypatch):
    """Cache review reads, use the cache on hits, and clear entries after a review."""
    user = service.register_user("Rin", "rin-password")

    assert service.get_reviews_for_media(101) == []
    reviews_key = service._cache_key("reviews:101")
    rating_key = service._cache_key("rating:101")
    assert reviews_key in memory_redis.values
    monkeypatch.setattr(
        service.database,
        "get_reviews_for_media",
        lambda media_id: (_ for _ in ()).throw(AssertionError("cache should be used")),
    )
    assert service.get_reviews_for_media(101) == []
    monkeypatch.undo()

    service.submit_review(user.id, 101, 5, "Wonderful")
    assert reviews_key not in memory_redis.values
    assert rating_key not in memory_redis.values

    assert [review.rating for review in service.get_reviews_for_media(101)] == [5.0]
    assert service.get_media_rating(101) == {"average_rating": 5.0, "review_count": 1}


def test_cache_entries_are_isolated_by_database_file(tmp_path, memory_redis):
    """Prevent same-ID media in different databases sharing cached ratings."""
    from database import Database
    from services import MediaReviewService

    first = MediaReviewService(
        Database(tmp_path / "first.db"), RedisCache(client=memory_redis)
    )
    second = MediaReviewService(
        Database(tmp_path / "second.db"), RedisCache(client=memory_redis)
    )
    user = first.register_user("Reviewer", "reviewer-password")
    first.submit_review(user.id, 101, 5, "Excellent")

    assert first.get_media_rating(101) == {"average_rating": 5.0, "review_count": 1}
    assert second.get_media_rating(101) == {"average_rating": None, "review_count": 0}


def test_recommendations_exclude_reviewed_media_and_use_review_count(service):
    """Exclude already-reviewed and poorly rated items from recommendations."""
    user = service.register_user("Reader", "reader-password")
    first_rater = service.register_user("Rater one", "first-password")
    second_rater = service.register_user("Rater two", "second-password")
    service.submit_review(user.id, 101, 5, "Favorite genre")
    service.submit_review(first_rater.id, 102, 5, "Excellent")
    service.submit_review(second_rater.id, 102, 4, "Very good")
    service.submit_review(first_rater.id, 201, 4, "Good")
    service.submit_review(second_rater.id, 201, 4, "Good")
    service.submit_review(first_rater.id, 103, 2, "Weak")
    service.submit_review(second_rater.id, 103, 3, "Fine")

    recommendations = service.get_recommendations(user.id)

    assert [item["id"] for item in recommendations] == [102, 201]
    assert all(item["review_count"] >= 2 for item in recommendations)
    assert all(item["id"] != 101 for item in recommendations)
    assert all(item["poster_url"] for item in recommendations)
    assert recommendations[0]["category"] == "movie"
    assert recommendations[0]["category_average_rating"] == 5
