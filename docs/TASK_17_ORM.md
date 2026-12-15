# Завдання 17: ORM

## ORM (Beanie)

ORM — це робота з базою через класи замість «сирих» запитів-словників.

| Без ORM (драйвер PyMongo) | З ORM (Beanie) |
|---|---|
| `await db.recipes.find_one({"_id": "r-1"})` → `dict` | `await RecipeDocument.get("r-1")` → об'єкт |
| `{"cook_time_min": {"$lte": 30}}` | `RecipeDocument.cook_time_min <= 30` |
| типи полів ніхто не перевіряє | pydantic перевіряє типи кожного поля |

- Моделі: `query-service/.../adapters/outbound/orm/models.py` (`RecipeDocument`, `ChefDocument`).
- Репозиторії: `orm/repositories.py` реалізують **ті самі порти**, що й драйверні. Тому сервіси й контролери не змінилися взагалі: у `container.py` підставляється інший клас.
- Перемикач у `.env`: `MONGO_READ_MODE=orm` (за замовчуванням) або `driver`.
- Запис (writer-service) лишився на драйвері: він пише пачками по 500 через `bulk_write`, а ORM додає перевірку кожного об'єкта і робить запис повільнішим. Це свідомий вибір: ORM там, де зручність (читання карток), драйвер там, де швидкість (масовий запис).
- Аналог у Java — Hibernate / Spring Data MongoDB.
