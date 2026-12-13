# Percorso: src/notch/paths.py
"""Percorsi del progetto, coerenti con la regola AYKO: la configurazione vive in config/."""

from pathlib import Path

SRC_DIR = Path(__file__).resolve().parent.parent
ROOT = SRC_DIR.parent
ASSETS = ROOT / "assets"
NOTCH_ASSETS = ASSETS / "notch"
CONFIG_DIR = ROOT / "config"
SETTINGS_PATH = CONFIG_DIR / "settings.json"
DEFAULTS_PATH = CONFIG_DIR / "default_settings.json"
CHANNEL_PATH = CONFIG_DIR / "notch-channel.json"
SHELF_PATH = CONFIG_DIR / "notch-shelf.json"
RECENTS_PATH = CONFIG_DIR / "notch-recents.json"
INBOX_PATH = CONFIG_DIR / "notch-inbox.json"
DATABASE_PATH = CONFIG_DIR / "notch.db"
HOOKS_DIR = Path.home() / ".ayko" / "bin"
