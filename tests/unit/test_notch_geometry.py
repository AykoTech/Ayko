# Percorso: tests/unit/test_notch_geometry.py
"""The click-through mask must always contain the whole pill, whatever the rounding or DPI."""

import itertools

import pytest

from ui.notch_geometry import MASK_PAD, mask_rect

W, H = 560, 520


def test_mask_always_contains_the_pill_with_margin():
    for w, h, frac in itertools.product((132, 133, 250, 400, 500), (36, 37, 120, 506), (0.0, 0.25, 0.5, 0.75)):
        x, y = (W - w) / 2 + frac, 6 + frac
        left, top, mw, mh = mask_rect(x, y, w, h, W, H)
        assert left <= x - min(MASK_PAD, x) and top <= max(0, y - MASK_PAD) + 0
        assert left + mw >= min(W, x + w) and top + mh >= min(H, y + h)


def test_mask_is_larger_than_the_pill_by_the_padding():
    left, top, mw, mh = mask_rect(214, 6, 132, 36, W, H)
    assert (left, top, mw, mh) == (214 - MASK_PAD, 0, 132 + 2 * MASK_PAD, 6 + 36 + MASK_PAD)


def test_mask_is_clamped_to_the_canvas():
    assert mask_rect(0, 0, W, H, W, H) == (0, 0, W, H)
    left, top, mw, mh = mask_rect(-20, -20, 40, 40, W, H)
    assert left == 0 and top == 0 and left + mw <= W and top + mh <= H


@pytest.mark.parametrize("w, h", [(0, 36), (132, 0), (-5, 10)])
def test_empty_or_invalid_sizes_return_none(w, h):
    assert mask_rect(10, 10, w, h, W, H) is None


def test_pill_fully_outside_the_canvas_returns_none():
    assert mask_rect(W + 50, 6, 100, 36, W, H) is None
