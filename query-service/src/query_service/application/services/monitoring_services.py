"""Прикладні сервіси панелі моніторингу."""

import time
from collections import deque
from collections.abc import Callable

from query_service.application.limits import MAX_RATE, MIN_RATE
from query_service.application.ports.outbound.monitoring_ports import (
    IngestConfigPort,
    QueueMetricsPort,
    StatsReadRepository,
)
from query_service.domain.stats import IngestConfig, SystemStats

WRITER_ROLES = ("mongo", "es", "neo4j")
# Швидкість рахуємо за кілька секунд, щоб цифра не стрибала від пачки до пачки.
RATE_WINDOW_SEC = 5.0
CHART_POINTS = 60


class StatsService:
    """Збирає статистику з кількох джерел в один знімок.

    Вимога методички: швидкість запису на UI має братися зі звернення до БД,
    а не з пам'яті процесу. Тому все читається з Redis і RabbitMQ.
    """

    def __init__(
        self,
        stats: StatsReadRepository,
        queue: QueueMetricsPort,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._stats = stats
        self._queue = queue
        self._clock = clock
        # Попередні знімки лічильників: (час, опубліковано, збережено за сховищами).
        # Самі лічильники — у Redis; тут лише кілька точок, щоб порахувати різницю за час.
        self._history: deque[tuple[float, int, dict[str, int]]] = deque()
        self._read_history: deque[tuple[float, int]] = deque()
        # Точки для графіка на панелі: остання хвилина (панель опитує раз на секунду).
        self.chart: dict[str, deque[float]] = {
            name: deque(maxlen=CHART_POINTS)
            for name in ("published", "mongo", "es", "neo4j", "reads")
        }

    async def snapshot(self) -> SystemStats:
        counters = await self._stats.get_counters()
        published = counters.get("published", 0)
        saved = {r: counters.get(f"saved:{r}", 0) for r in WRITER_ROLES}
        published_rps, saved_rps = self._rates(published, saved)
        reads = counters.get("reads", 0)
        repeats = counters.get("reads_repeat", 0)
        read_rps = self._read_rate(reads)
        self.chart["published"].append(published_rps)
        for role in WRITER_ROLES:
            self.chart[role].append(saved_rps[role])
        self.chart["reads"].append(read_rps)
        return SystemStats(
            read_total=counters.get("read", 0),
            published_total=published,
            saved_total=saved,
            failed_total=sum(counters.get(f"failed:{r}", 0) for r in WRITER_ROLES),
            write_rps=float(await self._stats.get_saved_last_second()),
            queue_depths=await self._queue.get_queue_depths(),
            published_rps=published_rps,
            saved_rps=saved_rps,
            reads_total=reads,
            read_rps=read_rps,
            repeat_share=repeats / reads if reads else 0.0,
            chart={name: list(points) for name, points in self.chart.items()},
        )

    def _read_rate(self, reads: int) -> float:
        """Читань/с за ~5 с — так само, як швидкість запису."""
        now = self._clock()
        self._read_history.append((now, reads))
        while len(self._read_history) > 2 and now - self._read_history[1][0] >= RATE_WINDOW_SEC:
            self._read_history.popleft()
        then, old = self._read_history[0]
        return max(0.0, (reads - old) / (now - then)) if now > then else 0.0

    def _rates(self, published: int, saved: dict[str, int]) -> tuple[float, dict[str, float]]:
        """Записів/с = (лічильник зараз - лічильник ~5 с тому) / минулий час."""
        now = self._clock()
        self._history.append((now, published, saved))
        while len(self._history) > 2 and now - self._history[1][0] >= RATE_WINDOW_SEC:
            self._history.popleft()
        then, old_published, old_saved = self._history[0]
        elapsed = now - then
        if elapsed <= 0:
            return 0.0, {r: 0.0 for r in WRITER_ROLES}
        # max(0, ...) — якщо лічильники в Redis скинули, швидкість не стає від'ємною
        return (
            max(0.0, (published - old_published) / elapsed),
            {r: max(0.0, (saved[r] - old_saved.get(r, 0)) / elapsed) for r in WRITER_ROLES},
        )


class GeneratorControlService:
    """Читання та зміна швидкості завантаження."""

    def __init__(self, config: IngestConfigPort, default_rate: int) -> None:
        self._config = config
        self._default_rate = default_rate

    async def get(self) -> IngestConfig:
        # У Redis може лежати значення, збережене до зміни меж (наприклад, 1000) — показуємо
        # його в поточних межах, інакше DTO не пройде перевірку і сторінка впаде з 500.
        return _clamp(await self._config.get())

    async def update(self, config: IngestConfig) -> IngestConfig:
        """Обмежити швидкість межами MIN_RATE..MAX_RATE (application/limits.py) і зберегти."""
        clamped = _clamp(config)
        await self._config.save(clamped)
        return clamped


def _clamp(config: IngestConfig) -> IngestConfig:
    return IngestConfig(
        rate_per_sec=max(MIN_RATE, min(MAX_RATE, config.rate_per_sec)), running=config.running
    )
