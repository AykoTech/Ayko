# Percorso: src/notch/agents/liveness.py
"""Vitalita' dei processi agente: pid -> create_time, per distinguere un pid riciclato."""

from __future__ import annotations

import logging
from typing import Dict, Iterable

logger = logging.getLogger("Notch.Liveness")


def process_start_times(pids: Iterable[int]) -> Dict[int, float]:
    """Solo i pid vivi. Un pid sconosciuto o gia' uscito non compare."""
    alive: Dict[int, float] = {}
    try:
        import psutil
    except ImportError:
        return alive
    for pid in set(int(p) for p in pids if p):
        try:
            alive[pid] = psutil.Process(pid).create_time()
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess, ValueError):
            continue
    return alive
