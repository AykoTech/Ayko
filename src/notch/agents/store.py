# Percorso: src/notch/agents/store.py
"""Store delle sessioni: applica envelope, rimuove processi morti, produce lo snapshot per la UI."""

from __future__ import annotations

import logging
import threading
import time
from typing import Dict, List, Optional

from .models import (AgentEnvelope, AgentKind, AgentPhase, AgentSession, AgentSessionKey,
                     AgentWait, AgentWaitKind, PhaseKind)
from .reducer import STALE_AFTER, Calmed, Effect, NeedsYou, TurnFinished, reduce

logger = logging.getLogger("Notch.Agents")


class AgentStore:
    def __init__(self):
        self._lock = threading.RLock()
        self._sessions: Dict[str, AgentSession] = {}
        self._assistant = AgentSession(
            key=AgentSessionKey(AgentKind.GENERIC, "ayko-assistant"),
            agent=AgentKind.GENERIC,
            session_id="ayko-assistant", is_assistant=True)

    # ---- agenti esterni ----

    def apply(self, envelope: AgentEnvelope, now: Optional[float] = None) -> List[Effect]:
        now = now if now is not None else time.time()
        key = envelope.key.raw
        with self._lock:
            session, effects = reduce(self._sessions.get(key), envelope, now)
            if session is None:
                self._sessions.pop(key, None)
            else:
                self._sessions[key] = session
            return effects

    def sweep(self, alive: Dict[int, float], now: Optional[float] = None) -> List[Effect]:
        """`alive` mappa pid -> create_time. Un pid assente o riciclato chiude la sessione."""
        now = now if now is not None else time.time()
        effects: List[Effect] = []
        with self._lock:
            for key, session in list(self._sessions.items()):
                if session.pid:
                    started = alive.get(session.pid)
                    if started is None:
                        effects.append(Calmed(key))
                        del self._sessions[key]
                        continue
                    if session.pid_started_at is None:
                        session.pid_started_at = started
                    elif abs(session.pid_started_at - started) > 0.5:
                        effects.append(Calmed(key))
                        del self._sessions[key]
                        continue
                if session.phase.is_working and now - session.updated_at > STALE_AFTER:
                    session.phase = AgentPhase(kind=PhaseKind.IDLE)
                    session.turn_started_at = None
                elif (not session.pid and session.phase.kind == PhaseKind.IDLE
                      and now - session.updated_at > STALE_AFTER):
                    del self._sessions[key]
        return effects

    def remove(self, key: str) -> None:
        with self._lock:
            self._sessions.pop(key, None)

    def get(self, key: str) -> Optional[AgentSession]:
        with self._lock:
            return self._sessions.get(key)

    def sessions(self) -> List[AgentSession]:
        with self._lock:
            return list(self._sessions.values())

    # ---- Ayko stesso ----

    def update_assistant(self, phase: str, task: str = "") -> None:
        """phase: idle | listening | processing | speaking."""
        with self._lock:
            a = self._assistant
            if phase == "idle":
                a.phase = AgentPhase(kind=PhaseKind.IDLE)
                a.turn_started_at = None
            elif phase == "listening":
                a.phase = AgentPhase(kind=PhaseKind.WORKING, tool="ascolto")
                a.turn_started_at = a.turn_started_at or time.time()
            elif phase == "processing":
                a.phase = AgentPhase(kind=PhaseKind.WORKING, tool="elaborazione")
                a.turn_started_at = a.turn_started_at or time.time()
            elif phase == "speaking":
                a.phase = AgentPhase(kind=PhaseKind.WORKING, tool="risposta")
                a.turn_started_at = a.turn_started_at or time.time()
            a.updated_at = time.time()
            a.phase.tool = task or a.phase.tool

    # ---- vista ----

    def summary(self) -> Dict:
        with self._lock:
            sessions = list(self._sessions.values())
        working = sum(1 for s in sessions if s.phase.is_working)
        waiting = sum(1 for s in sessions if s.phase.is_waiting)
        top = None
        for s in sessions:
            if s.phase.is_waiting:
                top = s
                break
        if top is None:
            top = next((s for s in sessions if s.phase.is_working), None)
        return {"working": working, "waiting": waiting, "total": len(sessions),
                "top": top.to_dict() if top else None}

    def snapshot(self, include_assistant: bool = True) -> List[Dict]:
        with self._lock:
            sessions = list(self._sessions.values())
            if include_assistant and self._assistant.phase.kind != PhaseKind.IDLE:
                sessions.append(self._assistant)
        def rank(s: AgentSession):
            return (0 if s.phase.is_waiting else 1 if s.phase.is_working else 2, -s.updated_at)
        return [s.to_dict() for s in sorted(sessions, key=rank)]
