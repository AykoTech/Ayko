# Percorso: src/core/proactive.py
#!/usr/bin/env python3
"""Proactive Engine - sorgenti periodiche che pubblicano avvisi sul NotificationBus.

Una sorgente è un oggetto con `name`, `interval_s` e `poll() -> list[dict]`, dove ogni dict
contiene gli argomenti di NotificationBus.post(). Aggiungere una sorgente (calendario,
mail, build…) non richiede modifiche al motore. Un errore in una sorgente non ferma le altre
e ne rallenta il polling con backoff esponenziale (max 10 minuti).
"""

import logging
import threading
import time
from typing import Callable, Dict, Iterable, List, Optional

logger = logging.getLogger("Proactive")

MAX_BACKOFF_S = 600.0


class BatterySource:
    """Avvisa quando la batteria è bassa e non in carica."""

    name = "battery"

    def __init__(self, interval_s: float = 60.0, low: int = 20, critical: int = 10, psutil_mod=None):
        self.interval_s = interval_s
        self.low, self.critical = low, critical
        self._psutil = psutil_mod

    def poll(self) -> List[Dict]:
        psutil = self._psutil
        if psutil is None:
            import psutil  # noqa: WPS433 (import tardivo: dipendenza opzionale)
        battery = psutil.sensors_battery()
        if battery is None or battery.power_plugged or battery.percent is None:
            return []
        pct = float(battery.percent)
        if pct <= self.critical:
            return [dict(title="Batteria quasi scarica", body=f"{pct:.0f}% rimasto: collega il caricabatterie.",
                         level="urgent", source=self.name, dedupe_key="battery-critical", cooldown_s=900)]
        if pct <= self.low:
            return [dict(title="Batteria in esaurimento", body=f"{pct:.0f}% rimasto.",
                         level="warn", source=self.name, dedupe_key="battery-low", cooldown_s=1800)]
        return []


class ProactiveEngine:
    """Esegue le sorgenti in un unico thread; tick() è sincrono e testabile."""

    def __init__(self, bus, sources: Iterable, clock: Callable[[], float] = time.monotonic):
        self._bus = bus
        self._sources = list(sources)
        self._clock = clock
        now = clock()
        self._due: Dict[int, float] = {id(s): now for s in self._sources}
        self._failures: Dict[int, int] = {id(s): 0 for s in self._sources}
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None

    def add_source(self, source) -> None:
        self._sources.append(source)
        self._due[id(source)] = self._clock()
        self._failures[id(source)] = 0

    def tick(self, now: Optional[float] = None) -> int:
        """Esegue le sorgenti scadute. Ritorna il numero di avvisi consegnati."""
        now = self._clock() if now is None else now
        delivered = 0
        for source in list(self._sources):
            key = id(source)
            if now < self._due.get(key, now):
                continue
            try:
                items = source.poll() or []
                self._failures[key] = 0
                self._due[key] = now + float(source.interval_s)
            except Exception as e:
                self._failures[key] += 1
                self._due[key] = now + min(MAX_BACKOFF_S, float(source.interval_s) * (2 ** self._failures[key]))
                logger.warning(f"Source '{getattr(source, 'name', '?')}' failed ({type(e).__name__}); retry in "
                               f"{self._due[key] - now:.0f}s")
                continue
            for item in items:
                if self._bus.post(**item) is not None:
                    delivered += 1
        return delivered

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="ProactiveEngine", daemon=True)
        self._thread.start()

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                self.tick()
            except Exception as e:  # difesa estrema: il thread non deve morire
                logger.error(f"Proactive tick error: {e}")
            self._stop.wait(1.0)

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None and self._thread is not threading.current_thread():
            self._thread.join(timeout=2)
