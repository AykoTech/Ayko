#!/usr/bin/env python3
"""GoogleTool - Gmail (IMAP) + Google Calendar (feed iCal privato).
GNU General Public License v3.0

Nessuna API Google Cloud: solo IMAP su SSL e HTTPS standard.
Credenziali solo nel portachiavi del sistema operativo (keyring).

Uso isolato:
    python src/core/google_tool.py selftest   # test offline
    python src/core/google_tool.py setup      # salva credenziali nel portachiavi
    python src/core/google_tool.py inbox | leggi UID | bozza --a X | oggi | libero 15:30
"""

from __future__ import annotations

import argparse
import email
import functools
import getpass
import imaplib
import importlib
import io
import logging
import re
import ssl
import sys
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from datetime import time as dtime
from email import policy
from email.message import EmailMessage
from email.utils import formatdate, parseaddr, parsedate_to_datetime
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, List, Optional, Tuple
from zoneinfo import ZoneInfo

import requests

# Integrazione con l'architettura a tool di Ayko; fallback per l'uso standalone.
try:
    from .tool_base import Tool
except ImportError:
    try:
        from tool_base import Tool
    except ImportError:
        class Tool:  # type: ignore[no-redef]
            def __init__(self, name: str):
                self.name = name

            def validate_args(self, args: dict) -> Tuple[bool, str]:
                return (True, "")

logger = logging.getLogger("GoogleTool")

IMAP_HOST, IMAP_PORT = "imap.gmail.com", 993
NET_TIMEOUT = 15                   # secondi (IMAP e HTTP)
CACHE_TTL = 300                    # secondi di cache del feed iCal
MAX_ALLEGATO_BYTES = 10 * 1024 * 1024
MAX_PDF_PAGINE = 30
SERVICE = "ayko-google"            # nome del servizio nel portachiavi

MSG_GMAIL = ("Gmail non configurato. Esegui: python src/core/google_tool.py setup. "
             "Serve una App Password (myaccount.google.com/apppasswords, verifica in 2 passaggi attiva).")
MSG_ICAL = ("Calendario non configurato. Esegui: python src/core/google_tool.py setup e incolla "
            "l'indirizzo segreto iCal (Google Calendar > Impostazioni > calendario > "
            "Integra calendario > Indirizzo segreto in formato iCal).")
MSG_AUTH = ("Errore: autenticazione Gmail fallita. Controlla indirizzo e App Password "
            "(IMAP abilitato, verifica in 2 passaggi attiva).")

AZIONI = ("inbox", "read", "draft", "today", "free", "status")
_RICHIESTI = {"draft": ("to", "subject", "body"), "free": ("time",)}


# --------------------------------------------------------------------------- #
# Tipi di supporto
# --------------------------------------------------------------------------- #
class GoogleToolError(Exception):
    """Errore gestito: il messaggio è già pronto per l'utente."""


class Esito(str):
    """Stringa con attributo .ok (True se l'operazione è riuscita)."""

    ok: bool

    def __new__(cls, testo: str, ok: bool = True) -> "Esito":
        o = super().__new__(cls, testo)
        o.ok = ok
        return o


@dataclass(frozen=True)
class Evento:
    titolo: str
    inizio: Any        # datetime locale (a orario) | date (tutto il giorno)
    fine: Any          # datetime locale | date (esclusiva)
    tutto_giorno: bool


def _safe(fn):
    """Cattura ogni errore: i metodi pubblici restituiscono sempre un Esito, mai eccezioni."""

    @functools.wraps(fn)
    def wrapper(self, *a, **k) -> Esito:
        try:
            return Esito(fn(self, *a, **k))
        except GoogleToolError as e:
            return Esito(str(e), False)
        except imaplib.IMAP4.error:
            return Esito("Errore: risposta IMAP di Gmail non valida.", False)
        except requests.RequestException:
            # il messaggio di requests contiene l'URL segreto: non esporlo
            return Esito("Errore: Google Calendar non raggiungibile (rete o timeout).", False)
        except OSError:
            return Esito("Errore: rete non disponibile o timeout.", False)
        except Exception as e:
            logger.warning("%s: %s", fn.__name__, type(e).__name__)   # mai dettagli: possono contenere segreti
            return Esito(f"Errore imprevisto in {fn.__name__}.", False)

    return wrapper


def _importa(modulo: str, pip: str):
    try:
        return importlib.import_module(modulo)
    except ImportError:
        raise GoogleToolError(f"Errore: manca la libreria '{pip}' (pip install {pip}).") from None


def _clamp(v: Any, lo: int, hi: int, default: int) -> int:
    try:
        return max(lo, min(hi, int(v)))
    except (TypeError, ValueError):
        return default


def _ok(res: tuple) -> None:
    if res[0] != "OK":
        raise GoogleToolError("Errore: Gmail ha rifiutato l'operazione.")


# --------------------------------------------------------------------------- #
# Utilità testo
# --------------------------------------------------------------------------- #
class _Html2Text(HTMLParser):
    _BLOCK = {"p", "br", "div", "tr", "li", "table", "h1", "h2", "h3", "h4", "h5", "h6"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out: List[str] = []
        self._skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self._skip += 1
        elif tag in self._BLOCK:
            self.out.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self._skip = max(0, self._skip - 1)
        elif tag in self._BLOCK:
            self.out.append("\n")

    def handle_data(self, data):
        if not self._skip:
            self.out.append(data)


def _html_to_text(html: str) -> str:
    p = _Html2Text()
    p.feed(html)
    return "".join(p.out)


def _tronca(testo: str, limite: int) -> str:
    """Normalizza gli spazi; se troppo lungo tiene 70% inizio + 30% fine, tagliando a parola."""
    t = re.sub(r"[ \t]+", " ", testo)
    t = re.sub(r"\s*\n\s*", "\n", t).strip()
    if len(t) <= limite:
        return t
    testa = int(limite * 0.7)
    coda = limite - testa
    a = t[:testa].rsplit(" ", 1)[0]
    b = t[-coda:].split(" ", 1)[-1]
    return f"{a} […{len(t) - len(a) - len(b)} caratteri omessi…] {b}"


def _decodifica(dati: bytes, charset: Optional[str]) -> str:
    try:
        return dati.decode(charset or "utf-8", "replace")
    except LookupError:
        return dati.decode("utf-8", "replace")


def _pdf_testo(dati: bytes, limite: int) -> str:
    """Estrae testo da un PDF interamente in memoria (nessun file su disco)."""
    try:
        pypdf = _importa("pypdf", "pypdf")
        r = pypdf.PdfReader(io.BytesIO(dati))
        if r.is_encrypted and not r.decrypt(""):
            return "[PDF protetto da password]"
        out, tot = [], 0
        for i, pag in enumerate(r.pages):
            if i >= MAX_PDF_PAGINE or tot >= limite * 2:
                break
            t = pag.extract_text() or ""
            out.append(t)
            tot += len(t)
        return "\n".join(out).strip() or "[PDF senza testo estraibile: probabile scansione]"
    except GoogleToolError as e:
        return f"[{e}]"
    except Exception:
        return "[PDF non leggibile]"


def _normalizza_indirizzo(s: str) -> str:
    """Corregge la dettatura vocale ('mario chiocciola gmail punto com')."""
    s = s.strip().lower()
    if "@" not in s:
        s = re.sub(r"\s*(chiocciola|at)\s*", "@", s)
        s = re.sub(r"\s*punto\s*", ".", s)
    return re.sub(r"\s+", "", s) if "@" in s else s


# --------------------------------------------------------------------------- #
# Credenziali (portachiavi del sistema operativo)
# --------------------------------------------------------------------------- #
class CredenzialiStore:
    """Wrapper su keyring. Nessun fallback su file in chiaro."""

    @staticmethod
    def _kr():
        return _importa("keyring", "keyring")

    def get(self, chiave: str) -> Optional[str]:
        kr = self._kr()
        try:
            return kr.get_password(SERVICE, chiave)
        except Exception:
            raise GoogleToolError("Errore: portachiavi di sistema non disponibile.") from None

    def set(self, chiave: str, valore: str) -> None:
        kr = self._kr()
        try:
            kr.set_password(SERVICE, chiave, valore)
        except Exception:
            raise GoogleToolError("Errore: impossibile scrivere nel portachiavi di sistema.") from None

    def delete(self, chiave: str) -> None:
        kr = self._kr()
        try:
            kr.delete_password(SERVICE, chiave)
        except Exception:
            pass


def _fuso(nome: Optional[str]):
    """Fuso orario dell'utente (IANA): esplicito, altrimenti quello di sistema."""
    if nome:
        return ZoneInfo(nome)
    try:
        from tzlocal import get_localzone
        return get_localzone()
    except Exception:
        return datetime.now().astimezone().tzinfo


# --------------------------------------------------------------------------- #
# GoogleTool
# --------------------------------------------------------------------------- #
class GoogleTool(Tool):
    """Gmail (IMAP) + Google Calendar (iCal). Compatibile con l'interfaccia Tool di Ayko.

    Parametri solo per test: `tz` (es. "Europe/Rome") forza il fuso locale,
    `ical_text` usa un feed .ics in memoria invece del download.
    """

    def __init__(self, tz: Optional[str] = None, store: Optional[CredenzialiStore] = None,
                 ical_text: Optional[str] = None):
        super().__init__("google")
        self.tz = _fuso(tz)
        self._store = store or CredenzialiStore()
        self._ical_text = ical_text
        self._cal = None               # oggetto recurring_ical_events in cache
        self._cal_t = 0.0
        self._lock = threading.RLock()
        self._last_uids: List[str] = []

    # ---------------- configurazione ---------------- #
    @_safe
    def configura(self, email_gmail: str, app_password: str, url_ical: Optional[str] = None) -> str:
        """Salva nel portachiavi indirizzo Gmail, App Password e (opzionale) URL segreto iCal."""
        addr = _normalizza_indirizzo(email_gmail)
        pw = re.sub(r"\s+", "", app_password or "")
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", addr) or not pw:
            raise GoogleToolError("Errore: indirizzo Gmail o App Password non validi.")
        url = (url_ical or "").strip()
        if url and not url.lower().startswith("https://"):
            raise GoogleToolError("Errore: l'URL iCal deve iniziare con https://")
        self._store.set("email", addr)
        self._store.set("app_password", pw)
        if url:
            self._store.set("ical_url", url)
            self._cal = None
        return "Credenziali salvate nel portachiavi di sistema."

    @_safe
    def stato(self) -> str:
        """Indica quali servizi sono configurati (senza rivelare segreti)."""
        g = bool(self._store.get("email") and self._store.get("app_password"))
        c = bool(self._store.get("ical_url")) or self._ical_text is not None
        return f"Gmail: {'configurato' if g else 'non configurato'}. Calendario: {'configurato' if c else 'non configurato'}."

    @_safe
    def rimuovi_credenziali(self) -> str:
        """Cancella tutte le credenziali dal portachiavi."""
        for k in ("email", "app_password", "ical_url"):
            self._store.delete(k)
        self._cal = None
        return "Credenziali rimosse."

    def _creds_gmail(self) -> Tuple[str, str]:
        u, p = self._store.get("email"), self._store.get("app_password")
        if not u or not p:
            raise GoogleToolError(MSG_GMAIL)
        return u, p

    # ---------------- Gmail: connessione ---------------- #
    @contextmanager
    def _imap(self):
        """Connessione IMAP breve (aperta e chiusa a ogni chiamata), con verifica del certificato."""
        utente, pw = self._creds_gmail()
        try:
            c = imaplib.IMAP4_SSL(IMAP_HOST, IMAP_PORT, ssl_context=ssl.create_default_context(),
                                  timeout=NET_TIMEOUT)
        except OSError:
            raise GoogleToolError("Errore: Gmail non raggiungibile (rete o timeout).") from None
        try:
            try:
                c.login(utente, pw)
            except imaplib.IMAP4.error:
                raise GoogleToolError(MSG_AUTH) from None
            yield c
        finally:
            try:
                c.logout()
            except Exception:
                pass

    def _fmt_data(self, raw: Any) -> str:
        """Header Date -> 'DD/MM/YYYY HH:MM' nel fuso locale (niente stringhe grezze di fuso)."""
        if not raw:
            return "data n/d"
        try:
            dt = parsedate_to_datetime(str(raw))
        except (TypeError, ValueError, IndexError):
            return "data n/d"
        if dt.tzinfo is None:          # RFC 5322: fuso '-0000' = UTC
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(self.tz).strftime("%d/%m/%Y %H:%M")

    @staticmethod
    def _mittente(msg) -> str:
        nome, addr = parseaddr(str(msg.get("From", "")))
        return nome or addr or "sconosciuto"

    # ---------------- Gmail: elenco ---------------- #
    @_safe
    def ultime_email(self, n: int = 5, solo_non_lette: bool = True) -> str:
        """Elenca le ultime N email (max 20): mittente, data/ora di ricezione, oggetto.

        Con solo_non_lette=True considera solo le non lette. Non segna nulla come letto.
        """
        n = _clamp(n, 1, 20, 5)
        with self._imap() as c:
            _ok(c.select("INBOX", readonly=True))
            res = c.uid("SEARCH", None, "UNSEEN" if solo_non_lette else "ALL")
            _ok(res)
            tutti = res[1][0].split()
            scelti = tutti[-n:][::-1]                  # dalla più recente
            righe, uids = [], []
            for i, u in enumerate(scelti, 1):
                uid = u.decode()
                tipo, d = c.uid("FETCH", uid, "(BODY.PEEK[HEADER.FIELDS (FROM DATE SUBJECT)])")
                hdr = next((p[1] for p in d if isinstance(p, tuple)), b"") if tipo == "OK" else b""
                m = email.message_from_bytes(hdr, policy=policy.default)
                ogg = " ".join(str(m.get("Subject", "(senza oggetto)")).split())[:100]
                righe.append(f"{i}) {self._mittente(m)}, {self._fmt_data(m.get('Date'))}, {ogg} [id {uid}]")
                uids.append(uid)
        self._last_uids = uids
        if not righe:
            return "Nessuna email non letta." if solo_non_lette else "Casella vuota."
        et = "non lette" if solo_non_lette else "totali"
        return f"{len(tutti)} {et}; ultime {len(righe)}:\n" + "\n".join(righe)

    # ---------------- Gmail: lettura ---------------- #
    def _risolvi_uid(self, uid: Any, numero: Any) -> str:
        if uid:
            s = str(uid).strip().lstrip("#")
            if s.isdigit():
                return s
            raise GoogleToolError("Errore: id email non valido.")
        n = _clamp(numero, 0, 10_000, 0)
        if 1 <= n <= len(self._last_uids):
            return self._last_uids[n - 1]
        raise GoogleToolError("Errore: indica un id oppure elenca prima le email.")

    @staticmethod
    def _corpo(msg) -> str:
        part = msg.get_body(preferencelist=("plain", "html"))
        if part is None:
            return ""
        try:
            txt = part.get_content()
        except (LookupError, UnicodeDecodeError):
            txt = _decodifica(part.get_payload(decode=True) or b"", None)
        return _html_to_text(txt) if part.get_content_type() == "text/html" else txt

    def _descrivi_messaggio(self, msg, max_c: int, max_all: int) -> str:
        """Testo pulito + ora di ricezione + contenuto di allegati .pdf/.txt (solo in memoria)."""
        out = [f"Da: {self._mittente(msg)}",
               f"Ricevuta: {self._fmt_data(msg.get('Date'))}",
               f"Oggetto: {' '.join(str(msg.get('Subject', '(senza oggetto)')).split())[:150]}",
               "Testo: " + (_tronca(self._corpo(msg), max_c) or "(nessun testo)")]
        ignorati = []
        for p in msg.walk():
            if p.is_multipart():
                continue
            nome = p.get_filename()
            if not nome:
                continue
            nome = Path(nome).name
            ext = Path(nome).suffix.lower()
            if ext not in (".pdf", ".txt"):
                ignorati.append(nome)
                continue
            dati = p.get_payload(decode=True) or b""
            if len(dati) > MAX_ALLEGATO_BYTES:
                out.append(f"Allegato {nome}: troppo grande ({len(dati) // 1024} KB), non letto.")
                continue
            t = _pdf_testo(dati, max_all) if ext == ".pdf" else _decodifica(dati, p.get_content_charset())
            out.append(f"Allegato {nome}: " + (_tronca(t, max_all) or "(vuoto)"))
        if ignorati:
            out.append("Altri allegati non leggibili: " + ", ".join(ignorati))
        return "\n".join(out)

    @_safe
    def leggi_email(self, uid: Optional[str] = None, numero: Optional[int] = None,
                    max_caratteri: int = 3000, max_allegato: int = 2000) -> str:
        """Legge un'email (per id o per numero dell'ultimo elenco): mittente, ora, testo, allegati .pdf/.txt.

        I testi lunghi sono troncati (inizio+fine) per non saturare il contesto dell'LLM.
        """
        u = self._risolvi_uid(uid, numero)
        mc, ma = _clamp(max_caratteri, 200, 20000, 3000), _clamp(max_allegato, 200, 10000, 2000)
        with self._imap() as c:
            _ok(c.select("INBOX", readonly=True))
            tipo, d = c.uid("FETCH", u, "(BODY.PEEK[])")
            raw = next((p[1] for p in d if isinstance(p, tuple)), None) if tipo == "OK" else None
        if not raw:
            raise GoogleToolError("Errore: email non trovata.")
        return self._descrivi_messaggio(email.message_from_bytes(raw, policy=policy.default), mc, ma)

    # ---------------- Gmail: bozze ---------------- #
    @staticmethod
    def _cartella_bozze(c) -> str:
        """Individua la cartella Bozze tramite flag \\Drafts (indipendente dalla lingua)."""
        tipo, righe = c.list()
        if tipo == "OK":
            for r in righe:
                if not isinstance(r, bytes):
                    continue
                m = re.match(rb'\((?P<f>[^)]*)\)\s+(?:"[^"]*"|NIL)\s+(?P<n>.+)$', r)
                if m and b"\\Drafts" in m["f"]:
                    n = m["n"].decode("utf-8", "replace").strip()
                    return n if n.startswith('"') else f'"{n}"'
        return '"[Gmail]/Drafts"'

    @_safe
    def crea_bozza(self, destinatario: str, oggetto: str, testo: str) -> str:
        """Salva un messaggio nella cartella Bozze di Gmail. NON invia nulla (sicurezza vocale)."""
        addr = parseaddr(_normalizza_indirizzo(destinatario or ""))[1]
        if not re.fullmatch(r"[^@\s<>,;]+@[^@\s<>,;]+\.[^@\s<>,;]+", addr):
            raise GoogleToolError("Errore: indirizzo del destinatario non valido.")
        utente, _ = self._creds_gmail()
        m = EmailMessage()
        m["From"], m["To"] = utente, addr
        m["Subject"] = " ".join((oggetto or "").split())[:200] or "(senza oggetto)"   # niente newline negli header
        m["Date"] = formatdate(localtime=True)
        m.set_content((testo or "")[:20000])
        with self._imap() as c:
            _ok(c.append(self._cartella_bozze(c), "\\Draft", time.time(), m.as_bytes()))
        return f"Bozza salvata per {addr}. Controlla e invia da Gmail."

    # ---------------- Calendar ---------------- #
    def _calendario(self) -> Tuple[Any, bool]:
        """Restituisce (query iCal, dati_obsoleti). Cache TTL; senza rete usa la cache scaduta."""
        ric = _importa("recurring_ical_events", "recurring-ical-events")
        ical = _importa("icalendar", "icalendar")
        with self._lock:
            if self._ical_text is not None:
                if self._cal is None:
                    self._cal = ric.of(ical.Calendar.from_ical(self._ical_text))
                return self._cal, False
            if self._cal is not None and time.monotonic() - self._cal_t < CACHE_TTL:
                return self._cal, False
        url = self._store.get("ical_url")
        if not url:
            raise GoogleToolError(MSG_ICAL)
        try:
            r = requests.get(url, timeout=(5, NET_TIMEOUT), headers={"User-Agent": "Ayko/0.0.1"})
        except requests.RequestException:
            if self._cal is not None:
                return self._cal, True
            raise GoogleToolError("Errore: Google Calendar non raggiungibile (rete o timeout).") from None
        if r.status_code in (401, 403, 404, 410):
            raise GoogleToolError("Errore: URL iCal non valido o revocato. Rigeneralo e rilancia 'setup'.")
        if not r.ok:
            raise GoogleToolError(f"Errore: Google Calendar ha risposto HTTP {r.status_code}.")
        try:
            q = ric.of(ical.Calendar.from_ical(r.content))
        except ValueError:
            raise GoogleToolError("Errore: feed iCal non leggibile.") from None
        with self._lock:
            self._cal, self._cal_t = q, time.monotonic()
        return q, False

    def _loc(self, v: Any) -> datetime:
        """Converte in datetime nel fuso locale (floating = locale, date = mezzanotte)."""
        if not isinstance(v, datetime):
            v = datetime.combine(v, dtime.min)
        if v.tzinfo is None:
            v = v.replace(tzinfo=self.tz)
        return v.astimezone(self.tz)

    def _normalizza(self, e) -> Optional[Evento]:
        """Evento iCal -> Evento (a orario preciso oppure tutto il giorno)."""
        try:
            s = e.decoded("DTSTART")
        except KeyError:
            return None
        titolo = " ".join(str(e.get("SUMMARY", "")).split()) or "Senza titolo"
        if isinstance(s, datetime):
            ini = self._loc(s)
            if "DTEND" in e:
                fin = self._loc(e.decoded("DTEND"))
            elif "DURATION" in e:
                fin = ini + e.decoded("DURATION")
            else:
                fin = ini
            return Evento(titolo, ini, fin, False)
        fin = e.decoded("DTEND") if "DTEND" in e else s + timedelta(days=1)
        return Evento(titolo, s, fin.date() if isinstance(fin, datetime) else fin, True)

    def _eventi(self, ini: datetime, fin: datetime) -> Tuple[List[Evento], bool]:
        q, stale = self._calendario()
        evs = []
        for e in q.between(ini, fin):                  # espande anche gli eventi ricorrenti
            if str(e.get("STATUS", "")).upper() == "CANCELLED":
                continue
            ev = self._normalizza(e)
            if ev:
                evs.append(ev)
        return evs, stale

    def _parse_data(self, data: Optional[str]) -> date:
        oggi = datetime.now(self.tz).date()
        s = (data or "").strip().lower()
        if s in ("", "oggi"):
            return oggi
        if s == "domani":
            return oggi + timedelta(days=1)
        if s == "dopodomani":
            return oggi + timedelta(days=2)
        try:
            return date.fromisoformat(s)
        except ValueError:
            raise GoogleToolError("Errore: data non valida (usa YYYY-MM-DD).") from None

    @staticmethod
    def _parse_ora(ora: str) -> Tuple[int, int]:
        s = (ora or "").strip().lower().replace(".", ":").replace("h", ":")
        m = re.fullmatch(r"(\d{1,2})(?::(\d{2}))?:?", s)
        if not m or int(m[1]) > 23 or int(m[2] or 0) > 59:
            raise GoogleToolError("Errore: ora non valida (usa HH:MM).")
        return int(m[1]), int(m[2] or 0)

    @staticmethod
    def _orario(e: Evento, g: date) -> str:
        s = e.inizio.strftime("%H:%M" if e.inizio.date() == g else "%d/%m %H:%M")
        f = e.fine.strftime("%H:%M" if e.fine.date() == g else "%d/%m %H:%M")
        return f"{s}-{f}"

    @_safe
    def eventi_del_giorno(self, data: Optional[str] = None) -> str:
        """Elenca gli impegni (titolo, inizio, fine) di oggi o di una data YYYY-MM-DD ('oggi'/'domani' accettati)."""
        g = self._parse_data(data)
        ini = datetime.combine(g, dtime.min, tzinfo=self.tz)
        fin = datetime.combine(g + timedelta(days=1), dtime.min, tzinfo=self.tz)
        evs, stale = self._eventi(ini, fin)
        sel = [e for e in evs if e.tutto_giorno and e.inizio <= g < e.fine]
        sel += [e for e in evs if not e.tutto_giorno and e.inizio < fin and (e.fine > ini or e.inizio >= ini)]
        sel.sort(key=lambda e: (not e.tutto_giorno, e.titolo if e.tutto_giorno else e.inizio))
        lab = g.strftime("%d/%m/%Y")
        pre = "(dati non aggiornati) " if stale else ""
        if not sel:
            return f"{pre}Nessun impegno il {lab}."
        righe = [f"{i}) {e.titolo} (tutto il giorno)" if e.tutto_giorno else f"{i}) {self._orario(e, g)} {e.titolo}"
                 for i, e in enumerate(sel, 1)]
        return f"{pre}Impegni del {lab} ({len(sel)}):\n" + "\n".join(righe)

    @_safe
    def verifica_disponibilita(self, ora: str, data: Optional[str] = None) -> str:
        """Verifica se l'ora (es. '15:30') è libera: segnala l'impegno in corso e gli eventi entro ±1 ora."""
        g = self._parse_data(data)
        h, mi = self._parse_ora(ora)
        t = datetime.combine(g, dtime(h, mi), tzinfo=self.tz)
        h1 = timedelta(hours=1)
        evs, stale = self._eventi(t - h1, t + h1)
        a_orario = [e for e in evs if not e.tutto_giorno]
        occ = [e for e in a_orario if e.inizio <= t < e.fine or e.inizio == t]
        vic = [e for e in a_orario if e not in occ and e.fine > t - h1 and e.inizio < t + h1]
        gg = [e for e in evs if e.tutto_giorno and e.inizio <= g < e.fine]
        hm, lab = f"{h:02d}:{mi:02d}", g.strftime("%d/%m/%Y")
        if occ:
            r = f"Occupato alle {hm} del {lab}: " + "; ".join(f"{e.titolo} ({self._orario(e, g)})" for e in occ) + "."
        else:
            r = f"Libero alle {hm} del {lab}."
        if vic:
            r += " Eventi vicini: " + "; ".join(
                f"{e.titolo} {'termina' if e.fine <= t else 'inizia'} alle "
                f"{(e.fine if e.fine <= t else e.inizio):%H:%M}" for e in vic) + "."
        if gg:
            r += " Tutto il giorno: " + ", ".join(e.titolo for e in gg) + "."
        return ("(dati non aggiornati) " if stale else "") + r

    # ---------------- Interfaccia Tool di Ayko ---------------- #
    def validate_args(self, args: dict) -> Tuple[bool, str]:
        a = args.get("action")
        if a not in AZIONI:
            return (False, "action deve essere: " + "|".join(AZIONI))
        mancanti = [k for k in _RICHIESTI.get(a, ()) if not args.get(k)]
        if a == "read" and not (args.get("uid") or args.get("number")):
            mancanti = ["uid|number"]
        return (False, "parametri mancanti: " + ", ".join(mancanti)) if mancanti else (True, "")

    @staticmethod
    def _bool(v: Any, default: bool = True) -> bool:
        if isinstance(v, str):
            return v.strip().lower() not in ("false", "0", "no", "tutte", "")
        return default if v is None else bool(v)

    def execute(self, args: dict, state: dict) -> dict:
        a = args.get("action")
        if a == "inbox":
            r = self.ultime_email(args.get("count", 5), self._bool(args.get("unread_only")))
        elif a == "read":
            r = self.leggi_email(args.get("uid"), args.get("number"))
        elif a == "draft":
            r = self.crea_bozza(args.get("to", ""), args.get("subject", ""), args.get("body", ""))
        elif a == "today":
            r = self.eventi_del_giorno(args.get("date"))
        elif a == "free":
            r = self.verifica_disponibilita(args.get("time", ""), args.get("date"))
        else:
            r = self.stato()
        return {"success": r.ok, "result": str(r), "state_updates": None, "log": f"google:{a}"}


# --------------------------------------------------------------------------- #
# Test isolato + CLI
# --------------------------------------------------------------------------- #
_ICS = "\n".join([
    "BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//ayko//test//IT",
    "BEGIN:VEVENT", "UID:1@t", "DTSTART;TZID=Europe/Rome:20261207T140000",
    "DTEND;TZID=Europe/Rome:20261207T150000", "SUMMARY:Riunione", "END:VEVENT",
    "BEGIN:VEVENT", "UID:2@t", "DTSTART:20261207T150000Z", "DTEND:20261207T153000Z",
    "SUMMARY:Call UTC", "END:VEVENT",
    "BEGIN:VEVENT", "UID:3@t", "DTSTART;VALUE=DATE:20261207", "DTEND;VALUE=DATE:20261208",
    "SUMMARY:Ferie", "END:VEVENT",
    "BEGIN:VEVENT", "UID:4@t", "DTSTART;TZID=Europe/Rome:20261130T090000",
    "DTEND;TZID=Europe/Rome:20261130T093000", "RRULE:FREQ=WEEKLY;COUNT=4",
    "SUMMARY:Standup", "END:VEVENT", "END:VCALENDAR", ""])


def _selftest() -> int:
    """Test offline: nessuna rete, nessun portachiavi."""
    g = GoogleTool(tz="Europe/Rome", ical_text=_ICS)
    prove: List[bool] = []

    def t(nome: str, cond: bool) -> None:
        prove.append(bool(cond))
        print(("OK   " if cond else "FAIL ") + nome)

    r = g.eventi_del_giorno("2026-12-07")
    t("agenda: evento TZID", "14:00-15:00 Riunione" in r)
    t("agenda: evento UTC -> locale", "16:00-16:30 Call UTC" in r)
    t("agenda: tutto il giorno", "Ferie (tutto il giorno)" in r)
    t("agenda: ricorrenza", "09:00-09:30 Standup" in r and "Standup" in g.eventi_del_giorno("2026-12-14"))
    t("agenda: giorno vuoto", g.eventi_del_giorno("2026-12-08").startswith("Nessun impegno"))
    r = g.verifica_disponibilita("14:30", "2026-12-07")
    t("disponibilità: occupato", r.startswith("Occupato") and "Riunione" in r)
    r = g.verifica_disponibilita("15:30", "2026-12-07")
    t("disponibilità: libero con vicini ±1h", r.startswith("Libero") and "Call UTC" in r and "Riunione" in r)
    t("disponibilità: libero senza vicini", "Eventi vicini" not in g.verifica_disponibilita("11:00", "2026-12-07"))
    t("input errato gestito", not g.verifica_disponibilita("99:99").ok and not g.eventi_del_giorno("xx").ok)
    t("data header -> locale", g._fmt_data("Mon, 07 Dec 2026 14:05:00 +0000") == "07/12/2026 15:05")
    lungo = _tronca("parola " * 1000, 200)
    t("troncamento", len(lungo) < 300 and "omessi" in lungo)
    m = EmailMessage()
    m["From"], m["Subject"], m["Date"] = "Mario Rossi <mario@example.com>", "Test", "Mon, 07 Dec 2026 14:05:00 +0000"
    m.set_content("Ciao mondo")
    m.add_attachment(b"contenuto allegato", maintype="text", subtype="plain", filename="n.txt")
    out = g._descrivi_messaggio(email.message_from_bytes(m.as_bytes(), policy=policy.default), 1000, 500)
    t("MIME: testo+allegato+ora", all(x in out for x in ("Ciao mondo", "contenuto allegato", "07/12/2026 15:05")))
    t("indirizzo dettato", _normalizza_indirizzo("mario chiocciola gmail punto com") == "mario@gmail.com")
    t("tool: validate_args", g.validate_args({"action": "draft"})[0] is False)
    t("tool: execute", g.execute({"action": "today", "date": "2026-12-07"}, {})["success"] is True)
    print(f"{sum(prove)}/{len(prove)} test superati")
    return 0 if all(prove) else 1


def _main() -> int:
    logging.basicConfig(level=logging.WARNING)
    ap = argparse.ArgumentParser(description="GoogleTool - test e configurazione")
    sp = ap.add_subparsers(dest="cmd", required=True)
    for nome in ("selftest", "setup", "stato", "reset"):
        sp.add_parser(nome)
    p = sp.add_parser("inbox")
    p.add_argument("-n", type=int, default=5)
    p.add_argument("--tutte", action="store_true")
    sp.add_parser("leggi").add_argument("uid")
    p = sp.add_parser("bozza")
    p.add_argument("--a", required=True)
    p.add_argument("--oggetto", default="")
    p.add_argument("--testo", default="")
    sp.add_parser("oggi").add_argument("data", nargs="?")
    p = sp.add_parser("libero")
    p.add_argument("ora")
    p.add_argument("data", nargs="?")
    a = ap.parse_args()

    if a.cmd == "selftest":
        return _selftest()
    g = GoogleTool()
    if a.cmd == "setup":
        r = g.configura(input("Indirizzo Gmail: "), getpass.getpass("App Password (nascosta): "),
                        getpass.getpass("URL segreto iCal (nascosto, invio per saltare): ") or None)
    elif a.cmd == "stato":
        r = g.stato()
    elif a.cmd == "reset":
        r = g.rimuovi_credenziali()
    elif a.cmd == "inbox":
        r = g.ultime_email(a.n, not a.tutte)
    elif a.cmd == "leggi":
        r = g.leggi_email(a.uid)
    elif a.cmd == "bozza":
        r = g.crea_bozza(a.a, a.oggetto, a.testo)
    elif a.cmd == "oggi":
        r = g.eventi_del_giorno(a.data)
    else:
        r = g.verifica_disponibilita(a.ora, a.data)
    print(r)
    return 0 if r.ok else 1


if __name__ == "__main__":
    sys.exit(_main())
