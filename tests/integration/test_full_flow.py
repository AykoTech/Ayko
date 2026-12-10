# Percorso: tests/integration/test_full_flow.py
#!/usr/bin/env python3
"""Integration tests for full AYKO flow."""

import pytest
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent.parent / "src"))

def test_full_command_execution(mock_core, mock_command_memory):
    """Senza LLM nessun tool viene eseguito: il comando risulta non riconosciuto."""
    result = mock_core.execute_command("test command")

    assert result["success"] is False
    assert result["tool"] == "unknown"
    assert result["result"] == "Comando non riconosciuto"
    assert result["timestamp"] is not None

def test_command_memory_integration(mock_core, mock_command_memory):
    """Test command memory integration."""
    # Add command
    mock_command_memory.add_command("open chrome", "open_app", True)

    # Verify
    recent = mock_command_memory.get_recent()
    assert len(recent) > 0
    assert "open" in recent[0]["text"].lower()

def test_core_records_commands_in_memory(mock_command_memory):
    """Il core registra ogni comando nello storico iniettato."""
    from core.core import AYKOCore
    core = AYKOCore(memory=mock_command_memory)
    core.execute_command("test command")

    recent = mock_command_memory.get_recent()
    assert len(recent) == 1
    assert recent[0]["text"] == "test command"
    assert recent[0]["success"] is False


class _LLM:
    is_ready, status, last_source = True, "ready", "llm"

    def interpret(self, text):
        return ("mutate", {})


class _Parser:
    def parse(self, intent, args):
        return intent, args


def _core_with_tool(tool_fn):
    from core.core import AYKOCore

    class Executor:
        @staticmethod
        def execute(tool, args, state):
            return tool_fn(state)

    core = AYKOCore(llm=_LLM())
    core._parser, core._executor = _Parser(), Executor
    core.context = {"a": 1}
    return core


def test_failed_tool_cannot_mutate_live_context():
    """Un tool fallito non altera il contesto reale, né in place né via state_updates."""
    def failing(state):
        state["context"]["leak"] = True
        return {"success": False, "result": "no", "state_updates": {"b": 2}, "log": ""}

    core = _core_with_tool(failing)
    result = core.execute_command("go")

    assert result["success"] is False
    assert core.context == {"a": 1}


def test_successful_tool_updates_context():
    core = _core_with_tool(lambda s: {"success": True, "result": "ok", "state_updates": {"b": 2}, "log": ""})
    core.execute_command("go")

    assert core.context == {"a": 1, "b": 2}
