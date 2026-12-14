"""Прикладний сервіс — бізнес-логіка ingest-service.

Реалізує вхідний порт IngestUseCase і використовує лише вихідні порти (інтерфейси).
Зверніть увагу: тут немає жодного імпорту aio_pika, redis чи csv. Конкретні
реалізації портів передаються в конструктор ззовні (див. container.py) —
це і є впровадження залежностей (Dependency Injection).
"""

import logging

from ingest_service.application.ports.inbound.ingest_use_case import IngestUseCase
from ingest_service.application.ports.outbound.ingest_config_port import IngestConfigPort
from ingest_service.application.ports.outbound.ingest_stats_port import IngestStatsPort
from ingest_service.application.ports.outbound.recipe_publisher_port import RecipePublisherPort
from ingest_service.application.ports.outbound.recipe_source_port import RecipeSourcePort
from ingest_service.application.services.backpressure import Backpressure
from ingest_service.application.services.rate_limiter import RateLimiter

logger = logging.getLogger(__name__)


class IngestService(IngestUseCase):
    def __init__(
        self,
        source: RecipeSourcePort,
        publisher: RecipePublisherPort,
        config: IngestConfigPort,
        stats: IngestStatsPort,
        rate_limiter: RateLimiter,
        backpressure: Backpressure | None = None,
    ) -> None:
        self._source = source
        self._publisher = publisher
        self._config = config
        self._stats = stats
        self._rate_limiter = rate_limiter
        self._backpressure = backpressure

    async def run_tick(self) -> int:
        """Один такт:
        1. config.is_running() — якщо вимкнено, нічого не робити;
        2. якщо черги переповнені (backpressure) — чекати, доки writer'и їх розберуть;
        3. config.get_rate() -> rate_limiter.batch_size(rate);
        4. source.next_batch(size) -> stats.incr_read(...);
        5. publisher.publish_batch(batch) -> stats.incr_published(...).
        """
        if not await self._config.is_running():
            self._rate_limiter.reset()
            return 0
        if await self._queues_full():
            self._rate_limiter.reset()  # після паузи без «залпу» накопичених маркерів
            return 0
        size = self._rate_limiter.batch_size(await self._config.get_rate())
        if size == 0:
            return 0  # при малій швидкості маркери накопичуються кілька тактів

        batch = await self._source.next_batch(size)
        if not batch:
            return 0
        await self._stats.incr_read(len(batch))

        published = await self._publisher.publish_batch(batch)
        await self._stats.incr_published(published)
        logger.debug("Такт: прочитано %d, опубліковано %d", len(batch), published)
        return published

    async def _queues_full(self) -> bool:
        bp = self._backpressure
        if bp is None:
            return False
        if bp.due():
            was_paused = bp.paused
            depth = await self._publisher.max_queue_depth()
            if bp.update(depth) and not was_paused:
                logger.warning(
                    "Черга переповнена (%d >= %d): генератор чекає, доки writer'и її розберуть",
                    depth,
                    bp.high,
                )
            elif was_paused and not bp.paused:
                logger.info("Черга розібрана до %d: генератор продовжує", depth)
        return bp.paused
