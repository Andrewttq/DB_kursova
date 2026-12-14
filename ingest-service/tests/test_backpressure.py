"""Гістерезис зворотного тиску."""

import pytest

from ingest_service.application.services.backpressure import Backpressure


def test_pause_above_high_resume_below_low():
    bp = Backpressure(high=100, low=20)
    assert bp.update(50) is False
    assert bp.update(100) is True
    assert bp.update(60) is True  # між порогами стан не змінюється
    assert bp.update(20) is False
    assert bp.update(60) is False


def test_checks_queue_not_more_than_once_per_interval():
    now = [0.0]
    bp = Backpressure(high=100, low=20, check_every_sec=1.0, clock=lambda: now[0])
    assert bp.due() is True
    now[0] = 0.5
    assert bp.due() is False
    now[0] = 1.1
    assert bp.due() is True


def test_low_must_be_below_high():
    with pytest.raises(ValueError):
        Backpressure(high=10, low=10)
