# Percorso: tests/unit/test_core_state.py
"""Tests for the core's real-state wiring: LLM, TTS, microphone and input preemption."""

from core.core import AYKOCore


class FakeLLM:
    status, is_ready, last_source = "ready", True, "llm"

    def __init__(self, result=("noop", {})):
        self.result, self.listener = result, None

    def set_status_listener(self, cb):
        self.listener = cb

    def interpret(self, text):
        return self.result


class FakeParser:
    def parse(self, intent, args):
        return intent, args


class FakeExecutor:
    def __init__(self, fn):
        self.fn = fn

    def execute(self, tool, args, state):
        return self.fn(tool, args, state)

    def get_tool(self, name):
        return None


class FakeTTS:
    def __init__(self):
        self.spoken, self.stops, self.start_cb, self.end_cb = [], 0, None, None

    def set_listeners(self, on_start=None, on_end=None):
        self.start_cb, self.end_cb = on_start, on_end

    def speak(self, text, **kw):
        self.spoken.append(text)

    def stop(self):
        self.stops += 1


class FakeAudio:
    def __init__(self):
        self.muted = []

    def set_muted(self, v):
        self.muted.append(v)

    def stop(self):
        pass


class Silent:
    """Segnale finto: connect() è un no-op."""
    def connect(self, *_):
        pass


def make_core(llm=None, tts=None, audio=None, fn=lambda t, a, s: {"success": True, "result": "ok", "state_updates": None, "log": ""}):
    if audio is not None:
        for name in ("command_detected",):
            setattr(audio, name, Silent())
    core = AYKOCore(llm=llm, tts=tts, audio=audio)
    core._parser, core._executor = FakeParser(), FakeExecutor(fn)
    return core


def test_llm_status_changes_reach_the_system_state():
    llm = FakeLLM()
    core = make_core(llm=llm)
    changes = []
    core.state_changed.connect(changes.append)
    assert core.get_state()["llm"] == "ready"
    llm.listener("offline")
    assert core.get_state()["llm"] == "offline"
    assert changes[-1]["llm"] == "offline"


def test_processing_flag_is_true_only_while_executing():
    seen = {}

    def fn(tool, args, state):
        seen["during"] = core.get_state()["processing"]
        return {"success": True, "result": "ok", "state_updates": None, "log": ""}

    core = make_core(llm=FakeLLM(), fn=fn)
    core.execute_command("fai qualcosa")
    assert seen["during"] is True
    assert core.get_state()["processing"] is False


def test_unrecognized_command_hints_that_ollama_is_offline():
    llm = FakeLLM(result=("unknown", {}))
    llm.status = "offline"
    core = make_core(llm=llm)
    result = core.execute_command("qualcosa")
    assert result["success"] is False
    assert result["result"] == "Comando non riconosciuto (LLM non raggiungibile: avvia Ollama)"


def test_failed_tool_never_updates_context_and_cannot_mutate_it():
    def fn(tool, args, state):
        state["context"]["leak"] = True
        return {"success": False, "result": "no", "state_updates": {"x": 1}, "log": ""}

    core = make_core(llm=FakeLLM(), fn=fn)
    core.context = {"keep": 1}
    core.execute_command("go")
    assert core.context == {"keep": 1}


def test_successful_tool_updates_are_committed():
    core = make_core(llm=FakeLLM(), fn=lambda t, a, s: {"success": True, "result": "ok", "state_updates": {"x": 1}, "log": ""})
    core.execute_command("go")
    assert core.context == {"x": 1}


def test_new_input_stops_current_speech():
    tts = FakeTTS()
    core = make_core(tts=tts)
    core._dispatch("ciao")
    assert tts.stops == 1


def test_tts_events_mute_microphone_and_set_speaking_state():
    tts, audio = FakeTTS(), FakeAudio()
    core = make_core(tts=tts, audio=audio)
    tts.start_cb()
    assert core.get_state()["speaking"] is True and audio.muted == [True]
    tts.end_cb()
    assert core.get_state()["speaking"] is False and audio.muted == [True, False]


def test_speech_is_a_short_first_line():
    long_line = "parola " * 100
    text = AYKOCore._build_feedback({"success": True, "result": f"{long_line}\nseconda riga"})
    assert "\n" not in text and len(text) <= 201 and text.endswith("…")
    assert AYKOCore._build_feedback({"success": True, "result": "uno\ndue"}) == "uno"
    assert AYKOCore._build_feedback({"success": True, "result": "x", "speech": "dedicata"}) == "dedicata"
    assert AYKOCore._build_feedback({"success": False, "result": "boom"}).endswith("boom")
