"""ORM-моделі MongoDB (завдання 17) на бібліотеці Beanie.

ORM (Object-Relational / Object-Document Mapping) — це коли з базою працюють
через звичайні класи, а не через «сирі» запити-словники:

    без ORM:  await db.recipes.find_one({"_id": "r-1"})          -> dict
    з ORM:    await RecipeDocument.get("r-1")                      -> об'єкт RecipeDocument

Один клас = одна колекція, один об'єкт = один документ, одне поле = одне поле документа.
Beanie сам перевіряє типи полів (через pydantic) і будує запити з виразів Python:
    RecipeDocument.find(RecipeDocument.cook_time_min <= 30)
перетворюється на {"cook_time_min": {"$lte": 30}}.

Аналог у Java — Hibernate / Spring Data, у Python для SQL — SQLAlchemy.
"""

from beanie import Document
from pydantic import Field


class RecipeDocument(Document):
    """Колекція `recipes`: картка рецепта (пише writer-service)."""

    id: str  # _id у MongoDB, наприклад "r-137739"
    title: str = ""
    chef_id: str = ""
    cuisine: str | None = None
    cook_time_min: int | None = None
    calories: float | None = None
    tags: list[str] = Field(default_factory=list)
    ingredients: list[str] = Field(default_factory=list)
    steps: list[str] = Field(default_factory=list)
    description: str = ""

    class Settings:
        name = "recipes"  # назва колекції


class ChefDocument(Document):
    """Колекція `chefs`: шеф-кухар."""

    id: str  # наприклад "c-47892"
    full_name: str = "невідомий автор"

    class Settings:
        name = "chefs"


ORM_MODELS = [RecipeDocument, ChefDocument]
