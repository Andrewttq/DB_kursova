"""Репозиторії для читання через ORM (Beanie).

Реалізують ті самі порти, що й MongoRecipeReadRepository / MongoChefReadRepository
(див. ../mongo_repositories.py). Тому решта коду (сервіси, фасади, контролери)
не помічає, ORM під ним чи драйвер: у container.py ми просто підставляємо інший клас.
Перемикач — змінна MONGO_READ_MODE=orm|driver у .env.
"""

from beanie.operators import In

from query_service.adapters.outbound.orm.models import ChefDocument, RecipeDocument
from query_service.application.ports.outbound.chef_repositories import ChefReadRepository
from query_service.application.ports.outbound.recipe_repositories import RecipeReadRepository
from query_service.domain.chef import Chef
from query_service.domain.recipe import Recipe


def to_recipe(doc: RecipeDocument) -> Recipe:
    """ORM-об'єкт -> доменний Recipe (домен не залежить від бібліотеки Beanie)."""
    return Recipe(
        id=doc.id,
        title=doc.title,
        chef_id=doc.chef_id,
        cuisine=doc.cuisine,
        cook_time_min=doc.cook_time_min,
        calories=doc.calories,
        tags=doc.tags,
        ingredients=doc.ingredients,
        steps=doc.steps,
        description=doc.description,
    )


class OrmRecipeReadRepository(RecipeReadRepository):
    async def find_by_id(self, recipe_id: str) -> Recipe | None:
        doc = await RecipeDocument.get(recipe_id)
        return to_recipe(doc) if doc is not None else None

    async def find_by_ids(self, recipe_ids: list[str]) -> list[Recipe]:
        if not recipe_ids:
            return []
        docs = await RecipeDocument.find(In(RecipeDocument.id, recipe_ids)).to_list()
        by_id = {d.id: to_recipe(d) for d in docs}
        # $in не зберігає порядок, тому відновлюємо порядок вхідного списку
        return [by_id[rid] for rid in recipe_ids if rid in by_id]

    async def find_by_chef(self, chef_id: str, limit: int) -> list[Recipe]:
        docs = await RecipeDocument.find(RecipeDocument.chef_id == chef_id).limit(limit).to_list()
        return [to_recipe(d) for d in docs]

    async def find_by_filter(
        self,
        cuisine: str | None,
        max_cook_time_min: int | None,
        max_calories: float | None,
        skip: int,
        limit: int,
    ) -> list[Recipe]:
        conditions = []
        if cuisine:
            conditions.append(RecipeDocument.cuisine == cuisine)
        if max_cook_time_min is not None:
            conditions.append(RecipeDocument.cook_time_min <= max_cook_time_min)
        if max_calories is not None:
            conditions.append(RecipeDocument.calories <= max_calories)
        # Так само, як у драйверній версії: з фільтром часу сортуємо за часом, інакше за назвою.
        order = ["+cook_time_min", "+_id"] if max_cook_time_min is not None else ["+name", "+_id"]
        query = RecipeDocument.find(*conditions).sort(*order).skip(skip).limit(limit)
        return [to_recipe(d) for d in await query.to_list()]


class OrmChefReadRepository(ChefReadRepository):
    async def find_by_id(self, chef_id: str) -> Chef | None:
        doc = await ChefDocument.get(chef_id)
        return Chef(id=doc.id, full_name=doc.full_name) if doc is not None else None
