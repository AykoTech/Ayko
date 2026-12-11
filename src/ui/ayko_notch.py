# Percorso: src/ui/ayko_notch.py
#!/usr/bin/env python3
"""AYKO Notch - finestra desktop senza cornice (stile Dynamic Island).

Python: finestra OS + bridge verso AYKOCore. HTML/CSS/JS: grafica e animazioni.

- Riusa AykoBridge di ayko_app.py (stessi segnali/slot, stesso nome "aykoBridge").
- Finestra = canvas fisso trasparente (CANVAS_W x CANVAS_H) in alto al centro
  dello schermo principale. L'HTML comunica il rettangolo della pillola con
  setInteractiveRect(): solo quell'area riceve il mouse (setMask), il resto
  del canvas lascia passare i click alle finestre sotto.
"""

import logging
from pathlib import Path

from PyQt6.QtCore import QRectF, Qt, QUrl, pyqtSignal, pyqtSlot
from PyQt6.QtGui import QColor, QGuiApplication, QPainterPath, QRegion
from PyQt6.QtWebChannel import QWebChannel
from PyQt6.QtWebEngineWidgets import QWebEngineView
from PyQt6.QtWidgets import QVBoxLayout, QWidget

from core.core import AYKOCore
from ui.ayko_app import AykoBridge

logger = logging.getLogger("AykoNotch")

NOTCH_PATH = Path(__file__).resolve().parent.parent.parent / "assets" / "ayko_notch.html"

CANVAS_W, CANVAS_H = 560, 520
# Pillola iniziale (x, y, w, h, raggio) valida finche' il JS non invia la misura reale.
DEFAULT_PILL = (214, 6, 132, 36, 18)


class AykoNotchBridge(AykoBridge):
    """AykoBridge + slot specifici della finestra notch (chiamabili dal JS)."""

    interactiveRectChanged = pyqtSignal(int, int, int, int, int)

    @pyqtSlot(int, int, int, int, int)
    def setInteractiveRect(self, x: int, y: int, w: int, h: int, r: int):
        """Area (px CSS = px logici) che deve ricevere il mouse; fuori e' click-through."""
        self.interactiveRectChanged.emit(x, y, w, h, r)

    @pyqtSlot()
    def quitApp(self):
        """Compatibilità: equivale a requestWindow("quit")."""
        self.windowRequested.emit("quit")


class AykoNotch(QWidget):
    """Finestra notch: trasparente, sempre in primo piano, senza focus forzato."""

    windowRequested = pyqtSignal(str)   # inoltra le richieste del JS al WindowCoordinator

    def __init__(self, core: AYKOCore, parent=None):
        super().__init__(parent)
        self._core = core

        self.setWindowTitle("AYKO Notch")
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setFixedSize(CANVAS_W, CANVAS_H)

        self._view = QWebEngineView(self)
        self._view.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self._view.setStyleSheet("background: transparent;")
        self._view.page().setBackgroundColor(QColor(0, 0, 0, 0))

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self._view)

        # Canale registrato PRIMA di caricare la pagina (come in AYKOApp).
        self._channel = QWebChannel()
        self._bridge = AykoNotchBridge(core, parent=self)
        self._bridge.interactiveRectChanged.connect(self._apply_mask)
        self._bridge.windowRequested.connect(self.windowRequested)
        self._channel.registerObject("aykoBridge", self._bridge)
        self._view.page().setWebChannel(self._channel)

        self._apply_mask(*DEFAULT_PILL)
        self._watch_screen()
        self._reposition()
        self._load_page()

        logger.info("✓ AykoNotch initialized")

    # ---- Posizionamento ----

    def _watch_screen(self):
        app = QGuiApplication.instance()
        app.primaryScreenChanged.connect(self._on_primary_changed)
        self._on_primary_changed(app.primaryScreen())

    def _on_primary_changed(self, screen):
        if screen is not None:
            screen.geometryChanged.connect(self._reposition)
        self._reposition()

    def _reposition(self, *_):
        """Alto al centro dello schermo principale (geometry: include il bordo superiore)."""
        screen = QGuiApplication.primaryScreen()
        if screen is None:
            return
        geo = screen.geometry()
        self.move(geo.x() + (geo.width() - self.width()) // 2, geo.y())

    def showEvent(self, event):
        super().showEvent(event)
        self._reposition()

    # ---- Click-through ----

    def _apply_mask(self, x: int, y: int, w: int, h: int, r: int):
        """Limita input (e disegno) alla pillola; il resto del canvas e' trasparente al mouse."""
        if w <= 0 or h <= 0:
            return
        rect = QRectF(x, y, w, h).adjusted(-1, -1, 1, 1).intersected(
            QRectF(0, 0, CANVAS_W, CANVAS_H)
        )
        if rect.isEmpty():
            return
        radius = max(0.0, min(float(r) + 1, rect.width() / 2, rect.height() / 2))
        path = QPainterPath()
        path.addRoundedRect(rect, radius, radius)
        self.setMask(QRegion(path.toFillPolygon().toPolygon()))

    # ---- Ciclo di vita ----

    def _load_page(self):
        if not NOTCH_PATH.exists():
            logger.error(f"Notch non trovato: {NOTCH_PATH}")
            self._view.setHtml(
                "<body style='margin:0;background:transparent'>"
                "<div style='margin:6px auto 0;width:max-content;padding:10px 18px;"
                "border-radius:999px;background:#05070d;color:#ff8a96;"
                "font:13px sans-serif'>ayko_notch.html non trovato</div></body>"
            )
            return
        self._view.load(QUrl.fromLocalFile(str(NOTCH_PATH)))
        logger.info(f"✓ Notch caricato da {NOTCH_PATH}")

    def closeEvent(self, event):
        """Ferma il microfono in modo pulito alla chiusura."""
        self._core.stop_listening()
        super().closeEvent(event)
