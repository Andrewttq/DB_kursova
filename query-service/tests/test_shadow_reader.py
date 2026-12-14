"""Слайдер читання: фонове читання з заданою швидкістю і ~20 % повторів (без БД)."""

import random

from query_fakes import FakeRecipes

from query_service.application.limits import MAX_READ_RATE
from query_service.application.ports.outbound.reader_ports import (
    ReadCounterPort,
    ReaderConfigPort,
    RecipeIdSourcePort,
)
from query_service.application.services.shadow_reader import ReaderControlService, ShadowReader
from query_service.domain.recipe import Recipe
from query_service.domain.stats import ReaderConfig

# ------------------------------------------------------- фонове читання (слайдер читання)


class FakeReaderConfig(ReaderConfigPort):
    def __init__(self, rate, running=True):
        self.config = ReaderConfig(rate, running)

    async def get(self):
        return self.config

    async def save(self, config):
        self.config = config


class FakeIds(RecipeIdSourcePort):
    def __init__(self, n):
        self.n = n
        self.calls = 0

    async def sample_ids(self, count):
        self.calls += 1
        start = (self.calls - 1) * count
        return [f"r-{i}" for i in range(start, min(start + count, self.n))]


class FakeCounter(ReadCounterPort):
    def __init__(self):
        self.reads = 0
        self.repeats = 0

    async def add(self, reads, repeats):
        self.reads += reads
        self.repeats += repeats


def make_reader(rate=1000, running=True):
    recipes = FakeRecipes(
        [Recipe(id=f"r-{i}", title="t", chef_id="c", cuisine=None) for i in range(5000)]
    )
    counter = FakeCounter()
    reader = ShadowReader(
        FakeReaderConfig(rate, running), recipes, FakeIds(5000), counter, random.Random(1)
    )
    return reader, counter


async def test_reader_reads_with_given_speed():
    reader, counter = make_reader(rate=150)
    for _ in range(10):  # 10 тактів по 0,1 с = 1 секунда
        await reader.tick(0.1)
    assert counter.reads == 150


async def test_rate_saved_above_limit_is_clamped():
    # У Redis лишилось 1000 з часів, коли межа була вищою: читаємо не більше MAX_READ_RATE
    reader, counter = make_reader(rate=1000)
    for _ in range(10):
        await reader.tick(0.1)
    assert counter.reads == MAX_READ_RATE
    shown = await ReaderControlService(FakeReaderConfig(1000)).get()
    assert shown.rate_per_sec == MAX_READ_RATE


async def test_reader_repeats_are_about_20_percent():
    reader, counter = make_reader(rate=200)
    for _ in range(100):
        await reader.tick(0.1)
    share = counter.repeats / counter.reads
    assert 0.15 < share < 0.25


async def test_reader_stopped_reads_nothing():
    reader, counter = make_reader(running=False)
    assert await reader.tick(0.1) == 0
    assert counter.reads == 0
