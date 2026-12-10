# Percorso: tests/unit/test_fallback_interpreter.py
"""Tests for the deterministic fallback interpreter."""

import pytest

from core.fallback_interpreter import interpret_rules


@pytest.mark.parametrize(
    "text, expected",
    [
        ("open chrome", ("open_app", {"app": "chrome"})),
        ("Apri Spotify.", ("open_app", {"app": "spotify"})),
        ("apri youtube.com", ("open_url", {"url": "youtube.com"})),
        ("open url github.com", ("open_url", {"url": "github.com"})),
        ("chiudi discord", ("close_app", {"app": "discord"})),
        ("close notepad", ("close_app", {"app": "notepad"})),
        ("che ora è", ("system_info", {"type": "time"})),
        ("what time is it", ("system_info", {"type": "time"})),
        ("che giorno è", ("system_info", {"type": "date"})),
        ("uso della CPU", ("system_info", {"type": "cpu"})),
        ("batteria", ("system_info", {"type": "battery"})),
        ("volume 80", ("volume_control", {"level": 80})),
        ("imposta volume a 30%", ("volume_control", {"level": 30})),
        ("volume 250", ("volume_control", {"level": 100})),
        ("mute", ("volume_control", {"level": 0})),
        ("cerca python tutorial", ("web_search", {"query": "python tutorial"})),
        ("search for c++ news", ("web_search", {"query": "c++ news"})),
        ("cosa ho fatto", ("memory", {"query": "recent"})),
        ("statistiche comandi", ("memory", {"query": "stats"})),
        ("cosa posso dire", ("suggest", {"query": "help"})),
        ("what's on my screen", ("context_awareness", {"question": "what's on my screen"})),
        ("any unread emails", ("google", {"action": "inbox", "count": 5, "unread_only": True})),
        ("email non lette", ("google", {"action": "inbox", "count": 5, "unread_only": True})),
        ("what's on my calendar tomorrow", ("google", {"action": "today", "date": "tomorrow"})),
        ("agenda di oggi", ("google", {"action": "today", "date": "today"})),
        ("google status", ("google", {"action": "status"})),
    ],
)
def test_known_phrases(text, expected):
    assert interpret_rules(text) == expected


@pytest.mark.parametrize("text", ["", "   ", None, "raccontami una barzelletta", "test command"])
def test_unrecognized_text_is_unknown(text):
    assert interpret_rules(text) == ("unknown", {})


def test_returned_args_are_independent_copies():
    first = interpret_rules("che ora è")
    first[1]["type"] = "mutated"
    assert interpret_rules("che ora è")[1] == {"type": "time"}
