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
import queue
import re
import threading
import time
from typing import Dict, Optional
from datetime import datetime, timezone

from PyQt6.QtCore import QObject, pyqtSignal

from .system_state import SystemStateStore

logger = logging.getLogger("AYKOCore")

SPEECH_MAX_CHARS = 200
MAX_QUEUED_COMMANDS = 5
CONFIRM_TTL_S = 20.0
_YES = {"si", "sì", "yes", "y", "ok", "conferma", "confermo", "certo", "vai", "procedi", "confirm"}
_NO = {"no", "annulla", "cancel", "stop", "negativo", "lascia stare", "non farlo"}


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
        self._queue: "queue.Queue" = queue.Queue(maxsize=MAX_QUEUED_COMMANDS)
        self._worker: Optional[threading.Thread] = None
        self._worker_lock = threading.Lock()
        self._pending: Optional[Dict] = None      # azione in attesa di conferma
        self._pending_timer: Optional[threading.Timer] = None
        self._pending_lock = threading.Lock()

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
            from .tool_registry import TOOL_REGISTRY
            from .tool_runtime import ToolRuntime
            self._executor = ToolRuntime(TOOL_REGISTRY)     # policy default-deny + audit log
        except Exception as e:
            logger.warning(f"ToolRuntime unavailable ({e}): uso ToolExecutor senza audit")
            try:
                from .tool_registry import ToolExecutor
                self._executor = ToolExecutor
            except Exception as e2:
                logger.warning(f"ToolExecutor unavailable: {e2}")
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
        self._clear_pending()
        if self._worker is not None:
            try:
                self._queue.put_nowait(None)
            except queue.Full:
                pass
        for dep in (self.tts, self.llm):
            if dep is None:
                continue
            closer = getattr(dep, "shutdown", None) or getattr(dep, "close", None)
            if closer:
                try:
                    closer()
                except Exception as e:
                    logger.warning(f"Shutdown error: {e}")

    def process_text_command(self, text: str, confirmed: bool = False):
        """Punto d'ingresso per input testuale diretto (bypassa il microfono).
        confirmed=True: l'azione è già stata confermata dall'utente nella UI (salta la domanda di conferma)."""
        self._dispatch(text, confirmed)

    def _on_audio_command(self, text: str):
        """Gira sul thread del microfono: accoda subito, non blocca mai il loop audio."""
        self._dispatch(text)

    def _dispatch(self, text: str, confirmed: bool = False):
        # Nuovo input: interrompe l'audio in corso e svuota la coda vocale.
        if self.tts is not None and hasattr(self.tts, "stop"):
            self.tts.stop()
        self.command_received.emit(text)
        self._ensure_worker()
        try:
            self._queue.put_nowait((text, confirmed))
        except queue.Full:
            self.error_occurred.emit("Troppi comandi in coda: riprova tra poco")

    def _ensure_worker(self):
        with self._worker_lock:
            if self._worker is None or not self._worker.is_alive():
                self._worker = threading.Thread(target=self._worker_loop, name="CommandWorker", daemon=True)
                self._worker.start()

    def _worker_loop(self):
        """Unico consumatore: i comandi vengono eseguiti uno alla volta, in ordine di arrivo."""
        while True:
            item = self._queue.get()
            if item is None:
                return
            self._handle_command(*item)

    def _handle_command(self, text: str, confirmed: bool = False):
        """Esegue il comando e lo pronuncia."""
        try:
            self.command_processing.emit(text)
            result = self.execute_command(text, confirmed=confirmed)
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

    # ---- Conferma di azioni distruttive ----

    @staticmethod
    def _needs_confirmation(tool_name: str, args: Dict) -> Optional[str]:
        """Domanda da porre prima di eseguire, o None se l'azione non richiede conferma."""
        if tool_name == "close_app":
            app = str(args.get("app") or "l'app").strip()
            return f"Vuoi chiudere {app}? Di' sì o no."
        if tool_name == "memory" and args.get("query") == "clear":
            return "Vuoi cancellare lo storico dei comandi? Di' sì o no."
        return None

    @staticmethod
    def _parse_answer(text: str) -> Optional[str]:
        t = re.sub(r"[.!?,;]+$", "", text.strip().lower())
        if t in _YES:
            return "yes"
        if t in _NO:
            return "no"
        return None

    def _set_pending(self, pending: Dict):
        with self._pending_lock:
            if self._pending_timer is not None:
                self._pending_timer.cancel()
            self._pending = pending
            timer = threading.Timer(CONFIRM_TTL_S, self._expire_pending, args=(pending,))
            timer.daemon = True
            self._pending_timer = timer
            timer.start()
        self.system.update(confirm=pending["prompt"])

    def _expire_pending(self, pending: Dict):
        with self._pending_lock:
            if self._pending is not pending:
                return
            self._pending = None
            self._pending_timer = None
        self.system.update(confirm="")

    def _clear_pending(self) -> Optional[Dict]:
        with self._pending_lock:
            pending, self._pending = self._pending, None
            if self._pending_timer is not None:
                self._pending_timer.cancel()
                self._pending_timer = None
        self.system.update(confirm="")
        return pending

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

    def execute_command(self, text: str, confirmed: bool = False) -> Dict:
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

                intent, args, tool_name, result = "unknown", {}, "unknown", None

                # Risposta a una conferma in sospeso (sì/no) senza passare dall'LLM.
                pending = self._clear_pending()
                answer = self._parse_answer(text) if pending else None
                if answer == "yes":
                    intent, tool_name, args = pending["intent"], pending["tool"], pending["args"]
                    confirmed = True
                    tl.append(f"Confirmed: {tool_name}")
                elif answer == "no":
                    tool_name = "none"
                    result = {"success": True, "result": "Annullato.", "state_updates": None, "log": "cancelled"}
                    tl.append("Cancelled pending action")
                else:
                    if self.llm is not None:
                        intent, args = self.llm.interpret(text)
                        tl.append(f"Intent: {intent} ({getattr(self.llm, 'last_source', 'llm')})")
                    if self._parser and intent != "unknown":
                        tool_name, args = self._parser.parse(intent, args)
                        tl.append(f"Tool: {tool_name}")

                asked = False
                if result is None and tool_name != "unknown" and not confirmed:
                    question = self._needs_confirmation(tool_name, args)
                    if question:
                        self._set_pending({"intent": intent, "tool": tool_name, "args": args, "prompt": question})
                        result = {"success": True, "result": question, "needs_confirmation": True,
                                  "state_updates": None, "log": f"confirmation requested: {tool_name}"}
                        asked = True
                        tl.append(f"Confirmation requested: {tool_name}")

                if result is None:
                    if self._executor and tool_name != "unknown":
                        result = self._executor.execute(tool_name, args, {"context": self._snapshot_context()})
                        # Il contesto reale si aggiorna solo se il tool è riuscito.
                        if result.get("success") and result.get("state_updates"):
                            self.context.update(result["state_updates"])
                    else:
                        # Nessun tool eseguito: non dichiarare un successo che non c'è stato
                        result = {"success": False, "result": "Comando non riconosciuto" + self._llm_hint(),
                                  "state_updates": None, "log": ""}

                if not asked:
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
