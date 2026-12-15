"""Завдання 21: швидкість росту шардів у блоці «Стан системи» (без БД)."""

from query_service.application.services.system_service import SystemStatusService
from query_service.domain.system import ComponentStatus, ShardStatus


class FakeCluster:
    def __init__(self):
        self.docs = 1000

    async def shards(self):
        return [ShardStatus("shard1RS", self.docs)]


class FakePings:
    async def ping_all(self):
        return [ComponentStatus("Redis", True, "1 мс")]


async def test_shard_growth_rate():
    now = [0.0]
    cluster = FakeCluster()
    service = SystemStatusService(cluster, FakePings(), clock=lambda: now[0])
    await service.status()
    now[0] = 2.0
    cluster.docs = 1600
    status = await service.status()
    assert status.shards[0].docs_per_sec == 300


class FakeClusterOps:
    """Upsert уже наявних рецептів: документів не більшає, а операцій запису — так."""

    def __init__(self):
        self.writes = 0
        self.reads = 0

    async def shards(self):
        s = ShardStatus("shard1RS", 1000)
        s.writes, s.reads = self.writes, self.reads
        return [s]


async def test_shard_ops_rate_visible_without_growth():
    now = [0.0]
    cluster = FakeClusterOps()
    service = SystemStatusService(cluster, FakePings(), clock=lambda: now[0])
    await service.status()
    now[0] = 2.0
    cluster.writes, cluster.reads = 400, 100
    status = await service.status()
    shard = status.shards[0]
    assert shard.docs_per_sec == 0
    assert shard.writes_per_sec == 200
    assert shard.reads_per_sec == 50
