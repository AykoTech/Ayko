# Percorso: src/notch/bridge.py
"""Bridge QWebChannel: un solo oggetto `aykoBridge` per la pagina del notch.

Tutti i payload sono stringhe JSON (come nella dashboard di Ayko): niente ambiguita'
di marshalling tra Python e JS. Il bridge e' sottile: la logica sta nel controller.
"""

from __future__ import annotations

import json
import logging
from typing import Any, Dict, List

from PyQt6.QtCore import pyqtSignal, pyqtSlot

from ui.ayko_app import AykoBridge

logger = logging.getLogger("Notch.Bridge")


def _json(payload: Any) -> str:
    return json.dumps(payload, ensure_ascii=False, default=str)


class NotchBridge(AykoBridge):
    """AykoBridge + API del notch. Le connessioni ai segnali del controller sono pass-through."""

    interactiveRectChanged = pyqtSignal(int, int, int, int, int)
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
    toastRequested = pyqtSignal(str)
    externalDrag = pyqtSignal(str)
    levelChanged = pyqtSignal(str)
    launcherShown = pyqtSignal(str)
    launcherResults = pyqtSignal(str)
    notchReady = pyqtSignal(str)
    windowBlurred = pyqtSignal()
    hotkeyPressed = pyqtSignal(str)

    def __init__(self, core, controller, parent=None):
        super().__init__(core, parent)
        self._controller = controller
        controller.mediaChanged.connect(self.mediaChanged)
        controller.agentsChanged.connect(self.agentsChanged)
        controller.inboxChanged.connect(self.inboxChanged)
        controller.bannerChanged.connect(self.bannerChanged)
        controller.shelfChanged.connect(self.shelfChanged)
        controller.metricsChanged.connect(self.metricsChanged)
        controller.hudShown.connect(self.hudShown)
        controller.calendarChanged.connect(self.calendarChanged)
        controller.settingsChanged.connect(self.settingsChanged)
        controller.channelStatus.connect(self.channelStatus)
        controller.toast.connect(self.toastRequested)
        controller.externalDrag.connect(self.externalDrag)
        controller.launcherResults.connect(self.launcherResults)

    # ---- finestra / bootstrap ----

    @pyqtSlot(int, int, int, int, int)
    def setInteractiveRect(self, x: int, y: int, w: int, h: int, r: int):
        self.interactiveRectChanged.emit(x, y, w, h, r)

    @pyqtSlot(result=str)
    def bootstrap(self) -> str:
        payload = self._controller.bootstrap()
        self.notchReady.emit(_json(payload.get("settings", {})))
        return _json(payload)

    @pyqtSlot(str)
    def setLevel(self, level: str):
        self.levelChanged.emit(level)
        self._controller.set_level(level)

    @pyqtSlot(bool)
    def setPinned(self, pinned: bool):
        self._controller.set_pinned(bool(pinned))

    @pyqtSlot()
    def quitApp(self):
        self.windowRequested.emit("quit")

    @pyqtSlot(str)
    def logFromJs(self, message: str):
        logger.warning("JS: %s", str(message)[:500])

    # ---- media ----

    @pyqtSlot(str, float)
    def mediaCommand(self, name: str, arg: float = 0.0):
        self._controller.media_command(name, arg)

    @pyqtSlot(int, result=str)
    def mediaLevels(self, count: int = 28) -> str:
        return _json(self._controller.media_levels(count))

    # ---- agenti ----

    @pyqtSlot(str, str)
    def agentAction(self, key: str, action: str):
        self._controller.agent_action(key, action)

    @pyqtSlot(str, result=str)
    def agentList(self) -> str:
        return _json(self._controller.agents())

    # ---- inbox / banner ----

    @pyqtSlot(str, str)
    def inboxAction(self, notification_id: str, action: str):
        self._controller.inbox_action(notification_id, action)

    @pyqtSlot(str)
    def bannerAction(self, action: str):
        self._controller.banner_action(action)

    # ---- shelf ----

    @pyqtSlot(str, str)
    def shelfAction(self, item_id: str, action: str):
        self._controller.shelf_action(item_id, action)

    @pyqtSlot(str, result=str)
    def shelfAdd(self, paths_json: str) -> str:
        try:
            paths = json.loads(paths_json) if paths_json else []
        except ValueError:
            paths = []
        return _json(self._controller.shelf_add(paths))

    # ---- metriche / HUD ----

    @pyqtSlot(bool)
    def setMetricsActive(self, active: bool):
        self._controller.set_metrics_active(bool(active))

    @pyqtSlot(result=str)
    def metrics(self) -> str:
        return _json(self._controller.metrics())

    # ---- launcher ----

    @pyqtSlot(str, str)
    def launcherQuery(self, query: str, request_id: str):
        self._controller.launcher_query(query, request_id)

    @pyqtSlot(str)
    def launcherLaunch(self, app_id: str):
        self._controller.launcher_launch(app_id)

    @pyqtSlot(result=str)
    def launcherRecent(self) -> str:
        return _json(self._controller.launcher_recent())

    # ---- calendario ----

    @pyqtSlot(int, int, result=str)
    def calendarMonth(self, year: int, month: int) -> str:
        return _json(self._controller.calendar_month(year, month))

    @pyqtSlot(str, str, result=str)
    def reminderAdd(self, title: str, due: str) -> str:
        return _json(self._controller.reminder_add(title, due))

    @pyqtSlot(str, result=str)
    def reminderToggle(self, item_id: str) -> str:
        return _json(self._controller.reminder_toggle(item_id))

    @pyqtSlot(str, result=str)
    def reminderDelete(self, item_id: str) -> str:
        return _json(self._controller.reminder_delete(item_id))

    @pyqtSlot(result=str)
    def calendarRefresh(self) -> str:
        return _json(self._controller.calendar_refresh())

    # ---- impostazioni / hook / canale ----

    @pyqtSlot(result=str)
    def getSettings(self) -> str:
        return _json(self._controller.settings_public())

    @pyqtSlot(str, result=str)
    def setSettings(self, patch_json: str) -> str:
        try:
            patch = json.loads(patch_json) if patch_json else {}
        except ValueError:
            patch = {}
        return _json(self._controller.settings_update(patch))

    @pyqtSlot(result=str)
    def resetSettings(self) -> str:
        return _json(self._controller.settings_reset())

    @pyqtSlot(result=str)
    def hookStatus(self) -> str:
        return _json(self._controller.hooks_status())

    @pyqtSlot(str, result=str)
    def hookInstall(self, agent: str) -> str:
        return _json(self._controller.hook_install(agent))

    @pyqtSlot(str, result=str)
    def hookUninstall(self, agent: str) -> str:
        return _json(self._controller.hook_uninstall(agent))

    @pyqtSlot(result=str)
    def channelInfo(self) -> str:
        return _json(self._controller.channel_info())

    @pyqtSlot(result=str)
    def regenerateToken(self) -> str:
        return _json(self._controller.regenerate_token())

    @pyqtSlot()
    def openDataFolder(self):
        self._controller.open_data_folder()

    @pyqtSlot(str)
    def copyText(self, text: str):
        self._controller.copy_text(text)

    @pyqtSlot(str)
    def openUrl(self, url: str):
        self._controller.open_url(url)
