# Percorso: tests/unit/test_notifications.py
"""Tests for the notification bus and the proactive engine."""

from types import SimpleNamespace

from core.notifications import NotificationBus
from core.proactive import MAX_BACKOFF_S, BatterySource, ProactiveEngine


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def test_post_delivers_notice_with_defaults_per_level():
    bus, seen = NotificationBus(), []
    bus.subscribe(seen.append)
    n = bus.post("Ciao", "corpo", level="warn")
    assert seen == [n] and n.ttl_s == 10.0 and n.to_dict()["level"] == "warn"


def test_invalid_input_is_sanitized_or_dropped():
    bus, seen = NotificationBus(), []
    bus.subscribe(seen.append)
    assert bus.post("   ") is None
    n = bus.post("x", level="boh", actions=[{"label": "ok", "command": "do"}, {"label": "", "command": "x"}, "junk", None])
    assert n.level == "info" and n.actions == [{"label": "ok", "command": "do"}]


def test_dedupe_respects_cooldown():
    clock, bus = Clock(), None
    bus = NotificationBus(clock=clock)
    assert bus.post("a", dedupe_key="k", cooldown_s=60) is not None
    clock.t += 30
    assert bus.post("a", dedupe_key="k", cooldown_s=60) is None
    clock.t += 31
    assert bus.post("a", dedupe_key="k", cooldown_s=60) is not None


def test_focus_mode_lets_only_urgent_through_but_keeps_history():
    bus, seen, focus = NotificationBus(), [], []
    bus.subscribe(seen.append)
    bus.on_focus_change(focus.append)
    bus.set_focus_mode(True)
    bus.set_focus_mode(True)
    assert bus.post("info") is None and bus.post("warn", level="warn") is None
    assert bus.post("urgente", level="urgent") is not None
    assert [n.title for n in seen] == ["urgente"]
    assert [h["suppressed"] for h in bus.history()] == [True, True, False]
    assert focus == [True]
    bus.set_focus_mode(False)
    assert focus == [True, False] and bus.post("di nuovo") is not None


def test_broken_subscriber_does_not_break_others():
    bus, seen = NotificationBus(), []
    bus.subscribe(lambda n: 1 / 0)
    bus.subscribe(seen.append)
    assert bus.post("x") is not None and len(seen) == 1


def test_history_is_bounded():
    bus = NotificationBus(max_history=3)
    for i in range(10):
        bus.post(f"n{i}")
    assert [h["title"] for h in bus.history()] == ["n7", "n8", "n9"]


def battery(percent, plugged=False):
    return SimpleNamespace(sensors_battery=lambda: None if percent is None else SimpleNamespace(percent=percent, power_plugged=plugged))


def test_battery_source_levels():
    assert BatterySource(psutil_mod=battery(80)).poll() == []
    assert BatterySource(psutil_mod=battery(15, plugged=True)).poll() == []
    assert BatterySource(psutil_mod=battery(None)).poll() == []
    assert BatterySource(psutil_mod=battery(18)).poll()[0]["level"] == "warn"
    assert BatterySource(psutil_mod=battery(7)).poll()[0]["level"] == "urgent"


class Source:
    def __init__(self, items=None, fail=False, interval=10):
        self.name, self.interval_s, self.items, self.fail, self.calls = "t", interval, items or [], fail, 0

    def poll(self):
        self.calls += 1
        if self.fail:
            raise RuntimeError("boom")
        return self.items


def test_engine_runs_sources_on_their_interval():
    clock, bus = Clock(), NotificationBus()
    src = Source([dict(title="ping", dedupe_key="p", cooldown_s=0)])
    engine = ProactiveEngine(bus, [src], clock=clock)
    assert engine.tick() == 1
    clock.t += 5
    engine.tick()
    assert src.calls == 1
    clock.t += 6
    assert engine.tick() == 1 and src.calls == 2


def test_failing_source_backs_off_without_affecting_others():
    clock, bus = Clock(), NotificationBus()
    bad, good = Source(fail=True), Source([dict(title="ok")])
    engine = ProactiveEngine(bus, [bad, good], clock=clock)
    assert engine.tick() == 1
    clock.t += 10
    engine.tick()
    assert bad.calls == 1          # in backoff (20 s), non richiamata
    clock.t += 11
    engine.tick()
    assert bad.calls == 2
    assert engine._due[id(bad)] - clock.t <= MAX_BACKOFF_S


def test_engine_thread_starts_and_stops():
    bus, seen = NotificationBus(), []
    bus.subscribe(seen.append)
    engine = ProactiveEngine(bus, [Source([dict(title="subito")])])
    engine.start()
    import time
    end = time.monotonic() + 2
    while not seen and time.monotonic() < end:
        time.sleep(0.01)
    engine.stop()
    assert [n.title for n in seen] == ["subito"]
