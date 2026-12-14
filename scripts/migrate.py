"""Завдання 16: міграції — перенесення даних на інший сервер і зміни схеми.

1) Перенести дані на інший сервер MongoDB (наприклад, зі старого сервера на новий
   або з кластера на окремий сервер). Копіюємо пачками по 1000, запис через upsert:
   якщо перенесення обірвалося, його можна просто запустити ще раз — дублікатів не буде,
   а --resume продовжить з місця зупинки. У кінці звіряємо кількість документів.

       uv run python scripts/migrate.py copy --to mongodb://localhost:27030
       uv run python scripts/migrate.py copy --from mongodb://localhost:27017 --to ... --resume

2) Міграції схеми з версіями (як Flyway / Liquibase у Java чи Alembic у Python).
   Кожна міграція — функція з номером. У колекції `_migrations` записуємо, які вже
   виконано, тому кожна виконується рівно один раз і в однаковому порядку на будь-якому сервері.

       uv run python scripts/migrate.py status      — які міграції виконано, які ні
       uv run python scripts/migrate.py up          — виконати нові

Демонстрація перенесення на «новий сервер» (окремий контейнер MongoDB):
       docker run -d --name mongo-new -p 27030:27017 mongo:8.0
       uv run python scripts/migrate.py copy --to mongodb://localhost:27030
       docker rm -f mongo-new
"""

import argparse
import time
from datetime import UTC, datetime

from pymongo import MongoClient, ReplaceOne
from pymongo.database import Database

DB_NAME = "recipes"
COLLECTIONS = ["recipes", "chefs"]
BATCH = 1000
CHECKPOINT = "_migration_checkpoint"  # колекція на сервері-приймачі: до якого _id дійшли


# ------------------------------------------------------------ 1. перенесення даних


def copy_collection(src: Database, dst: Database, name: str, resume: bool) -> None:
    """Скопіювати одну колекцію пачками, впорядкованими за _id."""
    query: dict = {}
    if resume:
        mark = dst[CHECKPOINT].find_one({"_id": name})
        if mark:
            query = {"_id": {"$gt": mark["last_id"]}}
            print(f"  {name}: продовжую після _id={mark['last_id']}")

    total = src[name].estimated_document_count()
    done, started = 0, time.perf_counter()
    batch: list[ReplaceOne] = []
    last_id = None
    for doc in src[name].find(query).sort("_id", 1).batch_size(BATCH):
        batch.append(ReplaceOne({"_id": doc["_id"]}, doc, upsert=True))
        last_id = doc["_id"]
        if len(batch) == BATCH:
            done += flush(dst, name, batch, last_id)
            print(f"  {name}: {done} / ~{total}", end="\r")
    done += flush(dst, name, batch, last_id)
    speed = done / max(time.perf_counter() - started, 1e-6)
    print(f"  {name}: перенесено {done} документів ({speed:.0f}/с)          ")


def flush(dst: Database, name: str, batch: list[ReplaceOne], last_id) -> int:
    """Записати пачку і запам'ятати останній _id (щоб --resume продовжив звідси)."""
    if not batch:
        return 0
    dst[name].bulk_write(batch, ordered=False)
    dst[CHECKPOINT].replace_one({"_id": name}, {"_id": name, "last_id": last_id}, upsert=True)
    count = len(batch)
    batch.clear()
    return count


def copy(args: argparse.Namespace) -> None:
    src = MongoClient(args.source)[DB_NAME]
    dst = MongoClient(args.target)[DB_NAME]
    print(f"Перенесення {args.source} -> {args.target}")
    for name in COLLECTIONS:
        copy_collection(src, dst, name, args.resume)

    print("Звірка кількості документів:")
    ok = True
    for name in COLLECTIONS:
        a, b = src[name].count_documents({}), dst[name].count_documents({})
        ok &= a == b
        print(f"  {name}: джерело {a}, приймач {b} -> {'OK' if a == b else 'НЕ ЗБІГАЄТЬСЯ'}")
    print("Готово, дані перенесено повністю." if ok else "Є розбіжності, запустіть з --resume.")


# ------------------------------------------------------------ 2. міграції схеми


def m001_indexes(db: Database) -> str:
    """Індекси для фільтрів списку рецептів і для сторінки шефа."""
    db.recipes.create_index([("cuisine", 1), ("cook_time_min", 1), ("calories", 1)])
    db.recipes.create_index([("chef_id", 1)])
    return "створено 2 індекси"


def m002_ingredients_count(db: Database) -> str:
    """Нове поле n_ingredients — кількість інгредієнтів (для майбутнього фільтра).

    Оновлення з конвеєром агрегації: значення поля рахується з іншого поля прямо в базі,
    без перекачування документів у Python.
    """
    result = db.recipes.update_many(
        {"n_ingredients": {"$exists": False}},
        [{"$set": {"n_ingredients": {"$size": {"$ifNull": ["$ingredients", []]}}}}],
    )
    return f"оновлено документів: {result.modified_count}"


def m003_name_index(db: Database) -> str:
    """Індекс за назвою: сторінка «Рецепти» тепер сортує список за абеткою.

    Без індексу кожен шард сортував би всі свої рецепти в пам'яті на кожен запит сторінки.
    """
    db.recipes.create_index([("name", 1)])
    return "створено індекс name"


MIGRATIONS = [
    ("001", "індекси для фільтрів і шефів", m001_indexes),
    ("002", "поле n_ingredients", m002_ingredients_count),
    ("003", "індекс name для сортування списку", m003_name_index),
]


def status(args: argparse.Namespace) -> None:
    db = MongoClient(args.source)[DB_NAME]
    applied = {m["_id"]: m for m in db["_migrations"].find()}
    for version, title, _ in MIGRATIONS:
        mark = applied.get(version)
        state = f"виконано {mark['applied_at']:%Y-%m-%d %H:%M}" if mark else "НЕ виконано"
        print(f"  {version}  {title:<35} {state}")


def up(args: argparse.Namespace) -> None:
    db = MongoClient(args.source)[DB_NAME]
    applied = {m["_id"] for m in db["_migrations"].find({}, {"_id": 1})}
    pending = [m for m in MIGRATIONS if m[0] not in applied]
    if not pending:
        print("Усі міграції вже виконано.")
    for version, title, func in pending:
        result = func(db)
        db["_migrations"].insert_one(
            {"_id": version, "title": title, "applied_at": datetime.now(UTC), "result": result}
        )
        print(f"  {version}  {title}: {result}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Міграції MongoDB (завдання 16)")
    # --from можна вказати в будь-якій команді; за замовчуванням — наш кластер (mongos)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--from", dest="source", default="mongodb://localhost:27017")
    sub = parser.add_subparsers(dest="command", required=True)
    p_copy = sub.add_parser("copy", parents=[common], help="перенести дані на інший сервер")
    p_copy.add_argument("--to", dest="target", required=True)
    p_copy.add_argument("--resume", action="store_true", help="продовжити з місця зупинки")
    sub.add_parser("status", parents=[common], help="які міграції схеми виконано")
    sub.add_parser("up", parents=[common], help="виконати нові міграції схеми")
    args = parser.parse_args()
    {"copy": copy, "status": status, "up": up}[args.command](args)


if __name__ == "__main__":
    main()
