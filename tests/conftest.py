import pytest

from cache import RedisCache
from database import Database
from services import MediaReviewService


class MemoryRedis:
    """Provide an in-memory Redis substitute with controllable key expiry."""

    def __init__(self) -> None:
        """Start with no values and a simulated clock at zero."""
        self.values: dict[str, str] = {}
        self.expirations: dict[str, int] = {}
        self.current_time = 0

    def get(self, name: str) -> str | None:
        """Return a live value and discard it if its expiration has passed."""
        if self.expirations.get(name, self.current_time + 1) <= self.current_time:
            self.values.pop(name, None)
            self.expirations.pop(name, None)
            return None
        return self.values.get(name)

    def set(self, name: str, value: str, ex: int) -> bool:
        """Store a value with an expiration relative to the simulated clock."""
        self.values[name] = value
        self.expirations[name] = self.current_time + ex
        return True

    def delete(self, *names: str) -> int:
        """Remove the requested values and return the number deleted."""
        deleted = 0
        for name in names:
            deleted += self.values.pop(name, None) is not None
            self.expirations.pop(name, None)
        return deleted


@pytest.fixture
def database(tmp_path):
    """Create an isolated SQLite database for a test."""
    return Database(tmp_path / "reviews.db")


@pytest.fixture
def memory_redis():
    """Provide the in-memory Redis substitute to a test."""
    return MemoryRedis()


@pytest.fixture
def service(database, memory_redis):
    """Build a service connected to the temporary database and cache."""
    return MediaReviewService(database, RedisCache(client=memory_redis))
