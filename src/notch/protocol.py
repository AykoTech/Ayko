# Percorso: src/notch/protocol.py
"""Protocollo del canale AykoNotch: notifiche v1 (`POST /reminder`) e v2 (`POST /v2/notifications`).

Il modello e' quello di iOS, come nel progetto di riferimento: il mittente fornisce contenuto e
intenzione (livello di interruzione, dove porta il click), il notch decide come mostrarlo.
La durata resta una richiesta, limitata a 1..60 secondi.
"""

from __future__ import annotations

import base64
import binascii
import json
import math
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

MAX_PAYLOAD_BYTES = 64 * 1024
MAX_AGENT_PAYLOAD_BYTES = 4 * 1024 * 1024
DEFAULT_DURATION = 4.0
DURATION_RANGE = (1.0, 60.0)
MAX_ACTIONS = 3

LEVELS = ("passive", "active", "time-sensitive")
ICON_KINDS = ("sf_symbol", "win_icon", "png_base64", "app_bundle", "exe")
SOUNDS = ("none", "default")

_PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


class PayloadError(ValueError):
    """Errore di validazione con il codice previsto dal protocollo HTTP."""

    def __init__(self, code: str, field: Optional[str] = None):
        super().__init__(code)
        self.code = code
        self.field = field

    def body(self) -> Dict[str, Any]:
        out: Dict[str, Any] = {"error": self.code}
        if self.field:
            out["field"] = self.field
        return out


@dataclass(frozen=True)
class Icon:
    kind: str
    value: str

    def to_dict(self) -> Dict[str, str]:
        return {"kind": self.kind, "value": self.value}


@dataclass(frozen=True)
class OpenTarget:
    url: Optional[str] = None
    app: Optional[str] = None

    def to_dict(self) -> Dict[str, str]:
        return {"url": self.url} if self.url else {"app": self.app or ""}


@dataclass(frozen=True)
class Action:
    title: str
    url: Optional[str] = None
    copy: Optional[str] = None

    def to_dict(self) -> Dict[str, str]:
        out = {"title": self.title}
        if self.url:
            out["url"] = self.url
        else:
            out["copy"] = self.copy or ""
        return out


@dataclass
class ChannelNotification:
    id: str
    title: str
    level: str = "active"
    source: Optional[str] = None
    thread: Optional[str] = None
    icon: Optional[Icon] = None
    subtitle: Optional[str] = None
    body: Optional[str] = None
    duration: float = DEFAULT_DURATION
    banner: str = "temporary"          # temporary | until_seen
    sound: str = "none"
    open: Optional[OpenTarget] = None
    actions: List[Action] = field(default_factory=list)
    delivered_at: float = field(default_factory=time.time)
    read: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "title": self.title,
            "level": self.level,
            "source": self.source,
            "thread": self.thread,
            "icon": self.icon.to_dict() if self.icon else None,
            "subtitle": self.subtitle,
            "body": self.body,
            "duration": self.duration,
            "banner": self.banner,
            "sound": self.sound,
            "open": self.open.to_dict() if self.open else None,
            "actions": [a.to_dict() for a in self.actions],
            "delivered_at": self.delivered_at,
            "read": self.read,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "ChannelNotification":
        icon = data.get("icon")
        target = data.get("open")
        return cls(
            id=str(data.get("id") or uuid.uuid4()),
            title=str(data.get("title") or ""),
            level=str(data.get("level") or "active"),
            source=data.get("source"),
            thread=data.get("thread"),
            icon=Icon(**icon) if isinstance(icon, dict) and icon.get("kind") else None,
            subtitle=data.get("subtitle"),
            body=data.get("body"),
            duration=float(data.get("duration") or DEFAULT_DURATION),
            banner=str(data.get("banner") or "temporary"),
            sound=str(data.get("sound") or "none"),
            open=OpenTarget(**target) if isinstance(target, dict) else None,
            actions=[Action(**a) for a in data.get("actions") or [] if isinstance(a, dict)],
            delivered_at=float(data.get("delivered_at") or time.time()),
            read=bool(data.get("read")),
        )


# --------------------------------------------------------------------------- helpers


def _string(value: Any) -> Optional[str]:
    if isinstance(value, str):
        value = value.strip()
        return value or None
    return None


def _require_title(payload: Dict[str, Any]) -> str:
    title = _string(payload.get("title"))
    if title is None:
        raise PayloadError("missing_title", "title")
    return title[:300]


def _duration(value: Any) -> float:
    if value is None:
        return DEFAULT_DURATION
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(float(value)):
        return DEFAULT_DURATION
    return min(DURATION_RANGE[1], max(DURATION_RANGE[0], float(value)))


def _decode_icon(raw: Any) -> Optional[Icon]:
    if raw is None:
        return None
    if not isinstance(raw, dict):
        raise PayloadError("unknown_icon_kind", "icon")
    kind = raw.get("kind")
    value = raw.get("value")
    if kind not in ICON_KINDS:
        raise PayloadError("unknown_icon_kind", "icon.kind")
    if not isinstance(value, str) or not value:
        raise PayloadError("invalid_icon_data", "icon.value")
    if kind == "png_base64":
        try:
            data = base64.b64decode(value, validate=True)
        except (binascii.Error, ValueError):
            raise PayloadError("invalid_icon_data", "icon.value")
        if not data.startswith(_PNG_SIGNATURE):
            raise PayloadError("invalid_icon_data", "icon.value")
    if kind in ("app_bundle", "exe") and len(value) > 4096:
        raise PayloadError("invalid_icon_data", "icon.value")
    return Icon(kind=kind, value=value)


def _decode_level(raw: Any) -> str:
    if raw is None:
        return "active"
    if raw not in LEVELS:
        raise PayloadError("unknown_level", "level")
    return raw


def _decode_sound(raw: Any) -> str:
    if raw is None:
        return "none"
    if raw not in SOUNDS:
        raise PayloadError("unknown_sound", "sound")
    return raw


def _decode_open(raw: Any) -> Optional[OpenTarget]:
    if raw is None:
        return None
    if not isinstance(raw, dict):
        raise PayloadError("invalid_open", "open")
    url, app = _string(raw.get("url")), _string(raw.get("app"))
    if bool(url) == bool(app):
        raise PayloadError("invalid_open", "open")
    if url and len(url) > 2048:
        raise PayloadError("invalid_open", "open.url")
    return OpenTarget(url=url, app=app)


def _decode_actions(raw: Any) -> List[Action]:
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise PayloadError("invalid_action", "actions")
    if len(raw) > MAX_ACTIONS:
        raise PayloadError("too_many_actions", "actions")
    out: List[Action] = []
    for item in raw:
        if not isinstance(item, dict):
            raise PayloadError("invalid_action", "actions")
        title = _string(item.get("title"))
        url, copy = _string(item.get("url")), _string(item.get("copy"))
        if not title or bool(url) == bool(copy):
            raise PayloadError("invalid_action", "actions")
        out.append(Action(title=title[:40], url=url, copy=copy))
    return out


def _object(data: bytes) -> Dict[str, Any]:
    try:
        payload = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise PayloadError("malformed")
    if not isinstance(payload, dict):
        raise PayloadError("malformed")
    return payload


def decode_v2(data: bytes, now: Optional[float] = None) -> ChannelNotification:
    """Decodifica una notifica v2. Campi sconosciuti ignorati, valori noti errati rifiutati."""
    payload = _object(data)
    return ChannelNotification(
        id=_string(payload.get("id")) or str(uuid.uuid4()),
        title=_require_title(payload),
        level=_decode_level(payload.get("level")),
        source=_string(payload.get("source")),
        thread=_string(payload.get("thread")),
        icon=_decode_icon(payload.get("icon")),
        subtitle=_string(payload.get("subtitle")),
        body=_string(payload.get("body")),
        duration=_duration(payload.get("duration")),
        banner="temporary",
        sound=_decode_sound(payload.get("sound")),
        open=_decode_open(payload.get("open")),
        actions=_decode_actions(payload.get("actions")),
        delivered_at=now or time.time(),
    )


def decode_v1(data: bytes, now: Optional[float] = None) -> ChannelNotification:
    """Decodifica una notifica v1 (`POST /reminder`). `sticky` diventa `until_seen`."""
    payload = _object(data)
    action = payload.get("action")
    actions: List[Action] = []
    if action is not None:
        if not isinstance(action, dict):
            raise PayloadError("invalid_action", "action")
        title, url = _string(action.get("title")), _string(action.get("url"))
        if not title or not url:
            raise PayloadError("invalid_action", "action")
        actions = [Action(title=title[:40], url=url)]
    return ChannelNotification(
        id=_string(payload.get("id")) or str(uuid.uuid4()),
        title=_require_title(payload),
        level="active",
        icon=_decode_icon(payload.get("icon")),
        subtitle=_string(payload.get("subtitle")),
        body=_string(payload.get("body")),
        duration=_duration(payload.get("duration")),
        banner="until_seen" if payload.get("sticky") is True else "temporary",
        sound=_decode_sound(payload.get("sound")),
        actions=actions,
        delivered_at=now or time.time(),
    )


def parse_agent_payload(data: bytes) -> Dict[str, Any]:
    """Body degli eventi agente: deve essere un oggetto JSON."""
    if len(data) > MAX_AGENT_PAYLOAD_BYTES:
        raise PayloadError("too_large")
    payload = _object(data)
    return payload
