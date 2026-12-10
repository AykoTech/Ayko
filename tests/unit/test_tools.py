# Percorso: tests/unit/test_tools.py
"""Unit tests for system-facing tools."""

from subprocess import CompletedProcess
from unittest.mock import patch

from core.tools import (
    CloseAppTool,
    MemoryTool,
    OpenAppTool,
    OpenUrlTool,
    VolumeControlTool,
    WebSearchTool,
)
from core.command_memory import CommandMemory


def test_open_app_windows_passes_the_name_as_a_single_argument():
    """On Windows the app name is one argv item of `cmd /c start`, never joined into shell text."""
    tool = OpenAppTool()
    tool.system = "Windows"

    with patch("core.tools.subprocess.Popen") as popen:
        result = tool.execute({"app": "calculator"}, {})

    popen.assert_called_once_with(["cmd", "/c", "start", "", "calculator"])
    assert result["success"] is True


def test_open_app_rejects_shell_metacharacters_before_execution():
    """Names carrying shell syntax never reach the launcher."""
    assert OpenAppTool().validate_args({"app": "calculator & unexpected-command"}) == (
        False,
        "invalid app name",
    )


def test_close_app_reports_system_command_failure():
    """Closing an app must fail when the operating system rejects the request."""
    tool = CloseAppTool()
    tool.system = "Windows"

    with patch(
        "core.tools.subprocess.run",
        return_value=CompletedProcess([], 128, stderr="Process not found"),
    ):
        result = tool.execute({"app": "missing.exe"}, {})

    assert result["success"] is False
    assert result["result"] == "missing.exe is not running"


def test_volume_control_windows_applies_the_requested_level():
    """Windows volume control resets to zero and raises by level/2 volume-up steps."""
    tool = VolumeControlTool()
    tool.system = "Windows"

    with patch("core.tools.subprocess.run", return_value=CompletedProcess([], 0)) as run:
        result = tool.execute({"level": 50}, {})

    command = run.call_args.args[0]
    assert command[0] == "powershell"
    assert "1..25|" in command[-1]
    assert result["success"] is True
    assert result["state_updates"] == {"volume": 50}


def test_volume_control_rejects_a_non_numeric_level():
    """Invalid volume input must produce a validation failure instead of an exception."""
    tool = VolumeControlTool()

    assert tool.validate_args({"level": None}) == (False, "level must be integer")


def test_text_tools_reject_missing_non_text_or_blank_input():
    """System and web tools require meaningful text inputs."""
    assert OpenAppTool().validate_args({"app": "  "}) == (False, "app parameter required")
    assert CloseAppTool().validate_args({"app": ["calculator"]}) == (False, "invalid app name")
    assert WebSearchTool().validate_args({"query": None}) == (
        False,
        "query parameter required",
    )


def test_web_search_url_encodes_special_characters():
    """Search input becomes a query parameter rather than part of the URL syntax."""
    tool = WebSearchTool()

    with patch("core.tools.webbrowser.open", return_value=True) as open_browser:
        result = tool.execute({"query": "c++ & python"}, {})

    open_browser.assert_called_once_with("https://www.google.com/search?q=c%2B%2B+%26+python")
    assert result["success"] is True


def test_open_url_allows_only_web_schemes():
    """The browser tool refuses every non-HTTP(S) scheme before opening anything."""
    tool = OpenUrlTool()

    with patch("core.tools.webbrowser.open", return_value=True) as open_browser:
        accepted = tool.execute({"url": "https://example.com"}, {})
        rejected = tool.execute({"url": "file:///sensitive.txt"}, {})

    open_browser.assert_called_once_with("https://example.com")
    assert accepted["success"] is True
    assert rejected["success"] is False
    assert rejected["result"] == "Only http/https URLs are allowed"


def test_memory_tool_reads_the_memory_assigned_by_the_core(tmp_path):
    """The memory tool reports statistics from the memory instance the core assigns to it."""
    memory = CommandMemory(config_path=tmp_path / "history.json")
    memory.add_command("open calculator", "open_app", True)
    memory.add_command("open browser", "open_app", False)

    tool = MemoryTool()
    tool.memory = memory
    result = tool.execute({"query": "stats"}, {})

    assert result["success"] is True
    assert "issued 2 commands" in result["result"]
    assert "Most used: open_app" in result["result"]
