# Percorso: tests/unit/test_window_coordinator.py
"""Tests for Notch <-> Dashboard visibility coordination (no WebEngine needed)."""

import pytest
from PyQt6.QtCore import pyqtSignal
from PyQt6.QtGui import QGuiApplication
from PyQt6.QtWidgets import QApplication, QWidget

from ui import window_coordinator as wc
from ui.window_coordinator import ReportingWindow, WindowCoordinator


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


class FakeNotch(QWidget):
    windowRequested = pyqtSignal(str)

    def __init__(self):
        super().__init__()
        self.shows = self.hides = 0

    def show(self):
        self.shows += 1
        super().show()

    def hide(self):
        self.hides += 1
        super().hide()


class FakeDashboard(ReportingWindow):
    pass


@pytest.fixture
def setup(qapp):
    created = []

    def factory():
        d = FakeDashboard()
        created.append(d)
        return d

    notch = FakeNotch()
    coord = WindowCoordinator(notch, factory, start_with="notch")
    yield coord, notch, created
    for w in [notch, *created]:
        w.allow_close() if hasattr(w, "allow_close") else None
        w.hide()


def test_starts_with_notch_and_creates_dashboard_lazily(setup):
    coord, notch, created = setup
    coord.start()
    assert notch.isVisible() and created == []


def test_start_with_dashboard_hides_notch(qapp):
    notch, created = FakeNotch(), []
    coord = WindowCoordinator(notch, lambda: created.append(FakeDashboard()) or created[-1], start_with="dashboard")
    coord.start()
    assert created[0].isVisible() and not notch.isVisible()
    created[0].hide()


def test_dashboard_visible_hides_notch_and_hide_restores_it(setup):
    coord, notch, created = setup
    coord.start()
    coord.handle_request("show_dashboard")
    assert created[0].isVisible() and not notch.isVisible()
    coord.handle_request("hide_dashboard")
    assert not created[0].isVisible() and notch.isVisible()


def test_dashboard_is_created_once_and_sync_is_idempotent(setup):
    coord, notch, created = setup
    coord.start()
    for _ in range(3):
        coord.handle_request("show_dashboard")
    assert len(created) == 1
    assert notch.hides == 1       # nessun loop: una sola chiusura del notch


def test_closing_dashboard_window_hides_it_and_returns_to_notch(setup):
    coord, notch, created = setup
    coord.start()
    coord.handle_request("show_dashboard")
    created[0].close()
    assert not created[0].isVisible() and notch.isVisible()
    coord.handle_request("show_dashboard")          # riusata, non ricreata
    assert len(created) == 1 and created[0].isVisible() and not notch.isVisible()


def test_minimized_dashboard_counts_as_not_visible(setup, qapp):
    coord, notch, created = setup
    coord.start()
    coord.handle_request("show_dashboard")
    created[0].showMinimized()
    qapp.processEvents()
    if not created[0].isMinimized():
        pytest.skip("la piattaforma offscreen non supporta lo stato 'minimizzato'")
    assert notch.isVisible()
    coord.handle_request("show_dashboard")
    assert not created[0].isMinimized() and not notch.isVisible()


def test_unknown_actions_are_ignored(setup):
    coord, notch, created = setup
    coord.start()
    coord.handle_request("rm -rf")
    coord.handle_request("")
    assert notch.isVisible() and created == []


def test_quit_is_explicit_final_and_lets_dashboard_close(setup, monkeypatch):
    coord, notch, created = setup
    quits = []
    monkeypatch.setattr(QGuiApplication, "quit", staticmethod(lambda: quits.append(1)))
    coord.start()
    coord.handle_request("show_dashboard")
    coord.handle_request("quit")
    coord.handle_request("quit")
    assert quits == [1]
    assert created[0]._closing_allowed is True
    assert not notch.isVisible()
    coord.handle_request("show_dashboard")          # ignorato durante lo spegnimento
    assert not created[0].isVisible()


def test_actions_whitelist_matches_bridge():
    assert set(wc.ACTIONS) == {"show_dashboard", "hide_dashboard", "minimize_dashboard", "show_notch", "quit"}
