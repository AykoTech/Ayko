# Percorso: src/notch/launcher/scanner.py
"""Scoperta applicazioni: Start Menu (.lnk), UWP (AppX) e PATH. Solo lettura, cache in memoria."""

from __future__ import annotations

import json
import logging
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Dict, List, Optional

from .search import AppEntry, fold

logger = logging.getLogger("Notch.Launcher")

_SKIP = ("uninstall", "disinstalla", "unins", "readme", "help", "website", "manual",
         "license", "licenza", "changelog", "release notes")


class AppScanner:
    def __init__(self):
        self._apps: List[AppEntry] = []
        self._scanned_at = 0.0
        self._icon_resolver = None

    @property
    def apps(self) -> List[AppEntry]:
        return list(self._apps)

    def scan(self, force: bool = False) -> List[AppEntry]:
        if self._apps and not force and time.time() - self._scanned_at < 300:
            return self.apps
        entries: List[AppEntry] = []
        seen = set()

        def add(entry: AppEntry):
            key = (fold(entry.name), entry.target.lower())
            if key in seen:
                return
            seen.add(key)
            entries.append(entry)

        for entry in self._start_menu():
            add(entry)
        for entry in self._uwp():
            add(entry)
        for entry in self._path_apps():
            add(entry)

        self._apps = entries
        self._scanned_at = time.time()
        logger.info("Launcher: %d applicazioni", len(entries))
        return self.apps

    def icon_for(self, entry: AppEntry, size: int = 32) -> Optional[str]:
        """Icona come data URL; richiede una QApplication (chiamare dal thread UI)."""
        if entry.icon:
            return entry.icon
        if self._icon_resolver is None:
            try:
                from .icons import IconResolver
                self._icon_resolver = IconResolver(size=size)
            except Exception as exc:
                logger.debug("IconResolver non disponibile: %s", exc)
                return None
        entry.icon = self._icon_resolver.png_data_url(entry.icon_source or entry.target)
        return entry.icon

    # ---- Start Menu ----

    def _start_menu(self) -> List[AppEntry]:
        if sys.platform != "win32":
            return []
        roots = []
        appdata = os.environ.get("APPDATA")
        programdata = os.environ.get("PROGRAMDATA")
        if appdata:
            roots.append(Path(appdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs")
        if programdata:
            roots.append(Path(programdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs")
        out: List[AppEntry] = []
        for root in roots:
            if not root.exists():
                continue
            try:
                for path in root.rglob("*.lnk"):
                    name = path.stem.strip()
                    if not name or any(word in name.casefold() for word in _SKIP):
                        continue
                    target = _resolve_lnk(path) or str(path)
                    out.append(AppEntry(
                        id=f"lnk:{fold(name)}", name=name, target=str(path), kind="lnk",
                        source="start_menu", keywords=f"{Path(target).stem} {path.parent.name}",
                        icon_source=target if Path(target).exists() else str(path)))
            except OSError as exc:
                logger.debug("Start Menu non leggibile: %s", exc)
        return out

    # ---- UWP ----

    def _uwp(self) -> List[AppEntry]:
        if sys.platform != "win32":
            return []
        try:
            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            result = subprocess.run(
                ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command",
                 "Get-StartApps | Select-Object Name,AppID | ConvertTo-Json -Compress"],
                capture_output=True, text=True, timeout=12, creationflags=flags)
            if result.returncode != 0 or not result.stdout.strip():
                return []
            data = json.loads(result.stdout)
            if isinstance(data, dict):
                data = [data]
            out = []
            for item in data:
                name, app_id = str(item.get("Name", "")).strip(), str(item.get("AppID", "")).strip()
                if not name or not app_id or app_id.lower().endswith(".exe"):
                    continue
                out.append(AppEntry(
                    id=f"uwp:{app_id}", name=name, target=f"shell:AppsFolder\\{app_id}",
                    kind="uwp", source="uwp", keywords="appx uwp",
                    icon_source=app_id))
            return out
        except (OSError, subprocess.SubprocessError, json.JSONDecodeError) as exc:
            logger.debug("UWP non disponibile: %s", exc)
            return []

    # ---- PATH ----

    def _path_apps(self) -> List[AppEntry]:
        out: List[AppEntry] = []
        seen_names = set()
        for directory in os.environ.get("PATH", "").split(os.pathsep):
            if not directory or not Path(directory).is_dir():
                continue
            try:
                files = sorted(Path(directory).glob("*.exe"))[:300]
            except OSError:
                continue
            for path in files:
                name = path.stem
                if fold(name) in seen_names or any(word in name.casefold() for word in _SKIP):
                    continue
                seen_names.add(fold(name))
                out.append(AppEntry(
                    id=f"exe:{fold(name)}", name=name, target=str(path), kind="exe",
                    source="path", keywords="exe", icon_source=str(path)))
                if len(out) >= 1500:
                    return out
        return out


def _resolve_lnk(path: Path) -> Optional[str]:
    """Target di un .lnk via WScript.Shell (pywin32), se disponibile."""
    try:
        import win32com.client  # type: ignore
        shell = win32com.client.Dispatch("WScript.Shell")
        shortcut = shell.CreateShortcut(str(path))
        target = str(shortcut.Targetpath or "").strip()
        return target or None
    except Exception:
        return None
