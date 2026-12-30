def test_review_cache_is_populated_used_and_invalidated(service, memory_redis, monkeypatch):
    """Cache review reads, use the cache on hits, and clear entries after a review."""
    user = service.register_user("Rin", "rin-password")

    assert service.get_reviews_for_media(101) == []
    assert "media-review:reviews:101" in memory_redis.values
    monkeypatch.setattr(
        service.database,
        "get_reviews_for_media",
        lambda media_id: (_ for _ in ()).throw(AssertionError("cache should be used")),
    )
    assert service.get_reviews_for_media(101) == []
    monkeypatch.undo()

    service.submit_review(user.id, 101, 5, "Wonderful")
    assert "media-review:reviews:101" not in memory_redis.values
    assert "media-review:rating:101" not in memory_redis.values

    assert [review.rating for review in service.get_reviews_for_media(101)] == [5.0]
    assert service.get_media_rating(101) == {"average_rating": 5.0, "review_count": 1}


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
