"""Вхідний порт сторінки логів."""

from abc import ABC, abstractmethod

from query_service.domain.logs import LogEntry


class LogsUseCase(ABC):
    @abstractmethod
    async def search(
        self, min_level: str, service: str | None, text: str | None, limit: int
    ) -> list[LogEntry]: ...

    @abstractmethod
    async def levels(self) -> dict[str, str]: ...

    @abstractmethod
    async def set_level(self, service: str, level: str) -> None: ...
