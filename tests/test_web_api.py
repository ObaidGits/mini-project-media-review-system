from fastapi.testclient import TestClient

from backend.main import create_app


def test_api_keeps_multiple_sessions_for_one_user_independent(database):
    """Keep one API token valid when another session for that user logs out."""
    with TestClient(create_app(database)) as client:
        registered = client.post(
            "/api/auth/register",
            json={"name": "Multi-session user", "password": "multi-password"},
        ).json()
        second_session = client.post(
            "/api/auth/login",
            json={
                "user_id": registered["user_id"],
                "password": "multi-password",
            },
        ).json()
        first_headers = {"Authorization": f"Bearer {registered['access_token']}"}
        second_headers = {
            "Authorization": f"Bearer {second_session['access_token']}"
        }

        assert registered["access_token"] != second_session["access_token"]
        assert client.get("/api/me/reviews", headers=first_headers).status_code == 200
        assert client.get("/api/me/reviews", headers=second_headers).status_code == 200

        assert client.post(
            "/api/auth/logout", headers=first_headers
        ).status_code == 204
        assert client.get("/api/me/reviews", headers=first_headers).status_code == 401
        assert client.get("/api/me/reviews", headers=second_headers).status_code == 200


def test_web_api_auth_review_notification_and_logout(database):
    """Keep account ownership and favorite notifications intact through the API."""
    with TestClient(create_app(database)) as client:
        assert client.get("/api/health").json() == {"status": "ok"}
        assert len(client.get("/api/media").json()) == 58

        first = client.post(
            "/api/auth/register",
            json={
                "name": "First user",
                "username": "reviewer_one",
                "password": "first-password",
            },
        ).json()
        assert first["username"] == "reviewer_one"
        username_login = client.post(
            "/api/auth/login",
            json={"username": "REVIEWER_ONE", "password": "first-password"},
        )
        assert username_login.status_code == 200
        assert username_login.json()["user_id"] == first["user_id"]
        assert client.post(
            "/api/auth/login",
            json={
                "user_id": first["user_id"],
                "username": "reviewer_one",
                "password": "first-password",
            },
        ).status_code == 422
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
        assert submitted.json()["user_name"] == "Second user"

        duplicate = client.post(
            "/api/media/101/reviews",
            headers=second_headers,
            json={"rating": 4.0, "comment": "Another review"},
        )
        assert duplicate.status_code == 409
        assert duplicate.json()["detail"] == "You have already reviewed this title."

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
