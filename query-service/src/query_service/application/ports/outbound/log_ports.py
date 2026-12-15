"""Вихідний порт журналу логів (реалізація: RedisLogRepository)."""

from abc import ABC, abstractmethod

from query_service.domain.logs import LogEntry


class LogRepository(ABC):
    @abstractmethod
    async def recent(self, limit: int) -> list[LogEntry]:
        """Останні `limit` рядків логів усіх сервісів, найновіші першими."""

    @abstractmethod
    async def get_levels(self) -> dict[str, str]:
        """Сервіс -> поточний рівень логів."""

    @abstractmethod
    async def set_level(self, service: str, level: str) -> None:
        """Змінити рівень логів сервісу (сервіс підхопить його за ~2 с)."""
