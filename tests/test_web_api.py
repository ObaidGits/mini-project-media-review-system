from fastapi.testclient import TestClient

from backend.main import create_app


def test_web_api_auth_review_notification_and_logout(database):
    """Keep account ownership and favorite notifications intact through the API."""
    with TestClient(create_app(database)) as client:
        assert client.get("/api/health").json() == {"status": "ok"}
        assert len(client.get("/api/media").json()) == 58

        first = client.post(
            "/api/auth/register",
            json={"name": "First user", "password": "first-password"},
        ).json()
        second = client.post(
            "/api/auth/register",
            json={"name": "Second user", "password": "second-password"},
        ).json()
        first_headers = {"Authorization": f"Bearer {first['access_token']}"}
        second_headers = {"Authorization": f"Bearer {second['access_token']}"}

        assert client.post(
            "/api/media/101/reviews",
            json={"rating": 4.5, "comment": "Unauthenticated"},
        ).status_code == 401
        assert client.post(
            "/api/me/favorites/101",
            headers=first_headers,
        ).json() == {"added": True}

        submitted = client.post(
            "/api/media/101/reviews",
            headers=second_headers,
            json={
                "rating": 4.25,
                "comment": "A useful review",
                "user_id": first["user_id"],
            },
        )
        assert submitted.status_code == 201
        assert submitted.json()["rating"] == 4.3
        assert submitted.json()["user_id"] == second["user_id"]

        notification = client.get(
            "/api/me/notifications",
            headers=first_headers,
        ).json()[0]
        assert notification["is_read"] is False
        marked = client.post(
            f"/api/me/notifications/{notification['id']}/read",
            headers=first_headers,
        )
        assert marked.json() == {"is_read": True}

        assert client.post(
            "/api/auth/logout",
            headers=first_headers,
        ).status_code == 204
        assert client.get(
            "/api/me/reviews",
            headers=first_headers,
        ).status_code == 401
