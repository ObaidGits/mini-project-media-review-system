"""Load project settings from the root .env file when present.

Shell variables are intentionally preserved so deployment and terminal
configuration can override repository-local values.
"""

from pathlib import Path

from dotenv import load_dotenv

PROJECT_ENV_FILE = Path(__file__).resolve().parent / ".env"


def load_project_environment() -> None:
    """Load .env without overriding variables already set by the shell."""
    load_dotenv(PROJECT_ENV_FILE)
