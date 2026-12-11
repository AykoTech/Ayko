# Percorso: tests/unit/test_system_state.py
"""Tests for the thread-safe system state store."""

import pytest

from core.system_state import SystemStateStore


def test_defaults_and_phase_priority():
    store = SystemStateStore()
    assert store.snapshot()["phase"] == "idle"
    store.update(listening=True)
    assert store.snapshot()["phase"] == "listening"
    store.update(wake=True)
    assert store.snapshot()["phase"] == "wake"
    store.update(speaking=True)
    assert store.snapshot()["phase"] == "speaking"
    store.update(processing=True)
    assert store.snapshot()["phase"] == "processing"


def test_error_phase_only_when_nothing_else_is_active():
    store = SystemStateStore()
    store.update(error="boom")
    assert store.snapshot()["phase"] == "error"
    store.update(listening=True)
    assert store.snapshot()["phase"] == "listening"


def test_callback_fires_only_on_real_changes():
    seen = []
    store = SystemStateStore(on_change=seen.append)
    assert store.update(speaking=True) is True
    assert store.update(speaking=True) is False
    assert store.update(speaking=False, llm="ready") is True
    assert [s["speaking"] for s in seen] == [True, False]
    assert seen[-1]["llm"] == "ready"


def test_unknown_field_is_rejected():
    with pytest.raises(ValueError):
        SystemStateStore().update(nonexistent=True)


def test_failing_callback_does_not_break_update():
    def boom(_):
        raise RuntimeError("listener down")

    store = SystemStateStore(on_change=boom)
    assert store.update(processing=True) is True
    assert store.snapshot()["processing"] is True


def test_confirm_phase_sits_between_speaking_and_wake():
    store = SystemStateStore()
    store.update(wake=True, confirm="Vuoi chiudere chrome?")
    assert store.snapshot()["phase"] == "confirm"
    store.update(speaking=True)
    assert store.snapshot()["phase"] == "speaking"
