"""Доменні класи журналу логів (завдання 19)."""

from dataclasses import dataclass
from datetime import datetime

# Порядок важливий: фільтр «від рівня» показує цей рівень і всі серйозніші.
LEVELS = ("DEBUG", "INFO", "WARNING", "ERROR")


@dataclass
class LogEntry:
    """Один рядок логу будь-якого сервісу."""

    timestamp: datetime
    service: str  # query-service, ingest-service, writer-mongo, writer-es, writer-neo4j
    level: str
    logger: str
    message: str


def level_at_least(level: str, minimum: str) -> bool:
    """Чи рівень `level` не нижчий за `minimum` (ERROR >= WARNING >= INFO >= DEBUG)."""
    if level not in LEVELS or minimum not in LEVELS:
        return True
    return LEVELS.index(level) >= LEVELS.index(minimum)
