"""Optional Redis cache-aside helpers."""

import json
import logging
import os
from typing import Protocol

logger = logging.getLogger(__name__)

class CacheUnavailableError(Exception):
    """Raised when an installed Redis client cannot complete a cache operation."""


class RedisClient(Protocol):
    def get(self, name: str) -> str | bytes | None: ...

    def set(self, name: str, value: str, ex: int) -> object: ...

    def delete(self, *names: str) -> object: ...


class RedisPyAdapter:
    def __init__(self, client: RedisClient, error_type: type[BaseException]) -> None:
        self._client = client
        self._error_type = error_type

    def get(self, name: str) -> str | bytes | None:
        try:
            return self._client.get(name)
        except self._error_type as error:
            raise CacheUnavailableError(str(error)) from error

    def set(self, name: str, value: str, ex: int) -> object:
        try:
            return self._client.set(name, value, ex=ex)
        except self._error_type as error:
            raise CacheUnavailableError(str(error)) from error

    def delete(self, *names: str) -> object:
        try:
            return self._client.delete(*names)
        except self._error_type as error:
            raise CacheUnavailableError(str(error)) from error


def _create_redis_client(redis_url: str) -> RedisClient | None:
    try:
        from redis import Redis
        from redis.exceptions import RedisError
    except ImportError:
        return None
    client = Redis.from_url(redis_url, decode_responses=True)
    return RedisPyAdapter(client, RedisError)


class RedisCache:
    def __init__(
        self,
        redis_url: str | None = None,
        ttl_seconds: int = 300,
        client: RedisClient | None = None,
    ) -> None:
        if ttl_seconds <= 0:
            raise ValueError("Cache TTL must be greater than zero.")
        self.ttl_seconds = ttl_seconds
        self._warned_unavailable = False
        if client is not None:
            self.client = client
        else:
            self.client = _create_redis_client(
                redis_url or os.getenv("REDIS_URL", "redis://localhost:6379/0")
            )

    def _warn_unavailable(self, detail: str) -> None:
        if not self._warned_unavailable:
            logger.warning("Redis cache unavailable (%s); continuing with SQLite.", detail)
            self._warned_unavailable = True

    def get_json(self, key: str) -> object | None:
        if self.client is None:
            self._warn_unavailable("redis-py is not installed")
            return None
        try:
            value = self.client.get(key)
        except CacheUnavailableError as error:
            self._warn_unavailable(str(error))
            return None
        if value is None:
            return None
        try:
            if isinstance(value, bytes):
                value = value.decode("utf-8")
            return json.loads(value)
        except (UnicodeDecodeError, json.JSONDecodeError):
            logger.warning("Ignoring invalid JSON in Redis cache key %s.", key)
            return None

    def set_json(self, key: str, value: object) -> None:
        if self.client is None:
            self._warn_unavailable("redis-py is not installed")
            return
        try:
            self.client.set(key, json.dumps(value), ex=self.ttl_seconds)
        except CacheUnavailableError as error:
            self._warn_unavailable(str(error))

    def invalidate(self, *keys: str) -> None:
        if not keys:
            return
        if self.client is None:
            self._warn_unavailable("redis-py is not installed")
            return
        try:
            self.client.delete(*keys)
        except CacheUnavailableError as error:
            self._warn_unavailable(str(error))
