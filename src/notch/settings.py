# Percorso: src/notch/settings.py
"""Impostazioni della sezione `notch`: schema, merge profondo, validazione e scorciatoie.

Config.set_nested fa un update superficiale: qui il merge e' ricorsivo, cosi' una UI
puo' salvare solo le chiavi che cambia senza perdere il resto della sezione.
"""

from __future__ import annotations

import copy
import secrets
import sys
from typing import Any, Dict, Optional, Tuple

DEFAULTS: Dict[str, Any] = {
    "enabled": True,
    "shape": "notch",                 # notch | pill
    "monitor": "primary",             # primary | indice dello schermo
    "canvas": {"width": 640, "height": 580},
    "glass": {"acrylic": True, "refraction": False, "tint": "auto", "blur": True},
    "hover_peek": True,
    "click_out_close": True,
    "hide_fullscreen": True,
    "language": "it",
    "demo": False,
    "launcher": {
        "enabled": True,
        "hotkey": "alt+shift+space",
        "max_results": 8,
        "include_uwp": True,
        "show_recents": True,
    },
    "channel": {
        "enabled": True,
        "port": 45999,
        "token": "",
        "sounds": True,
    },
    "agents": {
        "enabled": True,
        "stale_minutes": 15,
        "banner_min_turn_seconds": 10,
        "claude_hooks": True,
        "codex_hooks": True,
        "opencode_plugin": True,
        "notify_done": True,
        "notify_waiting": True,
    },
    "media": {
        "enabled": True,
        "lyrics": True,
        "online_lyrics": True,
        "visualizer": True,
        "spectrum_bands": 48,
    },
    "hud": {
        "volume": True,
        "brightness": True,
        "battery": True,
        "ttl_ms": 1600,
    },
    "stats": {"enabled": True, "interval": 2.0, "gpu": True},
    "shelf": {"enabled": True, "max_items": 24},
    "inbox": {"max_items": 50, "banners": 5},
    "calendar": {
        "enabled": True,
        "ics_sources": [],
        "check_seconds": 30,
    },
}

BOOLS = {
    "enabled": "enabled", "hover_peek": "hover_peek", "click_out_close": "click_out_close",
    "hide_fullscreen": "hide_fullscreen", "demo": "demo",
    "launcher.enabled": "launcher.enabled", "launcher.include_uwp": "launcher.include_uwp",
    "launcher.show_recents": "launcher.show_recents",
    "channel.enabled": "channel.enabled", "channel.sounds": "channel.sounds",
    "agents.enabled": "agents.enabled", "agents.claude_hooks": "agents.claude_hooks",
    "agents.codex_hooks": "agents.codex_hooks", "agents.opencode_plugin": "agents.opencode_plugin",
    "agents.notify_done": "agents.notify_done", "agents.notify_waiting": "agents.notify_waiting",
    "media.enabled": "media.enabled", "media.lyrics": "media.lyrics",
    "media.online_lyrics": "media.online_lyrics", "media.visualizer": "media.visualizer",
    "hud.volume": "hud.volume", "hud.brightness": "hud.brightness", "hud.battery": "hud.battery",
    "stats.enabled": "stats.enabled", "stats.gpu": "stats.gpu",
    "shelf.enabled": "shelf.enabled", "calendar.enabled": "calendar.enabled",
    "glass.acrylic": "glass.acrylic", "glass.refraction": "glass.refraction", "glass.blur": "glass.blur",
}


def deep_merge(base: Dict[str, Any], patch: Dict[str, Any]) -> Dict[str, Any]:
    """Merge ricorsivo: i dict si fondono, gli scalari/lista del patch vincono."""
    result = copy.deepcopy(base)
    for key, value in (patch or {}).items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = deep_merge(result[key], value)
        else:
            result[key] = copy.deepcopy(value)
    return result


def _dig(data: Dict[str, Any], dotted: str, default=None):
    node: Any = data
    for part in dotted.split("."):
        if not isinstance(node, dict) or part not in node:
            return default
        node = node[part]
    return node


def _put(data: Dict[str, Any], dotted: str, value: Any) -> None:
    parts = dotted.split(".")
    node = data
    for part in parts[:-1]:
        node = node.setdefault(part, {})
    node[parts[-1]] = value


def normalize(data: Dict[str, Any]) -> Dict[str, Any]:
    """Applica i default mancanti e riporta i valori nei limiti ammessi."""
    merged = deep_merge(DEFAULTS, data if isinstance(data, dict) else {})
    merged["shape"] = merged.get("shape") if merged.get("shape") in ("notch", "pill") else "notch"
    merged["language"] = merged.get("language") if merged.get("language") in ("it", "en") else "it"
    if not isinstance(merged.get("monitor"), (int, str)):
        merged["monitor"] = "primary"

    def clamp_int(value, low, high, fallback):
        try:
            return max(low, min(high, int(value)))
        except (TypeError, ValueError):
            return fallback

    def clamp_float(value, low, high, fallback):
        try:
            return max(low, min(high, float(value)))
        except (TypeError, ValueError):
            return fallback

    merged["canvas"]["width"] = clamp_int(_dig(merged, "canvas.width"), 420, 1600, 640)
    merged["canvas"]["height"] = clamp_int(_dig(merged, "canvas.height"), 420, 1400, 580)
    merged["launcher"]["max_results"] = clamp_int(_dig(merged, "launcher.max_results"), 3, 30, 8)
    merged["channel"]["port"] = clamp_int(_dig(merged, "channel.port"), 1024, 65535, 45999)
    merged["channel"]["token"] = str(_dig(merged, "channel.token") or "").strip()
    merged["agents"]["stale_minutes"] = clamp_int(_dig(merged, "agents.stale_minutes"), 1, 240, 15)
    merged["agents"]["banner_min_turn_seconds"] = clamp_float(
        _dig(merged, "agents.banner_min_turn_seconds"), 0, 600, 10)
    merged["media"]["spectrum_bands"] = clamp_int(_dig(merged, "media.spectrum_bands"), 8, 96, 48)
    merged["hud"]["ttl_ms"] = clamp_int(_dig(merged, "hud.ttl_ms"), 400, 10000, 1600)
    merged["stats"]["interval"] = clamp_float(_dig(merged, "stats.interval"), 1, 10, 2.0)
    merged["shelf"]["max_items"] = clamp_int(_dig(merged, "shelf.max_items"), 4, 64, 24)
    merged["inbox"]["max_items"] = clamp_int(_dig(merged, "inbox.max_items"), 10, 200, 50)
    merged["inbox"]["banners"] = clamp_int(_dig(merged, "inbox.banners"), 1, 10, 5)
    merged["calendar"]["check_seconds"] = clamp_int(_dig(merged, "calendar.check_seconds"), 5, 600, 30)
    sources = _dig(merged, "calendar.ics_sources", [])
    merged["calendar"]["ics_sources"] = [str(s) for s in sources if isinstance(s, (str,))] \
        if isinstance(sources, list) else []
    return merged


def load(config) -> Dict[str, Any]:
    """Legge la sezione dalla Config dell'app, la normalizza e la risalva se mancava qualcosa."""
    raw = config.get("notch", {}) or {}
    merged = normalize(raw)
    if merged.get("channel", {}).get("token") == "":
        merged["channel"]["token"] = secrets.token_urlsafe(32)
    if merged != raw:
        config.set("notch", merged)
    return merged


def update(config, patch: Dict[str, Any]) -> Dict[str, Any]:
    """Merge + validazione + salvataggio. Ritorna la sezione completa aggiornata."""
    current = config.get("notch", {}) or {}
    merged = normalize(deep_merge(current, patch if isinstance(patch, dict) else {}))
    if not merged["channel"]["token"]:
        merged["channel"]["token"] = secrets.token_urlsafe(32)
    config.set("notch", merged)
    return merged


def public(data: Dict[str, Any]) -> Dict[str, Any]:
    """Copia per la UI: nasconde il token, espone solo un flag."""
    out = copy.deepcopy(data)
    channel = out.setdefault("channel", {})
    token = channel.pop("token", "")
    channel["token_set"] = bool(token)
    return out


def channel_token(data: Dict[str, Any]) -> str:
    return str(_dig(data, "channel.token") or "")


def parse_hotkey(text: str) -> Optional[Tuple[int, int]]:
    """'alt+shift+space' -> (MOD_ALT|MOD_SHIFT, VK_SPACE) per RegisterHotKey; None se non valida."""
    if not text:
        return None
    mods = 0
    key = ""
    for part in str(text).lower().replace(" ", "").split("+"):
        if part in ("alt", "option"):
            mods |= 0x0001
        elif part in ("ctrl", "control"):
            mods |= 0x0002
        elif part == "shift":
            mods |= 0x0004
        elif part in ("win", "meta", "cmd", "super"):
            mods |= 0x0008
        elif part:
            key = part
    vk = _virtual_key(key)
    if vk is None or not mods:
        return None
    return mods, vk


def _virtual_key(key: str) -> Optional[int]:
    if len(key) == 1:
        char = key.upper()
        if "A" <= char <= "Z" or "0" <= char <= "9":
            return ord(char)
    if key.startswith("f") and key[1:].isdigit():
        number = int(key[1:])
        if 1 <= number <= 24:
            return 0x70 + number - 1
    special = {
        "space": 0x20, "enter": 0x0D, "return": 0x0D, "tab": 0x09, "escape": 0x1B, "esc": 0x1B,
        "backspace": 0x08, "delete": 0x2E, "insert": 0x2D, "home": 0x24, "end": 0x23,
        "pageup": 0x21, "pagedown": 0x22, "left": 0x25, "up": 0x26, "right": 0x27, "down": 0x28,
        "printscreen": 0x2C, "pause": 0x13, "`": 0xC0, "-": 0xBD, "=": 0xBB, "[": 0xDB,
        "]": 0xDD, ";": 0xBA, "'": 0xDE, ",": 0xBC, ".": 0xBE, "/": 0xBF, "\\": 0xDC,
    }
    return special.get(key)


def hotkey_supported() -> bool:
    return sys.platform == "win32"
