# Percorso: src/core/system_state.py
#!/usr/bin/env python3
"""System State - stato reale del sistema, thread-safe, con notifica delle variazioni.

RESPONSIBILITY: conservare i flag di stato e avvisare chi ascolta quando cambiano.
Non esegue nulla e non conosce la UI.
"""

import threading
from typing import Callable, Dict, Optional

_DEFAULTS = {
    "listening": False,    # stream microfono realmente aperto
    "wake": False,         # wake-word sentita, in attesa del comando
    "processing": False,   # comando in elaborazione
    "speaking": False,     # TTS in corso
    "focus": False,        # modalità focus/silenzio: solo avvisi urgenti
    "confirm": "",         # domanda in attesa di sì/no (vuoto = nessuna)
    "llm": "unknown",      # unknown | offline | model_missing | ready
    "error": "",           # ultimo errore di sistema (vuoto = nessuno)
}


class SystemStateStore:
    """Stato condiviso; on_change(snapshot) viene chiamato fuori dal lock a ogni variazione reale."""

    def __init__(self, on_change: Optional[Callable[[Dict], None]] = None):
        self._lock = threading.RLock()
        self._data = dict(_DEFAULTS)
        self._on_change = on_change

    @staticmethod
    def _phase(d: Dict) -> str:
        if d["processing"]:
            return "processing"
        if d["speaking"]:
            return "speaking"
        if d["confirm"]:
            return "confirm"
        if d["wake"]:
            return "wake"
        if d["listening"]:
            return "listening"
        if d["error"]:
            return "error"
        return "idle"

    def snapshot(self) -> Dict:
        with self._lock:
            d = dict(self._data)
        d["phase"] = self._phase(d)
        return d

    def update(self, **changes) -> bool:
        """Aggiorna i campi indicati. Ritorna True se almeno uno è cambiato."""
        unknown = set(changes) - set(_DEFAULTS)
        if unknown:
            raise ValueError(f"Unknown state fields: {sorted(unknown)}")
        with self._lock:
            diff = {k: v for k, v in changes.items() if self._data[k] != v}
            if not diff:
                return False
            self._data.update(diff)
        if self._on_change is not None:
            try:
                self._on_change(self.snapshot())
            except Exception:
                pass
        return True
