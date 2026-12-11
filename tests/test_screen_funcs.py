"""Tests for automonkey.screen_funcs: monitors, scale, window rect/point, chain window= target."""
import sys

import pytest

pytest.importorskip("pyautogui")

import automonkey
import automonkey.automonkey as am
from automonkey import screen_funcs as sf


def test_monitors_numbered_left_to_right():
    mons = automonkey.monitors()
    assert mons and [m[0] for m in mons] == list(range(1, len(mons) + 1))
    assert [m[1] for m in mons] == sorted(m[1] for m in mons)
    for _, _, _, w, h, scale in mons:
        assert w > 0 and h > 0
        assert scale is None if sys.platform != "win32" else scale is None or scale >= 1.0


def test_scale_at_matches_monitor_and_off_screen_is_none():
    n, left, top, w, h, scale = automonkey.monitors()[0]
    assert automonkey.scale_at(left + w // 2, top + h // 2) == scale
    assert automonkey.scale_at(-10 ** 6, -10 ** 6) is None


def test_window_rect_missing_window_is_none():
    assert automonkey.window_rect("no such window zzz-qq-17", timeout=0) is None


@pytest.mark.skipif(sys.platform != "win32", reason="ctypes WindowFromPoint")
def test_window_at_returns_title_and_containing_rect():
    n, left, top, w, h, _ = automonkey.monitors()[0]
    hit = automonkey.window_at(left + w // 2, top + h // 2)
    if hit is not None:
        title, (l, t, r, b) = hit
        assert isinstance(title, str) and l <= left + w // 2 < r and t <= top + h // 2 < b


def test_window_point_scales_and_auto(monkeypatch):
    monkeypatch.setattr(sf, "window_rect", lambda *_a, **_k: (100, 200, 500, 600))
    monkeypatch.setattr(sf, "scale_at", lambda *_a: 1.5)
    assert sf.window_point("W", 40, 30) == (140, 230)
    assert sf.window_point("W", 40, 30, scale=1.25) == (150, 238)
    assert sf.window_point("W", 40, 30, scale="auto") == (160, 245)


def test_window_point_missing_window_raises(monkeypatch):
    monkeypatch.setattr(sf, "window_rect", lambda *_a, **_k: None)
    with pytest.raises(LookupError):
        sf.window_point("W", 1, 1, timeout=0)


def test_chain_window_target_becomes_screen_point(monkeypatch):
    seen = []
    monkeypatch.setattr(am, "window_point", lambda w, x, y, scale=None, timeout=10: (x + 1000, y + 2000))
    monkeypatch.setitem(am.__dict__, "click", lambda t: seen.append(t))
    am.chain({"click": (40, 30), "window": "Notepad", "scale": 1.25})
    assert seen == [(1040, 2030)]


def test_chain_window_missing_skip(monkeypatch):
    def boom(*a, **k):
        raise LookupError("none")
    monkeypatch.setattr(am, "window_point", boom)
    assert am.chain({"click": (1, 2), "window": "X", "skip": True}) == [None]
    with pytest.raises(automonkey.AutoMonkeyTimeout):
        am.chain({"click": (1, 2), "window": "X", "timeout": 0})


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="Linux X11 geometry")
def test_linux_geometry_comes_from_x11_not_atspi(monkeypatch):
    # GTK4 apps report AT-SPI extents at 0,0; the X11 rectangle must win.
    monkeypatch.setattr(sf, "_x11_windows", lambda: [
        ("Back", (0, 0, 800, 600)), ("Calculator", (457, 165, 822, 674))])
    assert sf.window_rect("Calc") == (457, 165, 822, 674)
    assert sf.window_rect("nothing") is None
    assert sf.window_at(500, 200) == ("Calculator", (457, 165, 822, 674))  # topmost
    assert sf.window_at(10, 10) == ("Back", (0, 0, 800, 600))
    assert sf.window_at(900, 700) is None
