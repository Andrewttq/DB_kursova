"""Вхідний порт блоку «Стан системи»."""

from abc import ABC, abstractmethod

from query_service.domain.system import SystemStatus


class SystemStatusUseCase(ABC):
    @abstractmethod
    async def status(self) -> SystemStatus:
        """Стан баз, брокера і вузлів кожного шарда MongoDB."""
