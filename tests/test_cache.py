from cache import CacheUnavailableError, RedisCache


def test_cache_miss_hit_ttl_and_invalidation(memory_redis):
    """Cache misses, hits, expiration settings, and explicit deletion work."""
    cache = RedisCache(ttl_seconds=42, client=memory_redis)

    assert cache.get_json("item") is None
    cache.set_json("item", {"value": 7})
    assert cache.get_json("item") == {"value": 7}
    assert memory_redis.expirations["item"] == 42

    cache.invalidate("item")
    assert cache.get_json("item") is None


def test_cache_entry_expires_after_ttl(memory_redis):
    """An entry is unavailable after its configured lifetime."""
    cache = RedisCache(ttl_seconds=2, client=memory_redis)
    cache.set_json("item", {"value": 7})
    memory_redis.current_time += 2

    assert cache.get_json("item") is None


def test_redis_errors_fall_back_without_raising(caplog):
    """Cache operations log Redis errors and continue without raising."""
    class UnavailableRedis:
        def get(self, name):
            """Simulate a failed Redis read."""
            raise CacheUnavailableError("connection refused")

        def set(self, name, value, ex):
            """Simulate a failed Redis write."""
            raise CacheUnavailableError("connection refused")

        def delete(self, *names):
            """Simulate a failed Redis delete."""
            raise CacheUnavailableError("connection refused")

    cache = RedisCache(client=UnavailableRedis())

    assert cache.get_json("item") is None
    cache.set_json("item", {"value": 7})
    cache.invalidate("item")
    assert "continuing with SQLite" in caplog.text
