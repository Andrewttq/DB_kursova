"""Фасад сторінки логів: LogsController -> LogsFacade -> LogService -> RedisLogRepository."""

from query_service.application.ports.inbound.log_use_cases import LogsUseCase
from query_service.application.services.log_service import LogService
from query_service.domain.logs import LogEntry


class LogsFacade(LogsUseCase):
    def __init__(self, logs: LogService) -> None:
        self._logs = logs

    async def search(
        self, min_level: str, service: str | None, text: str | None, limit: int
    ) -> list[LogEntry]:
        return await self._logs.search(min_level, service, text, limit)

    async def levels(self) -> dict[str, str]:
        return await self._logs.levels()

    async def set_level(self, service: str, level: str) -> None:
        await self._logs.set_level(service, level)
