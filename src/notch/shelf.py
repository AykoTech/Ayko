# Percorso: src/notch/shelf.py
"""File Shelf: parcheggio di file con persistenza su config/notch-shelf.json.

Il notch non copia i file: tiene i percorsi. Alla riapertura scarta quelli spariti.
"""

from __future__ import annotations

import json
import logging
import os
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Iterable, List, Optional

logger = logging.getLogger("Notch.Shelf")

MAX_ITEMS = 24

_KIND_BY_EXT = {
    "image": {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".svg", ".ico"},
    "archive": {".zip", ".rar", ".7z", ".tar", ".gz", ".bz2", ".xz"},
    "code": {".py", ".js", ".ts", ".html", ".css", ".json", ".java", ".c", ".cpp", ".rs",
             ".go", ".sh", ".ps1", ".sql", ".md", ".txt", ".xml", ".yml", ".yaml"},
    "doc": {".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".odt"},
    "media": {".mp3", ".wav", ".flac", ".mp4", ".mkv", ".mov", ".avi"},
}


def kind_of(path: Path) -> str:
    ext = path.suffix.lower()
    for kind, extensions in _KIND_BY_EXT.items():
        if ext in extensions:
            return kind
    return "file"


@dataclass
class ShelfItem:
    id: str
    path: str
    name: str
    size: int
    kind: str
    added_at: float = field(default_factory=time.time)
    thumb: Optional[str] = None       # data URL, non persistito

    def to_dict(self, with_thumb: bool = True) -> Dict:
        out = {"id": self.id, "path": self.path, "name": self.name, "size": self.size,
               "kind": self.kind, "addedAt": self.added_at}
        if with_thumb:
            out["thumb"] = self.thumb
        return out


class ShelfStore:
    def __init__(self, path: Optional[Path] = None, max_items: int = MAX_ITEMS):
        self.path = Path(path) if path else None
        self.max_items = max_items
        self._items: List[ShelfItem] = []
        self._load()

    # ---- API ----

    def add_paths(self, paths: Iterable[str]) -> List[ShelfItem]:
        added: List[ShelfItem] = []
        existing = {os.path.normcase(i.path) for i in self._items}
        for raw in paths:
            if len(self._items) + len(added) >= self.max_items:
                break
            try:
                path = Path(str(raw)).expanduser()
                if not path.exists() or not path.is_file():
                    continue
                key = os.path.normcase(str(path.resolve()))
                if key in existing:
                    continue
                existing.add(key)
                stat = path.stat()
                added.append(ShelfItem(id=uuid.uuid4().hex[:12], path=str(path.resolve()),
                                       name=path.name, size=stat.st_size, kind=kind_of(path)))
            except OSError:
                continue
        if added:
            self._items.extend(added)
            self._save()
        return added

    def remove(self, item_id: str) -> bool:
        before = len(self._items)
        self._items = [i for i in self._items if i.id != item_id]
        changed = len(self._items) != before
        if changed:
            self._save()
        return changed

    def clear(self) -> None:
        self._items.clear()
        self._save()

    def items(self) -> List[ShelfItem]:
        return list(self._items)

    def get(self, item_id: str) -> Optional[ShelfItem]:
        return next((i for i in self._items if i.id == item_id), None)

    # ---- persistenza ----

    def _load(self) -> None:
        if not self.path or not self.path.exists():
            return
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            for item in raw if isinstance(raw, list) else []:
                if not isinstance(item, dict):
                    continue
                path = Path(str(item.get("path", "")))
                if not path.is_file():
                    continue
                self._items.append(ShelfItem(
                    id=str(item.get("id") or uuid.uuid4().hex[:12]), path=str(path),
                    name=str(item.get("name") or path.name),
                    size=int(item.get("size") or path.stat().st_size),
                    kind=str(item.get("kind") or kind_of(path)),
                    added_at=float(item.get("addedAt") or time.time())))
        except (OSError, ValueError) as exc:
            logger.warning("Shelf non leggibile: %s", exc)

    def _save(self) -> None:
        if not self.path:
            return
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            data = json.dumps([i.to_dict(with_thumb=False) for i in self._items],
                              indent=2, ensure_ascii=False)
            self.path.write_text(data, encoding="utf-8")
        except OSError as exc:
            logger.warning("Shelf non salvato: %s", exc)


# --------------------------------------------------------------------------- azioni


def reveal(path: str) -> None:
    """Mostra il file in Explorer."""
    import subprocess
    import sys
    if sys.platform == "win32":
        subprocess.Popen(["explorer.exe", "/select,", os.path.normpath(path)])
    else:
        subprocess.Popen(["xdg-open", str(Path(path).parent)])


def open_path(path: str) -> None:
    if hasattr(os, "startfile"):
        os.startfile(path)  # type: ignore[attr-defined]
    else:
        import subprocess
        subprocess.Popen(["xdg-open", path])
