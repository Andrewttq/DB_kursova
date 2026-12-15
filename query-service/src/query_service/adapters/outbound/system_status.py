"""Вихідні адаптери блоку «Стан системи»: шарди MongoDB, вузли, пінг усіх баз.

Звідки беремо дані:
- скільки рецептів на кожному шарді — агрегація $collStats через mongos
  (mongos питає кожен шард і повертає по рядку на шард);
- з яких вузлів складається шард — колекція config.shards
  (поле host: "shard1RS/mongo-shard1:27017,mongo-shard1b:27017,...");
- роль кожного вузла — команда hello напряму до вузла:
  isWritablePrimary -> PRIMARY, secondary -> SECONDARY, не відповів -> DOWN;
- скільки операцій виконав шард — serverStatus.opcounters на його PRIMARY
  (insert/update/delete — запис, query/getmore — читання).
Вузли мають імена з мережі Docker (mongo-shard1), тому ролі видно, коли
query-service запущено в Docker (start.bat). Поза Docker вузли будуть DOWN.
"""

import asyncio
import time

import httpx
from elasticsearch import AsyncElasticsearch
from neo4j import AsyncDriver
from pymongo import AsyncMongoClient
from redis.asyncio import Redis

from query_service.application.ports.outbound.system_ports import (
    ClusterStatusPort,
    ComponentPingPort,
)
from query_service.domain.system import ComponentStatus, NodeStatus, ShardStatus

TIMEOUT_SEC = 1.5


class MongoClusterStatusAdapter(ClusterStatusPort):
    def __init__(self, mongos: AsyncMongoClient, db_name: str) -> None:
        self._mongos = mongos
        self._db_name = db_name
        self._direct: dict[str, AsyncMongoClient] = {}  # окремий клієнт на кожен вузол
        self._last_counts: dict[str, int] = {}  # остання відома кількість на кожному шарді

    async def shards(self) -> list[ShardStatus]:
        shard_docs = await self._mongos["config"]["shards"].find().to_list()
        db_meta = await self._mongos["config"]["databases"].find_one({"_id": self._db_name}) or {}
        # Усе паралельно і кожне зі своїм тайм-аутом: коли один шард лежить, підрахунок через
        # mongos зависає, але таблиця все одно має показати, який саме шард упав (DOWN).
        counts, shards = await asyncio.gather(
            self._fresh_counts(),
            asyncio.gather(
                *(self._one_shard(d) for d in sorted(shard_docs, key=lambda d: d["_id"]))
            ),
        )
        for shard in shards:
            shard.is_primary_shard = db_meta.get("primary") == shard.name
            if shard.name in counts:
                shard.docs = counts[shard.name]
            else:  # свіжої кількості немає — показуємо останню відому
                shard.docs = self._last_counts.get(shard.name, 0)
                shard.docs_stale = True
        self._last_counts.update(counts)
        return list(shards)

    async def _one_shard(self, doc: dict) -> ShardStatus:
        hosts = doc["host"].split("/", 1)[-1].split(",")
        nodes = await asyncio.gather(*(self._node_state(h) for h in hosts))
        shard = ShardStatus(name=doc["_id"], docs=0, nodes=list(nodes))
        primary = next((n.host for n in nodes if n.state == "PRIMARY"), None)
        if primary:
            shard.writes, shard.reads = await self._opcounters(primary)
        return shard

    async def _fresh_counts(self) -> dict[str, int]:
        try:
            return await asyncio.wait_for(self._counts(), TIMEOUT_SEC)
        except Exception:  # noqa: BLE001 — шард недоступний: mongos не може порахувати
            return {}

    async def _opcounters(self, host: str) -> tuple[int, int]:
        """(записів, читань) на вузлі від його старту. Вузол не відповів — (0, 0)."""
        try:
            status = await asyncio.wait_for(
                self._client(host).admin.command("serverStatus"), TIMEOUT_SEC
            )
        except Exception:  # noqa: BLE001
            return 0, 0
        ops = status.get("opcounters", {})
        writes = ops.get("insert", 0) + ops.get("update", 0) + ops.get("delete", 0)
        reads = ops.get("query", 0) + ops.get("getmore", 0)
        return int(writes), int(reads)

    async def _counts(self) -> dict[str, int]:
        """Шард -> кількість рецептів. Якщо колекції ще немає — порожньо.

        Спершу $shardedDataDistribution (MongoDB 6+): рахує лише «свої» документи шарда,
        без сиріт (orphans), які тимчасово лишаються після переїзду чанка на інший шард.
        Якщо стадія недоступна — $collStats (рахує все, що фізично лежить на шарді).
        """
        try:
            cursor = await self._mongos["admin"].aggregate(
                [
                    {"$shardedDataDistribution": {}},
                    {"$match": {"ns": f"{self._db_name}.recipes"}},
                ]
            )
            rows = await cursor.to_list()
            if rows:
                return {
                    s["shardName"]: int(s.get("numOwnedDocuments", 0)) for s in rows[0]["shards"]
                }
        except Exception:  # noqa: BLE001 — стара версія MongoDB: беремо $collStats
            pass
        try:
            cursor = await self._mongos[self._db_name]["recipes"].aggregate(
                [{"$collStats": {"count": {}}}]
            )
            return {d.get("shard", "?"): int(d.get("count", 0)) for d in await cursor.to_list()}
        except Exception:  # noqa: BLE001
            return {}

    def _client(self, host: str) -> AsyncMongoClient:
        client = self._direct.get(host)
        if client is None:
            client = AsyncMongoClient(
                f"mongodb://{host}/?directConnection=true",
                serverSelectionTimeoutMS=int(TIMEOUT_SEC * 1000),
                connectTimeoutMS=int(TIMEOUT_SEC * 1000),
            )
            self._direct[host] = client
        return client

    async def _node_state(self, host: str) -> NodeStatus:
        client = self._client(host)
        try:
            hello = await asyncio.wait_for(client.admin.command("hello"), TIMEOUT_SEC)
        except Exception:  # noqa: BLE001 — вузол вимкнено або він недоступний
            return NodeStatus(host=host, state="DOWN")
        if hello.get("isWritablePrimary"):
            return NodeStatus(host=host, state="PRIMARY")
        if hello.get("secondary"):
            return NodeStatus(host=host, state="SECONDARY")
        return NodeStatus(host=host, state="STARTING")  # ще копіює дані або обирає primary

    async def close(self) -> None:
        for client in self._direct.values():
            await client.close()


class ComponentPingAdapter(ComponentPingPort):
    def __init__(
        self,
        mongo: AsyncMongoClient,
        redis: Redis,
        es: AsyncElasticsearch,
        neo4j: AsyncDriver,
        http: httpx.AsyncClient,
        rabbit_management_url: str,
    ) -> None:
        self._checks = {
            "MongoDB (mongos)": lambda: mongo.admin.command("ping"),
            "Redis": redis.ping,
            "Elasticsearch": self._es_check(es),
            "Neo4j": neo4j.verify_connectivity,
            "RabbitMQ": lambda: self._rabbit(http, rabbit_management_url),
        }

    @staticmethod
    def _es_check(es: AsyncElasticsearch):
        async def check() -> None:
            if not await es.options(request_timeout=1, max_retries=0).ping():
                raise ConnectionError("не відповідає")

        return check

    @staticmethod
    async def _rabbit(http: httpx.AsyncClient, url: str) -> None:
        response = await http.get(url.rstrip("/") + "/api/overview")
        response.raise_for_status()

    async def _one(self, name: str, check) -> ComponentStatus:
        start = time.perf_counter()
        try:
            await asyncio.wait_for(check(), TIMEOUT_SEC)
        except Exception as exc:  # noqa: BLE001
            return ComponentStatus(name=name, ok=False, detail=type(exc).__name__)
        return ComponentStatus(
            name=name, ok=True, detail=f"{(time.perf_counter() - start) * 1000:.0f} мс"
        )

    async def ping_all(self) -> list[ComponentStatus]:
        return list(await asyncio.gather(*(self._one(n, c) for n, c in self._checks.items())))
