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


# ---- conferma azioni distruttive ----

class Recorder:
    def __init__(self):
        self.calls = []

    def __call__(self, tool, args, state):
        self.calls.append((tool, dict(args)))
        return {"success": True, "result": "eseguito", "state_updates": None, "log": ""}


def confirm_core(intent=("close_app", {"app": "chrome"})):
    rec = Recorder()
    return make_core(llm=FakeLLM(result=intent), fn=rec), rec


def test_destructive_tool_asks_before_executing():
    core, rec = confirm_core()
    result = core.execute_command("chiudi chrome")
    assert result["needs_confirmation"] is True
    assert result["result"] == "Vuoi chiudere chrome? Di' sì o no."
    assert rec.calls == []
    assert core.get_state()["confirm"] == result["result"]
    assert core.get_state()["phase"] == "confirm"


def test_yes_executes_the_pending_action_without_llm():
    core, rec = confirm_core()
    core.execute_command("chiudi chrome")
    core.llm.result = ("unknown", {})                # l'LLM non deve essere interpellato
    result = core.execute_command("Sì.")
    assert rec.calls == [("close_app", {"app": "chrome"})]
    assert result["success"] is True and core.get_state()["confirm"] == ""


def test_no_cancels_the_pending_action():
    core, rec = confirm_core()
    core.execute_command("chiudi chrome")
    result = core.execute_command("no")
    assert result["result"] == "Annullato." and rec.calls == []
    assert core.get_state()["confirm"] == ""


def test_unrelated_input_drops_the_pending_action():
    core, rec = confirm_core()
    core.execute_command("chiudi chrome")
    core.llm.result = ("system_info", {"type": "time"})
    core.execute_command("che ora è")
    core.llm.result = ("unknown", {})
    core.execute_command("sì")
    assert rec.calls == [("system_info", {"type": "time"})]


def test_ui_confirmed_command_skips_the_question():
    core, rec = confirm_core()
    result = core.execute_command("chiudi chrome", confirmed=True)
    assert "needs_confirmation" not in result and rec.calls == [("close_app", {"app": "chrome"})]


def test_memory_clear_requires_confirmation_but_recent_does_not():
    core, rec = confirm_core(("memory", {"query": "clear"}))
    assert core.execute_command("cancella storico")["needs_confirmation"] is True
    core.llm.result = ("memory", {"query": "recent"})
    assert "needs_confirmation" not in core.execute_command("cosa ho fatto")
    assert rec.calls == [("memory", {"query": "recent"})]


def test_pending_confirmation_expires(monkeypatch):
    import time
    from core import core as core_module

    monkeypatch.setattr(core_module, "CONFIRM_TTL_S", 0.05)
    core, rec = confirm_core()
    core.execute_command("chiudi chrome")
    time.sleep(0.2)
    assert core.get_state()["confirm"] == ""
    core.llm.result = ("unknown", {})
    core.execute_command("sì")
    assert rec.calls == []


def test_asking_for_confirmation_is_not_recorded_in_history():
    class Mem:
        def __init__(self):
            self.rows = []

        def add_command(self, *a):
            self.rows.append(a)

    mem = Mem()
    core, rec = confirm_core()
    core.memory = mem
    core.execute_command("chiudi chrome")
    assert mem.rows == []
    core.execute_command("sì")
    assert len(mem.rows) == 1


# ---- coda comandi ----

def wait_until(cond, timeout=3.0):
    import time
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.005)
    return cond()


def test_commands_run_one_at_a_time_in_arrival_order():
    tts = FakeTTS()

    class Echo(FakeLLM):
        def interpret(self, text):
            return ("noop", {"n": text})

    core = make_core(llm=Echo(), tts=tts,
                     fn=lambda t, a, s: {"success": True, "result": "fatto " + a["n"], "state_updates": None, "log": ""})
    for n in ("uno", "due", "tre"):
        core.process_text_command(n)
    assert wait_until(lambda: len(tts.spoken) == 3)
    assert tts.spoken == ["fatto uno", "fatto due", "fatto tre"]
    core.shutdown()


def test_queue_overflow_reports_an_error_instead_of_growing():
    import threading
    from core.core import MAX_QUEUED_COMMANDS

    gate, errors = threading.Event(), []

    def slow(tool, args, state):
        gate.wait(3)
        return {"success": True, "result": "ok", "state_updates": None, "log": ""}

    core = make_core(llm=FakeLLM(result=("noop", {})), fn=slow)
    core.error_occurred.connect(errors.append)
    for i in range(MAX_QUEUED_COMMANDS + 4):
        core.process_text_command(f"cmd {i}")
    gate.set()
    assert any("coda" in e for e in errors)
    core.shutdown()


# ---- avvisi da transizioni di stato ----

def test_llm_going_offline_and_back_posts_notices():
    llm = FakeLLM()
    core = make_core(llm=llm)
    seen = []
    core.notices.subscribe(seen.append)
    llm.listener("offline")
    llm.listener("ready")
    assert [n.title for n in seen] == ["Ollama non raggiungibile", "LLM di nuovo disponibile"]
    assert seen[0].level == "warn"


def test_microphone_error_posts_a_warning_once():
    core = make_core()
    seen = []
    core.notices.subscribe(seen.append)
    core.system.update(error="Microfono: no input device")
    core.system.update(error="Microfono: no input device")
    assert [n.title for n in seen] == ["Microfono non disponibile"]


def test_focus_mode_is_mirrored_in_state_and_filters_notices():
    llm = FakeLLM()
    core = make_core(llm=llm)
    seen = []
    core.notices.subscribe(seen.append)
    core.set_focus_mode(True)
    assert core.get_state()["focus"] is True
    llm.listener("offline")
    assert seen == []
    core.set_focus_mode(False)
    assert core.get_state()["focus"] is False
