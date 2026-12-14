"""Точка входу writer-service.

Запуск (з кореня репозиторію):
    uv run --package writer-service python -m writer_service.main
Екземплярів три, по одному на сховище. Роль задає змінна оточення WRITER_ROLE
(mongo, es або neo4j; за замовчуванням mongo), наприклад у PowerShell:
    $env:WRITER_ROLE = "es"; uv run --package writer-service python -m writer_service.main
"""

import asyncio
import logging.config
import os

import yaml

from contracts.logstream import setup_redis_logging
from writer_service.container import build_container
from writer_service.settings import Settings


def setup_logging(path: str) -> None:
    os.makedirs("logs", exist_ok=True)
    with open(path, encoding="utf-8") as f:
        logging.config.dictConfig(yaml.safe_load(f))


async def main() -> None:
    settings = Settings()
    setup_logging(settings.log_config)
    setup_redis_logging(f"writer-{settings.writer_role}", "writer_service", settings.redis_url)
    container = build_container(settings)

    # Схему сховища готуємо один раз при старті, до читання черги.
    if settings.writer_role == "es":
        await container.es_index.ensure_index()
    elif settings.writer_role == "neo4j":
        await container.graph.ensure_schema()
    await container.consumer.start()
    logging.getLogger("writer_service").info(
        "writer-service запущено, роль: %s", settings.writer_role
    )
    try:
        await asyncio.Event().wait()  # працюємо, доки процес не зупинять (Ctrl+C)
    finally:
        await container.consumer.stop()
        await container.close()


if __name__ == "__main__":
    asyncio.run(main())
