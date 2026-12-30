"""Optional Redis cache-aside helpers.

Redis accelerates selected reads only. SQLite remains the source of truth,
and every cache miss or Redis failure returns control to database-backed code.
"""

import json
import logging
import os
from typing import Protocol

logger = logging.getLogger(__name__)

class CacheUnavailableError(Exception):
    """Raised when an installed Redis client cannot complete a cache operation."""


class RedisClient(Protocol):
    """Minimal Redis operations required by the cache."""

    def get(self, name: str) -> str | bytes | None:
        """Return a key's value, or None if Redis has no such key."""
        ...

    def set(self, name: str, value: str, ex: int) -> object:
        """Store a string value with an expiration in seconds."""
        ...

    def delete(self, *names: str) -> object:
        """Remove the specified keys from Redis."""
        ...


class RedisPyClient(Protocol):
    """Describe redis-py's generic responses at the adapter boundary."""

    def get(self, name: str) -> object:
        """Return the raw value stored for a key."""
        ...

    def set(self, name: str, value: str, ex: int) -> object:
        """Store a string value with an expiration in seconds."""
        ...

    def delete(self, *names: str) -> object:
        """Remove the specified keys from Redis."""
        ...


class RedisPyAdapter:
    """Translate redis-py's API and exceptions to the project's cache protocol."""

    def __init__(self, client: RedisPyClient, error_type: type[BaseException]) -> None:
        """Wrap a Redis client and normalize its connection errors."""
        self._client = client
        self._error_type = error_type

    def get(self, name: str) -> str | bytes | None:
        """Read a key and convert Redis errors to CacheUnavailableError."""
        try:
            value = self._client.get(name)
        except self._error_type as error:
            raise CacheUnavailableError(str(error)) from error
        if value is None or isinstance(value, (str, bytes)):
            return value
        raise CacheUnavailableError(
            f"Redis returned an unsupported value type: {type(value).__name__}"
        )

    def set(self, name: str, value: str, ex: int) -> object:
        """Write a key with an expiration and normalize Redis errors."""
        try:
            return self._client.set(name, value, ex=ex)
        except self._error_type as error:
            raise CacheUnavailableError(str(error)) from error

    def delete(self, *names: str) -> object:
        """Delete keys and normalize Redis errors."""
        try:
            return self._client.delete(*names)
        except self._error_type as error:
            raise CacheUnavailableError(str(error)) from error


def _create_redis_client(redis_url: str) -> RedisClient | None:
    """Create a wrapped Redis client, or return None if redis-py is absent."""
    try:
        from redis import Redis
        from redis.exceptions import RedisError
    except ImportError:
        return None
    client = Redis.from_url(
        redis_url,
        decode_responses=True,
        socket_connect_timeout=2,
        socket_timeout=2,
    )
    return RedisPyAdapter(client, RedisError)


class RedisCache:
    """Provide optional JSON caching while keeping SQLite as the source of truth.

    Cache entries expire after ``ttl_seconds`` and are invalidated after review
    writes. If Redis is absent or unavailable, callers receive ``None`` or an
    empty operation and continue with SQLite.
    """

    def __init__(
        self,
        redis_url: str | None = None,
        ttl_seconds: int = 300,
        client: RedisClient | None = None,
    ) -> None:
        """Configure the optional Redis cache and its entry lifetime."""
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

    def check_connection(self) -> tuple[bool, str]:
        """Check Redis reachability with a read-only key lookup."""
        if self.client is None:
            return False, "redis-py is not installed"
        try:
            self.client.get("media-review:health-check")
        except CacheUnavailableError as error:
            return False, str(error)
        return True, "reachable"

    def _warn_unavailable(self, detail: str) -> None:
        """Log one warning when cache operations cannot reach Redis."""
        if not self._warned_unavailable:
            logger.warning("Redis cache unavailable (%s); continuing with SQLite.", detail)
            self._warned_unavailable = True

    def get_json(self, key: str) -> object | None:
        """Return decoded cached JSON, or None when no usable entry exists."""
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
        """Store a value as JSON using the configured cache expiration."""
        if self.client is None:
            self._warn_unavailable("redis-py is not installed")
            return
        try:
            self.client.set(key, json.dumps(value), ex=self.ttl_seconds)
        except CacheUnavailableError as error:
            self._warn_unavailable(str(error))

    def invalidate(self, *keys: str) -> None:
        """Remove cached values so later reads retrieve fresh database data."""
        if not keys:
            return
        if self.client is None:
            self._warn_unavailable("redis-py is not installed")
            return
        try:
            self.client.delete(*keys)
        except CacheUnavailableError as error:
            self._warn_unavailable(str(error))
