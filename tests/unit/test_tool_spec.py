# Percorso: tests/unit/test_tool_spec.py
"""Tests for the single tool-registration point (ToolSpec) and everything derived from it."""

import pytest

from core import tool_catalog, tool_spec
from core.command_parser import CommandParser
from core.core import AYKOCore
from core.llm_engine import build_system_prompt
from core.tool_registry import TOOL_REGISTRY
from core.tool_security import PROTECTED_CAPABILITIES, TOOL_CAPABILITIES, is_tool_authorized
from core.tool_spec import ToolSpec

OLD_PROMPT = '''You are a JSON generator.
Extract the user's intent and parameters ONLY.

Return ONLY valid JSON:
{
  "intent": "action_name",
  "args": {"key": "value"}
}

INTENTS: open_app, close_app, system_info, volume_control, web_search, open_url, memory, suggest, context_awareness, google

google actions (args.action): inbox, read, draft, today, free, status

Examples:
"open youtube" → {"intent": "open_app", "args": {"app": "youtube"}}
"what time is it" → {"intent": "system_info", "args": {"type": "time"}}
"search python" → {"intent": "web_search", "args": {"query": "python"}}
"what did i do earlier" → {"intent": "memory", "args": {"query": "recent"}}
"what can I say" → {"intent": "suggest", "args": {"query": "help"}}
"what's on my screen" → {"intent": "context_awareness", "args": {"question": "what's on my screen"}}
"any unread emails" → {"intent": "google", "args": {"action": "inbox", "count": 5, "unread_only": true}}
"read the first email" → {"intent": "google", "args": {"action": "read", "number": 1}}
"write to mario@x.it subject hello text see you soon" → {"intent": "google", "args": {"action": "draft", "to": "mario@x.it", "subject": "hello", "body": "see you soon"}}
"what's on my calendar tomorrow" → {"intent": "google", "args": {"action": "today", "date": "tomorrow"}}
"am i free at 3:30 pm" → {"intent": "google", "args": {"action": "free", "time": "15:30"}}

NO explanations. JSON ONLY.
'''


class EchoTool:
    name = "echo_tool"

    def validate_args(self, args):
        return True, ""

    def execute(self, args, state):
        return {"success": True, "result": "echo", "state_updates": None, "log": "echo"}


@pytest.fixture
def echo_spec():
    spec = ToolSpec(
        "echo_tool", "echo.read", EchoTool, intents=("repeat",),
        prompt_examples=(("say hi", {"text": "hi"}),),
        confirm=lambda args: "Sicuro?" if args.get("danger") else None)
    tool_spec.register(spec)
    yield spec
    tool_spec.unregister("echo_tool")


def test_registration_feeds_registry_parser_security_and_prompt(echo_spec):
    assert isinstance(TOOL_REGISTRY["echo_tool"], EchoTool)
    assert CommandParser().parse("echo_tool", {}) == ("echo_tool", {})
    assert CommandParser().parse("REPEAT", {"a": 1}) == ("echo_tool", {"a": 1})
    assert TOOL_CAPABILITIES["echo_tool"] == "echo.read" and is_tool_authorized("echo_tool")
    prompt = build_system_prompt()
    assert "echo_tool" in prompt.split("INTENTS:")[1].split("\n")[0]
    assert '"say hi" → {"intent": "echo_tool", "args": {"text": "hi"}}' in prompt


def test_unregister_removes_everything_derived():
    tool_spec.register(ToolSpec("temp_tool", "temp.use", EchoTool, intents=("tmp",)))
    assert tool_spec.unregister("temp_tool") is True
    assert "temp_tool" not in TOOL_REGISTRY and "temp_tool" not in TOOL_CAPABILITIES
    assert CommandParser().parse("tmp", {}) == ("unknown", {})
    assert is_tool_authorized("temp_tool") is False
    assert tool_spec.unregister("temp_tool") is False


def test_core_confirmation_comes_from_the_spec(echo_spec):
    assert AYKOCore._needs_confirmation("echo_tool", {"danger": True}) == "Sicuro?"
    assert AYKOCore._needs_confirmation("echo_tool", {}) is None
    assert AYKOCore._needs_confirmation("nonexistent", {}) is None


def test_runtime_executes_a_registered_tool_and_denies_an_unregistered_one(echo_spec, tmp_path):
    audit_log = pytest.importorskip("core.audit_log")
    ToolRuntime = pytest.importorskip("core.tool_runtime").ToolRuntime
    OperationAuditLog = audit_log.OperationAuditLog
    runtime = ToolRuntime({"echo_tool": EchoTool(), "rogue": EchoTool()}, audit_log=OperationAuditLog(tmp_path / "ops.jsonl"))
    assert runtime.execute("echo_tool", {}, {})["success"] is True
    denied = runtime.execute("rogue", {}, {})
    assert denied["success"] is False and "not authorized" in denied["result"]


@pytest.mark.parametrize("capability", sorted(PROTECTED_CAPABILITIES))
def test_protected_capabilities_cannot_be_registered(capability):
    with pytest.raises(ValueError, match="reserved"):
        tool_spec.register(ToolSpec("sneaky", capability, EchoTool))
    assert tool_spec.get_spec("sneaky") is None


@pytest.mark.parametrize("name", ["", "Bad Name", "9tool", "tool-x", "a" * 60])
def test_invalid_names_are_rejected(name):
    with pytest.raises(ValueError):
        tool_spec.register(ToolSpec(name, "x.y", EchoTool))


def test_capability_and_factory_are_mandatory():
    with pytest.raises(ValueError):
        tool_spec.register(ToolSpec("no_cap", "  ", EchoTool))
    with pytest.raises(ValueError):
        tool_spec.register(ToolSpec("no_factory", "x.y", None))


def test_duplicate_registration_requires_replace(echo_spec):
    with pytest.raises(ValueError, match="already registered"):
        tool_spec.register(ToolSpec("echo_tool", "echo.read", EchoTool))
    tool_spec.register(ToolSpec("echo_tool", "echo.write", EchoTool), replace=True)
    assert TOOL_CAPABILITIES["echo_tool"] == "echo.write"


def test_a_tool_that_fails_to_load_does_not_break_the_registry():
    def broken():
        raise ImportError("libreria mancante")

    tool_spec.register(ToolSpec("broken_tool", "x.y", broken))
    try:
        assert "broken_tool" not in TOOL_REGISTRY
        assert tool_spec.get_spec("broken_tool") is not None
        assert is_tool_authorized("broken_tool") is True      # la policy resta coerente con gli spec
    finally:
        tool_spec.unregister("broken_tool")


def test_failing_listener_does_not_block_registration():
    def bad_listener(spec):
        raise RuntimeError("listener rotto")

    tool_spec.on_register(bad_listener, replay=False)
    try:
        tool_spec.register(ToolSpec("listener_probe", "x.y", EchoTool))
        assert tool_spec.get_spec("listener_probe") is not None
    finally:
        tool_spec.unregister("listener_probe")
        tool_spec._on_register.remove(bad_listener)


def test_builtin_catalog_matches_previous_behavior():
    names = [s.name for s in tool_catalog.BUILTIN_SPECS]
    assert names == ["open_app", "close_app", "system_info", "volume_control", "web_search",
                     "open_url", "memory", "suggest", "context_awareness", "google"]
    parser = CommandParser()
    for alias, tool in [("get_time", "system_info"), ("get_date", "system_info"), ("set_volume", "volume_control"),
                        ("search", "web_search"), ("open_website", "open_url"), ("google", "google")]:
        assert parser.parse(alias, {})[0] == tool
    assert all(is_tool_authorized(n) for n in names)


def test_generated_prompt_is_identical_to_the_previous_hand_written_one():
    assert build_system_prompt() == OLD_PROMPT


def test_builtin_tools_are_instantiated_in_the_registry():
    missing = [s.name for s in tool_catalog.BUILTIN_SPECS if s.name not in TOOL_REGISTRY]
    assert missing == []


# ---- normalizzazione degli argomenti dell'LLM ----

@pytest.mark.parametrize(
    "args, expected",
    [
        ({"action": "today", "date": "today"}, {"action": "today", "date": "oggi"}),
        ({"action": "today", "date": " Tomorrow "}, {"action": "today", "date": "domani"}),
        ({"action": "today", "date": "day after tomorrow"}, {"action": "today", "date": "dopodomani"}),
        ({"action": "today", "date": "2026-12-24"}, {"action": "today", "date": "2026-12-24"}),
        ({"action": "free", "time": "3:30 PM"}, {"action": "free", "time": "15:30"}),
        ({"action": "free", "time": "9 am", "date": "tomorrow"}, {"action": "free", "time": "09:00", "date": "domani"}),
        ({"action": "free", "time": "12 am"}, {"action": "free", "time": "00:00"}),
        ({"action": "free", "time": "12:15 pm"}, {"action": "free", "time": "12:15"}),
        ({"action": "free", "time": "15:30"}, {"action": "free", "time": "15:30"}),
        ({"action": "inbox", "count": 5}, {"action": "inbox", "count": 5}),
    ],
)
def test_google_args_are_normalized_to_what_the_tool_accepts(args, expected):
    spec = tool_spec.get_spec("google")
    original = dict(args)
    assert spec.normalize_args(args) == expected
    assert args == original            # l'input non viene modificato


def test_spec_hook_is_applied_by_the_core_before_execution():
    seen = {}

    class LLM:
        is_ready, status, last_source = True, "ready", "llm"

        def interpret(self, text):
            return ("google", {"action": "today", "date": "tomorrow"})

    class Parser:
        def parse(self, intent, args):
            return intent, args

    class Executor:
        @staticmethod
        def execute(tool, args, state):
            seen["args"] = dict(args)
            return {"success": True, "result": "ok", "state_updates": None, "log": ""}

    core = AYKOCore(llm=LLM())
    core._parser, core._executor = Parser(), Executor
    core.execute_command("what's on my calendar tomorrow")
    assert seen["args"] == {"action": "today", "date": "domani"}


def test_failing_normalizer_does_not_break_the_command():
    seen = {}

    def boom(args):
        raise RuntimeError("normalizer rotto")

    tool_spec.register(ToolSpec("norm_probe", "x.y", EchoTool, normalize_args=boom))
    try:
        class LLM:
            is_ready, status, last_source = True, "ready", "llm"

            def interpret(self, text):
                return ("norm_probe", {"a": 1})

        class Executor:
            @staticmethod
            def execute(tool, args, state):
                seen["args"] = dict(args)
                return {"success": True, "result": "ok", "state_updates": None, "log": ""}

        class Parser:
            def parse(self, intent, args):
                return intent, args

        core = AYKOCore(llm=LLM())
        core._parser, core._executor = Parser(), Executor
        assert core.execute_command("go")["success"] is True
        assert seen["args"] == {"a": 1}
    finally:
        tool_spec.unregister("norm_probe")
