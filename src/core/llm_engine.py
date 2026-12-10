# Percorso: src/core/llm_engine.py
"""LLM Engine - SINGLE responsibility: generate JSON intent + args (Ollama).

Non blocca mai l'avvio: un monitor in background tiene aggiornato lo stato
(offline | model_missing | ready), con backoff e warm-up del modello.
Se l'LLM non è utilizzabile, interpret() ripiega sulle regole di
fallback_interpreter (stesso formato di ritorno).
"""

import json
import logging
import threading
import time
from typing import Any, Callable, Dict, Optional, Tuple

import requests

from .fallback_interpreter import interpret_rules

logger = logging.getLogger("LLM")

UNKNOWN, OFFLINE, MODEL_MISSING, READY = "unknown", "offline", "model_missing", "ready"
KEEP_ALIVE = "15m"
CONNECT_TIMEOUT = 2.0
WARM_TIMEOUT_MAX = 10.0     # modello già in memoria: risposta attesa rapida
COLD_TIMEOUT_MIN = 30.0     # primo uso: il caricamento può richiedere più tempo
RECHECK_AFTER = 3.0         # secondi prima di un controllo "al volo" da interpret()

SYSTEM_PROMPT = """You are a JSON generator.
Extract the user's intent and parameters ONLY.

Return ONLY valid JSON:
{
  "intent": "action_name",
  "args": {"key": "value"}
}

INTENTS: open_app, close_app, system_info, volume_control, web_search, open_url, memory, suggest, context_awareness, google

google actions (args.action): inbox, read, draft, today, free, status

Examples:
"open youtube" → {"intent": "open_app", "args": {"app": "youtube"}}
"what time is it" → {"intent": "system_info", "args": {"type": "time"}}
"search python" → {"intent": "web_search", "args": {"query": "python"}}
"what did i do earlier" → {"intent": "memory", "args": {"query": "recent"}}
"what can I say" → {"intent": "suggest", "args": {"query": "help"}}
"what's on my screen" → {"intent": "context_awareness", "args": {"question": "what's on my screen"}}
"any unread emails" → {"intent": "google", "args": {"action": "inbox", "count": 5, "unread_only": true}}
"read the first email" → {"intent": "google", "args": {"action": "read", "number": 1}}
"write to mario@x.it subject hello text see you soon" → {"intent": "google", "args": {"action": "draft", "to": "mario@x.it", "subject": "hello", "body": "see you soon"}}
"what's on my calendar tomorrow" → {"intent": "google", "args": {"action": "today", "date": "tomorrow"}}
"am i free at 3:30 pm" → {"intent": "google", "args": {"action": "free", "time": "15:30"}}

NO explanations. JSON ONLY.
"""


class LLMEngine:
    """Generate intent + args from user text. ONLY interpretation."""

    def __init__(self, model: str = "qwen3:1.7b", host: str = "http://localhost:11434",
                 timeout: float = 10, max_tokens: int = 256, temperature: float = 0.7,
                 monitor: bool = True):
        self.model = model
        self.host = host.rstrip("/")
        self.url = f"{self.host}/api/generate"
        self.timeout = float(timeout)
        self.max_tokens = int(max_tokens)
        self.temperature = float(temperature)
        self.last_source = "none"           # llm | fallback | none (ultima interpret)

        self._status = UNKNOWN
        self._warm = False
        self._last_check = 0.0
        self._lock = threading.RLock()
        self._listener: Optional[Callable[[str], None]] = None
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._thread: Optional[threading.Thread] = None
        if monitor:
            self._thread = threading.Thread(target=self._monitor, name="LLMMonitor", daemon=True)
            self._thread.start()

    # ---- stato ----

    @property
    def status(self) -> str:
        return self._status

    @property
    def is_ready(self) -> bool:
        return self._status == READY

    def set_status_listener(self, cb: Optional[Callable[[str], None]]) -> None:
        self._listener = cb

    def _set_status(self, new: str) -> None:
        with self._lock:
            old = self._status
            if new == old:
                return
            self._status = new
            if new != READY:
                self._warm = False
        if new == READY:
            logger.info(f"✓ Ollama OK. Model: {self.model}")
        elif new == MODEL_MISSING:
            logger.warning(f"Ollama attivo ma modello mancante. Esegui: ollama pull {self.model}")
        else:
            logger.warning("Ollama non raggiungibile: modalità fallback attiva")
        cb = self._listener
        if cb is not None:
            try:
                cb(new)
            except Exception as e:
                logger.debug(f"Status listener error: {e}")

    def _has_model(self, names) -> bool:
        return any(n == self.model or n == f"{self.model}:latest" for n in names)

    def _check_health(self, timeout: float = 2.0) -> str:
        self._last_check = time.monotonic()
        try:
            r = requests.get(f"{self.host}/api/tags", timeout=timeout)
            if r.status_code != 200:
                status = OFFLINE
            else:
                names = [m.get("name", "") for m in (r.json() or {}).get("models", [])]
                status = READY if self._has_model(names) else MODEL_MISSING
        except (requests.RequestException, ValueError, AttributeError):
            status = OFFLINE
        self._set_status(status)
        return status

    def _monitor(self) -> None:
        backoff = 2.0
        while not self._stop.is_set():
            status = self._check_health()
            if status == READY:
                backoff = 2.0
                if not self._warm:
                    self._warmup()
                delay = 15.0
            elif status == MODEL_MISSING:
                delay = 15.0
            else:
                delay = backoff
                backoff = min(backoff * 2, 30.0)
            self._wake.wait(delay)
            self._wake.clear()

    def _warmup(self) -> None:
        """Carica il modello in memoria senza generare testo."""
        try:
            r = requests.post(self.url, json={"model": self.model, "prompt": "", "keep_alive": KEEP_ALIVE},
                              timeout=(CONNECT_TIMEOUT, max(self.timeout, 60.0)))
            if r.status_code == 200:
                self._warm = True
        except requests.RequestException as e:
            logger.debug(f"Warm-up failed: {e}")

    def close(self) -> None:
        self._stop.set()
        self._wake.set()

    def _read_timeout(self) -> float:
        return min(self.timeout, WARM_TIMEOUT_MAX) if self._warm else max(self.timeout, COLD_TIMEOUT_MIN)

    # ---- interpretazione ----

    def interpret(self, text: str) -> Tuple[str, Dict[str, Any]]:
        """Interpret user text → (intent, args). Does NOT select tool. Does NOT execute anything.

        Chiamata potenzialmente lunga: va invocata da un thread dedicato, mai dal thread audio/UI.
        Con LLM non disponibile (o risposta inutilizzabile) usa le regole di fallback.
        """
        self.last_source = "none"
        if not self.is_ready and time.monotonic() - self._last_check > RECHECK_AFTER:
            self._check_health(timeout=0.8)

        if self.is_ready:
            result = self._interpret_llm(text)
            if result is not None and result[0] != "unknown":
                self.last_source = "llm"
                return result

        result = interpret_rules(text)
        if result[0] != "unknown":
            self.last_source = "fallback"
        return result

    def _interpret_llm(self, text: str) -> Optional[Tuple[str, Dict[str, Any]]]:
        try:
            response = requests.post(
                self.url,
                json={
                    "model": self.model,
                    "prompt": f"{SYSTEM_PROMPT}\n\nUser: {text}",
                    "stream": False,
                    "format": "json",
                    "keep_alive": KEEP_ALIVE,
                    "options": {"temperature": 0.1, "num_predict": self.max_tokens},
                },
                timeout=(CONNECT_TIMEOUT, self._read_timeout()),
            )
        except requests.ConnectionError:
            self._set_status(OFFLINE)
            return None
        except requests.RequestException as e:
            logger.warning(f"LLM request failed: {type(e).__name__}")
            return None

        if response.status_code != 200:
            logger.error(f"LLM error: {response.status_code}")
            return None
        try:
            parsed = self._extract_json(response.json().get("response", ""))
        except ValueError:
            logger.warning("LLM returned invalid JSON")
            return None
        if parsed is None:
            return None

        intent = parsed.get("intent", "unknown")
        args = parsed.get("args", {})
        if not isinstance(intent, str) or not intent.strip():
            intent = "unknown"
        if not isinstance(args, dict):
            args = {}
        logger.info(f"Interpreted: {intent} {args}")
        return (intent, args)

    @staticmethod
    def _extract_json(result_text: str) -> Optional[Dict]:
        start, end = result_text.find("{"), result_text.rfind("}") + 1
        if start == -1 or end == 0:
            logger.warning(f"No JSON found in: {result_text[:50]}")
            return None
        parsed = json.loads(result_text[start:end])
        if not isinstance(parsed, dict):
            logger.warning("LLM JSON is not an object")
            return None
        return parsed

    # ---- generazione libera (sintesi, risposte): streaming ----

    def generate(self, prompt: str, system: Optional[str] = None,
                 on_token: Optional[Callable[[str], None]] = None) -> Optional[str]:
        """Testo libero in streaming. None se l'LLM non è disponibile o fallisce."""
        if not self.is_ready:
            return None
        body: Dict[str, Any] = {
            "model": self.model, "prompt": prompt, "stream": True, "keep_alive": KEEP_ALIVE,
            "options": {"temperature": self.temperature, "num_predict": self.max_tokens},
        }
        if system:
            body["system"] = system
        parts = []
        try:
            with requests.post(self.url, json=body, stream=True,
                               timeout=(CONNECT_TIMEOUT, self._read_timeout())) as r:
                if r.status_code != 200:
                    return None
                for line in r.iter_lines():
                    if not line:
                        continue
                    chunk = json.loads(line)
                    token = chunk.get("response", "")
                    if token:
                        parts.append(token)
                        if on_token is not None:
                            on_token(token)
                    if chunk.get("done"):
                        break
        except requests.ConnectionError:
            self._set_status(OFFLINE)
            return None
        except (requests.RequestException, ValueError):
            return None
        return "".join(parts).strip() or None
