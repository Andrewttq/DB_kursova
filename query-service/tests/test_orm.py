"""Завдання 17: ORM-об'єкт перетворюється на доменний Recipe (без БД)."""

from query_service.adapters.outbound.orm.models import RecipeDocument
from query_service.adapters.outbound.orm.repositories import to_recipe
from query_service.domain.recipe import Recipe


def test_orm_document_maps_to_domain_recipe():
    doc = RecipeDocument.model_construct(
        id="r-1", title="Борщ", chef_id="c-1", ingredients=["буряк"]
    )
    recipe = to_recipe(doc)
    assert recipe == Recipe(
        id="r-1", title="Борщ", chef_id="c-1", cuisine=None, ingredients=["буряк"]
    )
