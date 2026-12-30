"""Small HTTP client used by the Streamlit frontend.

Requests originate from the Streamlit server, not directly from the browser.
That lets the frontend attach the per-browser bearer token while keeping API
network configuration and error handling in one place.
"""

import os
from typing import Any

import httpx

from env_config import load_project_environment

load_project_environment()


class ApiError(Exception):
    """An API request failed with a useful status and message."""

    def __init__(self, status_code: int | None, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


def request_api(
    path: str,
    *,
    method: str = "GET",
    token: str | None = None,
    **request_options: Any,
) -> Any:
    """Call the backend; the bearer token stays between the two Python servers."""
    base_url = os.getenv("MEDIA_REVIEW_API_URL", "http://127.0.0.1:8000").rstrip("/")
    headers = dict(request_options.pop("headers", {}))
    if token:
        headers["Authorization"] = f"Bearer {token}"

    try:
        response = httpx.request(
            method,
            f"{base_url}{path}",
            headers=headers,
            timeout=10.0,
            **request_options,
        )
    except httpx.RequestError as error:
        raise ApiError(
            None,
            f"Could not connect to the API at {base_url}. "
            "Start it in another terminal with: "
            "python -m uvicorn backend.main:app --reload",
        ) from error

    if response.is_error:
        try:
            payload = response.json()
        except ValueError:
            payload = None
        detail = payload.get("detail") if isinstance(payload, dict) else None
        if isinstance(detail, list):
            detail = "; ".join(
                str(item.get("msg", item)) if isinstance(item, dict) else str(item)
                for item in detail
            )
        if not isinstance(detail, str) or not detail:
            detail = response.text or f"API returned HTTP {response.status_code}."
        raise ApiError(response.status_code, detail)

    if response.status_code == 204:
        return None
    return response.json()
