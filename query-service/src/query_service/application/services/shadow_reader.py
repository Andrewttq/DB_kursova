"""Фонове («тіньове») читання з БД із заданою швидкістю.

Вимога методички: на UI має бути повзунок швидкості читання з БД, яке йде
у фоні, і видно, скільки читань виконується зараз. Запити можуть повторюватись,
але не більше 20 %.

Як працює: 10 разів на секунду ShadowReader бере з Redis швидкість і робить
rate / 10 читань картки рецепта з MongoDB (find_one за _id) паралельно.
Id беремо з випадкової вибірки ($sample). З імовірністю 20 % читаємо id, який
уже читали недавно (повтор), інакше — новий. Скільки прочитано і скільки з них
повторів, пишемо в лічильники Redis, а панель рахує з них швидкість.
"""

import asyncio
import logging
import random
import time
from collections import deque

from query_service.application.limits import MAX_READ_RATE, MIN_READ_RATE
from query_service.application.ports.outbound.reader_ports import (
    ReadCounterPort,
    ReaderConfigPort,
    RecipeIdSourcePort,
)
from query_service.application.ports.outbound.recipe_repositories import RecipeReadRepository
from query_service.domain.stats import ReaderConfig

log = logging.getLogger(__name__)

TICK_SEC = 0.1
REPEAT_SHARE = 0.2  # не більше 20 % повторних читань
SAMPLE_SIZE = 500
# одночасних запитів до Mongo. Читання працює в тому ж процесі, що й сайт: із 50
# паралельними запитами воно забирало цикл подій, і пошук чекав у черзі.
MAX_PARALLEL = 10


class ShadowReader:
    def __init__(
        self,
        config: ReaderConfigPort,
        recipes: RecipeReadRepository,
        ids: RecipeIdSourcePort,
        counter: ReadCounterPort,
        rng: random.Random | None = None,
    ) -> None:
        self._config = config
        self._recipes = recipes
        self._ids = ids
        self._counter = counter
        self._rng = rng or random.Random()
        self._pool: list[str] = []  # нові id, які ще не читали
        self._recent: deque[str] = deque(maxlen=1000)  # недавно прочитані (для повторів)
        self._tokens = 0.0
        self._sem = asyncio.Semaphore(MAX_PARALLEL)

    async def next_ids(self, count: int) -> tuple[list[str], int]:
        """Вибрати `count` id: ~80 % нових, ~20 % повторів. Повертає (id, кількість повторів)."""
        result: list[str] = []
        repeats = 0
        for _ in range(count):
            if self._recent and self._rng.random() < REPEAT_SHARE:
                result.append(self._rng.choice(self._recent))
                repeats += 1
                continue
            if not self._pool:
                self._pool = await self._ids.sample_ids(SAMPLE_SIZE)
                if not self._pool:
                    break  # база порожня — читати нічого
            recipe_id = self._pool.pop()
            self._recent.append(recipe_id)
            result.append(recipe_id)
        return result, repeats

    async def _read_one(self, recipe_id: str) -> None:
        async with self._sem:
            await self._recipes.find_by_id(recipe_id)

    async def tick(self, elapsed: float) -> int:
        """Один такт: прочитати стільки, скільки належить за `elapsed` секунд."""
        config = clamp_reader(await self._config.get())
        if not config.running:
            self._tokens = 0.0
            return 0
        self._tokens += config.rate_per_sec * min(elapsed, 1.0)
        count = int(self._tokens)
        self._tokens -= count
        if count == 0:
            return 0
        ids, repeats = await self.next_ids(count)
        if not ids:
            return 0
        await asyncio.gather(*(self._read_one(i) for i in ids))
        await self._counter.add(len(ids), repeats)
        log.debug("Фонове читання: %d карток з Mongo, повторів %d", len(ids), repeats)
        return len(ids)

    async def run_forever(self) -> None:
        last = time.monotonic()
        while True:
            await asyncio.sleep(TICK_SEC)
            now = time.monotonic()
            try:
                await self.tick(now - last)
            except Exception as exc:  # noqa: BLE001 — БД недоступна: пробуємо далі
                log.warning("Фонове читання не вдалося: %s", exc)
                await asyncio.sleep(1)
            last = now


class ReaderControlService:
    """Читання і зміна швидкості фонового читання (межі — application/limits.py)."""

    def __init__(self, config: ReaderConfigPort) -> None:
        self._config = config

    async def get(self) -> ReaderConfig:
        return clamp_reader(await self._config.get())

    async def update(self, config: ReaderConfig) -> ReaderConfig:
        clamped = clamp_reader(config)
        await self._config.save(clamped)
        return clamped


def clamp_reader(config: ReaderConfig) -> ReaderConfig:
    """Значення з Redis могло бути збережене до зміни меж — приводимо до поточних."""
    return ReaderConfig(
        rate_per_sec=max(MIN_READ_RATE, min(MAX_READ_RATE, config.rate_per_sec)),
        running=config.running,
    )
