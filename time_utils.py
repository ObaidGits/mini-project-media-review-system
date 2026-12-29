"""Formatting helpers for timestamps shown by the CLI and web UI."""

from datetime import datetime, timedelta, timezone

INDIA_TIME = timezone(timedelta(hours=5, minutes=30), "IST")


def format_timestamp(value: str) -> str:
    """Convert a stored UTC timestamp to a readable India Standard Time value."""
    timestamp = value[:-1] + "+00:00" if value.endswith("Z") else value
    parsed = datetime.fromisoformat(timestamp)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(INDIA_TIME).strftime("%d %b %Y, %I:%M %p IST")
