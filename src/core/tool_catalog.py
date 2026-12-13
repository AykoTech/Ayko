# Percorso: src/core/tool_catalog.py
#!/usr/bin/env python3
"""Tool Catalog - i tool built-in di AYKO, dichiarati come ToolSpec.

PER AGGIUNGERE UN TOOL basta una voce qui (o register(ToolSpec(...)) da un plugin):
  1. scrivi la classe Tool in tools.py (o in un modulo tuo)
  2. aggiungi un ToolSpec con capability, intent/alias, esempi per l'LLM e (se serve) conferma
Registry, parser, policy di sicurezza e prompt LLM si aggiornano da soli.

Le factory importano in modo lazy: importare questo modulo non carica i tool concreti.
"""

import importlib
import re
from typing import Callable, Dict, Optional

from .tool_spec import ToolSpec, register


def _lazy(module: str, class_name: str) -> Callable[[], object]:
    def make():
        return getattr(importlib.import_module("." + module, __package__), class_name)()
    return make


def _confirm_close(args: Dict) -> Optional[str]:
    app = str(args.get("app") or "l'app").strip()
    return f"Vuoi chiudere {app}? Di' sì o no."


def _confirm_memory_clear(args: Dict) -> Optional[str]:
    if args.get("query") == "clear":
        return "Vuoi cancellare lo storico dei comandi? Di' sì o no."
    return None


_DATE_WORDS = {
    "today": "oggi", "tomorrow": "domani", "day after tomorrow": "dopodomani",
    "the day after tomorrow": "dopodomani", "oggi": "oggi", "domani": "domani", "dopodomani": "dopodomani",
}
_AMPM_RE = re.compile(r"^(\d{1,2})(?:[:.](\d{2}))?\s*([ap])\.?m\.?$")


def _normalize_google(args: Dict) -> Dict:
    """L'LLM risponde in inglese (today/tomorrow, 3:30 pm): GoogleTool vuole oggi/domani e HH:MM."""
    out = dict(args)
    date = out.get("date")
    if isinstance(date, str):
        out["date"] = _DATE_WORDS.get(date.strip().lower(), date.strip())
    when = out.get("time")
    if isinstance(when, str):
        m = _AMPM_RE.match(when.strip().lower())
        if m:
            hour = int(m.group(1)) % 12 + (12 if m.group(3) == "p" else 0)
            out["time"] = f"{hour:02d}:{m.group(2) or '00'}"
    return out


BUILTIN_SPECS = (
    ToolSpec("open_app", "process.launch", _lazy("tools", "OpenAppTool"),
             description="Apre un'applicazione",
             prompt_examples=(("open youtube", {"app": "youtube"}),)),
    ToolSpec("close_app", "process.terminate", _lazy("tools", "CloseAppTool"),
             description="Chiude un'applicazione (forzato)", confirm=_confirm_close),
    ToolSpec("system_info", "system.read", _lazy("tools", "SystemInfoTool"),
             intents=("get_time", "get_date"), description="Ora, data, CPU, memoria, batteria",
             prompt_examples=(("what time is it", {"type": "time"}),)),
    ToolSpec("volume_control", "audio.change", _lazy("tools", "VolumeControlTool"),
             intents=("set_volume",), description="Imposta il volume"),
    ToolSpec("web_search", "browser.open", _lazy("tools", "WebSearchTool"),
             intents=("search",), description="Ricerca web",
             prompt_examples=(("search python", {"query": "python"}),)),
    ToolSpec("open_url", "browser.open", _lazy("tools", "OpenUrlTool"),
             intents=("open_website",), description="Apre un URL http(s)"),
    ToolSpec("memory", "memory.read", _lazy("tools", "MemoryTool"),
             description="Storico comandi", confirm=_confirm_memory_clear,
             prompt_examples=(("what did i do earlier", {"query": "recent"}),)),
    ToolSpec("suggest", "suggestions.read", _lazy("tools", "SuggesterTool"),
             description="Suggerimenti di comandi",
             prompt_examples=(("what can I say", {"query": "help"}),)),
    ToolSpec("context_awareness", "screen.read", _lazy("tools", "ContextAwarenessTool"),
             description="Contesto dello schermo",
             prompt_examples=(("what's on my screen", {"question": "what's on my screen"}),)),
    ToolSpec("google", "workspace.mail_calendar", _lazy("google_tool", "GoogleTool"),
             description="Gmail (IMAP) e Google Calendar (iCal)", normalize_args=_normalize_google,
             prompt_notes=("google actions (args.action): inbox, read, draft, today, free, status",),
             prompt_examples=(
                 ("any unread emails", {"action": "inbox", "count": 5, "unread_only": True}),
                 ("read the first email", {"action": "read", "number": 1}),
                 ("write to mario@x.it subject hello text see you soon",
                  {"action": "draft", "to": "mario@x.it", "subject": "hello", "body": "see you soon"}),
                 ("what's on my calendar tomorrow", {"action": "today", "date": "tomorrow"}),
                 ("am i free at 3:30 pm", {"action": "free", "time": "15:30"}),
             )),
)

for _spec in BUILTIN_SPECS:
    register(_spec, replace=True)
