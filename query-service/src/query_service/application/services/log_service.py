"""Прикладний сервіс журналу логів: фільтр за рівнем, сервісом і пошук за текстом."""

from query_service.application.ports.outbound.log_ports import LogRepository
from query_service.domain.logs import LEVELS, LogEntry, level_at_least

# Скільки останніх рядків переглядаємо під час пошуку (у Redis їх зберігається ~5000).
SCAN_LIMIT = 5000


class LogService:
    def __init__(self, logs: LogRepository) -> None:
        self._logs = logs

    async def search(
        self, min_level: str, service: str | None, text: str | None, limit: int
    ) -> list[LogEntry]:
        """Найновіші рядки, що підходять під усі фільтри (не більше `limit`)."""
        needle = (text or "").strip().lower()
        result = []
        for entry in await self._logs.recent(SCAN_LIMIT):
            if not level_at_least(entry.level, min_level):
                continue
            if service and entry.service != service:
                continue
            if needle and needle not in entry.message.lower() and needle not in entry.logger:
                continue
            result.append(entry)
            if len(result) >= limit:
                break
        return result

    async def levels(self) -> dict[str, str]:
        return await self._logs.get_levels()

    async def set_level(self, service: str, level: str) -> None:
        if level not in LEVELS:
            raise ValueError(f"Невідомий рівень логів: {level}")
        await self._logs.set_level(service, level)
