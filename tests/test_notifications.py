import pytest

from database import Database
from services import MediaReviewService


def test_favorite_notification_is_persisted_across_database_instances(tmp_path):
    """Persist favorite notifications so another service instance can read them."""
    path = tmp_path / "notifications.db"
    first_service = MediaReviewService(Database(path))
    favorite_user = first_service.register_user("Favorite user", "favorite-password")
    reviewer = first_service.register_user("Reviewer", "reviewer-password")
    first_service.add_favorite(favorite_user.id, 101)

    first_service.submit_review(reviewer.id, 101, 5, "A new review")
    notifications = MediaReviewService(Database(path)).get_notifications(favorite_user.id)

    assert len(notifications) == 1
    media = first_service.database.get_media(101)
    assert media is not None
    assert notifications[0].message == f"New 5.0/5 review for {media.title}."
    assert not notifications[0].is_read


def test_notification_can_be_marked_read(service):
    """Update an existing notification and report a missing ID as false."""
    favorite_user = service.register_user("Favorite user", "favorite-password")
    reviewer = service.register_user("Reviewer", "reviewer-password")
    other_user = service.register_user("Other user", "other-password")
    service.add_favorite(favorite_user.id, 101)
    service.submit_review(reviewer.id, 101, 4, "Good")
    notification = service.get_notifications(favorite_user.id)[0]

    assert not service.mark_notification_read(notification.id, other_user.id)
    assert service.mark_notification_read(notification.id, favorite_user.id)
    assert service.get_notifications(favorite_user.id)[0].is_read
    assert not service.mark_notification_read(9999, favorite_user.id)


def test_notification_failure_rolls_back_review(database):
    """Roll back the review transaction when its observer fails."""
    user = database.register_user("Rollback user", "rollback-password")

    def fail_notification(connection, review):
        """Simulate an observer failure during review submission."""
        raise RuntimeError("observer failed")

    with pytest.raises(RuntimeError, match="observer failed"):
        database.submit_review(user.id, 101, 5, "Should roll back", fail_notification)

    assert database.get_reviews_for_media(101) == []
