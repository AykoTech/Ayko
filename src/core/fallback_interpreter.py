# Percorso: src/core/fallback_interpreter.py
#!/usr/bin/env python3
"""Fallback Interpreter - interpretazione deterministica (IT/EN) quando l'LLM non è disponibile.

RESPONSIBILITY: testo -> (intent, args) con regole esatte. Nessuna esecuzione.
Stesso formato di LLMEngine.interpret(); ("unknown", {}) se nessuna regola corrisponde.
"""

import re
from typing import Any, Dict, Tuple

Result = Tuple[str, Dict[str, Any]]

_DOMAIN_RE = re.compile(r"^(?:https?://)?[a-z0-9-]+(?:\.[a-z0-9-]+)+(?:/\S*)?$")

_EXACT = [
    (r"^(?:che ora (?:è|e)|che ore sono|what time is it|what'?s the time|current time|time|ora)$",
     ("system_info", {"type": "time"})),
    (r"^(?:che giorno (?:è|e)|che data (?:è|e)|data|what'?s (?:today'?s )?date|what is today'?s date|today'?s date|what day is it)$",
     ("system_info", {"type": "date"})),
    (r"^(?:uso (?:della )?cpu|cpu(?: usage)?)$", ("system_info", {"type": "cpu"})),
    (r"^(?:memoria disponibile|uso (?:della )?memoria|memory(?: usage)?|ram)$", ("system_info", {"type": "memory"})),
    (r"^(?:batteria|battery(?: status)?)$", ("system_info", {"type": "battery"})),
    (r"^(?:cosa ho fatto|ultimi comandi|what did i do(?: earlier)?|recent commands)$", ("memory", {"query": "recent"})),
    (r"^(?:statistiche comandi|show my command stats|command stats)$", ("memory", {"query": "stats"})),
    (r"^(?:comandi più usati|show most used commands|most used commands)$", ("memory", {"query": "frequency"})),
    (r"^(?:cancella storico|clear (?:command )?history)$", ("memory", {"query": "clear"})),
    (r"^(?:cosa posso dire|aiuto comandi|what can i say|help)$", ("suggest", {"query": "help"})),
    (r"^google status$", ("google", {"action": "status"})),
    (r"^(?:muto|mute)$", ("volume_control", {"level": 0})),
]
_EXACT = [(re.compile(p), r) for p, r in _EXACT]

_VOLUME = re.compile(r"^(?:imposta |set |metti )?(?:il )?volume(?: (?:a|al|to))? ?(\d{1,3}) ?%?$")
_SCREEN = re.compile(r"^(?:cosa c'è sullo schermo|che app è aperta|what'?s on my screen|which app is open)$")
_UNREAD = re.compile(r"(?:(?:email|mail).*(?:non lett|unread)|(?:non lett|unread).*(?:email|mail)|nuove (?:email|mail))")
_CALENDAR = re.compile(r"(?:agenda|calendar|impegni)")
_SEARCH = re.compile(r"^(?:cerca|search(?: for)?|google)\s+(.+)$")
_OPEN_URL = re.compile(r"^(?:apri|open)\s+(?:url|website|sito)\s+(.+)$")
_OPEN = re.compile(r"^(?:apri|open|launch|start|avvia|lancia)\s+(.+)$")
_CLOSE = re.compile(r"^(?:chiudi|close|quit|kill|termina|esci da)\s+(.+)$")


def _normalize(text: str) -> str:
    t = str(text or "").lower().replace("’", "'")
    t = re.sub(r"[.!?,;]+$", "", t.strip())
    return re.sub(r"\s+", " ", t)


def interpret_rules(text: str) -> Result:
    """Interpreta text con regole esatte; ("unknown", {}) se nessuna corrisponde."""
    t = _normalize(text)
    if not t:
        return ("unknown", {})

    for pattern, (intent, args) in _EXACT:
        if pattern.match(t):
            return (intent, dict(args))

    m = _VOLUME.match(t)
    if m:
        return ("volume_control", {"level": max(0, min(100, int(m.group(1))))})
    if _SCREEN.match(t):
        return ("context_awareness", {"question": t})

    if _UNREAD.search(t):
        return ("google", {"action": "inbox", "count": 5, "unread_only": True})
    if _CALENDAR.search(t):
        if re.search(r"domani|tomorrow", t):
            return ("google", {"action": "today", "date": "tomorrow"})
        if re.search(r"oggi|today", t):
            return ("google", {"action": "today", "date": "today"})

    m = _SEARCH.match(t)
    if m:
        return ("web_search", {"query": m.group(1)})
    m = _OPEN_URL.match(t)
    if m:
        return ("open_url", {"url": m.group(1)})
    m = _OPEN.match(t)
    if m:
        target = m.group(1)
        if _DOMAIN_RE.match(target):
            return ("open_url", {"url": target})
        return ("open_app", {"app": target})
    m = _CLOSE.match(t)
    if m:
        return ("close_app", {"app": m.group(1)})

    return ("unknown", {})
