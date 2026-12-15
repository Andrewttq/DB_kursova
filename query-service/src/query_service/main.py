"""Точка входу query-service (FastAPI).

Запуск (з кореня репозиторію):
    uv run --package query-service uvicorn query_service.main:app --reload
Після запуску:
    http://localhost:8000       — веб-інтерфейс
    http://localhost:8000/docs  — автоматична документація API (Swagger)
"""

import asyncio
import logging.config
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

import yaml
from beanie import init_beanie
from elasticsearch import ApiError as ElasticsearchApiError
from elasticsearch import ConnectionError as ElasticsearchConnectionError
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from neo4j.exceptions import ServiceUnavailable as Neo4jServiceUnavailable
from pymongo.errors import PyMongoError
from redis.exceptions import ConnectionError as RedisConnectionError

from contracts.logstream import setup_redis_logging
from query_service.adapters.outbound.orm.models import ORM_MODELS
from query_service.container import build_container
from query_service.settings import Settings

settings = Settings()
os.makedirs("logs", exist_ok=True)
with open(settings.log_config, encoding="utf-8") as f:
    logging.config.dictConfig(yaml.safe_load(f))
# Логи всіх сервісів збираються в Redis і показуються на сторінці /logs (завдання 19).
setup_redis_logging("query-service", "query_service", settings.redis_url)

container = build_container(settings)
templates = Jinja2Templates(directory=Path(__file__).parent / "templates")


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    """Код до yield виконується при старті, після — при зупинці сервісу."""
    if settings.mongo_read_mode == "orm":
        # ORM треба один раз «познайомити» з базою: Beanie дізнається, які класи
        # відповідають яким колекціям. Без цього RecipeDocument.get() не працює.
        await init_beanie(database=container.mongo[settings.mongo_db], document_models=ORM_MODELS)
    # Фонове читання з БД (другий слайдер на головній); за замовчуванням зупинене.
    reader_task = asyncio.create_task(container.shadow_reader.run_forever())
    yield
    reader_task.cancel()
    await container.close()


app = FastAPI(title="Recipes Hub — query-service", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=Path(__file__).parent / "static"), name="static")
for router in container.routers:
    app.include_router(router)


# Яку частину системи «впізнаємо» за типом помилки (для зрозумілого повідомлення).
DB_ERRORS = {
    PyMongoError: "MongoDB",
    ElasticsearchConnectionError: "Elasticsearch",
    ElasticsearchApiError: "Elasticsearch",
    Neo4jServiceUnavailable: "Neo4j",
    RedisConnectionError: "Redis",
}


async def db_unavailable_handler(request: Request, exc: Exception) -> Response:
    """Завдання 21: якщо база впала, користувач бачить зрозуміле повідомлення, а не «500».

    HTMX не підставляє на сторінку відповіді з кодом 5xx, тому для шматків сторінки
    віддаємо 200 з текстом помилки, а для звичайних сторінок і API — 503.
    """
    what = next((n for t, n in DB_ERRORS.items() if isinstance(exc, t)), "база даних")
    logging.getLogger("query_service").error("%s недоступна: %s", what, exc)
    detail = type(exc).__name__
    if request.url.path.startswith("/api"):
        return JSONResponse(status_code=503, content={"detail": f"{what} недоступна"})
    if request.headers.get("HX-Request"):
        return HTMLResponse(f'<p class="badge empty">{what} зараз недоступна ({detail}).</p>')
    return templates.TemplateResponse(
        request, "unavailable.html", {"what": what, "detail": detail}, status_code=503
    )


for error_type in DB_ERRORS:
    app.add_exception_handler(error_type, db_unavailable_handler)


@app.exception_handler(NotImplementedError)
async def not_implemented_handler(_: Request, __: NotImplementedError) -> JSONResponse:
    """Поки методи-заглушки не реалізовано, повертаємо 501 замість 500."""
    return JSONResponse(status_code=501, content={"detail": "Ще не реалізовано"})
