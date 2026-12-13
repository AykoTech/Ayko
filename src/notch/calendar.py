# Percorso: src/notch/calendar.py
"""Calendario: ICS locali/URL + promemoria in SQLite. Vista mensile pronta per la UI."""

from __future__ import annotations

import calendar as _calendar
import logging
import sqlite3
import threading
import time
import uuid
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional, Tuple

logger = logging.getLogger("Notch.Calendar")


@dataclass
class CalendarEvent:
    id: str
    title: str
    start: str
    end: Optional[str]
    all_day: bool
    location: str
    source: str

    def to_dict(self) -> Dict:
        return {"id": self.id, "title": self.title, "start": self.start, "end": self.end,
                "allDay": self.all_day, "location": self.location, "source": self.source}


class IcsService:
    def __init__(self, sources: Optional[List[str]] = None, cache_seconds: int = 300):
        self.sources = list(sources or [])
        self.cache_seconds = cache_seconds
        self._cache: List[CalendarEvent] = []
        self._cached_at = 0.0

    def events(self, start: date, end: date, force: bool = False) -> List[CalendarEvent]:
        if not force and self._cache and time.time() - self._cached_at < self.cache_seconds:
            return [e for e in self._cache if _in_range(e, start, end)]
        collected: List[CalendarEvent] = []
        for source in self.sources:
            try:
                collected.extend(self._load(source, start, end))
            except Exception as exc:  # una fonte rotta non deve fermare le altre
                logger.warning("Calendario %s non leggibile: %s", source, exc)
        self._cache = collected
        self._cached_at = time.time()
        return [e for e in collected if _in_range(e, start, end)]

    def _load(self, source: str, start: date, end: date) -> List[CalendarEvent]:
        from icalendar import Calendar  # dipendenza gia' in requirements
        data: bytes
        if source.lower().startswith(("http://", "https://")):
            import requests
            response = requests.get(source, timeout=8)
            response.raise_for_status()
            data = response.content
        else:
            data = Path(source).expanduser().read_bytes()
        cal = Calendar.from_ical(data)
        name = source.rstrip("/").rsplit("/", 1)[-1] or "Calendario"

        components = None
        try:
            import recurring_ical_events
            components = recurring_ical_events.of(cal).between(
                datetime.combine(start, datetime.min.time()),
                datetime.combine(end + timedelta(days=1), datetime.min.time()))
        except Exception:
            components = list(cal.walk("VEVENT"))

        out: List[CalendarEvent] = []
        for component in components:
            try:
                dtstart = component.get("dtstart").dt
            except (AttributeError, KeyError):
                continue
            all_day = isinstance(dtstart, date) and not isinstance(dtstart, datetime)
            start_iso = dtstart.isoformat() if all_day else dtstart.isoformat()
            end_prop = component.get("dtend")
            end_iso = end_prop.dt.isoformat() if end_prop is not None and hasattr(end_prop, "dt") else None
            title = str(component.get("summary", "Senza titolo"))
            uid = str(component.get("uid") or uuid.uuid4().hex[:10])
            out.append(CalendarEvent(
                id=f"{name}:{uid}:{start_iso}", title=title, start=start_iso, end=end_iso,
                all_day=all_day, location=str(component.get("location", "") or ""), source=name))
        return out


class ReminderStore:
    """Promemoria locali; SQLite in config/notch.db."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self._lock = threading.RLock()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.execute("""CREATE TABLE IF NOT EXISTS reminders (
                id TEXT PRIMARY KEY, title TEXT NOT NULL, due TEXT, done INTEGER DEFAULT 0,
                notified INTEGER DEFAULT 0, created REAL)""")

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.path), timeout=5, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        return conn

    def add(self, title: str, due: Optional[str] = None) -> Dict:
        title = (title or "").strip()[:200]
        if not title:
            raise ValueError("Titolo vuoto")
        item_id = uuid.uuid4().hex[:12]
        with self._lock, self._connect() as conn:
            conn.execute("INSERT INTO reminders(id,title,due,done,notified,created) VALUES(?,?,?,0,0,?)",
                         (item_id, title, due, time.time()))
        return {"id": item_id, "title": title, "due": due, "done": False}

    def list(self) -> List[Dict]:
        with self._lock, self._connect() as conn:
            rows = conn.execute("SELECT * FROM reminders ORDER BY done, due IS NULL, due, created").fetchall()
        return [{"id": r["id"], "title": r["title"], "due": r["due"], "done": bool(r["done"])} for r in rows]

    def toggle(self, item_id: str) -> bool:
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT done FROM reminders WHERE id=?", (item_id,)).fetchone()
            if row is None:
                return False
            conn.execute("UPDATE reminders SET done=? WHERE id=?", (0 if row["done"] else 1, item_id))
        return True

    def delete(self, item_id: str) -> bool:
        with self._lock, self._connect() as conn:
            cursor = conn.execute("DELETE FROM reminders WHERE id=?", (item_id,))
        return cursor.rowcount > 0

    def due_now(self, window_seconds: int = 60) -> List[Dict]:
        """Promemoria scaduti da notificare (una volta sola)."""
        now = datetime.now()
        out = []
        with self._lock, self._connect() as conn:
            rows = conn.execute("SELECT * FROM reminders WHERE done=0 AND notified=0 AND due IS NOT NULL").fetchall()
            for row in rows:
                try:
                    due = datetime.fromisoformat(str(row["due"]))
                except ValueError:
                    continue
                if due <= now and (now - due).total_seconds() <= max(window_seconds, 3600):
                    out.append({"id": row["id"], "title": row["title"], "due": row["due"]})
                    conn.execute("UPDATE reminders SET notified=1 WHERE id=?", (row["id"],))
        return out


def _in_range(event: CalendarEvent, start: date, end: date) -> bool:
    try:
        day = date.fromisoformat(event.start[:10])
    except ValueError:
        return False
    return start <= day <= end


class CalendarService:
    def __init__(self, ics_sources: Optional[List[str]], reminders: ReminderStore):
        self.ics = IcsService(ics_sources)
        self.reminders = reminders

    def month(self, year: int, month: int) -> Dict:
        first = date(year, month, 1)
        last = date(year, month, _calendar.monthrange(year, month)[1])
        # griglia lunedi-domenica, completa di giorni dei mesi adiacenti
        offset = first.weekday()
        grid_start = first - timedelta(days=offset)
        grid_end = grid_start + timedelta(days=41)
        events = self.ics.events(grid_start, grid_end)
        by_day: Dict[str, List[Dict]] = {}
        for event in events:
            by_day.setdefault(event.start[:10], []).append(event.to_dict())
        for item in self.reminders.list():
            if item.get("due"):
                by_day.setdefault(item["due"][:10], []).append(
                    {"id": "r:" + item["id"], "title": item["title"], "start": item["due"],
                     "allDay": True, "kind": "reminder", "done": item["done"], "source": "Promemoria"})
        weeks = []
        for week in range(6):
            days = []
            for weekday in range(7):
                day = grid_start + timedelta(days=week * 7 + weekday)
                key = day.isoformat()
                days.append({"date": key, "day": day.day, "inMonth": day.month == month,
                             "today": day == date.today(), "events": by_day.get(key, [])})
            weeks.append(days)
        return {"year": year, "month": month, "title": f"{_calendar.month_name[month]} {year}",
                "weeks": weeks, "reminders": self.reminders.list()}
