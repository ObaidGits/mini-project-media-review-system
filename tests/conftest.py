import pytest

from cache import RedisCache
from database import Database
from services import MediaReviewService


class MemoryRedis:
    def __init__(self) -> None:
        self.values: dict[str, str] = {}
        self.expirations: dict[str, int] = {}
        self.current_time = 0

    def get(self, name: str) -> str | None:
        if self.expirations.get(name, self.current_time + 1) <= self.current_time:
            self.values.pop(name, None)
            self.expirations.pop(name, None)
            return None
        return self.values.get(name)

    def set(self, name: str, value: str, ex: int) -> bool:
        self.values[name] = value
        self.expirations[name] = self.current_time + ex
        return True

    def delete(self, *names: str) -> int:
        deleted = 0
        for name in names:
            deleted += self.values.pop(name, None) is not None
            self.expirations.pop(name, None)
        return deleted


@pytest.fixture
def database(tmp_path):
    return Database(tmp_path / "reviews.db")


@pytest.fixture
def memory_redis():
    return MemoryRedis()


@pytest.fixture
def service(database, memory_redis):
    return MediaReviewService(database, RedisCache(client=memory_redis))
