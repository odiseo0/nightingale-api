from dataclasses import dataclass
from time import monotonic


@dataclass(frozen=True, slots=True)
class _CacheEntry:
    value: str
    expires_at: float | None


class InMemoryCache:
    def __init__(self) -> None:
        self._entries: dict[str, _CacheEntry] = {}

    async def start(self) -> None:
        pass

    async def get(self, key: str) -> str | None:
        entry = self._entries.get(key)

        if entry is None:
            return None

        if entry.expires_at is not None and entry.expires_at <= monotonic():
            del self._entries[key]
            return None

        return entry.value

    async def pop(self, key: str) -> str | None:
        entry = self._entries.pop(key, None)

        if entry is None:
            return None

        if entry.expires_at is not None and entry.expires_at <= monotonic():
            return None

        return entry.value

    async def set(
        self,
        key: str,
        value: str,
        *,
        ttl_seconds: int | None = None,
    ) -> None:
        expires_at = None

        if ttl_seconds is not None:
            expires_at = monotonic() + ttl_seconds

        self._entries[key] = _CacheEntry(value=value, expires_at=expires_at)

    async def increment(
        self,
        key: str,
        *,
        ttl_seconds: int,
    ) -> int:
        safe_ttl = max(1, ttl_seconds)
        now = monotonic()
        entry = self._entries.get(key)

        if (
            entry is None
            or (entry.expires_at is not None and entry.expires_at <= now)
            or not entry.value.isdigit()
        ):
            self._entries[key] = _CacheEntry(value="1", expires_at=now + safe_ttl)
            return 1

        next_value = int(entry.value) + 1
        expires_at = (
            entry.expires_at if entry.expires_at is not None else now + safe_ttl
        )
        self._entries[key] = _CacheEntry(value=str(next_value), expires_at=expires_at)
        return next_value

    async def delete(self, key: str) -> None:
        self._entries.pop(key, None)

    async def delete_prefix(self, prefix: str) -> None:
        matching_keys = [key for key in self._entries if key.startswith(prefix)]

        for key in matching_keys:
            del self._entries[key]

    async def close(self) -> None:
        pass
