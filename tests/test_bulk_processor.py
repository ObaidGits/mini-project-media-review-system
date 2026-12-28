import pytest

from bulk_processor import BulkReviewProcessor


def test_bulk_processing_isolates_invalid_and_duplicate_rows(service, tmp_path):
    """Count successful, duplicate, and invalid rows independently."""
    user = service.register_user("Bulk user", "bulk-password")
    csv_path = tmp_path / "reviews.csv"
    csv_path.write_text(
        "user_id,media_id,rating,comment\n"
        f"{user.id},101,5,First\n"
        f"{user.id},101,4,Duplicate\n"
        f"{user.id},102,8,Invalid rating\n"
        "999,103,4,Unknown user\n",
        encoding="utf-8",
    )

    result = BulkReviewProcessor(service, max_workers=3).process_file(csv_path)

    assert (result.successful, result.failed, result.skipped) == (1, 2, 1)
    assert len(result.failures) == 2
    assert len(service.get_reviews_for_media(101)) == 1


def test_bulk_processing_rejects_missing_required_header(service, tmp_path):
    """Reject a CSV that omits required column names."""
    csv_path = tmp_path / "bad.csv"
    csv_path.write_text("user_id,media_id\n1,101\n", encoding="utf-8")

    with pytest.raises(ValueError, match="CSV header"):
        BulkReviewProcessor(service).process_file(csv_path)


def test_bulk_processing_rounds_fractional_ratings(service, tmp_path):
    """Accept decimal ratings from CSV and round them to one decimal place."""
    user = service.register_user("Decimal user", "decimal-password")
    csv_path = tmp_path / "decimal-rating.csv"
    csv_path.write_text(
        "user_id,media_id,rating,comment\n"
        f"{user.id},101,4.25,Fractional rating\n",
        encoding="utf-8",
    )

    result = BulkReviewProcessor(service).process_file(csv_path, user.id)

    assert result.successful == 1
    assert result.failed == 0
    assert service.get_reviews_for_media(101)[0].rating == 4.3


def test_bulk_processing_rejects_concurrent_duplicate_submissions(service, tmp_path):
    """Allow only one concurrent submission for a user/media pair."""
    user = service.register_user("Concurrent user", "concurrent-password")
    csv_path = tmp_path / "duplicates.csv"
    csv_path.write_text(
        "user_id,media_id,rating,comment\n"
        + "".join(f"{user.id},101,5,Review {index}\n" for index in range(12)),
        encoding="utf-8",
    )

    result = BulkReviewProcessor(service, max_workers=8).process_file(csv_path)

    assert result.successful == 1
    assert result.skipped == 11
    assert result.failed == 0


def test_authenticated_bulk_import_rejects_other_users_rows(service, tmp_path):
    """Prevent a logged-in user from importing reviews as someone else."""
    owner = service.register_user("CSV owner", "owner-password")
    other = service.register_user("Other user", "other-password")
    csv_path = tmp_path / "other-user.csv"
    csv_path.write_text(
        "user_id,media_id,rating,comment\n"
        f"{other.id},101,5,Not my review\n",
        encoding="utf-8",
    )

    result = BulkReviewProcessor(service).process_file(csv_path, owner.id)

    assert result.successful == 0
    assert result.failed == 1
    assert "must match the logged-in user" in result.failures[0].reason
    assert service.get_reviews_for_media(101) == []
