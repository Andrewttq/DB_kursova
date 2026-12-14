"""Завдання 19: фільтр логів за рівнем, сервісом і текстом (без Redis, на фейку)."""

from datetime import datetime

from query_service.application.ports.outbound.log_ports import LogRepository
from query_service.application.services.log_service import LogService
from query_service.domain.logs import LogEntry

# ------------------------------------------------------------------ логи (завдання 19)


class FakeLogs(LogRepository):
    def __init__(self, entries):
        self.entries = entries
        self.levels = {"query-service": "INFO"}

    async def recent(self, limit):
        return self.entries[:limit]

    async def get_levels(self):
        return dict(self.levels)

    async def set_level(self, service, level):
        self.levels[service] = level


def entry(level, service, message):
    return LogEntry(datetime.now(), service, level, "test", message)


LOGS = [
    entry("ERROR", "writer-mongo", "Пачку не записано"),
    entry("INFO", "writer-mongo", "Записано пачку з 500 рецептів"),
    entry("DEBUG", "query-service", "Redis відповів за 1 мс"),
    entry("WARNING", "query-service", "Neo4j недоступний"),
]


async def test_filter_by_level_shows_level_and_more_serious():
    found = await LogService(FakeLogs(LOGS)).search("WARNING", None, None, 100)
    assert [e.level for e in found] == ["ERROR", "WARNING"]


async def test_filter_by_service_and_text():
    found = await LogService(FakeLogs(LOGS)).search("DEBUG", "writer-mongo", "пачку", 100)
    assert len(found) == 2
    assert all(e.service == "writer-mongo" for e in found)


async def test_set_level_rejects_unknown_level():
    service = LogService(FakeLogs(LOGS))
    await service.set_level("query-service", "DEBUG")
    assert (await service.levels())["query-service"] == "DEBUG"
    try:
        await service.set_level("query-service", "LOUD")
    except ValueError:
        pass
    else:
        raise AssertionError("очікували ValueError")
