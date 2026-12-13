# Percorso: src/core/diagnostics.py
#!/usr/bin/env python3
"""Diagnostics Hub - eventi strutturati recenti + log di warning/errore, per individuare subito i problemi.

RESPONSIBILITY: raccogliere in memoria (ring buffer) eventi con categoria/livello/campi.
Per privacy NON si registrano il testo dei comandi né i risultati dei tool: solo intent, tool,
esito, durata e componenti. I messaggi di log WARNING+ sono inclusi così come emessi.
"""

import logging
import threading
import time
from collections import deque
from typing import Deque, Dict, List, Optional

_LEVELS = {"debug": 10, "info": 20, "warn": 30, "error": 40}


class _LogCapture(logging.Handler):
    def __init__(self, hub: "DiagnosticsHub", level: int):
        super().__init__(level)
        self._hub = hub

    def emit(self, record: logging.LogRecord) -> None:
        try:
            level = "error" if record.levelno >= logging.ERROR else "warn"
            self._hub.record("log", record.getMessage()[:300], level=level, logger=record.name)
        except Exception:
            pass


class DiagnosticsHub:
    def __init__(self, max_events: int = 200):
        self._lock = threading.RLock()
        self._events: Deque[Dict] = deque(maxlen=max_events)
        self._handler: Optional[_LogCapture] = None
        self.started = time.time()

    def record(self, category: str, message: str, level: str = "info", **fields) -> None:
        if level not in _LEVELS:
            level = "info"
        event = {"time": time.time(), "category": str(category)[:30], "level": level,
                 "message": str(message)[:300], "fields": {k: v for k, v in fields.items() if v is not None}}
        with self._lock:
            self._events.append(event)

    def events(self, limit: int = 100, min_level: str = "debug") -> List[Dict]:
        floor = _LEVELS.get(min_level, 10)
        with self._lock:
            selected = [e for e in self._events if _LEVELS[e["level"]] >= floor]
        return selected[-limit:]

    def attach_logging(self, level: int = logging.WARNING) -> None:
        """Cattura i log WARNING+ di tutta l'app (handler sul root logger)."""
        if self._handler is None:
            self._handler = _LogCapture(self, level)
            logging.getLogger().addHandler(self._handler)

    def detach_logging(self) -> None:
        if self._handler is not None:
            logging.getLogger().removeHandler(self._handler)
            self._handler = None

    def uptime_s(self) -> float:
        return time.time() - self.started
