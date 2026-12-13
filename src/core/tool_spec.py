# Percorso: src/core/tool_spec.py
#!/usr/bin/env python3
"""Tool Spec - UNICO punto di registrazione dei tool.

Un ToolSpec descrive un tool: nome, capability di sicurezza, come istanziarlo, quali intent
gli corrispondono, quali esempi mostrare all'LLM e se richiede conferma. Da qui derivano:
  - TOOL_REGISTRY      (tool_registry.py)  istanze eseguibili
  - INTENT_TO_TOOL     (command_parser.py) routing intent -> tool
  - TOOL_CAPABILITIES  (tool_security.py)  policy default-deny
  - prompt dell'LLM    (llm_engine.py)     intent ed esempi
  - conferma sì/no     (core.py)           azioni distruttive

Il modulo è volutamente leggero (nessun import di tool concreti) e non contiene tool:
i built-in stanno in tool_catalog.py. Registrare un tool è codice fidato dell'applicazione:
le capability riservate (PROTECTED_CAPABILITIES) sono rifiutate.
"""

import logging
import re
import threading
from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional, Tuple

logger = logging.getLogger("ToolSpec")

# Mai assegnabili a tool instradati dall'LLM.
PROTECTED_CAPABILITIES = frozenset(
    {
        "permissions.manage",
        "permissions.modify",
        "monitoring.disable",
        "monitoring.stop",
        "operation_logs.modify",
        "operation_logs.delete",
    }
)

_NAME_RE = re.compile(r"^[a-z][a-z0-9_]{0,40}$")


@dataclass(frozen=True)
class ToolSpec:
    name: str                                   # chiave nel registry e intent principale
    capability: str                             # es. "process.launch": obbligatoria
    factory: Callable[[], Any]                  # crea l'istanza del Tool (può importare in modo lazy)
    intents: Tuple[str, ...] = ()               # alias aggiuntivi che l'LLM può restituire
    description: str = ""
    prompt_examples: Tuple[Tuple[str, Dict], ...] = ()   # (frase, args): intent = name
    prompt_notes: Tuple[str, ...] = ()          # righe extra nel prompt (es. azioni ammesse)
    confirm: Optional[Callable[[Dict], Optional[str]]] = None   # args -> domanda, None = nessuna conferma
    normalize_args: Optional[Callable[[Dict], Dict]] = None     # args dell'LLM -> args accettati dal tool


_lock = threading.RLock()
_specs: Dict[str, ToolSpec] = {}
_on_register: List[Callable[[ToolSpec], None]] = []
_on_unregister: List[Callable[[ToolSpec], None]] = []


def _safe(cb, spec) -> None:
    try:
        cb(spec)
    except Exception as e:
        logger.error(f"Tool listener failed for '{spec.name}': {e}")


def register(spec: ToolSpec, replace: bool = False) -> ToolSpec:
    """Registra un tool. Ritorna lo spec. ValueError se nome/capability non validi o duplicato."""
    if not _NAME_RE.match(spec.name or ""):
        raise ValueError(f"Invalid tool name: {spec.name!r}")
    if not isinstance(spec.capability, str) or not spec.capability.strip():
        raise ValueError(f"Tool '{spec.name}' must declare a capability")
    if spec.capability in PROTECTED_CAPABILITIES:
        raise ValueError(f"Capability '{spec.capability}' is reserved and cannot be granted to tools")
    if not callable(spec.factory):
        raise ValueError(f"Tool '{spec.name}' needs a callable factory")
    for intent in spec.intents:
        if not isinstance(intent, str) or not intent.strip():
            raise ValueError(f"Tool '{spec.name}' has an invalid intent alias")
    with _lock:
        if spec.name in _specs and not replace:
            raise ValueError(f"Tool '{spec.name}' is already registered")
        _specs[spec.name] = spec
        listeners = list(_on_register)
    for cb in listeners:
        _safe(cb, spec)
    return spec


def unregister(name: str) -> bool:
    with _lock:
        spec = _specs.pop(name, None)
        listeners = list(_on_unregister)
    if spec is None:
        return False
    for cb in listeners:
        _safe(cb, spec)
    return True


def get_spec(name: str) -> Optional[ToolSpec]:
    with _lock:
        return _specs.get(name)


def all_specs() -> List[ToolSpec]:
    """Spec in ordine di registrazione."""
    with _lock:
        return list(_specs.values())


def on_register(cb: Callable[[ToolSpec], None], replay: bool = True) -> None:
    """Sottoscrive le nuove registrazioni; con replay=True riceve subito quelle già presenti."""
    with _lock:
        _on_register.append(cb)
        existing = list(_specs.values()) if replay else []
    for spec in existing:
        _safe(cb, spec)


def on_unregister(cb: Callable[[ToolSpec], None]) -> None:
    with _lock:
        _on_unregister.append(cb)


# ---- parti del prompt LLM derivate dagli spec ----

def prompt_intents() -> str:
    return ", ".join(s.name for s in all_specs())


def prompt_notes() -> List[str]:
    return [note for s in all_specs() for note in s.prompt_notes]


def prompt_examples() -> List[str]:
    import json
    lines = []
    for s in all_specs():
        for utterance, args in s.prompt_examples:
            payload = json.dumps({"intent": s.name, "args": args}, ensure_ascii=False)
            lines.append(f'"{utterance}" → {payload}')
    return lines
