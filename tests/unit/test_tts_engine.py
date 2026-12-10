# Percorso: tests/unit/test_tts_engine.py
"""Tests for the single-worker TTS engine (no audio hardware needed)."""

import threading
import time

from core.tts_engine import MAX_QUEUE, TTSEngine


class FakeEngine:
    """Simula pyttsx3: eventi per parola, stop() dal callback, errore su loop concorrente."""

    def __init__(self, word_delay=0.005, fail_once=False):
        self.word_delay = word_delay
        self.fail_once = fail_once
        self.said, self.errors, self.props = [], [], {}
        self.running, self._stop, self._text, self._cb = False, False, "", None

    def setProperty(self, key, value):
        self.props[key] = value

    def connect(self, name, cb):
        self._cb = cb

    def say(self, text):
        self._text = text

    def stop(self):
        self._stop = True

    def endLoop(self):
        self.running = False

    def runAndWait(self):
        if self.fail_once:
            self.fail_once = False
            raise RuntimeError("run loop already started")
        if self.running:
            self.errors.append("concurrent runAndWait")
            raise RuntimeError("run loop already started")
        self.running, self._stop = True, False
        try:
            for word in self._text.split():
                if self._cb:
                    self._cb("utt", 0, len(word))
                if self._stop:
                    return
                time.sleep(self.word_delay)
            self.said.append(self._text)
        finally:
            self.running = False


def wait_until(cond, timeout=3.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.005)
    return cond()


def make(engine=None, **kw):
    engine = engine or FakeEngine()
    return TTSEngine(engine_factory=lambda: engine, **kw), engine


def test_calls_are_serialized_in_order_without_concurrent_loops():
    tts, eng = make()
    for t in ("uno", "due", "tre"):
        assert tts.speak(t) is True
    assert wait_until(lambda: len(eng.said) == 3)
    assert eng.said == ["uno", "due", "tre"]
    assert eng.errors == []
    tts.shutdown()


def test_parallel_callers_never_start_two_loops():
    tts, eng = make()
    threads = [threading.Thread(target=tts.speak, args=(f"frase {i}",)) for i in range(6)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert wait_until(lambda: len(eng.said) == 6)
    assert eng.errors == []
    tts.shutdown()


def test_stop_interrupts_current_utterance_and_clears_queue():
    started, ended = threading.Event(), threading.Event()
    tts, eng = make(FakeEngine(word_delay=0.02))
    tts.set_listeners(on_start=started.set, on_end=ended.set)
    tts.speak(" ".join(["parola"] * 100))
    tts.speak("coda che non deve essere detta")
    assert started.wait(2)
    tts.stop()
    assert ended.wait(2)
    assert eng.said == []
    assert tts.is_speaking is False
    tts.speak("nuova frase")
    assert wait_until(lambda: eng.said == ["nuova frase"])
    tts.shutdown()


def test_listeners_fire_once_per_speaking_cycle():
    events = []
    tts, eng = make()
    tts.set_listeners(on_start=lambda: events.append("start"), on_end=lambda: events.append("end"))
    tts.speak("uno due")
    tts.speak("tre quattro")
    assert wait_until(lambda: len(eng.said) == 2 and "end" in events)
    assert events == ["start", "end"]
    tts.shutdown()


def test_stop_between_utterances_still_reports_end():
    ended = threading.Event()
    tts, eng = make(FakeEngine(word_delay=0.01))
    tts.set_listeners(on_end=ended.set)
    tts.speak("prima frase breve")
    tts.speak("seconda")
    assert wait_until(lambda: len(eng.said) >= 1)
    tts.stop()
    assert ended.wait(2)
    assert wait_until(lambda: tts.is_speaking is False)
    tts.shutdown()


def test_recovers_from_run_loop_already_started():
    tts, eng = make(FakeEngine(fail_once=True))
    tts.speak("ciao mondo")
    assert wait_until(lambda: eng.said == ["ciao mondo"])
    tts.shutdown()


def test_unavailable_engine_degrades_silently():
    def broken():
        raise OSError("no audio device")

    tts = TTSEngine(engine_factory=broken)
    assert tts.available is False
    assert tts.speak("ciao") is False
    tts.stop()
    tts.shutdown()


def test_queue_is_bounded():
    tts, eng = make(FakeEngine(word_delay=0.05))
    tts.speak(" ".join(["lunga"] * 50))
    for i in range(MAX_QUEUE + 5):
        tts.speak(f"frase {i}")
    with tts._cv:
        assert len(tts._pending) <= MAX_QUEUE
    tts.stop()
    tts.shutdown()


def test_text_is_cleaned_and_mood_changes_rate():
    tts, eng = make(rate=150)
    tts.speak("riga uno\nriga due", mood={"rate": 1.3})
    assert wait_until(lambda: eng.said == ["riga uno. riga due"])
    assert eng.props["rate"] == 195
    assert tts.speak("   ") is False
    assert tts.speak(None) is False
    tts.shutdown()
