"""FastAPI routes that expose the existing media-review services.

Routes translate HTTP requests into calls on ``MediaReviewService``. They do
not duplicate review, favorite, notification, or recommendation rules.
"""

from contextlib import asynccontextmanager
from dataclasses import asdict
import os
from pathlib import Path
from typing import AsyncGenerator

from fastapi import Depends, FastAPI, HTTPException, Request, status

from backend.auth import (
    AuthenticatedSession,
    create_api_session,
    get_authenticated_session,
)
from backend.schemas import LoginRequest, RegisterRequest, ReviewRequest, SessionResponse
from database import DEFAULT_DATABASE, Database, DuplicateReviewError
from env_config import load_project_environment
from services import MediaReviewService

load_project_environment()


def create_app(database: Database | None = None) -> FastAPI:
    """Build the API, optionally injecting a database for tests."""

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
        selected_database = database
        if selected_database is None:
            path = Path(os.getenv("MEDIA_REVIEW_DB", str(DEFAULT_DATABASE)))
            selected_database = Database(path)
        app.state.database = selected_database
        app.state.service = MediaReviewService(selected_database)
        yield

    app = FastAPI(
        title="Media Review API",
        description="API used by the Streamlit frontend and other future clients.",
        version="1.0.0",
        lifespan=lifespan,
    )

    def service_for(request: Request) -> MediaReviewService:
        return request.app.state.service

    def database_for(request: Request) -> Database:
        return request.app.state.database

    @app.get("/api/health")
    def health() -> dict[str, str]:
        """Return a simple readiness response for the API process."""
        return {"status": "ok"}

    @app.post(
        "/api/auth/register",
        response_model=SessionResponse,
        status_code=status.HTTP_201_CREATED,
    )
    def register(
        payload: RegisterRequest,
        database: Database = Depends(database_for),
    ) -> SessionResponse:
        """Create an account and start its first API session."""
        try:
            user = database.register_user(
                payload.name, payload.password, payload.username
            )
            token, lifetime = create_api_session(database, user.id)
        except ValueError as error:
            raise HTTPException(status_code=400, detail=str(error)) from error
        return SessionResponse(
            user_id=user.id,
            name=user.name,
            username=user.username,
            access_token=token,
            expires_in=lifetime,
        )

    @app.post("/api/auth/login", response_model=SessionResponse)
    def login(
        payload: LoginRequest,
        database: Database = Depends(database_for),
    ) -> SessionResponse:
        """Verify a username or legacy user ID and issue an API bearer token."""
        if (payload.user_id is None) == (payload.username is None):
            raise HTTPException(
                status_code=422,
                detail="Provide exactly one of user_id or username.",
            )
        try:
            user = (
                database.get_user(payload.user_id)
                if payload.user_id is not None
                else database.get_user_by_username(payload.username or "")
            )
        except ValueError:
            user = None
        if user is None or not database.verify_password(user.id, payload.password):
            raise HTTPException(
                status_code=401, detail="Invalid user ID, username, or password."
            )
        token, lifetime = create_api_session(database, user.id)
        return SessionResponse(
            user_id=user.id,
            name=user.name,
            username=user.username,
            access_token=token,
            expires_in=lifetime,
        )

    @app.get("/api/auth/me")
    def current_user(
        session: AuthenticatedSession = Depends(get_authenticated_session),
        database: Database = Depends(database_for),
    ) -> dict[str, object]:
        """Return the account associated with the current API token."""
        user = database.get_user(session.user_id)
        if user is None:
            raise HTTPException(status_code=404, detail="User was not found.")
        return asdict(user)

    @app.post("/api/auth/logout", status_code=status.HTTP_204_NO_CONTENT)
    def logout(
        session: AuthenticatedSession = Depends(get_authenticated_session),
        database: Database = Depends(database_for),
    ) -> None:
        """Revoke the current bearer token."""
        database.delete_session(session.token_hash)

    @app.get("/api/media")
    def list_media(
        search: str | None = None,
        service: MediaReviewService = Depends(service_for),
    ) -> list[dict[str, object]]:
        """List the catalogue or search titles by a query string."""
        media = service.search_media(search) if search else service.list_media()
        return [asdict(item) for item in media]

    @app.get("/api/media/top-rated")
    def top_rated(
        service: MediaReviewService = Depends(service_for),
    ) -> list[dict[str, object]]:
        """Return media ranked by the existing rating service."""
        return service.get_top_rated()

    @app.get("/api/media/{media_id}/reviews")
    def media_reviews(
        media_id: int,
        service: MediaReviewService = Depends(service_for),
    ) -> dict[str, object]:
        """Return a media item's details, reviews, and rating summary."""
        media = service.get_media(media_id)
        if media is None:
            raise HTTPException(status_code=404, detail="Media item was not found.")
        return {
            "media": asdict(media),
            "reviews": [asdict(review) for review in service.get_reviews_for_media(media_id)],
            "rating": service.get_media_rating(media_id),
        }

    @app.post("/api/media/{media_id}/reviews", status_code=status.HTTP_201_CREATED)
    def submit_review(
        media_id: int,
        payload: ReviewRequest,
        service: MediaReviewService = Depends(service_for),
        session: AuthenticatedSession = Depends(get_authenticated_session),
    ) -> dict[str, object]:
        """Submit a review as the authenticated user, not a caller-supplied ID."""
        try:
            review = service.submit_review(
                session.user_id, media_id, payload.rating, payload.comment
            )
        except DuplicateReviewError as error:
            raise HTTPException(
                status_code=409,
                detail="You have already reviewed this title.",
            ) from error
        except ValueError as error:
            raise HTTPException(status_code=400, detail=str(error)) from error
        return asdict(review)

    @app.post("/api/me/favorites/{media_id}")
    def add_favorite(
        media_id: int,
        service: MediaReviewService = Depends(service_for),
        session: AuthenticatedSession = Depends(get_authenticated_session),
    ) -> dict[str, bool]:
        """Favorite media for the authenticated user."""
        try:
            added = service.add_favorite(session.user_id, media_id)
        except ValueError as error:
            raise HTTPException(status_code=404, detail=str(error)) from error
        return {"added": added}

    @app.get("/api/me/reviews")
    def my_reviews(
        service: MediaReviewService = Depends(service_for),
        session: AuthenticatedSession = Depends(get_authenticated_session),
    ) -> list[dict[str, object]]:
        """List reviews for the authenticated user."""
        return [
            asdict(review)
            for review in service.get_reviews_by_user(session.user_id)
        ]

    @app.get("/api/me/recommendations")
    def recommendations(
        service: MediaReviewService = Depends(service_for),
        session: AuthenticatedSession = Depends(get_authenticated_session),
    ) -> list[dict[str, object]]:
        """Return recommendations for the authenticated user."""
        return service.get_recommendations(session.user_id)

    @app.get("/api/me/notifications")
    def notifications(
        service: MediaReviewService = Depends(service_for),
        session: AuthenticatedSession = Depends(get_authenticated_session),
    ) -> list[dict[str, object]]:
        """List notifications for the authenticated user."""
        return [
            asdict(notification)
            for notification in service.get_notifications(session.user_id)
        ]

    @app.post("/api/me/notifications/{notification_id}/read")
    def mark_notification_read(
        notification_id: int,
        service: MediaReviewService = Depends(service_for),
        session: AuthenticatedSession = Depends(get_authenticated_session),
    ) -> dict[str, bool]:
        """Mark one of the authenticated user's notifications as read."""
        if not service.mark_notification_read(notification_id, session.user_id):
            raise HTTPException(status_code=404, detail="Notification was not found.")
        return {"is_read": True}

    return app


app = create_app()
