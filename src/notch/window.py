# Percorso: src/notch/window.py
"""Finestra del notch: canvas trasparente sempre in primo piano, maschera click-through,
hotkey globale, Acrylic Win32 e rilevamento fullscreen.

La pagina HTML decide la geometria (setInteractiveRect); Qt si limita a ritagliare il mouse
su quella zona. Fuori dalla maschera i click passano alle finestre sottostanti.
"""

from __future__ import annotations

import ctypes
import logging
import os
import sys
from pathlib import Path
from typing import Optional

from PyQt6.QtCore import QEvent, QRect, QTimer, Qt, QUrl, pyqtSignal
from PyQt6.QtGui import QColor, QGuiApplication, QRegion
from PyQt6.QtWebChannel import QWebChannel
from PyQt6.QtWebEngineCore import QWebEngineSettings
from PyQt6.QtWebEngineWidgets import QWebEngineView
from PyQt6.QtWidgets import QVBoxLayout, QWidget

from core.core import AYKOCore
from ui.notch_geometry import mask_rect

from .agents.windows import foreground_fullscreen, set_acrylic
from .bridge import NotchBridge
from .controller import NotchController
from .settings import parse_hotkey

logger = logging.getLogger("Notch.Window")

ASSETS = Path(__file__).resolve().parent.parent.parent / "assets"
NOTCH_PATH = ASSETS / "ayko_notch.html"
DEFAULT_PILL = (250, 6, 132, 36, 18)
HOTKEY_ID = 0xA1C0
WM_HOTKEY = 0x0312
MOD_NOREPEAT = 0x4000


class NotchWebView(QWebEngineView):
    """QWebEngineView che intercetta il drag di file locali (Explorer -> Shelf)."""

    filesDropped = pyqtSignal(list)
    dragStateChanged = pyqtSignal(bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setStyleSheet("background: transparent;")
        self.page().setBackgroundColor(QColor(0, 0, 0, 0))
        settings = self.page().settings()
        settings.setAttribute(QWebEngineSettings.WebAttribute.ShowScrollBars, False)
        settings.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls, True)
        settings.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessFileUrls, True)

    @staticmethod
    def _local_files(event) -> list:
        data = event.mimeData()
        if not data or not data.hasUrls():
            return []
        return [url.toLocalFile() for url in data.urls() if url.isLocalFile()]

    def dragEnterEvent(self, event):
        if self._local_files(event):
            event.acceptProposedAction()
            self.dragStateChanged.emit(True)
        else:
            super().dragEnterEvent(event)

    def dragMoveEvent(self, event):
        if self._local_files(event):
            event.acceptProposedAction()
        else:
            super().dragMoveEvent(event)

    def dragLeaveEvent(self, event):
        self.dragStateChanged.emit(False)
        super().dragLeaveEvent(event)

    def dropEvent(self, event):
        files = self._local_files(event)
        self.dragStateChanged.emit(False)
        if files:
            event.acceptProposedAction()
            self.filesDropped.emit(files)
        else:
            super().dropEvent(event)


class NotchWindow(QWidget):
    """Finestra senza cornice, sempre in primo piano, centrata in alto sul monitor scelto."""

    windowRequested = pyqtSignal(str)

    def __init__(self, core: AYKOCore, config, parent=None):
        super().__init__(parent)
        self._core = core
        self._config = config
        self._settings = None
        self._hotkey_registered = False
        self._hidden_fullscreen = False

        self.setWindowTitle("AykoNotch")
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.NoDropShadowWindowHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

        self._controller = NotchController(core, config, parent=self)
        self._settings = self._controller.settings
        self._controller.set_drag_widget(self)

        self._view = NotchWebView(self)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self._view)

        self._channel = QWebChannel()
        self._bridge = NotchBridge(core, self._controller, parent=self)
        self._bridge.interactiveRectChanged.connect(self._apply_mask)
        self._bridge.windowRequested.connect(self.windowRequested)
        self._channel.registerObject("aykoBridge", self._bridge)
        self._view.page().setWebChannel(self._channel)

        self._view.filesDropped.connect(self._on_files_dropped)
        self._view.dragStateChanged.connect(lambda on: self._bridge.externalDrag.emit("1" if on else "0"))
        self._controller.settingsChanged.connect(self._on_settings_changed)
        self._controller.windowState.connect(self._on_window_state)

        self._apply_canvas()
        self._apply_mask(*DEFAULT_PILL)
        self._watch_screens()
        self._reposition()
        self._load_page()
        self._controller.start()

        self._fullscreen_timer = QTimer(self)
        self._fullscreen_timer.setInterval(1500)
        self._fullscreen_timer.timeout.connect(self._check_fullscreen)
        self._fullscreen_timer.start()

        logger.info("Finestra notch pronta (%s)", NOTCH_PATH)

    # ---------------------------------------------------------------- pagina

    def _load_page(self):
        if not NOTCH_PATH.exists():
            logger.error("Pagina notch mancante: %s", NOTCH_PATH)
            self._view.setHtml(
                "<body style='margin:0;background:transparent'>"
                "<div style='margin:6px auto 0;width:max-content;padding:10px 18px;"
                "border-radius:999px;background:#05070d;color:#ff8a96;font:13px sans-serif'>"
                "ayko_notch.html non trovato</div></body>")
            return
        self._view.load(QUrl.fromLocalFile(str(NOTCH_PATH)))

    # ---------------------------------------------------------------- geometria

    def _apply_canvas(self):
        width = int(self._settings.get("canvas", {}).get("width", 640))
        height = int(self._settings.get("canvas", {}).get("height", 580))
        self.setFixedSize(width, height)

    def _screen(self):
        screens = QGuiApplication.screens()
        monitor = self._settings.get("monitor", "primary")
        if isinstance(monitor, int) and 0 <= monitor < len(screens):
            return screens[monitor]
        if isinstance(monitor, str) and monitor.startswith("screen:"):
            try:
                index = int(monitor.split(":", 1)[1])
                if 0 <= index < len(screens):
                    return screens[index]
            except ValueError:
                pass
        return QGuiApplication.primaryScreen()

    def _watch_screens(self):
        app = QGuiApplication.instance()
        app.primaryScreenChanged.connect(self._reposition)
        for screen in QGuiApplication.screens():
            screen.geometryChanged.connect(self._reposition)
            screen.availableGeometryChanged.connect(self._reposition)

    def _reposition(self, *_):
        screen = self._screen()
        if screen is None:
            return
        geo = screen.geometry()
        self.move(geo.x() + (geo.width() - self.width()) // 2, geo.y())

    def _apply_mask(self, x: int, y: int, w: int, h: int, r: int):
        rect = mask_rect(x, y, w, h, self.width(), self.height())
        if rect is None:
            return
        self.setMask(QRegion(QRect(*rect)))

    def _on_window_state(self, payload: str):
        import json
        try:
            data = json.loads(payload)
        except ValueError:
            return
        if data.get("action") == "launcherHide":
            self._bridge.windowBlurred.emit()

    # ---------------------------------------------------------------- drag & drop

    def _on_files_dropped(self, files: list):
        if not self._settings.get("shelf", {}).get("enabled", True):
            return
        self._controller.shelf_add([str(f) for f in files])

    # ---------------------------------------------------------------- hotkey

    def _register_hotkey(self):
        self._unregister_hotkey()
        if sys.platform != "win32":
            return
        # RegisterHotKey entra in codice nativo durante showEvent; su alcune
        # installazioni Windows/Qt può terminare il processo con 0xC000041D.
        # Il notch resta utilizzabile senza hotkey e la funzione è opt-in.
        if os.environ.get("AYKO_ENABLE_GLOBAL_HOTKEY", "").strip() != "1":
            logger.info("Hotkey globale disabilitata per stabilità (opt-in: AYKO_ENABLE_GLOBAL_HOTKEY=1)")
            return
        parsed = parse_hotkey(self._settings.get("launcher", {}).get("hotkey", "alt+shift+space"))
        if not parsed or not self._settings.get("launcher", {}).get("enabled", True):
            return
        mods, vk = parsed
        try:
            user32 = ctypes.windll.user32
            user32.RegisterHotKey.argtypes = [ctypes.c_void_p, ctypes.c_int,
                                               ctypes.c_uint, ctypes.c_uint]
            user32.RegisterHotKey.restype = ctypes.c_int
            if user32.RegisterHotKey(int(self.winId()), HOTKEY_ID, mods | MOD_NOREPEAT, vk):
                self._hotkey_registered = True
                logger.info("Hotkey globale registrata: %s", self._settings["launcher"]["hotkey"])
            else:
                logger.warning("Hotkey non registrata (gia' in uso?)")
        except Exception as exc:  # pragma: no cover
            logger.debug("RegisterHotKey: %s", exc)

    def _unregister_hotkey(self):
        if sys.platform == "win32" and self._hotkey_registered:
            try:
                unregister = ctypes.windll.user32.UnregisterHotKey
                unregister.argtypes = [ctypes.c_void_p, ctypes.c_int]
                unregister.restype = ctypes.c_int
                unregister(int(self.winId()), HOTKEY_ID)
            except Exception:
                pass
            self._hotkey_registered = False

    def nativeEvent(self, event_type, message):
        # PyQt invoca nativeEvent anche durante la creazione della finestra.
        # Dereferenziare il puntatore MSG quando la hotkey è disabilitata è
        # inutile e su alcune build Windows può causare 0xC000041D.
        if (sys.platform == "win32"
                and os.environ.get("AYKO_ENABLE_GLOBAL_HOTKEY", "").strip() == "1"):
            try:
                from ctypes import wintypes
                address = int(message)
                if not address:
                    return super().nativeEvent(event_type, message)
                msg = ctypes.cast(address, ctypes.POINTER(wintypes.MSG)).contents
                if msg.message == WM_HOTKEY and int(msg.wParam) == HOTKEY_ID:
                    self._on_hotkey()
                    return True, 0
            except Exception:
                pass
        return super().nativeEvent(event_type, message)

    def _on_hotkey(self):
        if not self.isVisible():
            self.show()
        self.raise_()
        self.activateWindow()
        self._bridge.hotkeyPressed.emit("launcher")

    # ---------------------------------------------------------------- vetro / fullscreen

    def _apply_acrylic(self):
        # Durante __init__ la QWidget non possiede ancora un HWND valido.
        # Chiamare winId()/SetWindowCompositionAttribute in quella fase può
        # causare un'access violation su Windows 11. showEvent viene eseguito
        # dopo la creazione della finestra nativa. L'API Acrylic è comunque
        # non documentata e può terminare il processo senza traceback: resta
        # quindi opt-in esplicito tramite AYKO_ENABLE_ACRYLIC=1.
        if sys.platform != "win32" or not self.isVisible() or not self.testAttribute(Qt.WidgetAttribute.WA_WState_Created):
            return
        if os.environ.get("AYKO_ENABLE_ACRYLIC", "").strip() != "1":
            logger.info("Acrylic Win32 disabilitato per stabilità (opt-in: AYKO_ENABLE_ACRYLIC=1)")
            return
        glass = self._settings.get("glass", {})
        set_acrylic(int(self.winId()), bool(glass.get("acrylic", True)))

    def _check_fullscreen(self):
        if not self._settings.get("hide_fullscreen", True) or sys.platform != "win32":
            return
        fullscreen = foreground_fullscreen()
        if fullscreen and self.isVisible():
            self._hidden_fullscreen = True
            self.hide()
        elif not fullscreen and self._hidden_fullscreen:
            self._hidden_fullscreen = False
            self.show()
            self._bridge.windowBlurred.emit()

    # ---------------------------------------------------------------- eventi

    def showEvent(self, event):
        super().showEvent(event)
        self._reposition()
        try:
            self._apply_acrylic()
        except Exception:
            logger.exception("Acrylic Win32 non applicato; continuo senza effetto vetro")
        try:
            if not self._hotkey_registered:
                self._register_hotkey()
        except Exception:
            logger.exception("Hotkey globale non registrata; continuo senza hotkey")
        logger.info("Finestra notch mostrata")

    def event(self, event):
        if event.type() == QEvent.Type.WindowDeactivate:
            self._bridge.windowBlurred.emit()
        return super().event(event)

    def _on_settings_changed(self, payload: str):
        self._settings = self._controller.settings
        self._apply_canvas()
        self._reposition()
        self._apply_acrylic()
        self._register_hotkey()

    def closeEvent(self, event):
        self._fullscreen_timer.stop()
        self._unregister_hotkey()
        self._controller.stop()
        try:
            self._core.stop_listening()
        except Exception:
            pass
        super().closeEvent(event)
