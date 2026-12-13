# Percorso: src/ui/ayko_app.py
#!/usr/bin/env python3
"""AYKO App - Finestra principale.

Carica la dashboard HTML (assets/ayko_dashboard.html) dentro una
QWebEngineView e la collega ad AYKOCore tramite QWebChannel.

Questo file NON modifica l'HTML: si limita a esporre un oggetto
`aykoBridge` che il JS della dashboard può chiamare, e a rilanciare
verso il JS i segnali Qt che AYKOCore già emette.
"""

import json
import logging
from pathlib import Path

from PyQt6.QtCore import QObject, QUrl, pyqtSignal, pyqtSlot
from PyQt6.QtWebEngineCore import QWebEngineScript
from PyQt6.QtWebEngineWidgets import QWebEngineView
from PyQt6.QtWebChannel import QWebChannel

from core.core import AYKOCore
from ui.window_coordinator import ACTIONS, ReportingWindow

logger = logging.getLogger("AYKOApp")

ASSETS_DIR = Path(__file__).resolve().parent.parent.parent / "assets"
DASHBOARD_PATH = ASSETS_DIR / "ayko_dashboard.html"
DASHBOARD_HOOKS_PATH = ASSETS_DIR / "ayko_dashboard_hooks.js"


class AykoBridge(QObject):
    """Oggetto esposto a JavaScript via QWebChannel come `aykoBridge`.

    - I metodi con @pyqtSlot sono chiamabili dal JS: aykoBridge.nomeMetodo(...)
    - I pyqtSignal sono ascoltabili dal JS: aykoBridge.nomeSegnale.connect(fn)
    - Ogni payload verso JS è una stringa JSON (JSON.parse() lato JS), per
      evitare ambiguità di marshalling tra tipi Python e JS.
    """

    commandReceived = pyqtSignal(str)    # {"text": "..."}
    commandProcessing = pyqtSignal(str)  # {"text": "..."}
    commandCompleted = pyqtSignal(str)   # risultato completo di execute_command (vedi core_api.md)
    speaking = pyqtSignal(str)           # {"text": "..."}
    errorOccurred = pyqtSignal(str)      # {"message": "..."}
    stateChanged = pyqtSignal(str)       # stato reale: listening/wake/processing/speaking/llm/error/phase
    partialReceived = pyqtSignal(str)    # {"text": "..."} testo parziale dal microfono
    windowRequested = pyqtSignal(str)    # azione finestra (vedi window_coordinator.ACTIONS)
    noticePosted = pyqtSignal(str)       # avviso proattivo (JSON di Notice)

    def __init__(self, core: AYKOCore, parent=None):
        super().__init__(parent)
        self._core = core

        self._core.command_received.connect(self._on_command_received)
        self._core.command_processing.connect(self._on_command_processing)
        self._core.command_completed.connect(self._on_command_completed)
        self._core.speaking.connect(self._on_speaking)
        self._core.error_occurred.connect(self._on_error_occurred)
        self._core.state_changed.connect(self._on_state_changed)
        self._core.partial_received.connect(self._on_partial_received)
        self._core.notice_posted.connect(self._on_notice_posted)

    # ---- AYKOCore -> JS (rilancio come segnali JSON) ----

    def _on_command_received(self, text: str):
        self.commandReceived.emit(json.dumps({"text": text}))

    def _on_command_processing(self, text: str):
        self.commandProcessing.emit(json.dumps({"text": text}))

    def _on_command_completed(self, result: dict):
        self.commandCompleted.emit(json.dumps(result, default=str))

    def _on_speaking(self, text: str):
        self.speaking.emit(json.dumps({"text": text}))

    def _on_error_occurred(self, message: str):
        self.errorOccurred.emit(json.dumps({"message": message}))

    def _on_state_changed(self, state: dict):
        self.stateChanged.emit(json.dumps(state, default=str))

    def _on_notice_posted(self, notice: dict):
        self.noticePosted.emit(json.dumps(notice, default=str))

    def _on_partial_received(self, text: str):
        self.partialReceived.emit(json.dumps({"text": text}))

    # ---- JS -> AYKOCore (slot chiamabili dalla dashboard) ----

    @pyqtSlot(str)
    def processTextCommand(self, text: str):
        """Chiamato dal JS quando l'utente invia un comando testuale."""
        self._core.process_text_command(text)

    @pyqtSlot(str)
    def processTextCommandConfirmed(self, text: str):
        """Come processTextCommand, per azioni già confermate dall'utente nella UI (salta la domanda del core)."""
        self._core.process_text_command(text, confirmed=True)

    @pyqtSlot(str)
    def requestWindow(self, action: str):
        """Chiede al coordinatore un'azione sulle finestre (mostra/nascondi/riduci Dashboard, spegni)."""
        if action in ACTIONS:
            self.windowRequested.emit(action)

    @pyqtSlot()
    def startListening(self):
        """Chiamato dal JS quando l'utente attiva il microfono."""
        self._core.start_listening()

    @pyqtSlot()
    def stopListening(self):
        """Chiamato dal JS quando l'utente disattiva il microfono."""
        self._core.stop_listening()

    @pyqtSlot(bool)
    def setFocusMode(self, enabled: bool):
        """Modalità focus/silenzio: solo gli avvisi urgenti vengono mostrati."""
        self._core.set_focus_mode(bool(enabled))

    @pyqtSlot(result=str)
    def getDiagnostics(self) -> str:
        """Report diagnostico (JSON) per il pannello della Dashboard."""
        return json.dumps(self._core.diagnostics_report(), default=str)

    @pyqtSlot(result=str)
    def getState(self) -> str:
        """Stato reale corrente (JSON): per allineare una vista appena aperta."""
        return json.dumps(self._core.get_state(), default=str)


class AYKOApp(ReportingWindow):
    """Finestra principale: ospita la dashboard HTML e il bridge verso AYKOCore."""

    def __init__(self, core: AYKOCore, parent=None):
        super().__init__(parent)
        self._core = core

        self.setWindowTitle("AYKO - Desktop AI Coworker")
        self.resize(1280, 800)

        self._web_view = QWebEngineView()
        self.setCentralWidget(self._web_view)

        # Il canale va registrato PRIMA di caricare la pagina, cosi'
        # `qt.webChannelTransport` e' gia' pronto quando il JS della
        # dashboard lo usa.
        self._channel = QWebChannel()
        self._bridge = AykoBridge(core, parent=self)
        self._channel.registerObject("aykoBridge", self._bridge)
        self._web_view.page().setWebChannel(self._channel)
        self._bridge.windowRequested.connect(self.windowRequested)

        self._install_hooks()
        self._load_dashboard()

        logger.info("✓ AYKOApp initialized")

    def _install_hooks(self):
        """Inietta (senza modificare l'HTML) i pulsanti riduci/chiudi e il pulsante di spegnimento."""
        if not DASHBOARD_HOOKS_PATH.exists():
            logger.warning(f"Hook dashboard non trovati: {DASHBOARD_HOOKS_PATH}")
            return
        script = QWebEngineScript()
        script.setName("ayko-dashboard-hooks")
        script.setSourceCode(DASHBOARD_HOOKS_PATH.read_text(encoding="utf-8"))
        script.setInjectionPoint(QWebEngineScript.InjectionPoint.DocumentReady)
        script.setWorldId(QWebEngineScript.ScriptWorldId.MainWorld)
        script.setRunsOnSubFrames(False)
        self._web_view.page().scripts().insert(script)

    def _load_dashboard(self):
        if not DASHBOARD_PATH.exists():
            logger.error(f"Dashboard non trovata: {DASHBOARD_PATH}")
            self._web_view.setHtml(
                "<body style='background:#0a0e27;color:#e0e0e0;"
                "font-family:sans-serif;padding:40px'>"
                f"<h2>File non trovato</h2><p>{DASHBOARD_PATH}</p></body>"
            )
            return
        self._web_view.load(QUrl.fromLocalFile(str(DASHBOARD_PATH)))
        logger.info(f"✓ Dashboard caricata da {DASHBOARD_PATH}")
