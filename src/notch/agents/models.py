# Percorso: src/notch/agents/models.py
"""Valori puri di una sessione agente (nessun I/O)."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Optional, Set


class AgentKind(str, Enum):
    CLAUDE = "claude-code"
    CODEX = "codex"
    OPENCODE = "opencode"
    GENERIC = "generic"

    @property
    def display_name(self) -> str:
        return {"claude-code": "Claude Code", "codex": "Codex",
                "opencode": "OpenCode", "generic": "Agente"}[self.value]


class AgentWaitKind(str, Enum):
    APPROVAL = "approval"
    QUESTION = "question"


@dataclass(frozen=True)
class AgentWait:
    kind: AgentWaitKind
    tool: Optional[str] = None


class PhaseKind(str, Enum):
    IDLE = "idle"
    WORKING = "working"
    WAITING = "waiting"


@dataclass
class AgentPhase:
    kind: PhaseKind = PhaseKind.IDLE
    tool: Optional[str] = None
    wait: Optional[AgentWait] = None

    @property
    def is_working(self) -> bool:
        return self.kind == PhaseKind.WORKING

    @property
    def is_waiting(self) -> bool:
        return self.kind == PhaseKind.WAITING


@dataclass(frozen=True)
class AgentHost:
    exe: Optional[str] = None
    hwnd: Optional[int] = None
    title: Optional[str] = None
    term_program: Optional[str] = None

    @property
    def is_known(self) -> bool:
        return bool(self.exe or self.hwnd or self.term_program)

    def to_dict(self) -> dict:
        return {"exe": self.exe, "hwnd": self.hwnd, "title": self.title,
                "termProgram": self.term_program}


@dataclass(frozen=True)
class AgentSessionKey:
    agent: AgentKind
    session_id: str

    @property
    def raw(self) -> str:
        return f"{self.agent.value}:{self.session_id}"


class AgentEventKind(str, Enum):
    SESSION_STARTED = "session_started"
    PROMPT_SUBMITTED = "prompt_submitted"
    TOOL_STARTED = "tool_started"
    TOOL_FINISHED = "tool_finished"
    PERMISSION_REQUESTED = "permission_requested"
    NEEDS_ATTENTION = "needs_attention"
    WENT_IDLE = "went_idle"
    TURN_ENDED = "turn_ended"
    INTERRUPTED = "interrupted"
    SESSION_ENDED = "session_ended"
    SUBAGENT_STARTED = "subagent_started"
    SUBAGENT_STOPPED = "subagent_stopped"


@dataclass(frozen=True)
class AgentEvent:
    kind: AgentEventKind
    tool: Optional[str] = None
    asks_user: bool = False
    wait: Optional[AgentWait] = None
    summary: Optional[str] = None
    failed: bool = False


@dataclass(frozen=True)
class AgentEnvelope:
    agent: AgentKind
    session_id: str
    event: AgentEvent
    subagent_id: Optional[str] = None
    cwd: Optional[str] = None
    host: Optional[AgentHost] = None
    pid: Optional[int] = None

    @property
    def key(self) -> AgentSessionKey:
        return AgentSessionKey(self.agent, self.session_id)


class TurnOutcome(str, Enum):
    FINISHED = "finished"
    FAILED = "failed"


@dataclass
class AgentSession:
    key: AgentSessionKey
    agent: AgentKind
    session_id: str
    host: Optional[AgentHost] = None
    cwd: Optional[str] = None
    pid: Optional[int] = None
    pid_started_at: Optional[float] = None
    phase: AgentPhase = field(default_factory=AgentPhase)
    turn_started_at: Optional[float] = None
    updated_at: float = field(default_factory=time.time)
    subagents: Set[str] = field(default_factory=set)
    turn_end_held: bool = False
    last_turn: Optional[TurnOutcome] = None
    waiting_subagent: Optional[str] = None
    # Ayko stesso e' un "agente" speciale: nome e stato vengono dal core.
    is_assistant: bool = False

    @property
    def project_name(self) -> str:
        if self.is_assistant:
            return "Ayko"
        if not self.cwd:
            return self.agent.display_name
        cleaned = self.cwd.replace("\\", "/").rstrip("/")
        return cleaned.rsplit("/", 1)[-1] or self.agent.display_name

    @property
    def elapsed(self) -> float:
        if self.turn_started_at is None:
            return 0.0
        return max(0.0, time.time() - self.turn_started_at)

    def to_dict(self) -> dict:
        wait = None
        if self.phase.wait:
            wait = {"kind": self.phase.wait.kind.value, "tool": self.phase.wait.tool}
        return {
            "id": self.key.raw,
            "agent": self.agent.value,
            "name": self.project_name,
            "title": self.agent.display_name,
            "cwd": self.cwd,
            "status": self.phase.kind.value,
            "tool": self.phase.tool,
            "wait": wait,
            "subagents": len(self.subagents),
            "startedAt": self.turn_started_at,
            "updatedAt": self.updated_at,
            "elapsed": round(self.elapsed, 1),
            "lastTurn": self.last_turn.value if self.last_turn else None,
            "host": self.host.to_dict() if self.host else None,
            "assistant": self.is_assistant,
        }
