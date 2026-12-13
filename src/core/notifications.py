# Percorso: src/core/notifications.py
#!/usr/bin/env python3
"""Notification Bus - avvisi contestuali con modalità focus, dedupe e storico.

RESPONSIBILITY: ricevere avvisi da qualunque sorgente (core, motore proattivo, tool futuri),
filtrarli (focus/silenzio, anti-duplicato) e consegnarli ai sottoscrittori (UI).
Non conosce la UI e non esegue azioni: le azioni sono comandi testuali che la UI
rimanda attraverso la pipeline normale.
"""

import itertools
import logging
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Callable, Deque, Dict, List, Optional

logger = logging.getLogger("Notifications")

LEVELS = ("info", "warn", "urgent")
_DEFAULT_TTL = {"info": 6.0, "warn": 10.0, "urgent": 15.0}
_MAX_ACTIONS = 3
_ids = itertools.count(1)


@dataclass
class Notice:
    title: str
    body: str = ""
    level: str = "info"
    source: str = "system"
    actions: List[Dict[str, str]] = field(default_factory=list)   # [{"label", "command"}]
    ttl_s: float = 6.0
    id: str = field(default_factory=lambda: f"n{next(_ids)}")
    created: float = field(default_factory=time.time)

    def to_dict(self) -> Dict:
        return {"id": self.id, "title": self.title, "body": self.body, "level": self.level,
                "source": self.source, "actions": list(self.actions), "ttl_s": self.ttl_s,
                "created": self.created}


class NotificationBus:
    """Thread-safe. In modalità focus passano solo gli avvisi 'urgent'; gli altri restano nello storico."""

    def __init__(self, focus_mode: bool = False, max_history: int = 50,
                 clock: Callable[[], float] = time.monotonic):
        self._lock = threading.RLock()
        self._focus = bool(focus_mode)
        self._history: Deque[Dict] = deque(maxlen=max_history)
        self._subscribers: List[Callable[[Notice], None]] = []
        self._focus_listeners: List[Callable[[bool], None]] = []
        self._last_by_key: Dict[str, float] = {}
        self._clock = clock

    # ---- sottoscrizioni ----

    def subscribe(self, cb: Callable[[Notice], None]) -> None:
        self._subscribers.append(cb)

    def on_focus_change(self, cb: Callable[[bool], None]) -> None:
        self._focus_listeners.append(cb)

    # ---- modalità focus ----

    @property
    def focus_mode(self) -> bool:
        return self._focus

    def set_focus_mode(self, enabled: bool) -> None:
        enabled = bool(enabled)
        with self._lock:
            if enabled == self._focus:
                return
            self._focus = enabled
        for cb in list(self._focus_listeners):
            self._safe(cb, enabled)

    # ---- pubblicazione ----

    @staticmethod
    def _clean_actions(actions) -> List[Dict[str, str]]:
        out = []
        for a in (actions or [])[:_MAX_ACTIONS]:
            if isinstance(a, dict) and str(a.get("label", "")).strip() and str(a.get("command", "")).strip():
                out.append({"label": str(a["label"]).strip()[:30], "command": str(a["command"]).strip()[:200]})
        return out

    def post(self, title: str, body: str = "", level: str = "info", source: str = "system",
             actions=None, ttl_s: Optional[float] = None, dedupe_key: Optional[str] = None,
             cooldown_s: float = 0.0) -> Optional[Notice]:
        """Pubblica un avviso. Ritorna None se scartato (vuoto, duplicato recente o soppresso dal focus)."""
        title = str(title or "").strip()[:80]
        if not title:
            return None
        if level not in LEVELS:
            level = "info"
        notice = Notice(title=title, body=str(body or "").strip()[:400], level=level, source=str(source)[:30],
                        actions=self._clean_actions(actions),
                        ttl_s=float(ttl_s) if ttl_s is not None else _DEFAULT_TTL[level])
        now = self._clock()
        with self._lock:
            if dedupe_key and cooldown_s > 0:
                last = self._last_by_key.get(dedupe_key)
                if last is not None and now - last < cooldown_s:
                    return None
                self._last_by_key[dedupe_key] = now
            suppressed = self._focus and level != "urgent"
            self._history.append({**notice.to_dict(), "suppressed": suppressed})
            if suppressed:
                return None
            subscribers = list(self._subscribers)
        for cb in subscribers:
            self._safe(cb, notice)
        return notice

    def history(self) -> List[Dict]:
        with self._lock:
            return list(self._history)

    @staticmethod
    def _safe(cb, arg) -> None:
        try:
            cb(arg)
        except Exception as e:
            logger.warning(f"Notification listener error: {e}")
