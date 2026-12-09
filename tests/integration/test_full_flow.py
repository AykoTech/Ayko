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
