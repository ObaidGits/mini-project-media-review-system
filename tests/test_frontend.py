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
