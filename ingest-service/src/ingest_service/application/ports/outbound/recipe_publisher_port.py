"""Вихідний порт — публікація рецептів для інших сервісів."""

from abc import ABC, abstractmethod

from ingest_service.domain.raw_recipe import RawRecipe


class RecipePublisherPort(ABC):
    @abstractmethod
    async def publish_batch(self, recipes: list[RawRecipe]) -> int:
        """Опублікувати пачку рецептів. Повертає кількість успішно опублікованих."""

    @abstractmethod
    async def max_queue_depth(self) -> int:
        """Скільки повідомлень у найдовшій із черг (для зворотного тиску)."""
