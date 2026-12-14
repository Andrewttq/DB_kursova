"""Вихідні порти фонового читання (слайдер «швидкість читання»)."""

from abc import ABC, abstractmethod

from query_service.domain.stats import ReaderConfig


class ReaderConfigPort(ABC):
    """Швидкість читання і Старт/Стоп (реалізація: RedisReaderConfigRepository)."""

    @abstractmethod
    async def get(self) -> ReaderConfig: ...

    @abstractmethod
    async def save(self, config: ReaderConfig) -> None: ...


class ReadCounterPort(ABC):
    """Лічильники прочитаного (реалізація: RedisReadCounter)."""

    @abstractmethod
    async def add(self, reads: int, repeats: int) -> None: ...


class RecipeIdSourcePort(ABC):
    """Випадкові id рецептів, які читатимемо (реалізація: MongoRecipeIdSource)."""

    @abstractmethod
    async def sample_ids(self, count: int) -> list[str]: ...
