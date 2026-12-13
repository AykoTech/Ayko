# Percorso: src/core/tts_engine.py
#!/usr/bin/env python3
"""TTS Engine - worker singolo, coda ordinata, interruzione dell'audio in corso.

pyttsx3 viene creato e usato SOLO dal thread worker: nessuna chiamata concorrente
a runAndWait ("run loop already started"). speak() accoda e torna subito;
stop() svuota la coda e interrompe la frase in corso (alla parola successiva).
"""

import itertools
import logging
import re
import threading
from typing import Callable, Dict, List, Optional

logger = logging.getLogger("TTSEngine")

MAX_QUEUE = 8
MAX_CHARS = 1000
_RATE_RANGE = (80, 300)


class TTSEngine:
    def __init__(self, rate: int = 150, volume: float = 0.7, engine_factory: Optional[Callable] = None):
        self.base_rate = int(rate)
        self.volume = max(0.0, min(1.0, float(volume)))
        self._factory = engine_factory or self._default_factory
        self._cv = threading.Condition()
        self._pending: List[Dict] = []
        self._seq = itertools.count()
        self._interrupt = threading.Event()
        self._ready = threading.Event()
        self._closing = False
        self._busy = False          # frase in corso
        self._active = False        # worker non idle (frase in corso o coda non vuota)
        self._started = False       # on_start già notificato per il ciclo corrente
        self._available = False
        self._engine = None
        self._on_start: Optional[Callable[[], None]] = None
        self._on_end: Optional[Callable[[], None]] = None

        self._thread = threading.Thread(target=self._run, name="TTSWorker", daemon=True)
        self._thread.start()
        self._ready.wait(timeout=5)

    # ---- API pubblica ----

    @property
    def available(self) -> bool:
        return self._available

    @property
    def is_speaking(self) -> bool:
        return self._active

    def info(self) -> Dict:
        with self._cv:
            queued = len(self._pending)
        return {"available": self._available, "speaking": self._active, "queued": queued, "base_rate": self.base_rate}

    def set_listeners(self, on_start: Optional[Callable[[], None]] = None,
                      on_end: Optional[Callable[[], None]] = None) -> None:
        """on_start: il worker passa da idle a parlante; on_end: coda esaurita o interrotta."""
        self._on_start, self._on_end = on_start, on_end

    def speak(self, text: str, mood: Optional[dict] = None, wait: bool = False,
              priority: int = 1, interrupt: bool = False) -> bool:
        """Accoda text. priority più basso = prima. Ritorna False se non accodato."""
        text = self._clean(text)
        if not text or not self._available or self._closing:
            return False
        if interrupt:
            self.stop()
        try:
            factor = float((mood or {}).get("rate", 1.0))
        except (TypeError, ValueError):
            factor = 1.0
        rate = max(_RATE_RANGE[0], min(_RATE_RANGE[1], int(self.base_rate * factor)))
        item = {"text": text, "rate": rate, "priority": int(priority),
                "seq": next(self._seq), "done": threading.Event()}
        with self._cv:
            if len(self._pending) >= MAX_QUEUE:
                victim = max(self._pending, key=lambda i: (i["priority"], -i["seq"]))
                self._pending.remove(victim)
                victim["done"].set()
            self._pending.append(item)
            self._pending.sort(key=lambda i: (i["priority"], i["seq"]))
            self._active = True
            self._cv.notify()
        if wait:
            item["done"].wait(timeout=60)
        return True

    def stop(self) -> None:
        """Svuota la coda e interrompe la frase in corso."""
        ended = False
        with self._cv:
            dropped, self._pending = self._pending, []
            if self._busy:
                self._interrupt.set()
            else:
                self._active = False
                ended, self._started = self._started, False
        for item in dropped:
            item["done"].set()
        if ended:
            self._notify(self._on_end)

    def shutdown(self) -> None:
        with self._cv:
            self._closing = True
            dropped, self._pending = self._pending, []
            if self._busy:
                self._interrupt.set()
            self._cv.notify_all()
        for item in dropped:
            item["done"].set()
        if self._thread is not threading.current_thread():
            self._thread.join(timeout=2)

    # ---- worker ----

    @staticmethod
    def _default_factory():
        import pyttsx3
        return pyttsx3.init()

    @staticmethod
    def _com_init() -> None:
        """Windows/SAPI5: il thread worker deve inizializzare COM (best effort)."""
        try:
            import pythoncom
            pythoncom.CoInitialize()
            return
        except ImportError:
            pass
        except Exception:
            return
        try:
            import comtypes
            comtypes.CoInitialize()
        except Exception:
            pass

    def _make_engine(self):
        engine = self._factory()
        engine.setProperty("volume", self.volume)
        try:
            engine.connect("started-word", self._on_word)
        except Exception as e:
            logger.debug(f"started-word non supportato: {e}")
        return engine

    def _on_word(self, *_args, **_kwargs) -> None:
        """Gira nel thread worker durante runAndWait: punto sicuro per interrompere."""
        if self._interrupt.is_set() and self._engine is not None:
            try:
                self._engine.stop()
            except Exception:
                pass

    def _run(self) -> None:
        try:
            self._com_init()
            self._engine = self._make_engine()
            self._available = True
            logger.info("TTS Engine initialized")
        except Exception as e:
            logger.warning(f"TTS unavailable: {e}")
        finally:
            self._ready.set()
        if not self._available:
            return

        while True:
            with self._cv:
                while not self._pending and not self._closing:
                    self._cv.wait()
                if self._closing:
                    break
                item = self._pending.pop(0)
                self._interrupt.clear()
                self._busy = True
                starting = not self._started
                self._started = True
            if starting:
                self._notify(self._on_start)
            self._speak_item(item)
            with self._cv:
                self._busy = False
                idle = not self._pending
                if idle:
                    self._active = False
            item["done"].set()
            if idle:
                self._notify(self._on_end)
                self._started = False

    def _speak_item(self, item: Dict) -> None:
        for attempt in (1, 2):
            try:
                self._engine.setProperty("rate", item["rate"])
                self._engine.say(item["text"])
                self._engine.runAndWait()
                return
            except Exception as e:
                logger.warning(f"TTS speak error (tentativo {attempt}): {e}")
                self._recover()
        logger.error("TTS speak failed: frase scartata")

    def _recover(self) -> None:
        """Ripristina il loop (es. 'run loop already started') ricreando l'engine."""
        try:
            self._engine.endLoop()
        except Exception:
            pass
        try:
            self._engine = self._make_engine()
        except Exception as e:
            logger.error(f"TTS re-init failed: {e}")

    @staticmethod
    def _notify(cb: Optional[Callable[[], None]]) -> None:
        if cb is None:
            return
        try:
            cb()
        except Exception as e:
            logger.warning(f"TTS listener error: {e}")

    @staticmethod
    def _clean(text) -> str:
        if not isinstance(text, str):
            return ""
        t = re.sub(r"\s*\n+\s*", ". ", text.strip())
        t = re.sub(r"\s+", " ", t)
        return t[:MAX_CHARS]
