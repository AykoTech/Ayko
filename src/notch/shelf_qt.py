# Percorso: src/notch/shelf_qt.py
"""Parte Qt dello Shelf: miniature e trascinamento verso altre app Windows."""

from __future__ import annotations

import base64
import logging
from pathlib import Path
from typing import List, Optional

logger = logging.getLogger("Notch.ShelfQt")


class Thumbnailer:
    """Miniatura immagine come data URL; None per i non-immagine (la UI disegna l'icona)."""

    def __init__(self, size: int = 96):
        self.size = size
        self._cache: dict[str, Optional[str]] = {}

    def data_url(self, path: str) -> Optional[str]:
        key = path.lower()
        if key in self._cache:
            return self._cache[key]
        value = None
        try:
            from PyQt6.QtCore import Qt
            from PyQt6.QtGui import QImageReader
            reader = QImageReader(path)
            reader.setAutoTransform(True)
            if reader.canRead():
                size = reader.size()
                if size.isValid():
                    size.scale(self.size, self.size, Qt.AspectRatioMode.KeepAspectRatio)
                    reader.setScaledSize(size)
                image = reader.read()
                if not image.isNull():
                    from PyQt6.QtCore import QBuffer, QIODevice
                    buffer = QBuffer()
                    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
                    image.save(buffer, "PNG")
                    value = "data:image/png;base64," + base64.b64encode(bytes(buffer.data())).decode("ascii")
                    buffer.close()
        except Exception as exc:  # pragma: no cover - dipende da Qt
            logger.debug("Miniatura fallita per %s: %s", path, exc)
        self._cache[key] = value
        return value


def start_drag(widget, paths: List[str]) -> bool:
    """Avvia un QDrag nativo: il file puo' essere rilasciato su Explorer o un'altra app."""
    try:
        from PyQt6.QtCore import QMimeData, QUrl
        from PyQt6.QtGui import QDrag
        mime = QMimeData()
        mime.setUrls([QUrl.fromLocalFile(str(Path(p))) for p in paths if Path(p).exists()])
        if not mime.hasUrls():
            return False
        drag = QDrag(widget)
        drag.setMimeData(mime)
        drag.exec(__import__("PyQt6.QtCore", fromlist=["Qt"]).Qt.DropAction.CopyAction)
        return True
    except Exception as exc:  # pragma: no cover
        logger.warning("Drag-out fallito: %s", exc)
        return False
