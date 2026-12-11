"""What an `act` step hit, remembered while it runs, so `save_sequence` can write it as a
CyberMonkey sequence with targets that survive a moved window (AutoMonkey-N65).

For a click: the top-level window and the control under the point (UI Automation on
Windows, AT-SPI on Linux) and a crop of the full-resolution screen around it, taken BEFORE
the click (the click may close the dialog or open a menu over it). Everything here is in
screen pixels (input pixels: physical pixels on Windows), never in screenshot pixels.

Probing is best effort: any failure leaves the field out, never fails the step. Set
AUTOMONKEY_RECORD_HITS=0 to switch it off.
"""
from __future__ import annotations

import datetime
import os
import re
import shutil
import sys
import time

from PIL import Image, ImageStat

from . import screen

ENABLED = os.environ.get("AUTOMONKEY_RECORD_HITS", "1") != "0"

# Crop around a point when the control is too big (a document, a list) or unknown, at 100 %
# display scale; it grows with the scale.
CROP_W, CROP_H = 60, 30
# A control whose box is at most this big (at 100 %) is cropped whole: its picture is the target.
MAX_CONTROL_W, MAX_CONTROL_H = 240, 80
MIN_CONTROL_W, MIN_CONTROL_H = 12, 8
# Grey-level standard deviation below which a crop is a plain area that matches anywhere.
PLAIN_STDDEV = 6.0
# How long the crops are kept (days).
KEEP_DAYS = 30

_INTERACTIVE = None


def _interactive() -> set:
    global _INTERACTIVE
    if _INTERACTIVE is None:
        from .controls import INTERACTIVE
        _INTERACTIVE = INTERACTIVE
    return _INTERACTIVE


def images_dir() -> str:
    """Where crops are kept: <session dir>/images/<date>/."""
    from . import SESSION_DIR
    return os.path.join(SESSION_DIR, "images", datetime.date.today().isoformat())


_pruned = False


def _prune():
    """Delete crop folders older than KEEP_DAYS, once per process."""
    global _pruned
    if _pruned:
        return
    _pruned = True
    from . import SESSION_DIR
    root = os.path.join(SESSION_DIR, "images")
    oldest = (datetime.date.today() - datetime.timedelta(days=KEEP_DAYS)).isoformat()
    try:
        for name in os.listdir(root):
            if re.fullmatch(r"\d{4}-\d{2}-\d{2}", name) and name < oldest:
                shutil.rmtree(os.path.join(root, name), ignore_errors=True)
    except OSError:
        pass


# ------------------------------------------------------------------ screen pixels

def scale_at(x: int, y: int):
    try:
        from ..screen_funcs import scale_at as _scale_at
        return _scale_at(x, y)
    except Exception:
        return None


def window_at(x: int, y: int):
    """{'title', 'rect': [l, t, r, b]} of the top-level window under the point, or None."""
    try:
        from ..screen_funcs import window_at as _window_at
        found = _window_at(x, y)
    except Exception:
        return None
    if not found:
        return None
    title, rect = found
    return {"title": title or "", "rect": [int(v) for v in rect]}


def grab_box(left: int, top: int, width: int, height: int) -> Image.Image:
    """Full-resolution picture of a rectangle in screen (input) pixels."""
    if sys.platform == "win32":
        return screen.gdi_grab(int(left), int(top), int(width), int(height))
    full = screen.grab()
    v = screen.view()
    sx, sy = full.width / v.input_w, full.height / v.input_h
    box = (round((left - v.origin_x) * sx), round((top - v.origin_y) * sy),
           round((left - v.origin_x + width) * sx), round((top - v.origin_y + height) * sy))
    return full.crop(box)


def _screen_bounds(x: int, y: int) -> tuple[int, int, int, int]:
    """(left, top, right, bottom) of the monitor under the point (Windows), else of the view."""
    if sys.platform == "win32":
        for left, top, w, h in screen.monitors():
            if left <= x < left + w and top <= y < top + h:
                return left, top, left + w, top + h
    v = screen.view()
    return v.origin_x, v.origin_y, v.origin_x + v.input_w, v.origin_y + v.input_h


def crop(x: int, y: int, control_rect=None, scale=None, name: str = "click") -> dict | None:
    """Save a crop for the point (x, y): the control's box when it is a sensible template
    size, else CROP_W x CROP_H around the point. Returns {'path', 'offset': [h, v], 'size':
    [w, h], 'plain': bool} (offset as chain()'s h_offset / v_offset: from the crop's centre
    to the point, v positive = up), or None."""
    s = scale or 1.0
    box = None
    if control_rect:
        cl, ct, cw, ch = (int(v) for v in control_rect)
        if MIN_CONTROL_W * s <= cw <= MAX_CONTROL_W * s and MIN_CONTROL_H * s <= ch <= MAX_CONTROL_H * s \
                and cl <= x < cl + cw and ct <= y < ct + ch:
            box = (cl, ct, cw, ch)
    if box is None:
        w, h = round(CROP_W * s), round(CROP_H * s)
        box = (x - w // 2, y - h // 2, w, h)
    sl, st, sr, sb = _screen_bounds(x, y)
    left = min(max(box[0], sl), sr - box[2])
    top = min(max(box[1], st), sb - box[3])
    try:
        img = grab_box(left, top, box[2], box[3])
    except Exception:
        return None
    if img.width < 4 or img.height < 4:
        return None
    _prune()
    folder = images_dir()
    os.makedirs(folder, exist_ok=True)
    safe = re.sub(r"[^\w-]+", "_", name, flags=re.UNICODE).strip("_")[:40] or "click"
    path = os.path.join(folder, f"{time.strftime('%H%M%S')}_{time.monotonic_ns() % 10**9}_{safe}.png")
    img.save(path)
    stddev = ImageStat.Stat(img.convert("L")).stddev[0]
    cx, cy = left + img.width / 2, top + img.height / 2
    return {"path": path, "offset": [round(x - cx), round(cy - y)], "size": [img.width, img.height],
            "plain": stddev < PLAIN_STDDEV}


# ------------------------------------------------------------------ controls

def _control_dict(p: dict) -> dict | None:
    if not p:
        return None
    out = {"control_type": p.get("type") or "", "title": p.get("name") or "", "auto_id": p.get("auto_id") or ""}
    if p.get("screen_rect"):
        out["rect"] = [int(v) for v in p["screen_rect"]]
    return out


def _named(p: dict) -> bool:
    return bool(p and (p.get("name") or p.get("auto_id")))


def _control_at_windows(x: int, y: int) -> dict | None:
    from pywinauto.uia_element_info import UIAElementInfo
    from .controls import _props
    ei = UIAElementInfo.from_point(int(x), int(y))
    first_named = None
    for level in range(6):
        if ei is None:
            break
        p = _props(ei)
        if p["type"] == "Window" and level:
            break  # reached a (top-level or MDI) window: its controls are below
        if _named(p) and p["type"] in _interactive():
            return p
        if first_named is None and _named(p) and level <= 1:
            first_named = p
        try:
            ei = ei.parent
        except Exception:
            break
    return first_named


def _control_at_walk(x: int, y: int, window: str, limit: int = 3000) -> dict | None:
    """Smallest named control of `window` whose box holds the point (Linux, AT-SPI)."""
    from . import atspi_tree
    from .controls import walk
    try:  # fast path: ask AT-SPI what is at the point (about 0.1 s) before walking every element
        found = atspi_tree.at_point(window, x, y, _interactive())
        if found:
            return found
    except Exception:
        pass
    best = None
    for n, (_level, _ei, p) in enumerate(walk(window)):
        if n >= limit:
            break
        r = p.get("screen_rect")
        if not r or not _named(p) or not (r[0] <= x < r[0] + r[2] and r[1] <= y < r[1] + r[3]):
            continue
        key = (p["type"] not in _interactive(), r[2] * r[3])
        if best is None or key < best[0]:
            best = (key, p)
    return best[1] if best else None


def control_at(x: int, y: int, window_title: str = "") -> dict | None:
    """{'control_type', 'title', 'auto_id', 'rect': [l, t, w, h]} of the control under the
    point (a named one: the element itself or an interactive parent), or None."""
    try:
        if sys.platform == "win32":
            p = _control_at_windows(x, y)
        elif sys.platform.startswith("linux") and window_title:
            p = _control_at_walk(x, y, re.escape(window_title))
        else:
            p = None
    except Exception:
        return None
    return _control_dict(p)


def _active_title() -> str:
    try:
        from . import windows
        return windows.active_window()["title"] or ""
    except Exception:
        return ""


def _same_process_as_active(x: int, y: int) -> bool:
    """Whether the top-level window under the point belongs to the active window's process
    (a menu or dropdown it opened), not to another app (the taskbar, a tray popup)."""
    if sys.platform != "win32":
        return True  # AT-SPI popups are named by their app; no cheap check here
    try:
        import ctypes
        from ctypes import wintypes
        user32 = ctypes.windll.user32
        user32.WindowFromPoint.argtypes = [wintypes.POINT]
        user32.WindowFromPoint.restype = wintypes.HWND
        user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
        user32.GetAncestor.restype = wintypes.HWND
        user32.GetForegroundWindow.restype = wintypes.HWND
        user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]

        def pid(hwnd):
            out = wintypes.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(out))
            return out.value
        hwnd = user32.WindowFromPoint(wintypes.POINT(int(x), int(y)))
        hwnd = user32.GetAncestor(hwnd, 2) or hwnd
        fg = user32.GetForegroundWindow()
        return bool(hwnd and fg) and pid(hwnd) == pid(fg)
    except Exception:
        return False


def point(x: int, y: int, name: str = "click") -> dict:
    """Everything known about a click at the screen point (x, y), before the click."""
    hit: dict = {"point": [int(x), int(y)]}
    if not ENABLED:
        return hit
    win = window_at(x, y)
    if win is not None:
        if not win["title"] and _same_process_as_active(x, y):
            # A popup (menu, dropdown) has no title: its owner is the active window.
            win["title"], win["popup"] = _active_title(), True
        hit["window"] = win
    sc = scale_at(x, y)
    if sc:
        hit["scale"] = sc
    ctl = control_at(x, y, win["title"] if win else "")
    if ctl:
        hit["control"] = ctl
    label = (ctl or {}).get("title") or (ctl or {}).get("auto_id") or name
    img = crop(x, y, (ctl or {}).get("rect"), sc, label)
    if img:
        hit["image"] = img
    return hit


def control(p: dict, window_title: str, name: str = "control") -> dict:
    """A control found by name (click_control, expect_control) and its window."""
    hit: dict = {}
    ctl = _control_dict(p)
    if ctl:
        hit["control"] = ctl
    if window_title:
        hit["window"] = {"title": window_title}
    if not ENABLED or not ctl or "rect" not in ctl:
        return hit
    l, t, w, h = ctl["rect"]
    x, y = l + w // 2, t + h // 2
    hit["point"] = [x, y]
    sc = scale_at(x, y)
    if sc:
        hit["scale"] = sc
    win = window_at(x, y)
    if win and win.get("rect"):
        hit.setdefault("window", {})["rect"] = win["rect"]
    img = crop(x, y, ctl["rect"], sc, ctl.get("title") or ctl.get("auto_id") or name)
    if img:
        hit["image"] = img
    return hit
