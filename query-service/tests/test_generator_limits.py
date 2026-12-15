"""Межі слайдера генератора: значення, збережене в Redis до зміни меж, не ламає сторінку."""

from query_service.application.limits import MAX_RATE
from query_service.application.ports.outbound.monitoring_ports import IngestConfigPort
from query_service.application.services.monitoring_services import GeneratorControlService
from query_service.domain.stats import IngestConfig


class FakeConfig(IngestConfigPort):
    def __init__(self, rate):
        self.config = IngestConfig(rate_per_sec=rate, running=True)

    async def get(self):
        return self.config

    async def save(self, config):
        self.config = config


async def test_old_rate_above_limit_is_shown_clamped():
    service = GeneratorControlService(FakeConfig(50000), default_rate=10)
    assert (await service.get()).rate_per_sec == MAX_RATE


async def test_update_clamps_and_saves():
    port = FakeConfig(100)
    service = GeneratorControlService(port, default_rate=10)
    saved = await service.update(IngestConfig(rate_per_sec=50000, running=True))
    assert saved.rate_per_sec == MAX_RATE == port.config.rate_per_sec
