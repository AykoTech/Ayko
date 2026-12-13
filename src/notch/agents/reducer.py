# Percorso: src/notch/agents/reducer.py
"""Reducer puro: (sessione, evento) -> (sessione, effetti). Porting della tabella di riferimento."""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import List, Optional, Tuple

from .models import (AgentEnvelope, AgentEventKind, AgentPhase, AgentSession, AgentWait,
                     AgentWaitKind, PhaseKind, TurnOutcome)

STALE_AFTER = 15 * 60


@dataclass
class TurnFinished:
    session: AgentSession
    summary: Optional[str]
    failed: bool
    duration: float


@dataclass
class NeedsYou:
    session: AgentSession
    wait: AgentWait


@dataclass
class Calmed:
    key: str


Effect = object  # TurnFinished | NeedsYou | Calmed


CONCERNS_PARENT = {AgentEventKind.PERMISSION_REQUESTED, AgentEventKind.NEEDS_ATTENTION}


def reduce(session: Optional[AgentSession], envelope: AgentEnvelope,
           now: Optional[float] = None) -> Tuple[Optional[AgentSession], List[Effect]]:
    now = now if now is not None else time.time()
    s = session or AgentSession(
        key=envelope.key, agent=envelope.agent, session_id=envelope.session_id,
        host=envelope.host, cwd=envelope.cwd, pid=envelope.pid, updated_at=now,
    )
    before = s.phase
    effects: List[Effect] = []

    if envelope.event.kind == AgentEventKind.SESSION_ENDED and envelope.subagent_id is None:
        return None, [Calmed(s.key.raw)]

    _observe(s, envelope, now)

    # --- sub-agenti: aggiornano il set, non la fase del padre (salvo permessi/domande) ---
    if envelope.subagent_id and envelope.event.kind not in CONCERNS_PARENT:
        if envelope.event.kind in (AgentEventKind.SUBAGENT_STOPPED, AgentEventKind.TURN_ENDED):
            s.subagents.discard(envelope.subagent_id)
        else:
            s.subagents.add(envelope.subagent_id)
        if s.waiting_subagent == envelope.subagent_id and before.wait is not None:
            s.phase = AgentPhase(kind=PhaseKind.WORKING)
            s.waiting_subagent = None
            effects.append(Calmed(s.key.raw))
        return s, effects

    def calm():
        if not any(isinstance(e, Calmed) for e in effects):
            effects.append(Calmed(s.key.raw))

    def enter_turn():
        if s.turn_started_at is None:
            s.turn_started_at = now
        s.last_turn = None

    def work(tool: Optional[str]):
        enter_turn()
        s.phase = AgentPhase(kind=PhaseKind.WORKING, tool=tool)
        s.waiting_subagent = None

    def wait(new_wait: AgentWait):
        enter_turn()
        s.phase = AgentPhase(kind=PhaseKind.WAITING, wait=new_wait)
        s.waiting_subagent = envelope.subagent_id
        if before.wait != new_wait:
            effects.append(NeedsYou(s, new_wait))

    kind = envelope.event.kind

    if kind in (AgentEventKind.SESSION_STARTED, AgentEventKind.SUBAGENT_STARTED,
                AgentEventKind.SUBAGENT_STOPPED):
        pass

    elif kind == AgentEventKind.PROMPT_SUBMITTED:
        s.subagents.clear()
        if not s.turn_end_held:
            s.turn_started_at = now
        s.turn_end_held = False
        work(None)
        calm()

    elif kind == AgentEventKind.TOOL_STARTED:
        if envelope.event.asks_user:
            wait(AgentWait(kind=AgentWaitKind.QUESTION))
        elif before.wait is None:
            work(envelope.event.tool)

    elif kind == AgentEventKind.PERMISSION_REQUESTED:
        wait_kind = AgentWaitKind.QUESTION if envelope.event.asks_user else AgentWaitKind.APPROVAL
        wait(AgentWait(kind=wait_kind, tool=envelope.event.tool))

    elif kind == AgentEventKind.NEEDS_ATTENTION:
        if before.wait is None and envelope.event.wait is not None:
            wait(envelope.event.wait)

    elif kind == AgentEventKind.TOOL_FINISHED:
        if before.wait is not None and before.wait.kind == AgentWaitKind.APPROVAL:
            waiting_on = before.wait.tool
            if waiting_on and envelope.event.tool and envelope.event.tool != waiting_on:
                return s, effects          # un altro tool noto e' ancora in attesa
        work(None)

    elif kind == AgentEventKind.WENT_IDLE:
        if before.kind != PhaseKind.IDLE:
            _go_idle(s)
            calm()

    elif kind == AgentEventKind.TURN_ENDED:
        if not envelope.event.failed and s.subagents:
            s.turn_end_held = True
            return s, effects
        duration = (now - s.turn_started_at) if s.turn_started_at else 0.0
        last = s.last_turn if before.kind == PhaseKind.IDLE else (
            TurnOutcome.FAILED if envelope.event.failed else TurnOutcome.FINISHED)
        was_working = before.is_working
        _go_idle(s)
        s.last_turn = last
        if was_working:
            effects.append(TurnFinished(s, envelope.event.summary, envelope.event.failed, duration))

    elif kind == AgentEventKind.INTERRUPTED:
        _go_idle(s)
        calm()

    if before.wait is not None and s.phase.wait is None:
        calm()
    return s, effects


def _observe(s: AgentSession, envelope: AgentEnvelope, now: float) -> None:
    s.updated_at = now
    if envelope.host is not None:
        s.host = envelope.host
    if envelope.cwd:
        s.cwd = envelope.cwd
    if envelope.pid and envelope.pid != s.pid:
        s.pid = envelope.pid
        s.pid_started_at = None


def _go_idle(s: AgentSession) -> None:
    s.last_turn = None
    s.phase = AgentPhase(kind=PhaseKind.IDLE)
    s.turn_started_at = None
    s.turn_end_held = False
    s.subagents.clear()
    s.waiting_subagent = None
