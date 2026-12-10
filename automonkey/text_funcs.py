"""Find text on screen with OCR, for the chain actions click_text, doubleclick_text,
rightclick_text, wait_text, waitwhile_text and find_text.

Works wherever the screen can be read (Windows, Linux X11, remote desktop windows) and does
not need the MCP server. It needs the tesseract binary, which stays optional: without it
the functions raise a RuntimeError that names the install command for the OS.

All coordinates are input pixels of the virtual desktop (what pyautogui clicks), and a
region is (left, top, width, height) in the same pixels.
"""
from __future__ import annotations

import time

from .exceptions import AutoMonkeyTextNotFound

DEFAULT_TIMEOUT = 10.0
POLL = 0.3

OFFSETS = {  # name -> (dx, dy) in multiples of the box size; y grows downwards
    "above": (0, -1), "bellow": (0, 1), "below": (0, 1), "right": (1, 0), "left": (-1, 0),
    "upper-left": (-1, -1), "upper-right": (1, -1), "lower-left": (-1, 1), "lower-right": (1, 1),
}


def available() -> bool:
    """True when tesseract is installed (the text actions can run)."""
    from .ai import ocr
    return ocr.available()


def _once(text: str, region, monitor, lang, confidence) -> list[dict]:
    from .ai import ocr, screen
    prev = screen._monitor
    try:
        if monitor is not None:
            screen.set_monitor(int(monitor))  # 0-based here; chain() passes monitor-1
        v = screen.view()
        img_region = None
        if region:
            x, y, w, h = region
            x0, y0 = v.to_image(x, y)
            x1, y1 = v.to_image(x + w, y + h)
            img_region = (x0, y0, x1 - x0, y1 - y0)
        min_conf = 30 if confidence is None else max(0.0, min(1.0, float(confidence))) * 100
        hits = ocr.find_text(text, lang=lang, region=img_region, min_conf=min_conf)
        out = []
        for h in hits:
            x0, y0 = v.to_input(h["x"], h["y"])
            x1, y1 = v.to_input(h["x"] + h["w"], h["y"] + h["h"])
            out.append(dict(text=h["text"], x=x0, y=y0, w=x1 - x0, h=y1 - y0,
                            cx=(x0 + x1) // 2, cy=(y0 + y1) // 2, exact=h["exact"]))
        return out
    finally:
        if monitor is not None and screen._monitor != prev:
            screen.set_monitor(prev)


def find_text(text: str, region=None, monitor=None, lang: str = "eng", confidence=None,
              timeout: float = 0) -> list[dict]:
    """Every place `text` is on screen (case-insensitive, may span several words), best
    match first: dicts with text, x, y, w, h, cx, cy, exact. `timeout` > 0 keeps looking
    until there is a match or the time is up. Empty list when not found."""
    end = time.time() + timeout
    while True:
        hits = _once(text, region, monitor, lang, confidence)
        if hits or time.time() >= end:
            return hits
        time.sleep(POLL)


def is_text_on_screen(text: str, **kw) -> bool:
    return bool(find_text(text, **kw))


def target_point(hit: dict, h_offset: int = 0, v_offset: int = 0, offset=None) -> tuple[int, int]:
    """Where to click: the centre of the hit, moved by `offset` (a whole box width/height
    in the named direction, like image actions) and then by h_offset (right) / v_offset (up) pixels."""
    x, y = hit["cx"], hit["cy"]
    if offset:
        try:
            dx, dy = OFFSETS[str(offset).lower()]
        except KeyError:
            raise ValueError(f"unknown offset {offset!r}; use one of: {', '.join(OFFSETS)}")
        x, y = x + dx * hit["w"], y + dy * hit["h"]
    return x + int(h_offset or 0), y - int(v_offset or 0)


def wait_text(text: str, timeout: float = 30.0, **kw) -> dict:
    """Wait until `text` is on screen; returns the best hit. Raises AutoMonkeyTextNotFound."""
    hits = find_text(text, timeout=timeout, **kw)
    if not hits:
        raise AutoMonkeyTextNotFound(f"text {text!r} did not appear on screen within {timeout:g} s")
    return hits[0]


def waitwhile_text(text: str, timeout: float = 30.0, **kw) -> None:
    """Wait until `text` is no longer on screen. Raises AutoMonkeyTextNotFound on timeout."""
    end = time.time() + timeout
    while find_text(text, **kw):
        if time.time() >= end:
            raise AutoMonkeyTextNotFound(f"text {text!r} was still on screen after {timeout:g} s")
        time.sleep(POLL)


def _click(kind: str, text: str, timeout: float = DEFAULT_TIMEOUT, h_offset: int = 0, v_offset: int = 0,
           offset=None, **kw):
    import pyautogui
    hit = wait_text(text, timeout=timeout, **kw)
    x, y = target_point(hit, h_offset, v_offset, offset)
    getattr(pyautogui, kind)(x, y)
    return hit


def click_text(text: str, **kw) -> dict:
    """Click the best match of `text`. Waits up to `timeout` seconds (default 10) for it."""
    return _click("leftClick", text, **kw)


def doubleclick_text(text: str, **kw) -> dict:
    return _click("doubleClick", text, **kw)


def rightclick_text(text: str, **kw) -> dict:
    return _click("rightClick", text, **kw)
