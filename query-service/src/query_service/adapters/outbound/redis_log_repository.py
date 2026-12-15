"""Вихідний адаптер Redis для журналу логів.

Сервіси пишуть логи в Redis Stream `logs:stream` (див. contracts/logstream.py).
XREVRANGE читає потік з кінця, тобто найновіші рядки першими.
Рівні логів лежать у ключах `logs:level:<сервіс>`, список сервісів — у множині `logs:services`.
"""

from datetime import UTC, datetime

from redis.asyncio import Redis

from query_service.application.ports.outbound.log_ports import LogRepository
from query_service.domain.logs import LogEntry

STREAM_KEY = "logs:stream"
LEVEL_KEY_PREFIX = "logs:level:"
SERVICES_KEY = "logs:services"


def _text(value: bytes | str | None) -> str:
    if value is None:
        return ""
    return value.decode("utf-8", "replace") if isinstance(value, bytes) else value


class RedisLogRepository(LogRepository):
    def __init__(self, client: Redis) -> None:
        self._client = client

    async def recent(self, limit: int) -> list[LogEntry]:
        rows = await self._client.xrevrange(STREAM_KEY, count=limit)
        result = []
        for _id, fields in rows:
            data = {_text(k): _text(v) for k, v in fields.items()}
            result.append(
                LogEntry(
                    timestamp=datetime.fromtimestamp(float(data.get("ts") or 0), UTC),
                    service=data.get("service", "?"),
                    level=data.get("level", "INFO"),
                    logger=data.get("logger", ""),
                    message=data.get("msg", ""),
                )
            )
        return result

    async def get_levels(self) -> dict[str, str]:
        services = sorted(_text(s) for s in await self._client.smembers(SERVICES_KEY))
        if not services:
            return {}
        values = await self._client.mget([LEVEL_KEY_PREFIX + s for s in services])
        return {s: _text(v) or "INFO" for s, v in zip(services, values, strict=True)}

    async def set_level(self, service: str, level: str) -> None:
        await self._client.set(LEVEL_KEY_PREFIX + service, level)
