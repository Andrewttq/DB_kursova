"""Сервіс блоку «Стан системи»: що живе, що впало, і скільки операцій іде на кожен шард."""

import asyncio
import time
from collections.abc import Callable

from query_service.application.ports.inbound.system_use_case import SystemStatusUseCase
from query_service.application.ports.outbound.system_ports import (
    ClusterStatusPort,
    ComponentPingPort,
)
from query_service.domain.system import ShardStatus, SystemStatus


class SystemStatusService(SystemStatusUseCase):
    """Логіка проста, тому окремий фасад не потрібен: сервіс сам реалізує вхідний порт."""

    def __init__(
        self,
        cluster: ClusterStatusPort,
        pings: ComponentPingPort,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._cluster = cluster
        self._pings = pings
        self._clock = clock
        # попередній знімок: час і {шард: (документів, записів, читань)}
        self._last: tuple[float, dict[str, tuple[int, int, int]]] | None = None

    async def status(self) -> SystemStatus:
        components, shards = await asyncio.gather(self._pings.ping_all(), self._safe_shards())
        self._add_rates(shards)
        return SystemStatus(components=components, shards=shards)

    async def _safe_shards(self) -> list[ShardStatus]:
        try:
            return await asyncio.wait_for(self._cluster.shards(), 3.0)
        except Exception:  # noqa: BLE001 — mongos недоступний: блок шардів буде порожній
            return []

    def _add_rates(self, shards: list[ShardStatus]) -> None:
        """Швидкості на кожному шарді = різниця лічильників між двома опитуваннями / час."""
        now = self._clock()
        snap = {s.name: (s.docs, s.writes, s.reads) for s in shards}
        if self._last is not None and now > self._last[0]:
            then, old = self._last
            dt = now - then
            for s in shards:
                docs0, writes0, reads0 = old.get(s.name, (s.docs, s.writes, s.reads))
                # max(0, ...): після перезапуску вузла лічильники починаються з нуля
                s.docs_per_sec = max(0.0, (s.docs - docs0) / dt)
                s.writes_per_sec = max(0.0, (s.writes - writes0) / dt)
                s.reads_per_sec = max(0.0, (s.reads - reads0) / dt)
        self._last = (now, snap)
