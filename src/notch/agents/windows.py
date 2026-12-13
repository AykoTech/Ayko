# Percorso: src/notch/agents/windows.py
"""Helper Win32 (solo Windows; no-op altrove): finestra di un pid, primo piano, fullscreen, vetro."""

from __future__ import annotations

import ctypes
import logging
import sys
from ctypes import wintypes
from typing import List, Optional

logger = logging.getLogger("Notch.Win32")

IS_WINDOWS = sys.platform == "win32"

if IS_WINDOWS:  # pragma: no cover - dipende dalla piattaforma
    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32
    try:
        dwmapi = ctypes.windll.dwmapi
    except OSError:
        dwmapi = None
    WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
    user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.SetForegroundWindow.argtypes = [wintypes.HWND]
    user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
else:
    user32 = kernel32 = dwmapi = None
    WNDENUMPROC = None


def _title(hwnd) -> str:
    length = user32.GetWindowTextLengthW(hwnd)
    if length <= 0:
        return ""
    buf = ctypes.create_unicode_buffer(length + 1)
    user32.GetWindowTextW(hwnd, buf, length + 1)
    return buf.value


def find_window_for_pid(pid: int) -> Optional[int]:
    """La finestra top-level visibile del processo (preferisce quelle con titolo)."""
    if not IS_WINDOWS or not pid:
        return None
    found: List[int] = []

    def callback(hwnd, _):
        owner = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
        if owner.value == pid and user32.IsWindowVisible(hwnd):
            style = user32.GetWindowLongW(hwnd, -16)  # GWL_STYLE
            if style & 0x10000000:  # WS_VISIBLE
                found.append(int(hwnd))
        return True

    user32.EnumWindows(WNDENUMPROC(callback), 0)
    if not found:
        return None
    for hwnd in found:
        if _title(hwnd):
            return hwnd
    return found[0]


def focus_window(hwnd: Optional[int], pid: Optional[int] = None) -> bool:
    """Porta in primo piano la finestra (o quella del pid)."""
    if not IS_WINDOWS:
        return False
    if not hwnd and pid:
        hwnd = find_window_for_pid(pid)
    if not hwnd:
        return False
    try:
        user32.ShowWindow(hwnd, 9)  # SW_RESTORE
        user32.SetForegroundWindow(hwnd)
        return True
    except Exception as exc:  # pragma: no cover
        logger.debug("focus_window fallito: %s", exc)
        return False


def foreground_window() -> Optional[int]:
    return int(user32.GetForegroundWindow()) if IS_WINDOWS else None


def foreground_fullscreen() -> bool:
    """True se la finestra in primo piano copre tutto il monitor (giochi, video, presentazioni)."""
    if not IS_WINDOWS:
        return False
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return False
    rect = wintypes.RECT()
    if not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
        return False
    monitor = user32.MonitorFromWindow(hwnd, 2)  # MONITOR_DEFAULTTONEAREST
    if not monitor:
        return False

    class MONITORINFO(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT),
                    ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD)]

    info = MONITORINFO()
    info.cbSize = ctypes.sizeof(MONITORINFO)
    if not user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
        return False
    return (rect.left <= info.rcMonitor.left and rect.top <= info.rcMonitor.top
            and rect.right >= info.rcMonitor.right and rect.bottom >= info.rcMonitor.bottom)


def set_no_activate(hwnd: Optional[int], enabled: bool) -> None:
    """WS_EX_NOACTIVATE: la finestra non ruba il focus (tranne quando serve digitare)."""
    if not IS_WINDOWS or not hwnd:
        return
    GWL_EXSTYLE, WS_EX_NOACTIVATE = -20, 0x08000000
    style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
    style = (style | WS_EX_NOACTIVATE) if enabled else (style & ~WS_EX_NOACTIVATE)
    user32.SetWindowLongW(hwnd, GWL_EXSTYLE, style)


def set_acrylic(hwnd: Optional[int], enabled: bool = True, tint: int = 0xCC0B1018) -> bool:
    """Acrylic dietro la finestra (Win10/11). Richiede una finestra senza cornice."""
    if not IS_WINDOWS or not hwnd:
        return False
    try:
        class ACCENTPOLICY(ctypes.Structure):
            _fields_ = [("AccentState", ctypes.c_int), ("AccentFlags", ctypes.c_int),
                        ("GradientColor", ctypes.c_uint), ("AnimationId", ctypes.c_int)]

        class WINDOWCOMPOSITIONATTRIBDATA(ctypes.Structure):
            _fields_ = [("Attribute", ctypes.c_int), ("Data", ctypes.c_void_p),
                        ("SizeOfData", ctypes.c_size_t)]

        policy = ACCENTPOLICY()
        policy.AccentState = 4 if enabled else 0  # ACCENT_ENABLE_ACRYLICBLURBEHIND
        policy.AccentFlags = 2
        policy.GradientColor = tint
        data = WINDOWCOMPOSITIONATTRIBDATA()
        data.Attribute = 19  # WCA_ACCENT_POLICY
        data.Data = ctypes.cast(ctypes.byref(policy), ctypes.c_void_p)
        data.SizeOfData = ctypes.sizeof(policy)
        setter = getattr(user32, "SetWindowCompositionAttribute", None)
        if not setter:
            return False
        setter.argtypes = [wintypes.HWND, ctypes.POINTER(WINDOWCOMPOSITIONATTRIBDATA)]
        setter(hwnd, ctypes.byref(data))
        return True
    except Exception as exc:  # pragma: no cover
        logger.debug("Acrylic non disponibile: %s", exc)
        return False


def set_dark_titlebar(hwnd: Optional[int], dark: bool = True) -> None:
    if not IS_WINDOWS or not hwnd or not dwmapi:
        return
    try:
        value = ctypes.c_int(1 if dark else 0)
        dwmapi.DwmSetWindowAttribute(wintypes.HWND(hwnd), 20, ctypes.byref(value), ctypes.sizeof(value))
    except Exception:  # pragma: no cover
        pass


def exe_name(pid: Optional[int]) -> Optional[str]:
    if not IS_WINDOWS or not pid:
        return None
    try:
        import psutil
        return psutil.Process(pid).name()
    except Exception:
        return None
