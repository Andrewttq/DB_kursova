"""Доменні класи блоку «Стан системи» (завдання 13, 15', 21)."""

from dataclasses import dataclass, field


@dataclass
class ComponentStatus:
    """Одна база чи брокер: працює чи ні."""

    name: str  # MongoDB (mongos), Redis, Elasticsearch, Neo4j, RabbitMQ
    ok: bool
    detail: str = ""  # наприклад «12 мс» або текст помилки


@dataclass
class NodeStatus:
    """Один вузол replica set: PRIMARY, SECONDARY, інший стан або DOWN."""

    host: str
    state: str


@dataclass
class ShardStatus:
    """Один шард: скільки рецептів на ньому і з яких вузлів він складається."""

    name: str  # shard1RS
    docs: int
    nodes: list[NodeStatus] = field(default_factory=list)
    docs_per_sec: float = 0.0  # як швидко ростуть дані на шарді
    # Лічильники операцій на PRIMARY шарда (serverStatus.opcounters), наростаючим підсумком.
    # Повторний upsert уже наявного рецепта не змінює кількість документів, але це все одно
    # операція запису — тому навантаження по шардах видно саме з цих лічильників.
    writes: int = 0  # insert + update + delete
    reads: int = 0  # query + getmore
    writes_per_sec: float = 0.0
    reads_per_sec: float = 0.0
    # «Головний» шард бази (primary shard): на ньому живуть нешардовані колекції (chefs),
    # тому запису на ньому більше, ніж на інших.
    is_primary_shard: bool = False
    # True, якщо свіжу кількість отримати не вдалося (шард лежить) і показано останню відому.
    docs_stale: bool = False


@dataclass
class SystemStatus:
    components: list[ComponentStatus]
    shards: list[ShardStatus]
