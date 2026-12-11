# Percorso: src/ui/window_coordinator.py
#!/usr/bin/env python3
"""Window Coordinator - un'unica fonte di verità su quale vista AYKO è visibile.

Regole:
- Dashboard visibile (non nascosta, non ridotta a icona) => notch nascosto.
- Dashboard nascosta/chiusa/ridotta a icona => notch visibile.
- Chiudere la Dashboard NON spegne AYKO; spegnere AYKO è un'azione esplicita ("quit").
- La Dashboard viene creata al primo utilizzo e poi riusata (hide/show, mai distrutta).

Il flusso è a senso unico (Dashboard -> visibilità -> notch) e la sincronizzazione è
idempotente: nascondere/mostrare il notch non genera eventi verso la Dashboard,
quindi non esistono loop.
"""

import logging
from typing import Callable, Optional

from PyQt6.QtCore import QEvent, QObject, pyqtSignal, pyqtSlot
from PyQt6.QtGui import QGuiApplication
from PyQt6.QtWidgets import QMainWindow

logger = logging.getLogger("WindowCoordinator")

ACTIONS = ("show_dashboard", "hide_dashboard", "minimize_dashboard", "show_notch", "quit")


class ReportingWindow(QMainWindow):
    """QMainWindow che segnala la propria visibilità reale e non si chiude per sbaglio.

    visibilityChanged(True) solo se la finestra è mostrata E non ridotta a icona.
    closeEvent la nasconde (a meno che allow_close() sia stato chiamato per uscire).
    """

    visibilityChanged = pyqtSignal(bool)
    windowRequested = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._last_visible = False
        self._closing_allowed = False

    @property
    def is_effectively_visible(self) -> bool:
        return self.isVisible() and not self.isMinimized()

    def allow_close(self):
        self._closing_allowed = True

    def _emit_visibility(self):
        visible = self.is_effectively_visible
        if visible != self._last_visible:
            self._last_visible = visible
            self.visibilityChanged.emit(visible)

    def showEvent(self, event):
        super().showEvent(event)
        self._emit_visibility()

    def hideEvent(self, event):
        super().hideEvent(event)
        self._emit_visibility()

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.Type.WindowStateChange:
            self._emit_visibility()

    def closeEvent(self, event):
        if self._closing_allowed:
            super().closeEvent(event)
            return
        event.ignore()
        self.hide()


class WindowCoordinator(QObject):
    """Coordina notch (sempre presente) e Dashboard (creata alla prima apertura)."""

    def __init__(self, notch, dashboard_factory: Callable[[], ReportingWindow],
                 start_with: str = "notch", parent=None):
        super().__init__(parent)
        self._notch = notch
        self._factory = dashboard_factory
        self._dashboard: Optional[ReportingWindow] = None
        self._start_with = start_with
        self._quitting = False
        notch.windowRequested.connect(self.handle_request)

    # ---- avvio ----

    def start(self):
        if self._start_with == "dashboard":
            self.show_dashboard()
        else:
            self._notch.show()

    # ---- richieste dalle viste ----

    @pyqtSlot(str)
    def handle_request(self, action: str):
        if action not in ACTIONS or self._quitting:
            return
        {
            "show_dashboard": self.show_dashboard,
            "hide_dashboard": self.hide_dashboard,
            "minimize_dashboard": self.minimize_dashboard,
            "show_notch": self.show_notch,
            "quit": self.quit,
        }[action]()

    def _ensure_dashboard(self) -> ReportingWindow:
        if self._dashboard is None:
            self._dashboard = self._factory()
            self._dashboard.windowRequested.connect(self.handle_request)
            self._dashboard.visibilityChanged.connect(self._sync_notch)
            logger.info("Dashboard creata")
        return self._dashboard

    def show_dashboard(self):
        dash = self._ensure_dashboard()
        if dash.isMinimized():
            dash.showNormal()
        else:
            dash.show()
        dash.raise_()
        dash.activateWindow()
        self._sync_notch(dash.is_effectively_visible)

    def hide_dashboard(self):
        if self._dashboard is not None:
            self._dashboard.hide()
        self._sync_notch(False)

    def minimize_dashboard(self):
        if self._dashboard is not None and self._dashboard.isVisible():
            self._dashboard.showMinimized()
        self._sync_notch(self.dashboard_visible)

    def show_notch(self):
        self._sync_notch(self.dashboard_visible)

    @property
    def dashboard_visible(self) -> bool:
        return self._dashboard is not None and self._dashboard.is_effectively_visible

    # ---- sincronizzazione notch (idempotente) ----

    @pyqtSlot(bool)
    def _sync_notch(self, dashboard_visible: bool):
        if self._quitting:
            return
        if dashboard_visible:
            if self._notch.isVisible():
                self._notch.hide()
        elif not self._notch.isVisible():
            self._notch.show()

    # ---- spegnimento (la conferma è già stata chiesta dalla vista) ----

    def quit(self):
        if self._quitting:
            return
        self._quitting = True
        logger.info("Spegnimento AYKO richiesto")
        if self._dashboard is not None:
            self._dashboard.allow_close()
            self._dashboard.hide()
        self._notch.hide()
        QGuiApplication.quit()
