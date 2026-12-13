"""Test dei moduli AykoNotch che non richiedono Qt (protocollo, impostazioni, canale, agenti)."""

import json
import socket
import urllib.error
import urllib.request
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest

from notch import protocol, settings, shelf
from notch.agents import models
from notch.agents.reducer import NeedsYou, TurnFinished
from notch.agents.store import AgentStore
from notch.calendar import IcsService, ReminderStore
from notch.channel_server import ChannelServer
from notch.launcher.search import AppEntry, fold, ranked
from notch.notifications import BannerQueue, NotificationInbox


def note(item_id="a", level="active", banner="temporary", duration=5.0):
    return protocol.ChannelNotification(id=item_id, title=item_id, level=level,
                                        banner=banner, duration=duration)


# ------------------------------------------------------------------ protocollo

def test_decode_v2_valido_e_clamp_durata():
    raw = json.dumps({"title": "Build", "level": "time-sensitive", "duration": 99999,
                      "actions": [{"title": "Apri", "url": "https://example.com"}]}).encode()
    decoded = protocol.decode_v2(raw)
    assert decoded.title == "Build"
    assert decoded.level == "time-sensitive"
    assert decoded.duration == protocol.DURATION_RANGE[1]
    assert decoded.actions[0].url == "https://example.com"


def test_decode_v2_rifiuta_livelli_e_campi_invalidi():
    with pytest.raises(protocol.PayloadError) as err:
        protocol.decode_v2(b'{"title":"x","level":"nope"}')
    assert err.value.code == "unknown_level"
    with pytest.raises(protocol.PayloadError) as err:
        protocol.decode_v2(b'{"title":"x","open":{"url":"a","app":"b"}}')
    assert err.value.code == "invalid_open"
    with pytest.raises(protocol.PayloadError):
        protocol.decode_v2(b"[]")


def test_decode_v1_sticky_e_azione():
    decoded = protocol.decode_v1(json.dumps({
        "title": "Promemoria", "sticky": True, "action": {"title": "Vedi", "url": "https://x"}}).encode())
    assert decoded.banner == "until_seen"
    assert decoded.actions[0].title == "Vedi"


# ------------------------------------------------------------------ impostazioni

def test_settings_normalizza_e_nasconde_token():
    data = settings.normalize({"channel": {"port": 80, "token": "secret"}, "hud": {"ttl_ms": 10},
                               "language": "fr", "shape": "x", "calendar": {"ics_sources": ["a", 3]}})
    assert data["channel"]["port"] == 1024
    assert data["hud"]["ttl_ms"] == 400
    assert data["language"] == "it" and data["shape"] == "notch"
    assert data["calendar"]["ics_sources"] == ["a"]
    public = settings.public(data)
    assert "token" not in public["channel"] and public["channel"]["token_set"] is True


def test_parse_hotkey():
    assert settings.parse_hotkey("Alt+Shift+Space") == (0x0005, 0x20)
    assert settings.parse_hotkey("ctrl+f12") == (0x0002, 0x7B)
    assert settings.parse_hotkey("space") is None
    assert settings.parse_hotkey("alt+nonesiste") is None


# ------------------------------------------------------------------ inbox e banner

def test_inbox_sostituisce_per_id_e_persiste(tmp_path):
    path = tmp_path / "inbox.json"
    inbox = NotificationInbox(path=path)
    inbox.put(note("a"))
    inbox.put(note("b"))
    inbox.put(note("a", level="time-sensitive"))
    assert len(inbox) == 2 and inbox.get("a").level == "time-sensitive"
    inbox.mark_read("a")
    assert inbox.unread_count() == 1
    reloaded = NotificationInbox(path=path)
    assert len(reloaded) == 2 and reloaded.get("a").read is True
    assert reloaded.withdraw("b") and reloaded.get("b") is None


def test_banner_priorita_scadenza_e_sticky():
    clock = [100.0]
    queue = BannerQueue(clock=lambda: clock[0])
    assert queue.enqueue(note("a")) is True
    assert queue.enqueue(note("passive", level="passive")) is False
    assert queue.enqueue(note("b")) is False
    assert [n.id for n in queue.waiting()] == ["b"]
    assert queue.enqueue(note("urgent", level="time-sensitive")) is True
    assert queue.current().id == "urgent"
    assert [n.id for n in queue.waiting()] == ["b", "a"]

    clock[0] += 6
    assert queue.tick().id == "b"
    clock[0] += 6
    assert queue.tick().id == "a"

    sticky = BannerQueue(clock=lambda: clock[0])
    sticky.enqueue(note("s", banner="until_seen"))
    sticky.mark_seen()
    assert sticky.current().sticky is False


# ------------------------------------------------------------------ agenti

def envelope(kind, agent=models.AgentKind.CLAUDE, session="s1", **event):
    return models.AgentEnvelope(agent=agent, session_id=session, event=models.AgentEvent(kind, **event))


def test_store_agente_ciclo_completo():
    store = AgentStore()
    store.apply(envelope(models.AgentEventKind.PROMPT_SUBMITTED), now=100)
    session = store.get("claude-code:s1")
    assert session.phase.kind == models.PhaseKind.WORKING

    effects = store.apply(envelope(models.AgentEventKind.PERMISSION_REQUESTED, tool="Bash"), now=101)
    assert session.phase.kind == models.PhaseKind.WAITING
    assert any(isinstance(e, NeedsYou) for e in effects)

    store.apply(envelope(models.AgentEventKind.TOOL_FINISHED, tool="Bash"), now=102)
    assert session.phase.kind == models.PhaseKind.WORKING
    effects = store.apply(envelope(models.AgentEventKind.TURN_ENDED), now=110)
    assert session.phase.kind == models.PhaseKind.IDLE
    assert any(isinstance(e, TurnFinished) for e in effects)

    store.apply(envelope(models.AgentEventKind.SESSION_ENDED), now=111)
    assert store.get("claude-code:s1") is None


# ------------------------------------------------------------------ shelf

def test_shelf_aggiunge_deduplica_e_persiste(tmp_path):
    image = tmp_path / "foto.png"
    image.write_bytes(b"x")
    archive = tmp_path / "backup.zip"
    archive.write_bytes(b"x")
    store = shelf.ShelfStore(path=tmp_path / "shelf.json", max_items=2)
    added = store.add_paths([str(image), str(image), str(archive), str(tmp_path / "manca.txt")])
    assert [item.name for item in added] == ["foto.png", "backup.zip"]
    assert added[0].kind == "image" and added[1].kind == "archive"
    assert len(store.add_paths([str(tmp_path / "altro.py")])) == 0
    reloaded = shelf.ShelfStore(path=tmp_path / "shelf.json")
    assert len(reloaded.items()) == 2


# ------------------------------------------------------------------ calendario e promemoria

def test_calendario_legge_ics_locale(tmp_path):
    pytest.importorskip("icalendar")
    ics = tmp_path / "cal.ics"
    ics.write_text("""BEGIN:VCALENDAR\nVERSION:2.0\nBEGIN:VEVENT\nUID:abc\nDTSTART;VALUE=DATE:20261215\nSUMMARY:Revisione\nEND:VEVENT\nEND:VCALENDAR\n""",
                   encoding="utf-8")
    service = IcsService([str(ics)])
    events = service.events(date(2026, 12, 1), date(2026, 12, 31), force=True)
    assert len(events) == 1 and events[0].title == "Revisione" and events[0].all_day


def test_promemoria_scaduto_una_sola_volta(tmp_path):
    store = ReminderStore(tmp_path / "reminders.db")
    due = (datetime.now() - timedelta(seconds=30)).replace(microsecond=0).isoformat()
    item = store.add("Pagare", due)
    assert store.list()[0]["title"] == "Pagare"
    assert [r["id"] for r in store.due_now()] == [item["id"]]
    assert store.due_now() == []
    assert store.toggle(item["id"]) and store.list()[0]["done"] is True
    assert store.delete(item["id"]) and store.list() == []


# ------------------------------------------------------------------ launcher

def test_launcher_ricerca_fuzzy_multicriterio():
    apps = [AppEntry("chrome", "Google Chrome", "chrome.lnk", keywords="browser web"),
            AppEntry("calc", "Calcolatrice", "calc.exe"),
            AppEntry("code", "Visual Studio Code", "code.exe", keywords="editor")]
    assert fold("Café") == "cafe"
    assert ranked(apps, "chr")[0].id == "chrome"
    assert ranked(apps, "calcolatrice")[0].id == "calc"
    assert ranked(apps, "editor")[0].id == "code"
    assert ranked(apps, "") == []


# ------------------------------------------------------------------ canale HTTP

def _free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def test_canale_autenticazione_e_notifica():
    port, seen = _free_port(), []
    server = ChannelServer(port=port, token="t0ken", on_notification=seen.append)
    assert server.start()
    try:
        url = f"http://127.0.0.1:{port}/v2/notifications"
        body = json.dumps({"title": "Build ok"}).encode()
        request = urllib.request.Request(url, data=body, method="POST",
                                         headers={"Authorization": "Bearer t0ken",
                                                  "Content-Type": "application/json"})
        with urllib.request.urlopen(request, timeout=5) as response:
            assert response.status == 202
        assert seen and seen[0].title == "Build ok"

        bad = urllib.request.Request(url, data=body, method="POST",
                                     headers={"Authorization": "Bearer no",
                                              "Content-Type": "application/json"})
        with pytest.raises(urllib.error.HTTPError) as err:
            urllib.request.urlopen(bad, timeout=5)
        assert err.value.code == 401
    finally:
        server.stop()
