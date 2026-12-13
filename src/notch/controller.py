# Percorso: src/notch/controller.py
"""Controller del notch: possiede i servizi e li espone alla UI tramite segnali.

Vive nel thread Qt; i servizi (canale HTTP, media, metriche, HUD) girano su thread propri e
comunicano solo con segnali o callback thread-safe. Nessuna chiamata Qt dai thread di lavoro.
"""

from __future__ import annotations

import json
import logging
import sys
import threading
import time
from datetime import date
from pathlib import Path
from typing import Any, Dict, List, Optional

from PyQt6.QtCore import QObject, QTimer, QUrl, pyqtSignal
from PyQt6.QtGui import QDesktopServices, QGuiApplication

from core.core import AYKOCore
from utils.config import Config

from . import settings as settings_mod
from .agents.adapters import envelope
from .agents.hooks import HookInstaller
from .agents.liveness import process_start_times
from .agents.reducer import Calmed, NeedsYou, TurnFinished
from .agents.store import AgentStore
from .agents.windows import focus_window
from .calendar import CalendarService, ReminderStore
from .channel_server import ChannelServer
from .launcher.launch import launch
from .launcher.recents import RecentsStore
from .launcher.scanner import AppScanner
from .launcher.search import AppEntry, ranked
from .media import LyricsService, MediaController, SpectrumCapture
from .notifications import BannerQueue, NotificationInbox
from .paths import (CHANNEL_PATH, CONFIG_DIR, DATABASE_PATH, HOOKS_DIR, INBOX_PATH,
                    RECENTS_PATH, SHELF_PATH)
from .protocol import ChannelNotification
from .shelf import ShelfStore, open_path, reveal
from .shelf_qt import Thumbnailer, start_drag
from .system import HudWatcher, MetricsSampler

logger = logging.getLogger("Notch.Controller")


class NotchController(QObject):
    mediaChanged = pyqtSignal(str)
    agentsChanged = pyqtSignal(str)
    inboxChanged = pyqtSignal(str)
    bannerChanged = pyqtSignal(str)
    shelfChanged = pyqtSignal(str)
    metricsChanged = pyqtSignal(str)
    hudShown = pyqtSignal(str)
    calendarChanged = pyqtSignal(str)
    settingsChanged = pyqtSignal(str)
    channelStatus = pyqtSignal(str)
    toast = pyqtSignal(str)
    externalDrag = pyqtSignal(str)
    launcherResults = pyqtSignal(str)
    windowState = pyqtSignal(str)

    def __init__(self, core: AYKOCore, config: Config, parent=None):
        super().__init__(parent)
        self.core = core
        self.config = config
        self.settings = settings_mod.load(config)
        self._started = False
        self._level = "pill"
        self._pinned = False
        self._drag_widget = None
        self._metrics_active = False
        self._last_metrics: Optional[Dict] = None
        self._last_media: Optional[Dict] = None
        self._banner_sig = ""
        self._last_calendar: Optional[Dict] = None
        self._launcher_apps: List[AppEntry] = []
        self._launcher_ready = False
        self._launcher_scanning = False
        self._launcher_pending: List[tuple] = []
        self._icon_cache: Dict[str, Optional[str]] = {}
        self._thumbs: Dict[str, Optional[str]] = {}
        self._thumbnailer = Thumbnailer()

        # servizi
        self.inbox = NotificationInbox(
            max_items=int(self.settings["inbox"]["max_items"]), path=INBOX_PATH)
        self.banners = BannerQueue(max_waiting=int(self.settings["inbox"]["banners"]))
        self.store = AgentStore()
        self.hooks = HookInstaller(HOOKS_DIR.parent)
        self.scanner = AppScanner()
        self.recents = RecentsStore(RECENTS_PATH)
        self.shelf = ShelfStore(SHELF_PATH, max_items=int(self.settings["shelf"]["max_items"]))
        self.reminders = ReminderStore(DATABASE_PATH)
        self.calendar = CalendarService(self.settings["calendar"]["ics_sources"], self.reminders)
        self.media = MediaController(on_state=self._on_media,
                                     lyrics=LyricsService(CONFIG_DIR / "lyrics",
                                                          online=bool(self.settings["media"]["online_lyrics"])),
                                     spectrum=SpectrumCapture(enabled=bool(self.settings["media"]["visualizer"])))
        self.metrics = MetricsSampler(interval=float(self.settings["stats"]["interval"]),
                                      on_sample=self._on_metrics)
        self.hud = HudWatcher(on_event=self._on_hud)
        self.channel: Optional[ChannelServer] = None

        # timer
        self._banner_timer = QTimer(self)
        self._banner_timer.setInterval(250)
        self._banner_timer.timeout.connect(self._tick_banner)
        self._agent_timer = QTimer(self)
        self._agent_timer.setInterval(5000)
        self._agent_timer.timeout.connect(self._sweep_agents)
        self._reminder_timer = QTimer(self)
        self._reminder_timer.timeout.connect(self._check_reminders)

        self.core.state_changed.connect(self._on_core_state)
        self._on_core_state(self.core.get_state())

    # ------------------------------------------------------------------ ciclo

    def start(self) -> None:
        if self._started or not self.settings.get("enabled", True):
            return
        self._started = True
        self._start_channel()
        self._banner_timer.start()
        self._agent_timer.start()
        self._reminder_timer.setInterval(int(self.settings["calendar"]["check_seconds"]) * 1000)
        self._reminder_timer.start()
        try:
            self.media.start()
        except Exception as exc:
            logger.warning("Media non avviato: %s", exc)
        if self._hud_enabled():
            self.hud.start()
        try:
            self.hooks.repair_installed()
        except Exception as exc:
            logger.debug("Riparazione hook: %s", exc)
        logger.info("Controller notch avviato (canale: %s)", self.channel.running if self.channel else False)

    def stop(self) -> None:
        if not self._started:
            return
        self._started = False
        for timer in (self._banner_timer, self._agent_timer, self._reminder_timer):
            timer.stop()
        if self.channel:
            self.channel.stop()
            self.channel = None
        try:
            self.media.stop()
        except Exception:
            pass
        self.metrics.stop()
        self.hud.stop()

    # ------------------------------------------------------------------ canale

    def _start_channel(self) -> None:
        if self.channel is not None:
            self.channel.stop()
        cfg = self.settings["channel"]
        self.channel = ChannelServer(
            host="127.0.0.1", port=int(cfg["port"]), token=str(cfg["token"]),
            on_notification=self._on_notification,
            on_withdraw=self._on_withdraw,
            on_agent_event=self._on_agent_event,
            discovery_path=CHANNEL_PATH)
        if cfg.get("enabled", True):
            ok = self.channel.start()
            self.channelStatus.emit(json.dumps(self.channel_info(), ensure_ascii=False))
            if not ok:
                self.toast.emit(json.dumps({"text": "Canale non avviato: porta occupata", "tone": "error"}))
        else:
            self.channelStatus.emit(json.dumps({"running": False, "enabled": False}))

    def channel_info(self) -> Dict:
        if not self.channel:
            return {"running": False, "enabled": False}
        info = self.channel.discovery()
        info.update({"running": self.channel.running, "enabled": bool(self.settings["channel"]["enabled"]),
                     "lastError": self.channel.last_error, "discoveryPath": str(CHANNEL_PATH)})
        return info

    def regenerate_token(self) -> Dict:
        import secrets
        token = secrets.token_urlsafe(32)
        self.settings = settings_mod.update(self.config, {"channel": {"token": token}})
        self._start_channel()
        self.settingsChanged.emit(json.dumps(settings_mod.public(self.settings), ensure_ascii=False))
        return self.channel_info()

    # ------------------------------------------------------------------ notifiche

    def _on_notification(self, notification: ChannelNotification) -> None:
        self.inbox.put(notification)
        self.banners.enqueue(notification)
        self.inboxChanged.emit(json.dumps(self._inbox_payload(), ensure_ascii=False))
        self._emit_banner()
        if notification.level == "time-sensitive" and self.settings["channel"].get("sounds", True):
            try:
                from PyQt6.QtWidgets import QApplication
                QApplication.beep()
            except Exception:
                pass

    def _on_withdraw(self, notification_id: str) -> None:
        self.inbox.withdraw(notification_id)
        self.banners.withdraw(notification_id)
        self.inboxChanged.emit(json.dumps(self._inbox_payload(), ensure_ascii=False))
        self._emit_banner()

    def _inbox_payload(self) -> List[Dict]:
        out = []
        for item in self.inbox.items():
            data = item.to_dict()
            data["agentKey"] = self._agent_key_for_notification(item.id)
            out.append(data)
        return out

    def _banner_payload(self) -> Optional[Dict]:
        banner = self.banners.current()
        if banner is None:
            return None
        data = banner.to_dict()
        data["agentKey"] = self._agent_key_for_notification(banner.id)
        data["actions"] = [a.to_dict() for a in banner.notification.actions]
        return data

    def _emit_banner(self) -> None:
        payload = self._banner_payload()
        signature = json.dumps(payload, sort_keys=True, default=str) if payload else ""
        if signature != self._banner_sig:
            self._banner_sig = signature
            self.bannerChanged.emit(json.dumps(payload, ensure_ascii=False) if payload else "null")

    def _tick_banner(self) -> None:
        before = self.banners.current()
        self.banners.tick()
        after = self.banners.current()
        if (before is None) != (after is None) or (before and after and before.id != after.id):
            self._emit_banner()

    def banner_action(self, action: str) -> None:
        current = self.banners.current()
        if current is None:
            return
        if action == "seen":
            self.banners.mark_seen(current.id)
        elif action == "dismiss":
            self.banners.dismiss(current.id)
            self.inbox.mark_read(current.id)
        elif action == "open":
            self.inbox.mark_read(current.id)
            self._open_notification(current.notification)
            self.banners.dismiss(current.id)
        self.inboxChanged.emit(json.dumps(self._inbox_payload(), ensure_ascii=False))
        self._emit_banner()

    def inbox_action(self, notification_id: str, action: str) -> None:
        if action == "readAll":
            self.inbox.mark_all_read()
        elif action == "clear":
            self.inbox.clear()
            self.banners.dismiss()
            self._banner_sig = "null"
            self.bannerChanged.emit("null")
        else:
            item = self.inbox.get(notification_id)
            if item is None:
                return
            if action == "read":
                self.inbox.mark_read(notification_id)
            elif action == "remove":
                self.inbox.withdraw(notification_id)
                self.banners.withdraw(notification_id)
            elif action == "open":
                self.inbox.mark_read(notification_id)
                self._open_notification(item)
                self.banners.dismiss(notification_id)
            elif action.startswith("action:"):
                try:
                    index = int(action.split(":", 1)[1])
                    target = item.actions[index]
                except (ValueError, IndexError):
                    target = None
                if target:
                    if target.url:
                        self.open_url(target.url)
                    elif target.copy:
                        self.copy_text(target.copy)
                self.inbox.mark_read(notification_id)
            elif action == "focusAgent":
                key = self._agent_key_for_notification(notification_id)
                if key:
                    self.agent_action(key, "focus")
        self.inboxChanged.emit(json.dumps(self._inbox_payload(), ensure_ascii=False))
        self._emit_banner()

    @staticmethod
    def _agent_key_for_notification(notification_id: str) -> Optional[str]:
        if notification_id.startswith("agent-wait:"):
            return notification_id[len("agent-wait:"):]
        return None

    def _open_notification(self, notification: ChannelNotification) -> None:
        target = notification.open
        if target and target.url:
            self.open_url(target.url)
        elif target and target.app:
            entry = next((a for a in self._launcher_apps if a.name.casefold() == target.app.casefold()), None)
            if entry:
                launch(entry)

    # ------------------------------------------------------------------ agenti

    def _on_agent_event(self, agent: str, body: bytes, headers: Dict[str, str]) -> str:
        try:
            env = envelope(agent, body, headers)
        except Exception as exc:
            logger.debug("Envelope %s non valido: %s", agent, exc)
            return "ignored"
        if env is None:
            return "ignored"
        effects = self.store.apply(env)
        self._handle_agent_effects(effects)
        self.agentsChanged.emit(json.dumps(self.agents(), ensure_ascii=False))
        return "accepted"

    def _handle_agent_effects(self, effects: List[Any]) -> None:
        for effect in effects:
            if isinstance(effect, NeedsYou):
                session = effect.session
                tool = effect.wait.tool or "richiesta"
                what = "domanda" if effect.wait.kind.value == "question" else "approvazione"
                title = f"{session.agent.display_name} chiede {what}"
                body = f"{session.project_name} · {tool}"
                notification = ChannelNotification(
                    id=f"agent-wait:{session.key.raw}", title=title, level="active",
                    source="agenti", subtitle=session.project_name, body=body,
                    duration=0.0, banner="until_seen", sound="none")
                self.inbox.put(notification)
                self.banners.enqueue(notification)
                self.inboxChanged.emit(json.dumps(self._inbox_payload(), ensure_ascii=False))
                self._emit_banner()
            elif isinstance(effect, TurnFinished):
                session = effect.session
                if effect.duration < float(self.settings["agents"]["banner_min_turn_seconds"]):
                    continue
                if not self.settings["agents"].get("notify_done", True):
                    continue
                title = ("Turno fallito" if effect.failed else "Turno completato")
                body = effect.summary or f"{session.project_name} · {int(effect.duration)}s"
                notification = ChannelNotification(
                    id=f"agent-done:{session.key.raw}:{int(time.time())}",
                    title=f"{session.agent.display_name}: {title}", level="active" if not effect.failed else "time-sensitive",
                    source="agenti", subtitle=session.project_name, body=body,
                    duration=6.0, banner="temporary")
                self.inbox.put(notification)
                self.banners.enqueue(notification)
                self.inboxChanged.emit(json.dumps(self._inbox_payload(), ensure_ascii=False))
                self._emit_banner()
            elif isinstance(effect, Calmed):
                notification_id = f"agent-wait:{effect.key}"
                self.inbox.withdraw(notification_id)
                self.banners.withdraw(notification_id)
                self.inboxChanged.emit(json.dumps(self._inbox_payload(), ensure_ascii=False))
                self._emit_banner()

    def _sweep_agents(self) -> None:
        sessions = self.store.sessions()
        pids = [s.pid for s in sessions if s.pid]
        if pids:
            effects = self.store.sweep(process_start_times(pids))
            self._handle_agent_effects(effects)
        self.agentsChanged.emit(json.dumps(self.agents(), ensure_ascii=False))

    def agents(self) -> List[Dict]:
        out = []
        for item in self.store.snapshot(include_assistant=True):
            status = {"working": "running", "waiting": "waiting"}.get(item.get("status"), "idle")
            wait = item.get("wait") or {}
            approval = None
            if status == "waiting":
                approval = {"kind": wait.get("kind"), "tool": wait.get("tool"),
                            "prompt": (f"Vuole usare {wait.get('tool')}" if wait.get("tool") else "Richiede attenzione")}
            out.append({
                "id": item["id"], "name": item["name"], "title": item["title"],
                "agent": item["agent"], "status": status,
                "task": item.get("tool") or (approval["prompt"] if approval else ""),
                "progress": 1.0 if status == "waiting" else (0.35 if status == "running" else 0.0),
                "approval": approval, "cwd": item.get("cwd"), "host": item.get("host"),
                "elapsed": item.get("elapsed", 0), "assistant": item.get("assistant", False),
            })
        return out

    def agent_action(self, key: str, action: str) -> None:
        if action in ("focus", "approve", "deny", "stop"):
            session = self.store.get(key)
            if session is None:
                return
            hwnd = session.host.hwnd if session.host else None
            if action == "stop":
                self.toast.emit(json.dumps({"text": "Interrompi dal terminale", "tone": "info"}))
            ok = focus_window(hwnd, session.pid)
            if not ok:
                self.toast.emit(json.dumps({"text": "Finestra del terminale non trovata", "tone": "error"}))
            if action in ("approve", "deny"):
                notification_id = f"agent-wait:{key}"
                self.inbox.mark_read(notification_id)
                self.banners.dismiss(notification_id)
                self.inboxChanged.emit(json.dumps(self._inbox_payload(), ensure_ascii=False))
                self._emit_banner()
        elif action == "dismiss":
            notification_id = f"agent-wait:{key}"
            self.inbox.withdraw(notification_id)
            self.banners.withdraw(notification_id)
            self.inboxChanged.emit(json.dumps(self._inbox_payload(), ensure_ascii=False))
            self._emit_banner()

    def _on_core_state(self, state: Dict) -> None:
        if not isinstance(state, dict):
            return
        phase = "idle"
        if state.get("speaking"):
            phase = "speaking"
        elif state.get("processing") or state.get("phase") == "processing":
            phase = "processing"
        elif state.get("listening") or state.get("wake"):
            phase = "listening"
        self.store.update_assistant(phase)
        self.agentsChanged.emit(json.dumps(self.agents(), ensure_ascii=False))

    # ------------------------------------------------------------------ media

    def _on_media(self, state: Optional[Dict]) -> None:
        self._last_media = state
        self.mediaChanged.emit(json.dumps(state, ensure_ascii=False) if state else "null")

    def media_command(self, name: str, arg: float = 0.0) -> None:
        self.media.command(name, float(arg))

    def media_levels(self, count: int = 28) -> List[float]:
        if not self.settings["media"].get("visualizer", True):
            return [0.0] * max(1, min(96, count))
        return [round(v, 3) for v in self.media.spectrum.levels(max(1, min(96, count)))]

    # ------------------------------------------------------------------ metriche

    def _on_metrics(self, snapshot: Dict) -> None:
        self._last_metrics = snapshot
        self.metricsChanged.emit(json.dumps(snapshot, ensure_ascii=False))

    def set_metrics_active(self, active: bool) -> None:
        active = bool(active) and self.settings["stats"].get("enabled", True)
        if active and not self._metrics_active:
            self._metrics_active = True
            self.metrics.start()
        elif not active and self._metrics_active:
            self._metrics_active = False
            self.metrics.stop()

    def metrics(self) -> Dict:
        if self._last_metrics:
            return self._last_metrics
        return {"cpu": {"value": 0, "history": []}, "ram": {"value": 0, "history": []},
                "gpu": {"value": None, "history": []}, "temp": {"value": None, "history": []},
                "net": {"down": 0, "up": 0, "history": []},
                "disk": {"value": 0, "read": 0, "write": 0, "history": []}}

    # ------------------------------------------------------------------ HUD

    def _hud_enabled(self) -> bool:
        return any(self.settings["hud"].get(k, True) for k in ("volume", "brightness", "battery"))

    def _on_hud(self, event: Dict) -> None:
        kind = event.get("kind")
        if not self.settings["hud"].get(kind, True):
            return
        self.hudShown.emit(json.dumps(event, ensure_ascii=False))

    # ------------------------------------------------------------------ shelf

    def shelf_items(self) -> List[Dict]:
        out = []
        for item in self.shelf.items():
            data = item.to_dict(with_thumb=False)
            if item.id not in self._thumbs:
                try:
                    self._thumbs[item.id] = self._thumbnailer.data_url(item.path)
                except Exception:
                    self._thumbs[item.id] = None
            data["thumb"] = self._thumbs.get(item.id)
            out.append(data)
        return out

    def shelf_add(self, paths: List[str]) -> List[Dict]:
        valid = [str(p) for p in paths if isinstance(p, str) and p.strip()]
        items = self.shelf.add_paths(valid)
        if items:
            self.shelfChanged.emit(json.dumps(self.shelf_items(), ensure_ascii=False))
            self.toast.emit(json.dumps({"text": f"{len(items)} file nello shelf", "tone": "info"}))
        return [i.to_dict() for i in items]

    def shelf_action(self, item_id: str, action: str) -> None:
        item = self.shelf.get(item_id)
        if item is None:
            return
        if action == "remove":
            self.shelf.remove(item_id)
        elif action == "open":
            open_path(item.path)
        elif action == "reveal":
            reveal(item.path)
        elif action == "copy":
            self.copy_text(item.path)
            self.toast.emit(json.dumps({"text": "Percorso copiato", "tone": "info"}))
        elif action == "drag" and self._drag_widget is not None:
            start_drag(self._drag_widget, [item.path])
        self.shelfChanged.emit(json.dumps(self.shelf_items(), ensure_ascii=False))

    def set_drag_widget(self, widget) -> None:
        self._drag_widget = widget

    # ------------------------------------------------------------------ launcher

    def _ensure_launcher(self) -> None:
        if self._launcher_ready or self._launcher_scanning:
            return
        self._launcher_scanning = True

        def scan():
            try:
                apps = self.scanner.scan()
            except Exception as exc:
                logger.warning("Scansione app: %s", exc)
                apps = []
            self._launcher_apps = apps
            self._launcher_ready = True
            self._launcher_scanning = False
            pending, self._launcher_pending = self._launcher_pending, []
            for query, request_id in pending:
                self._emit_launcher_results(query, request_id)

        threading.Thread(target=scan, name="AykoNotchLauncherScan", daemon=True).start()

    def _decorate(self, entries: List[AppEntry]) -> List[Dict]:
        out = []
        for entry in entries:
            icon = self._icon_cache.get(entry.id, "")
            if icon == "" and sys.platform == "win32":
                try:
                    icon = self.scanner.icon_for(entry) or ""
                except Exception:
                    icon = ""
                self._icon_cache[entry.id] = icon
            out.append({"id": entry.id, "name": entry.name, "kind": entry.kind,
                        "source": entry.source, "icon": icon or None})
        return out

    def _emit_launcher_results(self, query: str, request_id: str) -> None:
        limit = int(self.settings["launcher"]["max_results"])
        apps = self._launcher_apps
        if query.strip():
            results = ranked(apps, query, limit)
        elif self.settings["launcher"].get("show_recents", True):
            results = self.recents.recent(apps, limit)
        else:
            results = apps[:limit]
        payload = {"requestId": request_id, "query": query, "results": self._decorate(results)}
        self.launcherResults.emit(json.dumps(payload, ensure_ascii=False))

    def launcher_query(self, query: str, request_id: str) -> None:
        if not self.settings["launcher"].get("enabled", True):
            self.launcherResults.emit(json.dumps({"requestId": request_id, "results": []}))
            return
        if not self._launcher_ready:
            self._launcher_pending.append((query, request_id))
            self._ensure_launcher()
            return
        self._emit_launcher_results(query, request_id)

    def launcher_launch(self, app_id: str) -> None:
        entry = next((a for a in self._launcher_apps if a.id == app_id), None)
        if entry is None:
            return
        if launch(entry):
            self.recents.record(entry)
            self.toast.emit(json.dumps({"text": f"Apro {entry.name}", "tone": "info"}))
            self.windowState.emit(json.dumps({"action": "launcherHide"}))
        else:
            self.toast.emit(json.dumps({"text": f"Impossibile aprire {entry.name}", "tone": "error"}))

    def launcher_recent(self) -> List[Dict]:
        return self._decorate(self.recents.recent(self._launcher_apps,
                                                 int(self.settings["launcher"]["max_results"])))

    # ------------------------------------------------------------------ calendario

    def calendar_month(self, year: int, month: int) -> Dict:
        today = date.today()
        try:
            year = int(year) or today.year
            month = int(month) or today.month
            if not 1 <= month <= 12 or not 2000 <= year <= 2100:
                raise ValueError
        except (TypeError, ValueError):
            year, month = today.year, today.month
        data = self.calendar.month(year, month)
        self._last_calendar = data
        return data

    def calendar_refresh(self) -> Dict:
        self.calendar.ics._cached_at = 0
        data = self.calendar_month(date.today().year, date.today().month)
        self.calendarChanged.emit(json.dumps(data, ensure_ascii=False))
        return data

    def reminder_add(self, title: str, due: str) -> Dict:
        try:
            item = self.reminders.add(title, due or None)
        except ValueError as exc:
            return {"error": str(exc)}
        data = self.calendar_month(date.today().year, date.today().month)
        self.calendarChanged.emit(json.dumps(data, ensure_ascii=False))
        return item

    def reminder_toggle(self, item_id: str) -> Dict:
        ok = self.reminders.toggle(item_id)
        data = self.calendar_month(date.today().year, date.today().month)
        self.calendarChanged.emit(json.dumps(data, ensure_ascii=False))
        return {"ok": ok, "month": data}

    def reminder_delete(self, item_id: str) -> Dict:
        ok = self.reminders.delete(item_id)
        data = self.calendar_month(date.today().year, date.today().month)
        self.calendarChanged.emit(json.dumps(data, ensure_ascii=False))
        return {"ok": ok, "month": data}

    def _check_reminders(self) -> None:
        for item in self.reminders.due_now(3600):
            notification = ChannelNotification(
                id=f"reminder:{item['id']}", title="Promemoria", body=item["title"],
                level="active", source="Promemoria", duration=8.0, banner="temporary")
            self._on_notification(notification)

    # ------------------------------------------------------------------ impostazioni

    def settings_public(self) -> Dict:
        data = settings_mod.public(self.settings)
        data["channel"]["running"] = bool(self.channel and self.channel.running)
        data["channel"]["lastError"] = self.channel.last_error if self.channel else None
        data["paths"] = {"config": str(CONFIG_DIR), "discovery": str(CHANNEL_PATH),
                         "hooks": str(HOOKS_DIR)}
        return data

    def settings_update(self, patch: Dict) -> Dict:
        old = self.settings
        self.settings = settings_mod.update(self.config, patch if isinstance(patch, dict) else {})
        self._apply_settings(old, self.settings)
        public = self.settings_public()
        self.settingsChanged.emit(json.dumps(public, ensure_ascii=False))
        return public

    def settings_reset(self) -> Dict:
        old = self.settings
        base = settings_mod.normalize({})
        base["channel"]["token"] = old["channel"]["token"]
        self.settings = settings_mod.update(self.config, base)
        self._apply_settings(old, self.settings)
        public = self.settings_public()
        self.settingsChanged.emit(json.dumps(public, ensure_ascii=False))
        return public

    def _apply_settings(self, old: Dict, new: Dict) -> None:
        if old.get("channel") != new.get("channel"):
            self._start_channel()
        if old.get("stats", {}).get("interval") != new.get("stats", {}).get("interval"):
            self.metrics.set_interval(float(new["stats"]["interval"]))
        if old.get("media", {}).get("visualizer") != new.get("media", {}).get("visualizer"):
            if new["media"]["visualizer"]:
                self.media.spectrum.start()
            else:
                self.media.spectrum.stop()
        if old.get("media", {}).get("online_lyrics") != new.get("media", {}).get("online_lyrics"):
            self.media.lyrics.online = bool(new["media"]["online_lyrics"])
        if self._hud_enabled():
            self.hud.start()
        else:
            self.hud.stop()
        self._reminder_timer.setInterval(int(new["calendar"]["check_seconds"]) * 1000)
        if new["shelf"]["max_items"] != old["shelf"]["max_items"]:
            self.shelf.max_items = int(new["shelf"]["max_items"])

    def set_level(self, level: str) -> None:
        self._level = level or "pill"
        self.windowState.emit(json.dumps({"action": "level", "level": self._level}))

    def set_pinned(self, pinned: bool) -> None:
        self._pinned = bool(pinned)

    # ------------------------------------------------------------------ hook

    def hooks_status(self) -> List[Dict]:
        return [status.to_dict() for status in self.hooks.statuses()]

    def hook_install(self, agent: str) -> List[Dict]:
        self.hooks.install(agent)
        return self.hooks_status()

    def hook_uninstall(self, agent: str) -> List[Dict]:
        self.hooks.uninstall(agent)
        return self.hooks_status()

    # ------------------------------------------------------------------ utilità

    def open_data_folder(self) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(CONFIG_DIR)))

    def copy_text(self, text: str) -> None:
        clipboard = QGuiApplication.clipboard()
        if clipboard is not None:
            clipboard.setText(str(text or ""))

    def open_url(self, url: str) -> None:
        url = str(url or "").strip()
        if not url.lower().startswith(("http://", "https://")):
            return
        QDesktopServices.openUrl(QUrl(url))

    def bootstrap(self) -> Dict:
        today = date.today()
        return {
            "settings": settings_mod.public(self.settings),
            "state": self.core.get_state(),
            "media": self._last_media,
            "agents": self.agents(),
            "inbox": self._inbox_payload(),
            "banner": self._banner_payload(),
            "shelf": self.shelf_items(),
            "metrics": self._last_metrics,
            "calendar": self.calendar_month(today.year, today.month),
            "channel": self.channel_info(),
            "hooks": self.hooks_status(),
            "launcher": self.launcher_recent(),
            "platform": sys.platform,
            "paths": {"config": str(CONFIG_DIR), "discovery": str(CHANNEL_PATH)},
        }
