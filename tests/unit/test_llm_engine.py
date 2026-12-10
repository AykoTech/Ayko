# Percorso: tests/unit/test_llm_engine.py
"""Tests for LLMEngine: health states, fallback and streaming (network mocked)."""

import json

import pytest
import requests

from core import llm_engine
from core.llm_engine import MODEL_MISSING, OFFLINE, READY, LLMEngine


class Resp:
    def __init__(self, payload=None, status=200, lines=None):
        self.status_code, self._payload, self._lines = status, payload, lines or []

    def json(self):
        return self._payload

    def iter_lines(self):
        return iter(self._lines)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def tags(*names):
    return Resp({"models": [{"name": n} for n in names]})


@pytest.fixture
def net(monkeypatch):
    """Rete finta: net.get / net.post sono sostituibili; conta le chiamate."""
    class Net:
        gets = posts = 0
        get = staticmethod(lambda *a, **k: tags("qwen3:1.7b"))
        post = staticmethod(lambda *a, **k: Resp({"response": "{}"}))

    def _get(*a, **k):
        Net.gets += 1
        return Net.get(*a, **k)

    def _post(*a, **k):
        Net.posts += 1
        return Net.post(*a, **k)

    monkeypatch.setattr(llm_engine.requests, "get", _get)
    monkeypatch.setattr(llm_engine.requests, "post", _post)
    return Net


def engine(**kw):
    return LLMEngine(monitor=False, **kw)


def refuse(*a, **k):
    raise requests.ConnectionError("refused")


def test_status_ready_missing_and_offline(net):
    e, seen = engine(), []
    e.set_status_listener(seen.append)
    assert e._check_health() == READY and e.is_ready
    net.get = staticmethod(lambda *a, **k: tags("altro:1b"))
    assert e._check_health() == MODEL_MISSING and not e.is_ready
    net.get = staticmethod(refuse)
    assert e._check_health() == OFFLINE
    assert seen == [READY, MODEL_MISSING, OFFLINE]


def test_interpret_uses_llm_when_ready(net):
    net.post = staticmethod(lambda *a, **k: Resp(
        {"response": 'noise {"intent": "open_app", "args": {"app": "youtube"}} noise'}))
    e = engine()
    e._check_health()
    assert e.interpret("open youtube") == ("open_app", {"app": "youtube"})
    assert e.last_source == "llm"


def test_interpret_falls_back_when_ollama_is_offline_without_posting(net):
    net.get = staticmethod(refuse)
    e = engine()
    assert e.interpret("apri chrome") == ("open_app", {"app": "chrome"})
    assert e.last_source == "fallback"
    assert net.posts == 0


def test_offline_checks_are_rate_limited(net):
    net.get = staticmethod(refuse)
    e = engine()
    for _ in range(5):
        e.interpret("qualcosa")
    assert net.gets == 1


def test_connection_error_during_request_marks_offline_and_falls_back(net):
    e = engine()
    e._check_health()
    net.post = staticmethod(refuse)
    assert e.interpret("che ora è") == ("system_info", {"type": "time"})
    assert e.status == OFFLINE and e.last_source == "fallback"


def test_unknown_or_invalid_llm_output_uses_rules(net):
    e = engine()
    e._check_health()
    net.post = staticmethod(lambda *a, **k: Resp({"response": "non è json"}))
    assert e.interpret("volume 40") == ("volume_control", {"level": 40})
    net.post = staticmethod(lambda *a, **k: Resp({"response": '{"intent": "unknown", "args": {}}'}))
    assert e.interpret("volume 40") == ("volume_control", {"level": 40})
    assert e.interpret("frase senza senso") == ("unknown", {})
    assert e.last_source == "none"


def test_http_error_from_llm_uses_rules(net):
    e = engine()
    e._check_health()
    net.post = staticmethod(lambda *a, **k: Resp(status=500))
    assert e.interpret("open firefox") == ("open_app", {"app": "firefox"})


def test_read_timeout_depends_on_warm_state():
    e = engine(timeout=30)
    assert e._read_timeout() >= 30
    e._warm = True
    assert e._read_timeout() == 10
    assert engine(timeout=5)._read_timeout() >= 30


def test_generate_streams_tokens(net):
    chunks = [json.dumps({"response": t, "done": False}).encode() for t in ("Ciao", " mondo")]
    chunks.append(json.dumps({"response": "", "done": True}).encode())
    net.post = staticmethod(lambda *a, **k: Resp(lines=chunks))
    e, tokens = engine(), []
    e._check_health()
    assert e.generate("saluta", on_token=tokens.append) == "Ciao mondo"
    assert tokens == ["Ciao", " mondo"]


def test_generate_returns_none_when_unavailable(net):
    net.get = staticmethod(refuse)
    e = engine()
    e._check_health()
    assert e.generate("saluta") is None
