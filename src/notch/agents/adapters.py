# Percorso: src/notch/agents/adapters.py
"""Traduce il JSON grezzo di un hook nel vocabolario del reducer.

Una tabella per agente: un hook sconosciuto viene ignorato (nil), non e' un errore. Il body
non viene modificato; gli header aggiungono i fatti che solo il processo dell'hook conosce.
"""

from __future__ import annotations

import json
from typing import Any, Callable, Dict, Optional, Set

from .models import (AgentEnvelope, AgentEvent, AgentEventKind, AgentHost, AgentKind,
                     AgentWait, AgentWaitKind)


class AgentAdapterError(ValueError):
    """malformed | missing_session_id"""


def _header(headers: Dict[str, str], name: str) -> Optional[str]:
    for key, value in headers.items():
        if key.lower() == name and value:
            return value.strip()
    return None


def _pid(headers: Dict[str, str]) -> Optional[int]:
    raw = _header(headers, "x-agent-pid")
    try:
        value = int(raw) if raw else 0
    except ValueError:
        return None
    return value if value > 0 else None


def _host(headers: Dict[str, str]) -> Optional[AgentHost]:
    exe = _header(headers, "x-agent-host-exe")
    term = _header(headers, "x-agent-term-program")
    title = _header(headers, "x-agent-host-title")
    hwnd_raw = _header(headers, "x-agent-hwnd")
    hwnd = None
    if hwnd_raw:
        try:
            hwnd = int(hwnd_raw, 0)
        except ValueError:
            hwnd = None
    if not any((exe, term, title, hwnd)):
        return None
    return AgentHost(exe=exe, hwnd=hwnd, title=title, term_program=term)


class _Hook:
    def __init__(self, payload: Dict[str, Any], ask_user_tools: Set[str]):
        self.json = payload
        self.ask_user_tools = ask_user_tools

    def string(self, key: str) -> Optional[str]:
        value = self.json.get(key)
        return value.strip() if isinstance(value, str) and value.strip() else None

    @property
    def tool_name(self) -> Optional[str]:
        return self.string("tool_name")

    @property
    def is_subagent(self) -> bool:
        return self.string("agent_id") is not None

    @property
    def asks_user(self) -> bool:
        return bool(self.tool_name and self.tool_name in self.ask_user_tools)

    @property
    def summary(self) -> Optional[str]:
        message = self.string("last_assistant_message")
        if not message:
            return None
        for line in message.splitlines():
            line = line.strip()
            if line:
                return line[:300]
        return None


Translate = Callable[[_Hook], Optional[AgentEvent]]


def _ev(kind: AgentEventKind, **kwargs) -> AgentEvent:
    return AgentEvent(kind=kind, **kwargs)


# --------------------------------------------------------------------------- tabelle

CLAUDE_ASK_TOOLS = {"AskUserQuestion", "ExitPlanMode"}

CLAUDE_EVENTS: Dict[str, Translate] = {
    "SessionStart": lambda h: _ev(AgentEventKind.SESSION_STARTED),
    "UserPromptSubmit": lambda h: _ev(AgentEventKind.PROMPT_SUBMITTED),
    "PreToolUse": lambda h: _ev(AgentEventKind.TOOL_STARTED, tool=h.tool_name, asks_user=h.asks_user),
    "PostToolUse": lambda h: _ev(AgentEventKind.TOOL_FINISHED, tool=h.tool_name),
    "PostToolUseFailure": lambda h: _ev(AgentEventKind.TOOL_FINISHED, tool=h.tool_name),
    "PermissionRequest": lambda h: _ev(AgentEventKind.PERMISSION_REQUESTED, tool=h.tool_name,
                                       asks_user=h.asks_user),
    "Notification": lambda h: _claude_notification(h),
    "Stop": lambda h: _ev(AgentEventKind.TURN_ENDED, summary=h.summary, failed=False),
    "StopFailure": lambda h: _ev(AgentEventKind.TURN_ENDED,
                                 summary=h.summary or h.string("error"), failed=True),
    "SubagentStart": lambda h: _ev(AgentEventKind.SUBAGENT_STARTED),
    "SubagentStop": lambda h: _ev(AgentEventKind.SUBAGENT_STOPPED),
    "SessionEnd": lambda h: _ev(AgentEventKind.SESSION_ENDED),
}


def _claude_notification(h: _Hook) -> Optional[AgentEvent]:
    kind = h.string("notification_type")
    if kind == "permission_prompt":
        return _ev(AgentEventKind.NEEDS_ATTENTION,
                   wait=AgentWait(AgentWaitKind.APPROVAL))
    if kind == "elicitation_dialog":
        return _ev(AgentEventKind.NEEDS_ATTENTION, wait=AgentWait(AgentWaitKind.QUESTION))
    if kind == "idle_prompt":
        return _ev(AgentEventKind.WENT_IDLE)
    return None


CODEX_EVENTS: Dict[str, Translate] = {
    "SessionStart": lambda h: _ev(AgentEventKind.SESSION_STARTED),
    "UserPromptSubmit": lambda h: _ev(AgentEventKind.PROMPT_SUBMITTED),
    "PreToolUse": lambda h: _ev(AgentEventKind.TOOL_STARTED, tool=h.tool_name, asks_user=h.asks_user),
    "PostToolUse": lambda h: _ev(AgentEventKind.TOOL_FINISHED, tool=h.tool_name),
    "PermissionRequest": lambda h: _ev(AgentEventKind.PERMISSION_REQUESTED, tool=h.tool_name,
                                       asks_user=h.asks_user),
    "Stop": lambda h: _ev(AgentEventKind.TURN_ENDED, summary=h.summary, failed=False),
    "SubagentStart": lambda h: _ev(AgentEventKind.SUBAGENT_STARTED),
    "SubagentStop": lambda h: _ev(AgentEventKind.SUBAGENT_STOPPED),
    "Interrupt": lambda h: _ev(AgentEventKind.INTERRUPTED),
    "SessionEnd": lambda h: _ev(AgentEventKind.SESSION_ENDED),
}


def _pi_or_opencode_prompt(h: _Hook) -> Optional[AgentEvent]:
    kind = h.string("prompt_kind") or h.string("form_kind")
    if kind == "confirm":
        return _ev(AgentEventKind.PERMISSION_REQUESTED, tool=h.tool_name, asks_user=h.asks_user)
    return _ev(AgentEventKind.NEEDS_ATTENTION, wait=AgentWait(AgentWaitKind.QUESTION))


OPENCODE_EVENTS: Dict[str, Translate] = {
    "session.created": lambda h: _ev(AgentEventKind.SUBAGENT_STARTED if h.is_subagent
                                     else AgentEventKind.SESSION_STARTED),
    "session.execution.started": lambda h: _ev(AgentEventKind.PROMPT_SUBMITTED),
    "tool.execute.before": lambda h: _ev(AgentEventKind.TOOL_STARTED, tool=h.tool_name,
                                         asks_user=h.asks_user),
    "tool.execute.after": lambda h: _ev(AgentEventKind.TOOL_FINISHED, tool=h.tool_name),
    "permission.asked": lambda h: _ev(AgentEventKind.PERMISSION_REQUESTED, tool=h.tool_name,
                                      asks_user=h.asks_user),
    "permission.replied": lambda h: _ev(AgentEventKind.TOOL_FINISHED),
    "form.created": lambda h: (_ev(AgentEventKind.NEEDS_ATTENTION,
                                   wait=AgentWait(AgentWaitKind.QUESTION))
                               if (h.string("form_kind") == "question") else None),
    "form.replied": lambda h: _ev(AgentEventKind.TOOL_FINISHED),
    "form.cancelled": lambda h: _ev(AgentEventKind.TOOL_FINISHED),
    "session.execution.succeeded": lambda h: _ev(AgentEventKind.SUBAGENT_STOPPED if h.is_subagent
                                                 else AgentEventKind.TURN_ENDED,
                                                 summary=h.summary, failed=False),
    "session.execution.failed": lambda h: _ev(AgentEventKind.SUBAGENT_STOPPED if h.is_subagent
                                              else AgentEventKind.TURN_ENDED,
                                              summary=h.string("error") or h.summary, failed=True),
    "session.execution.interrupted": lambda h: _ev(AgentEventKind.SUBAGENT_STOPPED if h.is_subagent
                                                   else AgentEventKind.INTERRUPTED),
    "session.deleted": lambda h: _ev(AgentEventKind.SUBAGENT_STOPPED if h.is_subagent
                                     else AgentEventKind.SESSION_ENDED),
}


# --------------------------------------------------------------------------- generico

GENERIC_EVENTS = {
    "start": AgentEventKind.SESSION_STARTED,
    "session_start": AgentEventKind.SESSION_STARTED,
    "prompt": AgentEventKind.PROMPT_SUBMITTED,
    "prompt_submitted": AgentEventKind.PROMPT_SUBMITTED,
    "tool_start": AgentEventKind.TOOL_STARTED,
    "tool_started": AgentEventKind.TOOL_STARTED,
    "tool_end": AgentEventKind.TOOL_FINISHED,
    "tool_finished": AgentEventKind.TOOL_FINISHED,
    "permission": AgentEventKind.PERMISSION_REQUESTED,
    "permission_requested": AgentEventKind.PERMISSION_REQUESTED,
    "question": AgentEventKind.NEEDS_ATTENTION,
    "needs_attention": AgentEventKind.NEEDS_ATTENTION,
    "idle": AgentEventKind.WENT_IDLE,
    "went_idle": AgentEventKind.WENT_IDLE,
    "stop": AgentEventKind.TURN_ENDED,
    "turn_ended": AgentEventKind.TURN_ENDED,
    "interrupt": AgentEventKind.INTERRUPTED,
    "interrupted": AgentEventKind.INTERRUPTED,
    "end": AgentEventKind.SESSION_ENDED,
    "session_end": AgentEventKind.SESSION_ENDED,
    "subagent_start": AgentEventKind.SUBAGENT_STARTED,
    "subagent_stop": AgentEventKind.SUBAGENT_STOPPED,
}


def _generic(h: _Hook) -> Optional[AgentEvent]:
    raw = (h.string("event") or h.string("hook_event_name") or "").lower()
    kind = GENERIC_EVENTS.get(raw)
    if kind is None:
        return None
    if kind == AgentEventKind.NEEDS_ATTENTION:
        wait_kind = AgentWaitKind.APPROVAL if h.string("wait") == "approval" else AgentWaitKind.QUESTION
        return _ev(kind, wait=AgentWait(wait_kind, h.tool_name))
    if kind in (AgentEventKind.TOOL_STARTED, AgentEventKind.PERMISSION_REQUESTED):
        return _ev(kind, tool=h.tool_name, asks_user=bool(h.json.get("asks_user")))
    if kind == AgentEventKind.TOOL_FINISHED:
        return _ev(kind, tool=h.tool_name)
    if kind == AgentEventKind.TURN_ENDED:
        return _ev(kind, summary=h.summary or h.string("summary"),
                   failed=bool(h.json.get("failed")))
    return _ev(kind)


TABLES = {
    AgentKind.CLAUDE: (CLAUDE_ASK_TOOLS, CLAUDE_EVENTS),
    AgentKind.CODEX: ({"request_user_input"}, CODEX_EVENTS),
    AgentKind.OPENCODE: ({"question"}, OPENCODE_EVENTS),
    AgentKind.GENERIC: (set(), {}),
}


def envelope(agent: str, payload: bytes, headers: Dict[str, str]) -> Optional[AgentEnvelope]:
    """Hook JSON + header -> AgentEnvelope. None per hook sconosciuti."""
    try:
        data = json.loads(payload.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise AgentAdapterError("malformed")
    if not isinstance(data, dict):
        raise AgentAdapterError("malformed")

    try:
        kind = AgentKind(agent)
    except ValueError:
        return None

    hook = _Hook(data, TABLES[kind][0])
    if kind == AgentKind.GENERIC:
        event = _generic(hook)
    else:
        name = hook.string("hook_event_name")
        translate = TABLES[kind][1].get(name) if name else None
        event = translate(hook) if translate else None
    if event is None:
        return None

    session_id = hook.string("session_id")
    if not session_id:
        raise AgentAdapterError("missing_session_id")

    return AgentEnvelope(
        agent=kind,
        session_id=session_id,
        event=event,
        subagent_id=hook.string("agent_id"),
        cwd=hook.string("cwd"),
        host=_host(headers),
        pid=_pid(headers),
    )
