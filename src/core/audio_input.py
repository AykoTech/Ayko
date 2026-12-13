# Percorso: src/core/audio_input.py
#!/usr/bin/env python3
"""
AYKO v0.0.01 - Desktop AI Coworker
GNU General Public License v3.0
Copyright (C) 2026 Edoardo Pensi

This program is free software: you can redistribute it and/or modify
it under the terms of the GNU General Public License as published by
the Free Software Foundation, either version 3 of the License.

This program is distributed in the hope that it will be useful,
but WITHOUT ANY WARRANTY; without even the implied warranty of
MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.

For more info: https://www.gnu.org/licenses/gpl-3.0.html
"""

import sounddevice as sd
import threading
import time
import json
from vosk import Model, KaldiRecognizer
from PyQt6.QtCore import QObject, pyqtSignal
from pathlib import Path
import logging
from typing import Optional

logger = logging.getLogger("AudioInput")

WAKE_WINDOW_S = 6.0   # dopo la sola wake-word, tempo per pronunciare il comando


class AudioInputManager(QObject):
    """Real-time audio with Vosk - Emits raw command text."""

    command_detected = pyqtSignal(str)   # Raw user text
    listening_started = pyqtSignal()     # wake-word sentita (in attesa/ricezione comando)
    listening_stopped = pyqtSignal()     # comando consegnato o finestra scaduta
    stream_started = pyqtSignal()        # stream microfono realmente aperto
    stream_stopped = pyqtSignal(str)     # stream chiuso; arg = motivo errore ("" se normale)
    partial_detected = pyqtSignal(str)   # testo parziale (feedback immediato)

    def __init__(self, wake_word="AYKO", sensitivity=0.5, model_path: Optional[Path] = None):
        super().__init__()
        self.wake_word = wake_word.lower()
        self.sensitivity = max(0.1, min(1.0, sensitivity))
        self.is_listening = False
        self.model_loaded = False
        self.recognizer = None
        self.model = None
        self._thread = None
        self._state_lock = threading.Lock()
        self._muted = threading.Event()
        self._awaiting_until = 0.0

        try:
            model_root = Path(model_path) if model_path is not None else self._default_model_root()
            resolved_model_path = self._resolve_model_path(model_root)
            if resolved_model_path is None:
                logger.error("Vosk model not found. Download from https://alphacephei.com/vosk/models")
                return

            self.model = Model(str(resolved_model_path))
            self.recognizer = KaldiRecognizer(self.model, 16000)
            self.model_loaded = True
            logger.info(f"✓ Vosk loaded. Wake-word: '{self.wake_word}'")
        except Exception as e:
            logger.error(f"Vosk init failed: {e}")

    @staticmethod
    def _default_model_root() -> Path:
        """Return the repository model directory independently of the current folder."""
        return Path(__file__).resolve().parents[2] / "model"

    @staticmethod
    def _resolve_model_path(model_root: Path) -> Optional[Path]:
        """Accept either a Vosk model directory or a directory containing one model."""
        required_directories = ("am", "conf")
        if all((model_root / name).is_dir() for name in required_directories):
            return model_root
        if not model_root.is_dir():
            return None
        for candidate in model_root.iterdir():
            if candidate.is_dir() and all(
                (candidate / name).is_dir() for name in required_directories
            ):
                return candidate
        return None

    def info(self) -> dict:
        return {"model_loaded": self.model_loaded, "listening": self.is_listening,
                "muted": self._muted.is_set(), "wake_word": self.wake_word}

    def set_muted(self, muted: bool):
        """Con muted=True il microfono resta aperto ma l'audio viene scartato (es. mentre AYKO parla)."""
        if muted:
            self._muted.set()
        else:
            self._muted.clear()

    def start(self):
        """Start listening for wake-word."""
        if not self.model_loaded:
            logger.error("Model not loaded")
            return

        with self._state_lock:
            if self._thread is not None and self._thread.is_alive():
                if self.is_listening:
                    logger.warning("Already listening, ignoring start()")
                    return
                self._thread.join(timeout=1.5)      # loop precedente in chiusura
                if self._thread.is_alive():
                    logger.warning("Previous audio loop still closing, ignoring start()")
                    return

            try:
                self.recognizer.Reset()
            except Exception:
                pass
            self._awaiting_until = 0.0
            self.is_listening = True
            self._thread = threading.Thread(target=self._listen_loop, name="AudioLoop", daemon=True)
            self._thread.start()
        logger.info("Listening started")

    def stop(self):
        """Stop listening (attende la chiusura del loop, max 1.5s)."""
        self.is_listening = False
        thread = self._thread
        if thread is not None and thread.is_alive() and thread is not threading.current_thread():
            thread.join(timeout=1.5)
        logger.info("Listening stopped")

    def _listen_loop(self):
        """Main audio processing loop."""
        reason = ""
        try:
            with sd.RawInputStream(samplerate=16000, blocksize=4000, channels=1, dtype='int16') as stream:
                logger.info("Audio stream opened")
                self.stream_started.emit()
                was_muted = False
                last_partial = ""

                while self.is_listening:
                    data, _ = stream.read(4000)

                    if self._muted.is_set():
                        was_muted = True
                        continue
                    if was_muted:
                        self.recognizer.Reset()
                        was_muted, last_partial = False, ""

                    self._expire_wake_window()

                    if self.recognizer.AcceptWaveform(bytes(data)):
                        result = json.loads(self.recognizer.Result())
                        text = result.get('text', '').strip()
                        last_partial = ""
                        if text:
                            self._process_text(text)
                    else:
                        partial = json.loads(self.recognizer.PartialResult()).get('partial', '').strip()
                        if partial and partial != last_partial:
                            last_partial = partial
                            self.partial_detected.emit(partial)

        except Exception as e:
            reason = str(e) or type(e).__name__
            logger.error(f"Audio loop error: {e}")
        finally:
            self.is_listening = False
            if self._awaiting_until:
                self._awaiting_until = 0.0
                self.listening_stopped.emit()
            self.stream_stopped.emit(reason)

    def _expire_wake_window(self):
        if self._awaiting_until and time.monotonic() > self._awaiting_until:
            self._awaiting_until = 0.0
            self.listening_stopped.emit()

    def _emit_command(self, command: str):
        self._awaiting_until = 0.0
        logger.info(f"Command detected: {command}")
        self.command_detected.emit(command)
        self.listening_stopped.emit()

    def _process_text(self, text):
        """Wake-word + comando nella stessa frase, oppure comando entro WAKE_WINDOW_S dalla sola wake-word."""
        text_lower = text.lower().strip()

        if self.wake_word in text_lower:
            self.listening_started.emit()
            command = text_lower.split(self.wake_word, 1)[1].strip()
            if command:
                self._emit_command(command)
            else:
                self._awaiting_until = time.monotonic() + WAKE_WINDOW_S
        elif self._awaiting_until:
            if time.monotonic() <= self._awaiting_until:
                self._emit_command(text_lower)
            else:
                self._expire_wake_window()
