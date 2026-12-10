# Percorso: src/core/core.py
#!/usr/bin/env python3
"""AYKO Core - Orchestrator.

Punto centrale della pipeline: riceve testo (da microfono o da input
diretto), lo interpreta via LLM, lo instrada al tool corretto, e
restituisce/pronuncia il risultato. Espone segnali Qt cosi' che
qualunque UI (widget PyQt oppure bridge JS in QWebEngineView) possa
collegarsi senza che Core sappia nulla della UI stessa.

Le dipendenze pesanti (LLM, TTS, Audio, Memory) sono iniettate
dall'esterno, mai costruite qui dentro: chi assembla l'applicazione
(es. main.py) decide come costruirle. Questo mantiene Core testabile con
AYKOCore() a zero dipendenze, senza toccare microfono/Ollama/TTS/disco.

Lo stato reale (ascolto, wake-word, elaborazione, sintesi, LLM, errori) vive in
SystemStateStore ed è notificato con il segnale state_changed.
"""

import copy
import logging
import threading
from typing import Dict, Optional
from datetime import datetime, timezone

from PyQt6.QtCore import QObject, pyqtSignal

from .system_state import SystemStateStore

logger = logging.getLogger("AYKOCore")

SPEECH_MAX_CHARS = 200


class AYKOCore(QObject):
    """Orchestratore: Audio -> LLM -> Parser -> Tool -> TTS."""

    command_received = pyqtSignal(str)     # testo grezzo (microfono o chiamata diretta)
    command_processing = pyqtSignal(str)   # comando in elaborazione
    command_completed = pyqtSignal(dict)   # risultato completo di execute_command
    speaking = pyqtSignal(str)             # testo che sta per essere pronunciato
    error_occurred = pyqtSignal(str)
    state_changed = pyqtSignal(dict)       # snapshot di SystemStateStore a ogni variazione
    partial_received = pyqtSignal(str)     # testo parziale dal microfono

    def __init__(self, llm=None, tts=None, audio=None, parent=None, memory=None):
        super().__init__(parent)
        self.llm = llm
        self.tts = tts
        self.audio = audio
        self.memory = memory          # CommandMemory (opzionale): storico comandi

        self.state = "idle"           # stato macro (idle/processing/error), compatibilità
        self.context: Dict = {}       # dati accumulati dai tool, mai stringificati
        self.timeline = []
        self.system = SystemStateStore(on_change=self.state_changed.emit)

        self.execution_lock = threading.RLock()
        self._timeline_lock = threading.RLock()

        self._parser = None
        self._executor = None
        self._init_components()
        self._wire_llm()
        self._wire_tts()
        self._wire_audio()

        logger.info("AYKOCore initialized")

    def _init_components(self):
        try:
            from .command_parser import CommandParser
            self._parser = CommandParser()
        except Exception as e:
            logger.warning(f"Parser unavailable: {e}")
        try:
            from .tool_registry import ToolExecutor
            self._executor = ToolExecutor
        except Exception as e:
            logger.warning(f"ToolExecutor unavailable: {e}")
        # Collega la memoria iniettata al tool "memory"
        if self.memory is not None and self._executor is not None:
            memory_tool = self._executor.get_tool("memory")
            if memory_tool is not None:
                memory_tool.memory = self.memory

    # ---- Collegamento stato reale delle dipendenze ----

    def _wire_llm(self):
        if self.llm is None:
            return
        status = getattr(self.llm, "status", "ready" if getattr(self.llm, "is_ready", False) else "unknown")
        self.system.update(llm=status)
        if hasattr(self.llm, "set_status_listener"):
            self.llm.set_status_listener(lambda s: self.system.update(llm=s))

    def _wire_tts(self):
        if self.tts is not None and hasattr(self.tts, "set_listeners"):
            self.tts.set_listeners(on_start=self._on_tts_start, on_end=self._on_tts_end)

    def _on_tts_start(self):
        self._mute_mic(True)
        self.system.update(speaking=True)

    def _on_tts_end(self):
        self._mute_mic(False)
        self.system.update(speaking=False)

    def _mute_mic(self, muted: bool):
        if self.audio is not None and hasattr(self.audio, "set_muted"):
            self.audio.set_muted(muted)

    def _wire_audio(self):
        a = self.audio
        if a is None:
            return
        a.command_detected.connect(self._on_audio_command)
        if hasattr(a, "stream_started"):
            a.stream_started.connect(lambda: self.system.update(listening=True, error=""))
            a.stream_stopped.connect(
                lambda reason: self.system.update(listening=False, wake=False, error=f"Microfono: {reason}" if reason else ""))
            a.listening_started.connect(lambda: self.system.update(wake=True))
            a.listening_stopped.connect(lambda: self.system.update(wake=False))
            a.partial_detected.connect(self.partial_received.emit)

    def get_state(self) -> Dict:
        """Snapshot dello stato reale (listening, wake, processing, speaking, llm, error, phase)."""
        return self.system.snapshot()

    # ---- Controllo microfono (se un AudioInputManager è stato iniettato) ----

    def start_listening(self):
        """Avvia l'ascolto del microfono, se disponibile."""
        if self.audio is not None:
            self.audio.start()
        else:
            logger.warning("start_listening() chiamato ma nessun AudioInputManager iniettato")

    def stop_listening(self):
        """Ferma l'ascolto del microfono, se disponibile."""
        if self.audio is not None:
            self.audio.stop()

    def shutdown(self):
        """Rilascia microfono, voce e monitor LLM (chiamare all'uscita dell'app)."""
        self.stop_listening()
        for dep in (self.tts, self.llm):
            if dep is None:
                continue
            closer = getattr(dep, "shutdown", None) or getattr(dep, "close", None)
            if closer:
                try:
                    closer()
                except Exception as e:
                    logger.warning(f"Shutdown error: {e}")

    def process_text_command(self, text: str):
        """Punto d'ingresso per input testuale diretto (bypassa il microfono).
        Utile per test da terminale o per un futuro input testo nella UI.
        Esegue il comando e lo pronuncia, come un comando vocale."""
        self._dispatch(text)

    def _on_audio_command(self, text: str):
        """Gira sul thread del microfono: passa subito il lavoro pesante
        a un thread dedicato, per non bloccare mai il loop audio."""
        self._dispatch(text)

    def _dispatch(self, text: str):
        # Nuovo input: interrompe l'audio in corso e svuota la coda vocale.
        if self.tts is not None and hasattr(self.tts, "stop"):
            self.tts.stop()
        self.command_received.emit(text)
        worker = threading.Thread(target=self._handle_command, args=(text,), daemon=True)
        worker.start()

    def _handle_command(self, text: str):
        """Gira su thread dedicato: esegue il comando e lo pronuncia."""
        try:
            self.command_processing.emit(text)
            result = self.execute_command(text)
            self.command_completed.emit(result)
            self._speak_result(result)
        except Exception as e:
            logger.error(f"Command handling error: {e}", exc_info=True)
            self.system.update(error=str(e)[:200])
            self.error_occurred.emit(str(e))

    def _speak_result(self, result: Dict):
        feedback = self._build_feedback(result)
        if feedback:
            self.speaking.emit(feedback)
            if self.tts is not None:
                self.tts.speak(feedback)

    @staticmethod
    def _speech_text(text) -> str:
        """Riduce il risultato a una frase pronunciabile: prima riga, max SPEECH_MAX_CHARS."""
        first = str(text).strip().splitlines()[0] if str(text).strip() else ""
        if len(first) <= SPEECH_MAX_CHARS:
            return first
        cut = first[:SPEECH_MAX_CHARS].rsplit(" ", 1)[0]
        return cut + "…"

    @classmethod
    def _build_feedback(cls, result: Dict) -> str:
        """Trasforma il risultato di execute_command in una frase pronunciabile.
        Un tool può fornire result["speech"] per una versione parlata dedicata."""
        if not isinstance(result, dict):
            return ""
        if result.get("success"):
            speech = result.get("speech") or result.get("result")
            return cls._speech_text(speech) if speech else "Fatto."
        return "Non sono riuscito a completare il comando: " + cls._speech_text(
            result.get("result", "errore sconosciuto"))

    def _record_command(self, text: str, intent: str, success: bool):
        """Registra il comando nello storico (se iniettato). Non deve mai rompere l'esecuzione."""
        if self.memory is None:
            return
        try:
            self.memory.add_command(text, intent, success)
        except Exception as e:
            logger.warning(f"Command history not updated: {e}")

    def _snapshot_context(self) -> Dict:
        """Copia del contesto per i tool: un tool non può modificare quello reale."""
        try:
            return copy.deepcopy(self.context)
        except Exception:
            return dict(self.context)

    def _llm_hint(self) -> str:
        status = getattr(self.llm, "status", "ready") if self.llm is not None else "ready"
        if status == "offline":
            return " (LLM non raggiungibile: avvia Ollama)"
        if status == "model_missing":
            return " (modello LLM non installato)"
        return ""

    # ---- Esecuzione comando ----

    def execute_command(self, text: str) -> Dict:
        """Esegue un comando testuale attraverso LLM -> Parser -> Tool.
        Chiamabile direttamente (sincrono) per test o uso da terminale."""
        if not isinstance(text, str):
            raise TypeError("Command must be string")
        text = text.strip()
        if not text:
            return {"success": False, "result": "Empty command", "error": "ValidationError",
                    "intent": "unknown", "tool": "none", "timeline": []}
        if len(text.encode('utf-8')) > 5000:
            raise ValueError("Command exceeds maximum length")

        with self.execution_lock:
            timestamp = datetime.now(timezone.utc).isoformat()
            tl = []
            self.state = "processing"
            self.system.update(processing=True, error="")
            try:
                tl.append(f"[{timestamp}] START: {text[:50]}")

                intent, args = "unknown", {}
                if self.llm is not None:
                    intent, args = self.llm.interpret(text)
                    tl.append(f"Intent: {intent} ({getattr(self.llm, 'last_source', 'llm')})")

                tool_name = "unknown"
                if self._parser and intent != "unknown":
                    tool_name, args = self._parser.parse(intent, args)
                    tl.append(f"Tool: {tool_name}")

                if self._executor and tool_name != "unknown":
                    result = self._executor.execute(tool_name, args, {"context": self._snapshot_context()})
                    # Il contesto reale si aggiorna solo se il tool è riuscito.
                    if result.get("success") and result.get("state_updates"):
                        self.context.update(result["state_updates"])
                else:
                    # Nessun tool eseguito: non dichiarare un successo che non c'è stato
                    result = {"success": False, "result": "Comando non riconosciuto" + self._llm_hint(),
                              "state_updates": None, "log": ""}

                self._record_command(text, intent, bool(result.get("success")))

                self.state = "idle" if result.get("success") else "error"
                tl.append(f"[{timestamp}] END: {'SUCCESS' if result.get('success') else 'FAIL'}")
                with self._timeline_lock:
                    self.timeline.extend(tl)

                return {**result, "intent": intent, "tool": tool_name,
                        "timestamp": timestamp, "timeline": tl}

            except Exception as e:
                self.state = "error"
                self.system.update(error=f"{type(e).__name__}: {e}"[:200])
                tl.append(f"[{timestamp}] ERROR: {type(e).__name__}: {e}")
                logger.error(f"Execution error: {e}", exc_info=True)
                return {"success": False, "result": "Execution error", "error": type(e).__name__,
                        "intent": "unknown", "tool": "none", "timestamp": timestamp, "timeline": tl}
            finally:
                self.system.update(processing=False)
