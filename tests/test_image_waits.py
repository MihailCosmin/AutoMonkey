"""Image waits with a mocked locateOnScreen (pyscreeze >= 1.0 raises when the image is absent)."""
import threading

import pytest
from pyscreeze import ImageNotFoundException, Box

from automonkey import img_funcs, utils, automonkey as am
from automonkey.exceptions import AutoMonkeyCancelled, AutoMonkeyTimeout


@pytest.fixture
def screen(monkeypatch):
    state = {"present": False, "conf": [], "calls": 0}

    def locate(what, confidence=0.9):
        state["calls"] += 1
        state["conf"].append(confidence)
        if not state["present"]:
            raise ImageNotFoundException("not found")
        return Box(10, 20, 30, 40)

    monkeypatch.setattr(img_funcs, "locateOnScreen", locate)
    monkeypatch.setattr(utils, "sleep", lambda *_: None)
    return state


def test_is_on_screen_returns_false_when_absent(screen):
    assert img_funcs.is_on_screen("nope.png") is False
    assert img_funcs.get_center("nope.png") is None


def test_is_on_screen_uses_confidence(screen):
    screen["present"] = True
    assert img_funcs.is_on_screen("x.png", 0.6) is True
    assert screen["conf"][-1] == 0.6


def test_waituntil_waits_then_returns(screen):
    def appear(*_):
        if screen["calls"] >= 3:
            screen["present"] = True
    utils.sleep = appear
    utils.waituntil("x.png")
    assert screen["calls"] >= 3


def test_waitwhile_waits_until_gone(screen):
    screen["present"] = True
    def vanish(*_):
        if screen["calls"] >= 3:
            screen["present"] = False
    utils.sleep = vanish
    utils.waitwhile("x.png")


def test_timeout(screen):
    with pytest.raises(AutoMonkeyTimeout):
        utils.waituntil("x.png", timeout=0)


def test_cancel_event_and_callable(screen):
    ev = threading.Event()
    ev.set()
    with pytest.raises(AutoMonkeyCancelled):
        utils.waituntil("x.png", cancel=ev)
    screen["present"] = True
    with pytest.raises(AutoMonkeyCancelled):
        utils.waitwhile("x.png", cancel=lambda: True)


def test_chain_skip_and_confidence(screen, monkeypatch):
    clicks = []
    monkeypatch.setattr(am, "leftclick", lambda p: clicks.append(p))
    am.chain({"leftclick": "x.png", "skip": True})  # absent + skip: nothing, no exception
    assert clicks == []
    screen["present"] = True
    am.chain({"leftclick": "x.png", "confidence": 0.5})
    assert clicks == [(25, 40)]
    assert 0.5 in screen["conf"]


def test_chain_image_timeout_and_cancel(screen):
    with pytest.raises(AutoMonkeyTimeout):
        am.chain({"leftclick": "x.png", "timeout": 0})
    ev = threading.Event()
    ev.set()
    with pytest.raises(AutoMonkeyCancelled):
        am.chain({"leftclick": "x.png"}, cancel=ev)
