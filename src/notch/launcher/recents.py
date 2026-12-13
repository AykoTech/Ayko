# Percorso: src/notch/launcher/recents.py
"""Recenti del launcher: uso locale + scorciatoie della cartella Recent di Windows."""

from __future__ import annotations

import json
import logging
import os
import sys
import time
from pathlib import Path
from typing import Dict, List, Optional

from .search import AppEntry, fold

logger = logging.getLogger("Notch.Recents")


class RecentsStore:
    def __init__(self, path: Optional[Path] = None):
        self.path = Path(path) if path else None
        self._data: Dict[str, Dict] = {}
        self._load()

    def _load(self) -> None:
        if not self.path or not self.path.exists():
            return
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                self._data = {str(k): v for k, v in raw.items() if isinstance(v, dict)}
        except (OSError, json.JSONDecodeError) as exc:
            logger.debug("Recenti non leggibili: %s", exc)

    def _save(self) -> None:
        if not self.path:
            return
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps(self._data, indent=2, ensure_ascii=False), encoding="utf-8")
        except OSError as exc:
            logger.debug("Recenti non salvati: %s", exc)

    def record(self, app: AppEntry) -> None:
        key = app.id
        item = self._data.get(key, {"count": 0})
        item["count"] = int(item.get("count", 0)) + 1
        item["last"] = time.time()
        item["name"] = app.name
        self._data[key] = item
        self._save()

    def recent(self, apps: List[AppEntry], limit: int = 8) -> List[AppEntry]:
        by_id = {a.id: a for a in apps}
        ranked = sorted(self._data.items(), key=lambda kv: kv[1].get("last", 0), reverse=True)
        out = [by_id[key] for key, _ in ranked if key in by_id][:limit]
        if len(out) < limit:
            # completamento con le scorciatoie recenti di Windows, abbinate per nome
            names = self._windows_recent_names()
            for app in apps:
                if app in out:
                    continue
                if any(fold(app.name) in fold(n) or fold(n) in fold(app.name) for n in names):
                    out.append(app)
                    if len(out) >= limit:
                        break
        return out

    @staticmethod
    def _windows_recent_names() -> List[str]:
        if sys.platform != "win32":
            return []
        recent = Path(os.environ.get("APPDATA", "")) / "Microsoft" / "Windows" / "Recent"
        if not recent.exists():
            return []
        try:
            return [p.stem for p in recent.glob("*.lnk")][:200]
        except OSError:
            return []
