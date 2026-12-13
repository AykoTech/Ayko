# Percorso: src/notch/notifications.py
"""Inbox (max 50, persistente) e coda banner (max 5 in attesa, uno alla volta).

Logica pura e thread-safe: la UI legge snapshot, il server scrive dal proprio thread.
"""

from __future__ import annotations

import json
import logging
import os
import tempfile
import threading
import time
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Deque, Dict, List, Optional

from .protocol import ChannelNotification

logger = logging.getLogger("Notch.Notifications")

MAX_INBOX = 50
MAX_WAITING_BANNERS = 5


class NotificationInbox:
    """Le notifiche restano finche' non vengono lette, ritirate o cancellate."""

    def __init__(self, max_items: int = MAX_INBOX, path: Optional[Path] = None, persist: bool = True):
        self._lock = threading.RLock()
        self._items: Deque[ChannelNotification] = deque(maxlen=max_items)
        self._path = Path(path) if path else None
        self._persist = bool(persist and self._path)
        if self._persist:
            self._load()

    # ---- API ----

    def put(self, notification: ChannelNotification) -> bool:
        """Inserisce o sostituisce in place per id. True se e' una sostituzione."""
        with self._lock:
            for index, existing in enumerate(self._items):
                if existing.id == notification.id:
                    notification.read = existing.read
                    self._items[index] = notification
                    self._save_locked()
                    return True
            self._items.appendleft(notification)
            self._save_locked()
            return False

    def withdraw(self, notification_id: str) -> bool:
        with self._lock:
            before = len(self._items)
            self._items = deque((n for n in self._items if n.id != notification_id), maxlen=self._items.maxlen)
            changed = len(self._items) != before
            if changed:
                self._save_locked()
            return changed

    def get(self, notification_id: str) -> Optional[ChannelNotification]:
        with self._lock:
            return next((n for n in self._items if n.id == notification_id), None)

    def mark_read(self, notification_id: str) -> None:
        with self._lock:
            item = self.get(notification_id)
            if item is not None and not item.read:
                item.read = True
                self._save_locked()

    def mark_all_read(self) -> None:
        with self._lock:
            for item in self._items:
                item.read = True
            self._save_locked()

    def clear(self) -> None:
        with self._lock:
            self._items.clear()
            self._save_locked()

    def items(self) -> List[ChannelNotification]:
        with self._lock:
            return list(self._items)

    def unread_count(self) -> int:
        with self._lock:
            return sum(1 for n in self._items if not n.read)

    def __len__(self) -> int:
        with self._lock:
            return len(self._items)

    # ---- persistenza ----

    def _load(self) -> None:
        try:
            if not self._path or not self._path.exists():
                return
            raw = json.loads(self._path.read_text(encoding="utf-8"))
            for item in raw if isinstance(raw, list) else []:
                if isinstance(item, dict):
                    self._items.append(ChannelNotification.from_dict(item))
        except (OSError, ValueError) as exc:
            logger.warning("Inbox non leggibile: %s", exc)

    def _save_locked(self) -> None:
        if not self._persist or not self._path:
            return
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            data = json.dumps([n.to_dict() for n in self._items], ensure_ascii=False, indent=2)
            fd, tmp = tempfile.mkstemp(prefix=".inbox-", dir=str(self._path.parent))
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(data)
            os.replace(tmp, self._path)
        except OSError as exc:
            logger.warning("Inbox non salvata: %s", exc)


@dataclass
class Banner:
    notification: ChannelNotification
    expires_at: float
    sticky: bool = False
    seen: bool = False

    @property
    def id(self) -> str:
        return self.notification.id

    def to_dict(self) -> Dict:
        return {"notification": self.notification.to_dict(),
                "sticky": self.sticky, "remaining": max(0.0, self.expires_at - time.monotonic())}


class BannerQueue:
    """Un banner alla volta; i time-sensitive passano davanti agli active.

    - passive: mai un banner, solo Inbox.
    - until_seen (agenti in attesa): resta finche' non viene visto o ritirato.
    - max 5 in attesa: i piu' vecchi active vengono scartati.
    """

    def __init__(self, clock: Callable[[], float] = time.monotonic, max_waiting: int = MAX_WAITING_BANNERS):
        self._lock = threading.RLock()
        self._clock = clock
        self._max_waiting = max_waiting
        self._current: Optional[Banner] = None
        self._waiting: List[ChannelNotification] = []

    # ---- input ----

    def enqueue(self, notification: ChannelNotification) -> bool:
        if notification.level == "passive":
            return False
        now = self._clock()
        with self._lock:
            if self._current and self._current.id == notification.id:
                self._current = self._make(notification, now)
                return True
            self._waiting = [n for n in self._waiting if n.id != notification.id]
            if notification.level == "time-sensitive":
                # entra subito: un active in corso torna davanti agli altri active
                if self._current and self._current.notification.level != "time-sensitive":
                    self._push_waiting(self._current.notification)
                    self._current = None
                if self._current is None:
                    self._current = self._make(notification, now)
                    return True
                self._waiting.insert(0, notification)
                return True
            if self._current is None:
                self._current = self._make(notification, now)
                return True
            self._push_waiting(notification)
            return False

    def withdraw(self, notification_id: str) -> None:
        with self._lock:
            if self._current and self._current.id == notification_id:
                self._current = None
                self._promote()
            self._waiting = [n for n in self._waiting if n.id != notification_id]

    def tick(self) -> Optional[Banner]:
        """Scade il banner corrente e promuove il prossimo. Ritorna il corrente (o None)."""
        with self._lock:
            now = self._clock()
            if self._current and not self._current.sticky and now >= self._current.expires_at:
                self._current = None
                self._promote()
            return self._current

    def dismiss(self, notification_id: Optional[str] = None) -> None:
        with self._lock:
            if notification_id is None or (self._current and self._current.id == notification_id):
                self._current = None
                self._promote()

    def mark_seen(self, notification_id: Optional[str] = None) -> None:
        with self._lock:
            if self._current and (notification_id is None or self._current.id == notification_id):
                self._current.seen = True
                if self._current.sticky:
                    self._current.sticky = False
                    self._current.expires_at = self._clock() + 0.8

    def current(self) -> Optional[Banner]:
        with self._lock:
            return self._current

    def waiting(self) -> List[ChannelNotification]:
        with self._lock:
            return list(self._waiting)

    # ---- interno ----

    def _make(self, notification: ChannelNotification, now: float) -> Banner:
        return Banner(notification=notification, expires_at=now + notification.duration,
                      sticky=notification.banner == "until_seen")

    def _push_waiting(self, notification: ChannelNotification) -> None:
        self._waiting.append(notification)
        while len(self._waiting) > self._max_waiting:
            # scarta il primo active piu' vecchio, mai un time-sensitive
            for index, item in enumerate(self._waiting):
                if item.level != "time-sensitive":
                    self._waiting.pop(index)
                    break
            else:
                self._waiting.pop(0)

    def _promote(self) -> None:
        if self._current is None and self._waiting:
            nxt = self._waiting.pop(0)
            self._current = self._make(nxt, self._clock())
