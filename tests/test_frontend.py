from pathlib import Path

import httpx
import pytest
from streamlit.testing.v1 import AppTest

import frontend.api_client
from frontend.api_client import ApiError, request_api
from frontend.streamlit_app import poster_card


def test_song_card_uses_music_icon_instead_of_poster_image():
    """Render songs with a clear music icon rather than the external image."""
    card = poster_card(
        {
            "title": "Imagine",
            "category": "song",
            "release_year": 1971,
            "poster_url": "https://example.test/song.jpg",
        }
    )

    assert "music-icon" in card
    assert "♪" in card
    assert '<img class="poster-image"' not in card


def test_streamlit_browse_uses_media_category(monkeypatch):
    """Render the browser page with the API's actual category response field."""
    media = {
        "id": 101,
        "title": "The Clockmaker",
        "category": "movie",
        "description": "A mystery.",
        "release_year": 2020,
    }

    def fake_request_api(path, *, method="GET", token=None, **options):
        assert method == "GET"
        assert token is None
        assert not options
        if path == "/api/media":
            return [media]
        if path == "/api/media/top-rated":
            return []
        raise AssertionError(f"Unexpected API path: {path}")

    monkeypatch.setattr(frontend.api_client, "request_api", fake_request_api)
    app_path = Path(__file__).parent.parent / "frontend" / "streamlit_app.py"
    app = AppTest.from_file(app_path).run()

    assert not app.exception
    assert any("The Clockmaker" in block.value for block in app.markdown)

def test_streamlit_card_opens_media_detail(monkeypatch):
    """Open the detail experience from a discovery card."""
    media = {
        "id": 101,
        "title": "The Clockmaker",
        "category": "movie",
        "description": "A mystery.",
        "release_year": 2020,
    }

    def fake_request_api(path, *, method="GET", token=None, **options):
        assert method == "GET"
        assert token is None
        assert not options
        if path == "/api/media":
            return [media]
        if path == "/api/media/top-rated":
            return []
        if path == "/api/media/101/reviews":
            return {
                "media": media,
                "reviews": [],
                "rating": {"average_rating": None, "review_count": 0},
            }
        raise AssertionError(f"Unexpected API path: {path}")

    monkeypatch.setattr(frontend.api_client, "request_api", fake_request_api)
    app_path = Path(__file__).parent.parent / "frontend" / "streamlit_app.py"
    app = AppTest.from_file(app_path).run()
    app.button(key="open-media-101").click().run()

    assert not app.exception
    assert any("Community reviews" in block.value for block in app.markdown)


def test_api_client_sends_each_browser_session_token_independently(monkeypatch):
    """Use the bearer token passed by each Streamlit session for its request."""
    received_tokens = []

    class SuccessfulResponse:
        is_error = False
        status_code = 200

        @staticmethod
        def json():
            return []

    def fake_request(method, url, *, headers, **options):
        assert method == "GET"
        assert url.endswith("/api/me/reviews")
        assert options["timeout"] == 10.0
        received_tokens.append(headers["Authorization"])
        return SuccessfulResponse()

    monkeypatch.setattr(frontend.api_client.httpx, "request", fake_request)

    request_api("/api/me/reviews", token="browser-session-a")
    request_api("/api/me/reviews", token="browser-session-b")

    assert received_tokens == [
        "Bearer browser-session-a",
        "Bearer browser-session-b",
    ]


@pytest.mark.parametrize(
    ("identifier", "expected_identity"),
    [
        ("screen_name", {"username": "screen_name"}),
        ("42", {"user_id": 42}),
    ],
)
def test_streamlit_login_sends_username_or_legacy_id(
    identifier, expected_identity, monkeypatch
):
    """Translate the shared login field into username or backward-compatible ID."""
    calls = []

    def fake_request_api(path, *, method="GET", token=None, **options):
        if path == "/api/auth/login":
            calls.append(options["json"])
            return {
                "user_id": 42,
                "name": "Viewer",
                "username": "screen_name",
                "access_token": "browser-token",
                "expires_in": 3600,
            }
        if path in {
            "/api/media",
            "/api/media/top-rated",
            "/api/me/notifications",
        }:
            return []
        raise AssertionError(f"Unexpected API path: {path}")

    monkeypatch.setattr(frontend.api_client, "request_api", fake_request_api)
    app_path = Path(__file__).parent.parent / "frontend" / "streamlit_app.py"
    app = AppTest.from_file(app_path).run()
    app.button(key="header_sign_in").click().run()
    app.text_input[0].set_value(identifier)
    app.text_input[1].set_value("viewer-password")
    app.button(key="FormSubmitter:login_form-Sign in").click().run()

    assert not app.exception
    assert calls == [{**expected_identity, "password": "viewer-password"}]
    assert app.session_state["username"] == "screen_name"


def test_streamlit_registration_sends_display_name_and_username(monkeypatch):
    """Send the newly entered handle along with the display name to FastAPI."""
    calls = []

    def fake_request_api(path, *, method="GET", token=None, **options):
        if path == "/api/auth/register":
            calls.append(options["json"])
            return {
                "user_id": 9,
                "name": "A User",
                "username": "a_user",
                "access_token": "browser-token",
                "expires_in": 3600,
            }
        if path in {
            "/api/media",
            "/api/media/top-rated",
            "/api/me/notifications",
        }:
            return []
        raise AssertionError(f"Unexpected API path: {path}")

    monkeypatch.setattr(frontend.api_client, "request_api", fake_request_api)
    app_path = Path(__file__).parent.parent / "frontend" / "streamlit_app.py"
    app = AppTest.from_file(app_path).run()
    app.button(key="header_sign_up").click().run()
    app.text_input[0].set_value("A User")
    app.text_input[1].set_value("a_user")
    app.text_input[2].set_value("a-user-password")
    app.button(key="FormSubmitter:register_form-Create account").click().run()

    assert not app.exception
    assert calls == [
        {
            "name": "A User",
            "username": "a_user",
            "password": "a-user-password",
        }
    ]


def test_header_notification_opens_focused_notifications_page(monkeypatch):
    """Open the newest unread notification directly from the header bell."""
    notification = {
        "id": 8,
        "message": "A new review was added for a favorite.",
        "created_at": "2026-01-03T10:00:00",
        "is_read": False,
    }

    def fake_request_api(path, *, method="GET", token=None, **options):
        if path == "/api/me/notifications":
            return [notification]
        if path in {"/api/media", "/api/media/top-rated"}:
            return []
        raise AssertionError(f"Unexpected API path: {path}")

    monkeypatch.setattr(frontend.api_client, "request_api", fake_request_api)
    app_path = Path(__file__).parent.parent / "frontend" / "streamlit_app.py"
    app = AppTest.from_file(app_path, default_timeout=10)
    app.session_state["access_token"] = "browser-token"
    app.session_state["user_id"] = 42
    app.session_state["user_name"] = "Viewer"
    app.session_state["username"] = "screen_name"
    app.run()

    assert app.button(key="header_notifications").label == "Notifications · 1"
    app.button(key="header_notifications").click().run(timeout=10)

    assert not app.exception
    assert app.session_state["active_page"] == "Notifications"
    assert any("Latest unread notification" in item.value for item in app.info)
    assert any(notification["message"] in item.value for item in app.markdown)


def test_star_review_shows_author_and_clears_after_success(monkeypatch):
    """Show reviewer names and clear both review widgets after posting."""
    media = {
        "id": 101,
        "title": "The Clockmaker",
        "category": "movie",
        "description": "A mystery.",
        "release_year": 2020,
    }
    detail = {
        "media": media,
        "reviews": [
            {
                "id": 4,
                "media_id": 101,
                "user_id": 7,
                "user_name": "A User",
                "rating": 4.5,
                "comment": "A clever mystery.",
                "created_at": "2026-01-03T10:00:00",
            }
        ],
        "rating": {"average_rating": 4.5, "review_count": 1},
    }
    submissions = []

    def fake_request_api(path, *, method="GET", token=None, **options):
        if path == "/api/media":
            return [media]
        if path == "/api/media/top-rated":
            return []
        if path == "/api/me/notifications":
            return []
        if path == "/api/media/101/reviews" and method == "GET":
            return detail
        if path == "/api/media/101/reviews" and method == "POST":
            submissions.append(options["json"])
            return {"id": 10, **options["json"]}
        raise AssertionError(f"Unexpected API request: {method} {path}")

    monkeypatch.setattr(frontend.api_client, "request_api", fake_request_api)
    app_path = Path(__file__).parent.parent / "frontend" / "streamlit_app.py"
    app = AppTest.from_file(app_path, default_timeout=10)
    app.session_state["access_token"] = "browser-token"
    app.session_state["user_id"] = 42
    app.session_state["user_name"] = "Viewer"
    app.session_state["username"] = "screen_name"
    app.run()
    app.button(key="open-media-101").click().run(timeout=10)

    assert any("A User" in block.value for block in app.markdown)
    app.feedback(key="review-rating-101").set_value(4).run(timeout=10)
    app.text_area(key="review-comment-101").set_value(
        "A clever, satisfying mystery."
    ).run(timeout=10)
    app.button(key="post-review-101").click().run(timeout=10)

    assert not app.exception
    assert submissions == [
        {"rating": 5.0, "comment": "A clever, satisfying mystery."}
    ]
    assert app.feedback(key="review-rating-101").value is None
    assert app.text_area(key="review-comment-101").value == ""


def test_duplicate_review_shows_toast_and_keeps_entered_content(monkeypatch):
    """Explain duplicate submissions without discarding the user's draft."""
    media = {
        "id": 101,
        "title": "The Clockmaker",
        "category": "movie",
        "description": "A mystery.",
        "release_year": 2020,
    }

    def fake_request_api(path, *, method="GET", token=None, **options):
        if path == "/api/media":
            return [media]
        if path == "/api/media/top-rated":
            return []
        if path == "/api/me/notifications":
            return []
        if path == "/api/media/101/reviews" and method == "GET":
            return {
                "media": media,
                "reviews": [],
                "rating": {"average_rating": None, "review_count": 0},
            }
        if path == "/api/media/101/reviews" and method == "POST":
            raise ApiError(409, "You have already reviewed this title.")
        raise AssertionError(f"Unexpected API request: {method} {path}")

    monkeypatch.setattr(frontend.api_client, "request_api", fake_request_api)
    app_path = Path(__file__).parent.parent / "frontend" / "streamlit_app.py"
    app = AppTest.from_file(app_path, default_timeout=10)
    app.session_state["access_token"] = "browser-token"
    app.session_state["user_id"] = 42
    app.session_state["user_name"] = "Viewer"
    app.session_state["username"] = "screen_name"
    app.run()
    app.button(key="open-media-101").click().run(timeout=10)
    app.feedback(key="review-rating-101").set_value(3).run(timeout=10)
    app.text_area(key="review-comment-101").set_value("My draft").run(timeout=10)
    app.button(key="post-review-101").click().run(timeout=10)

    assert not app.exception
    assert any("already reviewed" in item.value for item in app.error)
    assert app.feedback(key="review-rating-101").value == 3
    assert app.text_area(key="review-comment-101").value == "My draft"
    assert any("already reviewed" in item.value for item in app.toast)


def test_api_connection_error_includes_backend_start_command(monkeypatch):
    """Tell users how to start FastAPI when the UI cannot reach it."""
    def fail_request(method, url, **options):
        assert method == "GET"
        assert url.endswith("/api/health")
        assert options["timeout"] == 10.0
        raise httpx.ConnectError("connection refused")

    monkeypatch.setattr(frontend.api_client.httpx, "request", fail_request)

    with pytest.raises(ApiError, match="python -m uvicorn backend.main:app --reload"):
        request_api("/api/health")
