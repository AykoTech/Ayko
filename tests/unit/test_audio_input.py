# Percorso: tests/unit/test_audio_input.py
"""Tests for wake-word handling, mute and loop bookkeeping (no microphone needed)."""

import time

import pytest
from PyQt6.QtCore import QCoreApplication

from core import audio_input
from core.audio_input import AudioInputManager


@pytest.fixture
def mgr(tmp_path):
    m = AudioInputManager(model_path=tmp_path / "missing-model")
    log = []
    m.command_detected.connect(lambda t: log.append(("cmd", t)))
    m.listening_started.connect(lambda: log.append("wake"))
    m.listening_stopped.connect(lambda: log.append("wake_end"))
    m.log = log
    return m


def test_wake_word_with_command_in_same_phrase(mgr):
    mgr._process_text("Ayko apri chrome")
    assert mgr.log == ["wake", ("cmd", "apri chrome"), "wake_end"]


def test_wake_word_alone_opens_a_command_window(mgr):
    mgr._process_text("ayko")
    assert mgr.log == ["wake"]
    mgr._process_text("che ora è")
    assert mgr.log == ["wake", ("cmd", "che ora è"), "wake_end"]
    mgr._process_text("rumore di fondo")
    assert mgr.log[-1] == "wake_end" and len(mgr.log) == 3


def test_speech_without_wake_word_is_ignored(mgr):
    mgr._process_text("apri chrome")
    assert mgr.log == []


def test_command_window_expires(mgr):
    mgr._process_text("ayko")
    mgr._awaiting_until = time.monotonic() - 1
    mgr._expire_wake_window()
    mgr._process_text("che ora è")
    assert mgr.log == ["wake", "wake_end"]


def test_late_command_after_expiry_is_dropped(mgr):
    mgr._process_text("ayko")
    mgr._awaiting_until = time.monotonic() - 1
    mgr._process_text("che ora è")
    assert ("cmd", "che ora è") not in mgr.log
    assert mgr.log[-1] == "wake_end"


def test_set_muted_toggles_flag(mgr):
    assert not mgr._muted.is_set()
    mgr.set_muted(True)
    assert mgr._muted.is_set()
    mgr.set_muted(False)
    assert not mgr._muted.is_set()


def test_start_without_model_does_nothing(mgr):
    mgr.start()
    assert mgr.is_listening is False and mgr._thread is None


def test_loop_reports_open_failure_and_closes_cleanly(mgr, monkeypatch):
    class Boom:
        def __init__(self, **kw):
            raise OSError("no input device")

    mgr.model_loaded = True
    mgr.recognizer = type("R", (), {"Reset": lambda self: None})()
    events = []
    mgr.stream_started.connect(lambda: events.append("started"))
    mgr.stream_stopped.connect(lambda r: events.append(("stopped", r)))
    monkeypatch.setattr(audio_input.sd, "RawInputStream", Boom, raising=False)
    app = QCoreApplication.instance() or QCoreApplication([])
    mgr.start()
    mgr._thread.join(timeout=2)
    app.processEvents()  # i segnali emessi dal thread audio sono consegnati dal loop eventi
    assert events == [("stopped", "no input device")]
    assert mgr.is_listening is False
