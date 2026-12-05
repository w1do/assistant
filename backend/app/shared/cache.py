"""Ключ-значение для rate limit и кулдаунов: Redis, без Redis — пропуск."""

import logging
from typing import Annotated, Any, Protocol

import redis.asyncio as redis
from fastapi import Depends, Request

logger = logging.getLogger(__name__)


class Cache(Protocol):
    async def get(self, key: str) -> str | None: ...

    async def set(self, key: str, value: str, ttl_seconds: int) -> None: ...

    async def set_if_absent(self, key: str, value: str, ttl_seconds: int) -> bool: ...

    async def incr(self, key: str, ttl_seconds: int) -> int: ...

    async def delete(self, *keys: str) -> None: ...

    async def close(self) -> None: ...


class RedisCache:
    def __init__(self, client: redis.Redis) -> None:
        self._client = client

    async def get(self, key: str) -> str | None:
        value = await self._client.get(key)
        if isinstance(value, bytes):
            return value.decode()
        return value

    async def set(self, key: str, value: str, ttl_seconds: int) -> None:
        await self._client.set(key, value, ex=max(1, ttl_seconds))

    async def set_if_absent(self, key: str, value: str, ttl_seconds: int) -> bool:
        result = await self._client.set(key, value, ex=max(1, ttl_seconds), nx=True)
        return bool(result)

    async def incr(self, key: str, ttl_seconds: int) -> int:
        count = await self._client.incr(key)
        if count == 1:
            await self._client.expire(key, max(1, ttl_seconds))
        return int(count)

    async def delete(self, *keys: str) -> None:
        if keys:
            await self._client.delete(*keys)

    async def close(self) -> None:
        await self._client.aclose()


class NullCache:
    """Redis недоступен: ограничения пропускаем, предупреждаем один раз."""

    def __init__(self) -> None:
        self._warned = False

    def _warn(self, operation: str) -> None:
        if not self._warned:
            self._warned = True
            logger.warning("Redis недоступен, %s работает без ограничений", operation)

    async def get(self, key: str) -> str | None:
        self._warn("кеш")
        return None

    async def set(self, key: str, value: str, ttl_seconds: int) -> None:
        self._warn("кеш")

    async def set_if_absent(self, key: str, value: str, ttl_seconds: int) -> bool:
        self._warn("кулдаун")
        return True

    async def incr(self, key: str, ttl_seconds: int) -> int:
        self._warn("rate limit")
        return 1

    async def delete(self, *keys: str) -> None:
        self._warn("кеш")

    async def close(self) -> None:
        return None


async def create_cache(redis_url: str) -> tuple[Cache, Any | None]:
    """Кеш и redis-клиент (для закрытия) либо заглушка без Redis."""
    client = redis.from_url(redis_url)
    try:
        await client.ping()
    except Exception:  # Redis может быть недоступен
        await client.aclose()
        logger.warning("Redis недоступен: rate limit и кулдауны отключены")
        return NullCache(), None
    return RedisCache(client), client


def get_cache(request: Request) -> Cache:
    return request.app.state.cache


CacheDep = Annotated[Cache, Depends(get_cache)]
