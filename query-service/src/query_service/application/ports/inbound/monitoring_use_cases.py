"""Вхідні порти панелі моніторингу."""

from abc import ABC, abstractmethod

from query_service.application.dto import IngestConfigDTO, ReaderConfigDTO, StatsDTO


class StatsQueryUseCase(ABC):
    @abstractmethod
    async def get_stats(self) -> StatsDTO:
        """Поточна статистика системи (оновлюється на UI раз на секунду)."""


class GeneratorControlUseCase(ABC):
    @abstractmethod
    async def get_config(self) -> IngestConfigDTO: ...

    @abstractmethod
    async def update_config(self, config: IngestConfigDTO) -> IngestConfigDTO:
        """Зберегти нову швидкість / стан Старт-Стоп (значення слайдера з UI)."""


class ReaderControlUseCase(ABC):
    @abstractmethod
    async def get_reader(self) -> ReaderConfigDTO: ...

    @abstractmethod
    async def update_reader(self, config: ReaderConfigDTO) -> ReaderConfigDTO:
        """Швидкість фонового читання з БД / Старт-Стоп (другий слайдер)."""
