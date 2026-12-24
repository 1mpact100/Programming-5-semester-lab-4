from hashlib import sha256

from url_shortener.redis_client import RedisClient


class CodeGenerationError(Exception):
    """All candidate short codes are occupied by other URLs."""


class LinkRepository:
    def __init__(self, redis_client: RedisClient, max_attempts: int = 100) -> None:
        self._redis_client = redis_client
        self._max_attempts = max_attempts

    async def create(self, url: str) -> str:
        base_code = sha256(url.encode("utf-8")).hexdigest()[:6]
        for attempt in range(self._max_attempts):
            code = base_code if attempt == 0 else f"{base_code}-{attempt}"
            key = f"link:{code}"
            if await self._redis_client.set_if_absent(key, url):
                return code
            if await self._redis_client.get(key) == url:
                return code
        raise CodeGenerationError("Short code generation attempts exhausted")

    async def get_url(self, code: str) -> str | None:
        return await self._redis_client.get(f"link:{code}")
