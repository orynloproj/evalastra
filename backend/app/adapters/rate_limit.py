import time
from collections import defaultdict

from app.core.config import get_settings


class MemoryRateLimiter:
    def __init__(self) -> None:
        self.hits: dict[str, list[float]] = defaultdict(list)

    def allow(self, key: str, limit: int, window_seconds: float = 60) -> bool:
        now = time.time()
        recent = [stamp for stamp in self.hits[key] if now - stamp < window_seconds]
        if len(recent) >= limit:
            self.hits[key] = recent
            return False
        recent.append(now)
        self.hits[key] = recent
        return True


class RedisRateLimiter:
    def __init__(self, url: str) -> None:
        import redis

        self.redis = redis.Redis.from_url(url)

    def allow(self, key: str, limit: int, window_seconds: float = 60) -> bool:
        bucket = f"rl:{key}:{int(time.time() // window_seconds)}"
        count = self.redis.incr(bucket)
        if count == 1:
            self.redis.expire(bucket, int(window_seconds) + 1)
        return int(count) <= limit


_memory = MemoryRateLimiter()


def get_limiter() -> MemoryRateLimiter | RedisRateLimiter:
    url = get_settings().redis_url
    if url:
        try:
            return RedisRateLimiter(url)
        except Exception:  # noqa: BLE001
            return _memory
    return _memory


def allow(key: str, limit: int) -> bool:
    return get_limiter().allow(key, limit)
