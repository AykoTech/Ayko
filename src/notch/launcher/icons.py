# Percorso: src/notch/launcher/icons.py
"""Icone delle app come data URL PNG, tramite QFileIconProvider (thread UI)."""

from __future__ import annotations

import base64
import logging
from pathlib import Path
from typing import Dict, Optional

logger = logging.getLogger("Notch.Icons")


class IconResolver:
    def __init__(self, size: int = 32):
        self.size = size
        self._cache: Dict[str, Optional[str]] = {}
        self._provider = None

    def _ensure(self):
        if self._provider is None:
            from PyQt6.QtWidgets import QFileIconProvider
            self._provider = QFileIconProvider()
        return self._provider

    def png_data_url(self, path: Optional[str]) -> Optional[str]:
        if not path:
            return None
        key = path.lower()
        if key in self._cache:
            return self._cache[key]
        value = None
        try:
            from PyQt6.QtCore import QBuffer, QFileInfo, QIODevice
            info = QFileInfo(path)
            if info.exists():
                icon = self._ensure().icon(info)
                pixmap = icon.pixmap(self.size, self.size)
                if not pixmap.isNull():
                    buffer = QBuffer()
                    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
                    pixmap.toImage().save(buffer, "PNG")
                    value = "data:image/png;base64," + base64.b64encode(bytes(buffer.data())).decode("ascii")
                    buffer.close()
        except Exception as exc:  # pragma: no cover - dipende da Qt/Windows
            logger.debug("Icona non estratta per %s: %s", path, exc)
        self._cache[key] = value
        return value
