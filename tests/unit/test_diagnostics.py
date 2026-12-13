# Percorso: tests/unit/test_diagnostics.py
"""Tests for the diagnostics hub and the core's diagnostic report."""

import logging

from core.core import AYKOCore
from core.diagnostics import DiagnosticsHub


def test_events_are_bounded_filtered_and_limited():
    hub = DiagnosticsHub(max_events=5)
    for i in range(8):
        hub.record("t", f"e{i}", level="warn" if i % 2 else "info")
    assert [e["message"] for e in hub.events()] == ["e3", "e4", "e5", "e6", "e7"]
    assert [e["message"] for e in hub.events(min_level="warn")] == ["e3", "e5", "e7"]
    assert len(hub.events(limit=2)) == 2


def test_invalid_level_falls_back_to_info_and_none_fields_are_dropped():
    hub = DiagnosticsHub()
    hub.record("t", "x", level="boh", a=1, b=None)
    event = hub.events()[0]
    assert event["level"] == "info" and event["fields"] == {"a": 1}


def test_logging_capture_collects_warnings_and_errors_only():
    hub = DiagnosticsHub()
    hub.attach_logging()
    hub.attach_logging()          # idempotente
    log = logging.getLogger("ProbeLogger")
    try:
        log.info("rumore")
        log.warning("attenzione")
        log.error("rotto")
    finally:
        hub.detach_logging()
    log.error("dopo il detach")
    messages = [(e["level"], e["message"]) for e in hub.events() if e["category"] == "log"]
    assert messages == [("warn", "attenzione"), ("error", "rotto")]


class LLM:
    is_ready, status, last_source = True, "ready", "llm"

    def interpret(self, text):
        return ("noop", {})

    def info(self):
        return {"model": "m", "status": "ready"}


class Parser:
    def parse(self, intent, args):
        return intent, args


class Executor:
    registry = {"noop": object()}

    def __init__(self, result):
        self.result = result

    def execute(self, tool, args, state):
        return self.result


def core_with(result):
    core = AYKOCore(llm=LLM())
    core._parser, core._executor = Parser(), Executor(result)
    return core


def test_command_events_never_contain_command_text_or_results():
    core = core_with({"success": True, "result": "RISULTATO SEGRETO", "state_updates": None, "log": ""})
    core.execute_command("la mia password è hunter2")
    dump = repr(core.diagnostics.events())
    assert "hunter2" not in dump and "SEGRETO" not in dump
    event = [e for e in core.diagnostics.events() if e["category"] == "command"][0]
    assert event["fields"]["intent"] == "noop" and event["fields"]["tool"] == "noop"
    assert event["fields"]["source"] == "llm" and event["fields"]["duration_ms"] >= 0


def test_failed_command_is_a_warning_event():
    core = core_with({"success": False, "result": "x", "state_updates": None, "log": ""})
    core.execute_command("go")
    event = [e for e in core.diagnostics.events() if e["category"] == "command"][0]
    assert event["level"] == "warn" and event["message"].endswith("fail")


def test_audit_warning_is_recorded():
    core = core_with({"success": True, "result": "ok", "state_updates": None, "log": "", "audit_warning": "log non scrivibile"})
    core.execute_command("go")
    assert any(e["category"] == "audit" and e["level"] == "warn" for e in core.diagnostics.events())


def test_state_transitions_are_recorded():
    core = core_with({"success": True, "result": "ok", "state_updates": None, "log": ""})
    core.system.update(speaking=True)
    assert any(e["category"] == "state" and "speaking" in e["fields"]["changed"] for e in core.diagnostics.events())


def test_report_has_components_tools_queue_and_events():
    core = core_with({"success": True, "result": "ok", "state_updates": None, "log": ""})
    core.execute_command("go")
    report = core.diagnostics_report()
    assert set(report) == {"uptime_s", "state", "components", "queue", "notices", "tools", "events"}
    assert report["components"]["llm"] == {"model": "m", "status": "ready"}
    assert report["components"]["tts"] is None and report["queue"] == {"pending": 0, "max": 5}
    assert {t["name"] for t in report["tools"]} >= {"open_app", "close_app", "google"}
    assert next(t for t in report["tools"] if t["name"] == "close_app")["confirm"] is True
    assert report["events"]
