# Percorso: src/notch/system.py
"""Metriche (CPU, GPU, RAM, temperatura, rete, disco) e HUD (volume, luminosita', batteria).

Tutto degrada con grazia: su una macchina senza GPU/WMI i campi restano None e la UI mostra "n/d".
"""

from __future__ import annotations

import logging
import subprocess
import sys
import threading
import time
from collections import deque
from typing import Callable, Deque, Dict, Optional

logger = logging.getLogger("Notch.System")

IS_WINDOWS = sys.platform == "win32"
HISTORY = 60


def _run_powershell(script: str, timeout: float = 4.0) -> Optional[str]:
    if not IS_WINDOWS:
        return None
    try:
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        result = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
                                capture_output=True, text=True, timeout=timeout, creationflags=flags)
        return result.stdout.strip() if result.returncode == 0 else None
    except (OSError, subprocess.SubprocessError):
        return None


class MetricsSampler:
    """Campionamento in un thread; il callback riceve uno snapshot JSON-ready."""

    def __init__(self, interval: float = 2.0, on_sample: Optional[Callable[[Dict], None]] = None):
        self.interval = max(0.5, float(interval))
        self.on_sample = on_sample
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._last_net = None
        self._last_disk = None
        self._last_time = time.monotonic()
        self._gpu_cache: Optional[float] = None
        self._gpu_at = 0.0
        self._temp_cache: Optional[float] = None
        self._temp_at = 0.0
        self._history = {k: deque([0.0] * HISTORY, maxlen=HISTORY)
                         for k in ("cpu", "ram", "gpu", "temp", "net", "disk")}
        try:
            import psutil
            self._psutil = psutil
            psutil.cpu_percent(interval=None)
        except ImportError:
            self._psutil = None
            logger.warning("psutil assente: metriche non disponibili")

    # ---- ciclo ----

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="AykoNotchMetrics", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()
        if self._thread:
            self._thread.join(timeout=2)
            self._thread = None

    def set_interval(self, interval: float) -> None:
        self.interval = max(0.5, float(interval))
        self._wake.set()

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                snapshot = self.sample()
                if self.on_sample and not self._stop.is_set():
                    self.on_sample(snapshot)
            except Exception as exc:  # pragma: no cover
                logger.debug("Campionamento fallito: %s", exc)
            self._wake.wait(self.interval)
            self._wake.clear()

    # ---- campionamento ----

    def sample(self) -> Dict:
        now = time.monotonic()
        dt = max(0.2, now - self._last_time)
        self._last_time = now
        ps = self._psutil
        cpu = float(ps.cpu_percent(interval=None)) if ps else 0.0
        mem = ps.virtual_memory() if ps else None
        ram = float(mem.percent) if mem else 0.0
        net = self._network(ps, dt)
        disk = self._disk(ps, dt)
        gpu = self._gpu()
        temp = self._temperature()

        def push(key: str, value: float):
            self._history[key].append(round(float(value), 2))

        push("cpu", cpu)
        push("ram", ram)
        push("gpu", gpu or 0)
        push("temp", temp or 0)
        push("net", net["down"])
        push("disk", disk["value"])
        return {
            "cpu": {"value": round(cpu, 1), "history": list(self._history["cpu"])},
            "ram": {"value": round(ram, 1), "used": round(mem.used / 1e9, 1) if mem else 0,
                    "total": round(mem.total / 1e9, 1) if mem else 0,
                    "history": list(self._history["ram"])},
            "gpu": {"value": gpu, "history": list(self._history["gpu"])},
            "temp": {"value": temp, "history": list(self._history["temp"])},
            "net": {"down": net["down"], "up": net["up"], "history": list(self._history["net"])},
            "disk": {"value": round(disk["value"], 1), "read": disk["read"], "write": disk["write"],
                     "free": disk["free"], "total": disk["total"], "history": list(self._history["disk"])},
            "at": time.time(),
        }

    def _network(self, ps, dt: float) -> Dict[str, float]:
        if not ps:
            return {"down": 0.0, "up": 0.0}
        counters = ps.net_io_counters()
        down = up = 0.0
        if self._last_net is not None:
            down = max(0.0, (counters.bytes_recv - self._last_net.bytes_recv) / dt / 1024)
            up = max(0.0, (counters.bytes_sent - self._last_net.bytes_sent) / dt / 1024)
        self._last_net = counters
        return {"down": round(down, 1), "up": round(up, 1)}

    def _disk(self, ps, dt: float) -> Dict[str, float]:
        if not ps:
            return {"value": 0.0, "read": 0.0, "write": 0.0, "free": 0.0, "total": 0.0}
        usage = ps.disk_usage("/" if not IS_WINDOWS else "C:\\")
        read = write = 0.0
        try:
            counters = ps.disk_io_counters()
            if counters and self._last_disk is not None:
                read = max(0.0, (counters.read_bytes - self._last_disk.read_bytes) / dt / 1048576)
                write = max(0.0, (counters.write_bytes - self._last_disk.write_bytes) / dt / 1048576)
            self._last_disk = counters
        except (RuntimeError, AttributeError):
            pass
        return {"value": usage.percent, "read": round(read, 1), "write": round(write, 1),
                "free": round(usage.free / 1e9, 1), "total": round(usage.total / 1e9, 1)}

    def _gpu(self) -> Optional[float]:
        now = time.monotonic()
        if now - self._gpu_at < 3:
            return self._gpu_cache
        self._gpu_at = now
        value = None
        try:
            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            result = subprocess.run(
                ["nvidia-smi", "--query-gpu=utilization.gpu,temperature.gpu",
                 "--format=csv,noheader,nounits"],
                capture_output=True, text=True, timeout=2, creationflags=flags)
            if result.returncode == 0 and result.stdout.strip():
                parts = result.stdout.strip().splitlines()[0].split(",")
                value = float(parts[0].strip())
                if len(parts) > 1 and self._temp_cache is None:
                    try:
                        self._temp_cache = float(parts[1].strip())
                    except ValueError:
                        pass
        except (OSError, subprocess.SubprocessError, ValueError):
            value = None
        if value is None:
            out = _run_powershell(
                "(Get-CimInstance -Namespace root/cimv2 -ClassName Win32_PerfFormattedData_GPUPerformanceCounters_GPUEngine "
                "| Measure-Object -Property UtilizationPercentage -Sum).Sum", timeout=3)
            try:
                value = round(float(out), 1) if out else None
            except ValueError:
                value = None
        self._gpu_cache = value
        return value

    def _temperature(self) -> Optional[float]:
        now = time.monotonic()
        if now - self._temp_at < 5:
            return self._temp_cache
        self._temp_at = now
        value = self._temp_cache
        if value is None:
            out = _run_powershell(
                "$t=(Get-CimInstance -Namespace root/WMI -ClassName MSAcpi_ThermalZoneTemperature "
                "-ErrorAction SilentlyContinue | Select-Object -First 1).CurrentTemperature; "
                "if($t){[math]::Round(($t/10)-273.15,1)}", timeout=4)
            try:
                value = float(out) if out else None
            except ValueError:
                value = None
        self._temp_cache = value
        return value


class HudWatcher:
    """Sorveglia volume, luminosita' e batteria; emette solo al cambiamento (nessun tasto intercettato)."""

    def __init__(self, on_event: Optional[Callable[[Dict], None]] = None):
        self.on_event = on_event
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._volume = None
        self._brightness = None
        self._battery = None
        self._charging = None
        self._endpoint = None

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="AykoNotchHud", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=2)
            self._thread = None

    def _emit(self, kind: str, value: float, **extra) -> None:
        if self.on_event:
            self.on_event({"kind": kind, "value": round(float(value)), **extra})

    def _loop(self) -> None:
        tick = 0
        while not self._stop.is_set():
            try:
                self._poll_volume()
                if tick % 2 == 0:
                    self._poll_brightness()
                if tick % 8 == 0:
                    self._poll_battery()
            except Exception as exc:  # pragma: no cover
                logger.debug("HUD poll: %s", exc)
            tick += 1
            self._stop.wait(0.4)

    def _poll_volume(self) -> None:
        if not IS_WINDOWS:
            return
        try:
            if self._endpoint is None:
                from pycaw.pycaw import AudioUtilities
                self._endpoint = AudioUtilities.GetSpeakers().EndpointVolume
            value = float(self._endpoint.GetMasterVolumeLevelScalar()) * 100
            muted = bool(self._endpoint.GetMute())
            if self._volume is None or abs(value - self._volume) >= 1 or muted != getattr(self, "_muted", None):
                self._volume = value
                self._muted = muted
                self._emit("volume", value, muted=muted)
        except Exception:
            self._endpoint = None

    def _poll_brightness(self) -> None:
        out = _run_powershell(
            "(Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightness "
            "-ErrorAction SilentlyContinue | Select-Object -First 1).CurrentBrightness", timeout=3)
        if not out:
            return
        try:
            value = float(out)
        except ValueError:
            return
        if self._brightness is None or abs(value - self._brightness) >= 1:
            self._brightness = value
            self._emit("brightness", value)

    def _poll_battery(self) -> None:
        try:
            import psutil
            battery = psutil.sensors_battery()
        except (ImportError, AttributeError):
            battery = None
        if battery is None:
            return
        value = float(battery.percent)
        charging = bool(battery.power_plugged)
        if (self._battery is None or abs(value - self._battery) >= 1
                or charging != self._charging):
            self._battery = value
            self._charging = charging
            self._emit("battery", value, charging=charging)
