# Percorso: src/notch/media.py
"""Media: SMTC di Windows (Spotify, YouTube Music nel browser, player locali), copertine,
colori adattivi, testi LRCLIB/.lrc e spettro WASAPI loopback.

Fuori da Windows, o senza winsdk, gira un provider demo deterministico: la UI resta provabile.
"""

from __future__ import annotations

import asyncio
import base64
import colorsys
import hashlib
import io
import logging
import math
import re
import sys
import threading
import time
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

logger = logging.getLogger("Notch.Media")

IS_WINDOWS = sys.platform == "win32"
MAX_ART_BYTES = 3 * 1024 * 1024


def _hues_from_bytes(data: bytes) -> Tuple[List[int], Optional[str]]:
    """Colori dominanti dalla copertina + data URL."""
    data_url = "data:image/png;base64," + base64.b64encode(data).decode("ascii") if data else None
    hues = [198, 286]
    try:
        from PIL import Image
        image = Image.open(io.BytesIO(data)).convert("RGB").resize((24, 24))
        pixels = list(image.getdata())
        if pixels:
            r = sum(p[0] for p in pixels) // len(pixels)
            g = sum(p[1] for p in pixels) // len(pixels)
            b = sum(p[2] for p in pixels) // len(pixels)
            h, s, v = colorsys.rgb_to_hsv(r / 255, g / 255, b / 255)
            h1 = int(h * 360)
            h2 = (h1 + 38) % 360
            hues = [h1, h2]
    except Exception:
        pass
    return hues, data_url


def _parse_lrc(text: str) -> List[List]:
    out: List[List] = []
    pattern = re.compile(r"\[(\d{1,2}):(\d{2})(?:[.:](\d{1,3}))?\]")
    for line in text.splitlines():
        stamps = list(pattern.finditer(line))
        if not stamps:
            continue
        content = pattern.sub("", line).strip()
        if not content:
            continue
        for match in stamps:
            seconds = int(match.group(1)) * 60 + int(match.group(2))
            frac = match.group(3)
            if frac:
                seconds += int(frac) / (10 ** len(frac))
            out.append([round(seconds, 2), content])
    out.sort(key=lambda item: item[0])
    return out


class LyricsService:
    """LRCLIB (online) con cache su disco; fallback ai file .lrc locali."""

    def __init__(self, cache_dir: Optional[Path] = None, online: bool = True):
        self.cache_dir = Path(cache_dir) if cache_dir else None
        self.online = online
        self._memory: Dict[str, List[List]] = {}
        if self.cache_dir:
            self.cache_dir.mkdir(parents=True, exist_ok=True)

    def lyrics(self, title: str, artist: str, album: str = "", duration: float = 0) -> List[List]:
        key = f"{title}|{artist}|{int(duration)}"
        if key in self._memory:
            return self._memory[key]
        local = self._local(title, artist)
        if local:
            self._memory[key] = local
            return local
        if not self.online:
            return []
        try:
            import requests
            response = requests.get("https://lrclib.net/api/get", timeout=5, params={
                "track_name": title, "artist_name": artist,
                "album_name": album or None, "duration": int(duration) or None})
            if response.status_code == 200:
                payload = response.json()
                text = payload.get("syncedLyrics") or ""
                parsed = _parse_lrc(text) if text else []
                if not parsed and payload.get("plainLyrics"):
                    parsed = [[0, line] for line in str(payload["plainLyrics"]).splitlines() if line.strip()]
                if parsed:
                    self._memory[key] = parsed
                    self._save_cache(key, parsed)
                    return parsed
        except Exception as exc:
            logger.debug("LRCLIB: %s", exc)
        self._memory[key] = []
        return []

    def _local(self, title: str, artist: str) -> List[List]:
        if not self.cache_dir:
            return []
        slug = re.sub(r"[^a-z0-9]+", "-", f"{artist}-{title}".lower()).strip("-")[:80]
        for path in (self.cache_dir / f"{slug}.lrc", self.cache_dir / f"{slug}.txt"):
            if path.exists():
                try:
                    text = path.read_text(encoding="utf-8", errors="replace")
                    parsed = _parse_lrc(text) if path.suffix == ".lrc" else [
                        [0, line] for line in text.splitlines() if line.strip()]
                    if parsed:
                        return parsed
                except OSError:
                    pass
        return []

    def _save_cache(self, key: str, lines: List[List]) -> None:
        if not self.cache_dir:
            return
        try:
            digest = hashlib.sha1(key.encode("utf-8")).hexdigest()[:16]
            text = "\n".join(f"[{int(t // 60):02d}:{t % 60:05.2f}] {line}" for t, line in lines)
            (self.cache_dir / f"{digest}.lrc").write_text(text, encoding="utf-8")
        except OSError:
            pass


class SpectrumCapture:
    """Loopback WASAPI: spettro normalizzato in bande logaritmiche. Fallback sintetico."""

    BANDS = 48

    def __init__(self, enabled: bool = True):
        self.enabled = enabled
        self._levels = [0.0] * self.BANDS
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._playing = False
        self._started = time.time()
        self._real = False

    def start(self) -> None:
        if not self.enabled or (self._thread and self._thread.is_alive()):
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="AykoNotchSpectrum", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=2)
            self._thread = None

    def set_playing(self, playing: bool) -> None:
        self._playing = bool(playing)

    def levels(self, count: int = BANDS) -> List[float]:
        with self._lock:
            source = list(self._levels)
        if count == len(source):
            return source
        return [source[min(len(source) - 1, int(i * len(source) / count))] for i in range(count)]

    def _loop(self) -> None:
        try:
            import numpy as np
            import soundcard as sc
            speaker = sc.default_speaker()
            microphone = sc.get_microphone(id=str(speaker.name), include_loopback=True)
            self._real = True
            with microphone.recorder(samplerate=48000, channels=1, blocksize=2048) as recorder:
                while not self._stop.is_set():
                    data = recorder.record(numframes=2048)
                    if data is None or len(data) == 0:
                        continue
                    samples = np.asarray(data)[:, 0]
                    spectrum = np.abs(np.fft.rfft(samples * np.hanning(len(samples))))
                    spectrum = spectrum[: len(spectrum) // 2]
                    bands = []
                    for index in range(self.BANDS):
                        low = int(len(spectrum) * (index / self.BANDS) ** 1.7)
                        high = max(low + 1, int(len(spectrum) * ((index + 1) / self.BANDS) ** 1.7))
                        value = float(np.mean(spectrum[low:high])) if high > low else 0.0
                        bands.append(min(1.0, value / 18.0))
                    self._smooth(bands)
        except Exception as exc:
            logger.debug("Loopback non disponibile: %s", exc)
            self._real = False
            self._synthetic()

    def _synthetic(self) -> None:
        while not self._stop.is_set():
            t = time.time() - self._started
            bands = []
            for i in range(self.BANDS):
                value = 0.0
                if self._playing:
                    value = (0.22 + 0.78 * abs(math.sin(t * (1.4 + i * 0.12) + i))
                             * (0.55 + 0.45 * math.sin(t * 0.8 + i * 0.4)))
                    value *= max(0.08, 1 - i / (self.BANDS * 1.4))
                bands.append(min(1.0, value))
            self._smooth(bands)
            self._stop.wait(1 / 30)

    def _smooth(self, bands: List[float]) -> None:
        with self._lock:
            for index, value in enumerate(bands[: self.BANDS]):
                self._levels[index] = self._levels[index] * 0.55 + value * 0.45


class MediaController:
    """Provider media: SMTC su Windows, demo altrove. Stato via callback."""

    def __init__(self, on_state: Optional[Callable[[Dict], None]] = None,
                 lyrics: Optional[LyricsService] = None, spectrum: Optional[SpectrumCapture] = None):
        self.on_state = on_state
        self.lyrics = lyrics
        self.spectrum = spectrum
        self._lock = threading.Lock()
        self._state: Optional[Dict] = None
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._session = None
        self._manager = None
        self._demo = not IS_WINDOWS
        self._demo_index = 0
        self._demo_pos = 0.0
        self._demo_playing = False
        self._demo_started = time.time()
        self._lyrics_key = ""

    # ---- ciclo ----

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="AykoNotchMedia", daemon=True)
        self._thread.start()
        if self.spectrum:
            self.spectrum.start()

    def stop(self) -> None:
        self._stop.set()
        if self._loop:
            try:
                self._loop.call_soon_threadsafe(self._loop.stop)
            except RuntimeError:
                pass
        if self._thread:
            self._thread.join(timeout=3)
            self._thread = None
        if self.spectrum:
            self.spectrum.stop()

    def state(self) -> Optional[Dict]:
        with self._lock:
            return dict(self._state) if self._state else None

    def command(self, name: str, arg=None) -> None:
        if self._demo or not self._loop or not self._session:
            self._demo_command(name, arg)
            return
        try:
            asyncio.run_coroutine_threadsafe(self._command(name, arg), self._loop)
        except RuntimeError:
            pass

    # ---- thread ----

    def _run(self) -> None:
        self._loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self._loop)
        try:
            self._loop.run_until_complete(self._main())
        except Exception as exc:  # pragma: no cover
            logger.warning("Media loop terminato: %s", exc)
        finally:
            try:
                self._loop.close()
            except Exception:
                pass

    async def _main(self) -> None:
        if not IS_WINDOWS:
            await self._demo_loop()
            return
        try:
            from winsdk.windows.media.control import \
                GlobalSystemMediaTransportControlsSessionManager as Manager
            self._manager = await Manager.request_async()
        except Exception as exc:
            logger.warning("SMTC non disponibile (%s): uso la demo", exc)
            self._demo = True
            await self._demo_loop()
            return
        while not self._stop.is_set():
            try:
                await self._poll()
            except Exception as exc:
                logger.debug("SMTC poll: %s", exc)
            await asyncio.sleep(0.8)

    async def _poll(self) -> None:
        session = self._manager.get_current_session()
        self._session = session
        if session is None:
            self._publish(None)
            return
        info = session.get_playback_info()
        status = getattr(info, "playback_status", None)
        playing = getattr(status, "name", str(status)) == "PLAYING"
        timeline = session.get_timeline_properties()
        position = float(getattr(timeline, "position", 0)) / 10_000_000
        duration = float(getattr(timeline, "end_time", 0)) / 10_000_000
        props = await session.try_get_media_properties_async()
        title = str(getattr(props, "title", "") or "")
        artist = str(getattr(props, "artist", "") or "")
        album = str(getattr(props, "album_title", "") or "")
        if not title:
            self._publish(None)
            return
        art, hues = None, [198, 286]
        try:
            thumb = getattr(props, "thumbnail", None)
            if thumb is not None:
                data = await self._thumbnail_bytes(thumb)
                if data:
                    hues, art = _hues_from_bytes(data)
        except Exception:
            pass
        source = str(getattr(session, "source_app_user_model_id", "") or "")
        await self._publish_track(title, artist, album, position, duration, playing, art, hues, source)

    async def _thumbnail_bytes(self, reference) -> Optional[bytes]:
        stream = await reference.open_read_async()
        size = int(stream.size)
        if size <= 0 or size > MAX_ART_BYTES:
            return None
        try:
            from winsdk.windows.storage.streams import Buffer, DataReader, InputStreamOptions
            buffer = Buffer(size)
            await stream.read_async(buffer, size, InputStreamOptions.NONE)
            reader = DataReader.from_buffer(buffer)
            return bytes(reader.read_bytes(size))
        except Exception:
            try:
                return bytes(stream)
            except Exception:
                return None

    async def _publish_track(self, title, artist, album, position, duration, playing,
                             art, hues, source) -> None:
        key = f"{title}|{artist}|{int(duration)}"
        lyrics: List[List] = []
        if self.lyrics:
            if key != self._lyrics_key:
                self._lyrics_key = key
                lyrics = await asyncio.get_event_loop().run_in_executor(
                    None, self.lyrics.lyrics, title, artist, album, duration)
            else:
                lyrics = self.lyrics._memory.get(key, [])  # cache calda
        state = {
            "track": {"title": title, "artist": artist, "album": album, "duration": duration,
                      "art": art, "hue": hues, "lyrics": lyrics},
            "playing": playing, "position": position, "duration": duration,
            "source": source, "provider": "smtc",
        }
        self._publish(state)
        if self.spectrum:
            self.spectrum.set_playing(playing)

    def _publish(self, state: Optional[Dict]) -> None:
        with self._lock:
            self._state = state
        if self.on_state:
            try:
                self.on_state(state)
            except Exception:
                logger.exception("Media callback")

    async def _command(self, name: str, arg) -> None:
        session = self._session
        if session is None:
            return
        try:
            if name in ("toggle", "play_pause"):
                await session.try_toggle_play_pause_async()
            elif name == "play":
                if not (session.get_playback_info().playback_status.name == "PLAYING"):
                    await session.try_toggle_play_pause_async()
            elif name == "pause":
                if session.get_playback_info().playback_status.name == "PLAYING":
                    await session.try_toggle_play_pause_async()
            elif name == "next":
                await session.try_skip_next_async()
            elif name == "prev":
                await session.try_skip_previous_async()
            elif name == "seek" and arg is not None:
                duration = float(self._state["duration"]) if self._state else 0
                await session.try_change_playback_position_async(int(float(arg) * duration * 10_000_000))
        except Exception as exc:
            logger.debug("Comando media %s: %s", name, exc)

    # ---- demo (Linux/test o SMTC assente) ----

    async def _demo_loop(self) -> None:
        tracks = [
            ("Neon Drift", "Aurora Vale", "Night Circuit", 214, [198, 286]),
            ("Soft Static", "Ilex Park", "Paper Weather", 187, [28, 330]),
            ("Glass Harbor", "Mareo", "Low Tide Club", 243, [160, 215]),
        ]
        while not self._stop.is_set():
            if self._demo_playing:
                self._demo_pos += 0.8
            title, artist, album, duration, hues = tracks[self._demo_index % len(tracks)]
            if self._demo_pos >= duration:
                self._demo_index += 1
                self._demo_pos = 0.0
                title, artist, album, duration, hues = tracks[self._demo_index % len(tracks)]
            self._publish({
                "track": {"title": title, "artist": artist, "album": album, "duration": duration,
                          "art": None, "hue": hues, "lyrics": []},
                "playing": self._demo_playing, "position": self._demo_pos,
                "duration": duration, "source": "Demo", "provider": "demo",
            })
            if self.spectrum:
                self.spectrum.set_playing(self._demo_playing)
            await asyncio.sleep(0.8)

    def _demo_command(self, name: str, arg=None) -> None:
        if name in ("toggle", "play_pause"):
            self._demo_playing = not self._demo_playing
        elif name == "play":
            self._demo_playing = True
        elif name == "pause":
            self._demo_playing = False
        elif name == "next":
            self._demo_index += 1
            self._demo_pos = 0.0
        elif name == "prev":
            self._demo_pos = 0.0
        elif name == "seek" and arg is not None:
            durations = (214, 187, 243)
            self._demo_pos = max(0.0, min(1.0, float(arg))) * durations[self._demo_index % 3]
