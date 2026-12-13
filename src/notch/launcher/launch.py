# Percorso: src/notch/launcher/launch.py
"""Apre una voce del launcher su Windows (o sul sistema corrente, per i test)."""

from __future__ import annotations

import logging
import os
import subprocess
import sys
from pathlib import Path

from .search import AppEntry

logger = logging.getLogger("Notch.Launch")


def launch(app: AppEntry) -> bool:
    try:
        if app.kind == "uwp":
            if sys.platform == "win32":
                os.startfile(app.target)  # type: ignore[attr-defined]
            else:
                return False
            return True
        target = Path(app.target)
        if sys.platform == "win32":
            if app.kind == "lnk":
                os.startfile(str(target))  # type: ignore[attr-defined]
            else:
                flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
                subprocess.Popen([str(target)] + ([app.args] if app.args else []),
                                 cwd=str(target.parent), creationflags=flags)
        else:
            if app.kind == "lnk":
                return False
            subprocess.Popen([str(target)], cwd=str(target.parent))
        return True
    except OSError as exc:
        logger.warning("Apertura %s fallita: %s", app.name, exc)
        return False
