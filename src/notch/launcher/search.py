# Percorso: src/notch/launcher/search.py
"""Ranking delle applicazioni, portato dall'originale.

Cinque bande, ognuna con il proprio centinaio: nome esatto, prefisso, parola interna, tratto
interno, poi le lettere in ordine. Nessun peso di lunghezza puo' far salire una banda debole
sopra una forte. A parita' di punteggio l'ordine e' alfabetico, cosi' la lista resta leggibile.
"""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass, field
from typing import Dict, List, Optional

LIMIT = 60

# Traslitterazione minima per i nomi non latini piu' comuni su Windows.
_TRANSLIT = {
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "e", "ж": "zh",
    "з": "z", "и": "i", "й": "i", "к": "k", "л": "l", "м": "m", "н": "n", "о": "o",
    "п": "p", "р": "r", "с": "s", "т": "t", "у": "u", "ф": "f", "х": "kh", "ц": "ts",
    "ч": "ch", "ш": "sh", "щ": "shch", "ъ": "", "ы": "y", "ь": "", "э": "e", "ю": "yu",
    "я": "ya", "α": "a", "β": "b", "γ": "g", "δ": "d", "ε": "e", "ζ": "z", "η": "i",
    "θ": "th", "ι": "i", "κ": "k", "λ": "l", "μ": "m", "ν": "n", "ξ": "x", "ο": "o",
    "π": "p", "ρ": "r", "σ": "s", "ς": "s", "τ": "t", "υ": "y", "φ": "f", "χ": "ch",
    "ψ": "ps", "ω": "o",
}


@dataclass
class AppEntry:
    id: str
    name: str
    target: str
    kind: str = "lnk"                 # lnk | uwp | exe
    source: str = "start_menu"        # start_menu | uwp | path | recent
    keywords: str = ""
    icon_source: Optional[str] = None
    icon: Optional[str] = None        # data URL, riempito dal controller
    args: str = ""

    def to_dict(self) -> Dict:
        return {"id": self.id, "name": self.name, "target": self.target, "kind": self.kind,
                "source": self.source, "icon": self.icon, "keywords": self.keywords}


def fold(text: str) -> str:
    """Minuscolo, senza accenti e larghezze: `cafe` trova Café e `Ａ` trova A."""
    normalized = unicodedata.normalize("NFKC", text or "")
    stripped = "".join(c for c in unicodedata.normalize("NFKD", normalized)
                       if not unicodedata.combining(c))
    return stripped.casefold().strip()


def transliterate(text: str) -> str:
    folded = fold(text)
    return "".join(_TRANSLIT.get(ch, ch) for ch in folded)


def _quality(offset: int, length: int) -> int:
    return max(0, 99 - offset - min(length, 99))


def _is_word_start(text: str, index: int) -> bool:
    if index <= 0:
        return True
    return not text[index - 1].isalnum()


def _subsequence(query: str, name: str) -> Optional[int]:
    pending = list(query)
    matched = 0
    score = 0
    run = 0
    previous: Optional[str] = None
    last_hit = -2
    for position, character in enumerate(name):
        if matched >= len(pending):
            break
        if character == pending[matched]:
            run = run + 1 if position == last_hit + 1 else 0
            score += 1 + run * 3
            if previous is None or not previous.isalnum():
                score += 4
            last_hit = position
            matched += 1
        previous = character
    return score if matched == len(pending) else None


def score(query: str, name: str) -> Optional[int]:
    if name == query:
        return 1000
    if name.startswith(query):
        return 900 + _quality(0, len(name))
    index = name.find(query)
    if index >= 0:
        band = 800 if _is_word_start(name, index) else 700
        return band + _quality(index, len(name))
    sub = _subsequence(query, name)
    return 600 + min(sub, 99) if sub is not None else None


def ranked(apps: List[AppEntry], query: str, limit: int = LIMIT) -> List[AppEntry]:
    """Migliori risultati, dal piu' forte. Query vuota -> nessun risultato (i recenti sono del chiamante)."""
    needle = transliterate(query)
    if not needle:
        return []
    scored = []
    for app in apps:
        haystack = transliterate(app.name)
        value = score(needle, haystack)
        if value is None and app.keywords:
            value = score(needle, transliterate(app.keywords))
            if value is not None:
                value -= 40
        if value is not None:
            scored.append((app, value))
    scored.sort(key=lambda pair: (-pair[1], fold(pair[0].name)))
    return [app for app, _ in scored[:limit]]
