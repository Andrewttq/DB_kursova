"""Вихідні порти блоку «Стан системи»."""

from abc import ABC, abstractmethod

from query_service.domain.system import ComponentStatus, ShardStatus


class ClusterStatusPort(ABC):
    """Шарди MongoDB і їх вузли (реалізація: MongoClusterStatusAdapter)."""

    @abstractmethod
    async def shards(self) -> list[ShardStatus]: ...


class ComponentPingPort(ABC):
    """Перевірка, чи живі бази й брокер (реалізація: ComponentPingAdapter)."""

    @abstractmethod
    async def ping_all(self) -> list[ComponentStatus]: ...
