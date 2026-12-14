#!/usr/bin/env python3
"""
AYKO v0.0.01 - Desktop AI Coworker
GNU General Public License v3.0
"""

import sys
import logging
import os
import time

# QtWebEngine può terminare il processo con 0xC000041D durante la creazione
# di una finestra trasparente su alcuni driver Windows 11. Il rendering
# software è il percorso stabile; l'accelerazione resta riattivabile tramite
# AYKO_ENABLE_GPU=1 per macchine verificate.
if sys.platform == "win32" and os.environ.get("AYKO_ENABLE_GPU", "").strip() != "1":
    os.environ.setdefault("QT_OPENGL", "software")
    os.environ.setdefault(
        "QTWEBENGINE_CHROMIUM_FLAGS",
        "--disable-gpu --disable-gpu-compositing",
    )

from utils.logger import AYKOLogger
_ayko_logger = AYKOLogger()
logger = logging.getLogger("AYKO_MAIN")
_RUNTIME = {}

try:
    from PyQt6.QtCore import qInstallMessageHandler
    from PyQt6.QtWidgets import QApplication
    from core.audio_input import AudioInputManager
    from core.command_memory import CommandMemory
    from core.llm_engine import LLMEngine
    from core.tts_engine import TTSEngine
    from core.core import AYKOCore
    from core.diagnostics import DiagnosticsHub
    from core.notifications import NotificationBus
    from core.proactive import BatterySource, ProactiveEngine
    from utils.config import Config
    from ui.ayko_app import AYKOApp
    from ui.ayko_notch import AykoNotch
    from ui.window_coordinator import WindowCoordinator
except ImportError as e:
    print(f"ERROR: {e}")
    print("Run: pip install -r requirements.txt")
    sys.exit(1)

UI_MODES = ("notch", "dashboard")


def _qt_message_handler(message_type, context, message):
    logger.debug("Qt[%s] %s", message_type, message)


def build_core(config: Config) -> AYKOCore:
    """Composition root: costruisce le dipendenze concrete e le inietta
    in AYKOCore. Core stesso non sa COME si costruisce un LLM/TTS/Audio,
    riceve solo istanze già pronte."""

    try:
        llm = LLMEngine(
            model=config.get_nested("ai", "model", default="qwen3:1.7b"),
            host=config.get_nested("ai", "host", default="http://localhost:11434"),
            timeout=float(config.get_nested("ai", "timeout", default=10)),
            max_tokens=int(config.get_nested("ai", "max_tokens", default=256)),
            temperature=float(config.get_nested("ai", "temperature", default=0.7)),
        )
    except Exception as e:
        logger.warning(f"LLM unavailable: {e}")
        llm = None

    try:
        rate = int(150 * config.get_nested("voice", "rate", default=1.0))
        volume = config.get_nested("voice", "volume", default=0.9)
        tts = TTSEngine(rate=rate, volume=volume)
    except Exception as e:
        logger.warning(f"TTS unavailable: {e}")
        tts = None

    audio = None
    try:
        candidate = AudioInputManager(wake_word="AYKO")
        if candidate.model_loaded:
            audio = candidate
        else:
            logger.warning("Audio unavailable: modello Vosk non trovato in ./model")
    except Exception as e:
        logger.warning(f"Audio unavailable: {e}")

    # Storico comandi: rispetta privacy.store_commands / privacy.max_history
    memory = None
    if config.get_nested("privacy", "store_commands", default=True):
        try:
            memory = CommandMemory(max_size=int(config.get_nested("privacy", "max_history", default=50)))
        except Exception as e:
            logger.warning(f"Command memory unavailable: {e}")

    notices = NotificationBus(focus_mode=bool(config.get_nested("notch", "focus_mode", default=False)))
    notices.on_focus_change(lambda enabled: config.set_nested("notch", {"focus_mode": enabled}))

    diagnostics = DiagnosticsHub()
    diagnostics.attach_logging()     # warning/errori di tutta l'app nel pannello diagnostico

    return AYKOCore(llm=llm, tts=tts, audio=audio, memory=memory, notices=notices, diagnostics=diagnostics)


def build_ui(core: AYKOCore, config: Config) -> WindowCoordinator:
    """Crea notch e coordinatore; la Dashboard nasce solo alla prima apertura.
    ui_mode ('notch' | 'dashboard') indica la vista iniziale."""
    mode = str(config.get_nested("ui_mode", default="notch")).strip().lower()
    if mode not in UI_MODES:
        logger.warning(f"ui_mode '{mode}' non valido, uso 'notch'")
        mode = "notch"
    logger.info(f"UI mode iniziale: {mode}")
    return WindowCoordinator(AykoNotch(core, config), dashboard_factory=lambda: AYKOApp(core), start_with=mode)


def main():
    app = QApplication(sys.argv)
    qInstallMessageHandler(_qt_message_handler)
    app.setApplicationName("AYKO")
    app.setQuitOnLastWindowClosed(False)   # chiudere una vista non spegne AYKO: si esce solo da "Spegni"

    config = Config()
    core = build_core(config)

    coordinator = build_ui(core, config)
    # Riferimenti espliciti: evita la raccolta prematura di QObject parentless
    # durante l'avvio su Windows/PyQt6.
    coordinator.setParent(app)
    _RUNTIME.update(app=app, core=core, coordinator=coordinator)
    app.aboutToQuit.connect(core.shutdown)
    if config.get_nested("notch", "proactive", default=True):
        proactive = ProactiveEngine(core.notices, [BatterySource()])
        proactive.start()
        app.aboutToQuit.connect(proactive.stop)
    try:
        logger.info("Avvio coordinatore notch")
        coordinator.start()
        logger.info("Notch visibile=%s, top-level=%d", coordinator._notch.isVisible(),
                    len(app.topLevelWidgets()))
        # Qt può restituire da exec() su alcune combinazioni Windows/WebEngine
        # senza che l'utente abbia richiesto l'uscita. In tal caso non dobbiamo
        # terminare AYKO: ripristiniamo la notch e rientriamo nel loop.
        exit_code = 0
        while not coordinator._quitting and not app.closingDown():
            logger.info("Ingresso nel loop eventi Qt")
            exit_code = app.exec()
            if coordinator._quitting or app.closingDown():
                break
            logger.error("Loop Qt terminato senza richiesta di uscita (codice=%s); riavvio", exit_code)
            coordinator.start()
            time.sleep(0.25)
        logger.info("Event loop Qt terminato (codice=%s, closingDown=%s)",
                    exit_code, app.closingDown())
        sys.exit(exit_code)
    except BaseException:
        logger.exception("Errore fatale durante l'avvio/event loop Qt")
        raise


if __name__ == "__main__":
    main()
