"""A tiny action language so an AI can do many steps in ONE tool call.

One command per line (or separated by ';'; write '\\;' for a literal ';'). Lines that
start with '#' are comments. Coordinates are image pixels of the latest screenshot.

Mouse (real input events: hover, drags and strokes reach every app):
    click X Y [left|right|middle] [N]   dclick X Y    rclick X Y    mclick X Y
    move X Y      (glides there: hover effects and tooltips fire)
    drag X1 Y1 X2 Y2 [button]           (press, glide, release - drag-and-drop, sliders, splitters)
    path X1 Y1 X2 Y2 ...                (press, glide through every point, release: freehand)
    stroke X1 Y1 X2 Y2 ...              (same as path)
    press [BUTTON]    release [BUTTON]  (hold a button across other steps)
    scroll N [X Y]    hscroll N [X Y]   (N>0 up / right, N<0 down / left)
Keyboard:
    type TEXT...      key K [K...]      hotkey ctrl+shift+t
    keydown K         keyup K           (hold a key, e.g. keydown ctrl; click ...; keyup ctrl)
Into a remote desktop window (mstsc) keys go as scan codes and text as Unicode, so they
reach the remote session whatever its keyboard layout. A keyboard step stops when another
program takes the foreground while it types (the rest is not sent anywhere).
Waiting:
    wait SECONDS      stable [TIMEOUT]  change [TIMEOUT]
Windows and apps:
    launch COMMAND... focus WINDOW      maximize [WINDOW]   close WINDOW   monitor N
    kill WINDOW       (end the window's process - ONLY for an app the test itself launched)
Lines after a line `finally:` always run, even after a failure: close the app under test there.
    url ADDRESS                         (focus address bar, type, Enter, wait for load)
Finding things:
    click_text TEXT...                  wait_text TEXT...   (OCR, needs tesseract)
    click_image PATH                    (template match)
    click_control NAME [in WINDOW]      (accessibility tree; real mouse click on its centre,
                                         scrolled into view first; fails if it stays outside the window)
    drag_control NAME to NAME [in WINDOW]  (drag-and-drop between two controls' centres)
    focused                             (which control has the keyboard focus)
    tab_order N [shift]                 (press Tab N times, report the focused control each time)
    clipped [WINDOW]                    (labels whose text is cut off: accessibility name vs OCR)
Text steps (click_text, wait_text, expect_text, expect_no_text) read only the ACTIVE
window, so text elsewhere (a terminal showing this very script) can't match; prefix the
text with "screen:" to search the whole screen, e.g. `expect_text screen: Saved`.
Checks (a failed check stops the script - use them in saved regression scripts):
    expect_text TEXT...       expect_no_text TEXT...      expect_window TITLE
    expect_no_window TITLE    expect_focus NAME           expect_control NAME [in WINDOW]
    expect_change [TIMEOUT]   (the screen changed since before the previous input step)
    expect_no_clipped [WINDOW]
    expect_order NAME, NAME, ... [in WINDOW]   (controls appear top-to-bottom in this order)
Evidence:
    save PATH                 (save a full-resolution screenshot, e.g. for a bug report)
Documentation shots (native resolution, not the downscaled picture you look at; a path with
spaces goes in "quotes"; ${NAME} is replaced by `replay --var NAME=VALUE`, or the MCP replay's variables):
    resize W H [in WINDOW]              (visible frame exactly W x H physical pixels, keeps the corner)
    shot PATH [in WINDOW] [pad=N]       (PNG of one window, the active one without `in`)
    shot_region PATH X Y W H            (PNG of a region; X Y W H are image pixels of the latest screenshot)
    bounds PATH [only A, B] [in WINDOW] [pad=N]
                                        (JSON with the boxes of the named controls, relative to the
                                         `shot` PNG of the same window, for callouts; all named
                                         controls without `only`)
    record_start PATH [in WINDOW] [fps=N] [pad=N]   (video of one window: .mp4, .webm or .gif, ffmpeg)
    record_stop                         (finish the video; a script that forgets it stops it at its end)
"""
from __future__ import annotations

import os
import re
import time

import pyautogui

from . import capture, inject, ocr, probe, screen, texttree, windows
from ..key_funcs import hotkey, key_down, key_up, press, write

pyautogui.PAUSE = 0.03  # default 0.1s per call adds up quickly

INPUT_COMMANDS = {"click", "dclick", "rclick", "mclick", "move", "drag", "scroll", "hscroll", "type", "key",
                  "hotkey", "url", "click_text", "click_image", "click_control", "press", "release", "path",
                  "stroke", "keydown", "keyup", "tab_order", "drag_control", "resize"}


class StepError(Exception):
    pass


class _State:
    """Per-run state: keys held with keydown, and the screen before the last input step
    (captured only when the script uses expect_change)."""

    def __init__(self):
        self.keys_held: list[str] = []
        self.recording_started_here = False
        self.track_input = False
        self.before_input = None
        self.hit: dict | None = None  # what the running step hit (probe.py), for save_sequence


_state = _State()

# One record per step of the last run(): {"n", "line", "ok", "result", "secs"[, "finally"][, "hit"]}.
# act() writes them into the session log; save_sequence turns them into a forceRPA file.
step_records: list[dict] = []


def _probe_click(x: int, y: int, name: str = "click"):
    """Remember what a click at the screen point (x, y) is about to hit (before it clicks)."""
    try:
        _state.hit = probe.point(x, y, name)
    except Exception:
        _state.hit = {"point": [int(x), int(y)]}


def _probe_window(w: dict):
    try:
        _state.hit = {"window": {"title": w.get("title", ""), "rect": [w["x"], w["y"], w["x"] + w["w"], w["y"] + w["h"]]}}
    except Exception:
        _state.hit = {"window": {"title": (w or {}).get("title", "")}}


def split_script(script: str) -> list[str]:
    lines = []
    for raw in script.splitlines():
        if raw.strip().startswith("#"):  # a comment line: its ';' are not separators
            continue
        for part in re.split(r"(?<!\\);", raw):
            part = part.replace("\\;", ";").strip()
            if part and not part.startswith("#"):
                lines.append(part)
    return lines


def _xy(args: list[str], i: int = 0) -> tuple[int, int]:
    try:
        return screen.view().to_input(float(args[i]), float(args[i + 1]))
    except (IndexError, ValueError):
        raise StepError("expected X Y coordinates")


def _points(args: list[str]) -> list[tuple[int, int]]:
    if len(args) < 4 or len(args) % 2:
        raise StepError("needs an even number of X Y values (at least two points)")
    return [_xy(args, i) for i in range(0, len(args), 2)]


def _keys(spec: str) -> list[str]:
    return [k.strip().lower() for k in re.split(r"[+\s]+", spec) if k.strip()]


def _name_in_window(rest: str) -> tuple[str, str | int]:
    """'Save in Notepad' -> ('Save', 'Notepad'); 'Save' -> ('Save', <active window>)."""
    m = re.match(r"(.+?)\s+in\s+(.+)$", rest)
    if m:
        return m.group(1).strip().strip('"'), m.group(2).strip().strip('"')
    return rest.strip().strip('"'), windows.active_window()["id"]


def _text_scope(rest: str) -> tuple[str, tuple[int, int, int, int] | None, str]:
    """('screen: Saved') -> ('Saved', None, 'on screen'); otherwise the active window's box."""
    text = rest.strip()
    if text.lower().startswith("screen:"):
        return text[7:].strip(), None, "on screen"
    try:
        w = windows.active_window()
    except LookupError:
        return text, None, "on screen"
    if w.get("minimized"):
        return text, None, "on screen"
    v = screen.view()
    x0, y0 = v.to_image(w["x"], w["y"])
    x1, y1 = v.to_image(w["x"] + w["w"], w["y"] + w["h"])
    return text, (x0, y0, x1 - x0, y1 - y0), f"in {w['title']!r}"


def _find_text(rest: str) -> tuple[list[dict], str, str]:
    """The Text interface of the active window's text controls first (exact boxes, no
    OCR), then OCR; text OCR can't read (tiny or low-contrast fonts) is finally looked up
    among the names of the active window's visible controls, which are the texts the
    app draws."""
    text, region, where = _text_scope(rest)
    if region is not None:
        try:
            hits = texttree.find(windows.active_window()["id"], text, region)
        except LookupError:
            hits = None
        if hits:
            return hits, text, where + " (accessibility text)"
    hits = ocr.find_text(text, region=region)
    if hits or region is None:
        return hits, text, where
    from . import controls
    want = controls.normalize(text)
    try:
        for _level, _ei, p in controls.walk(windows.active_window()["id"]):
            if p["rect"] and want in controls.normalize(p["name"]):
                x, y, w, h = p["rect"]
                return [dict(text=p["name"], x=x, y=y, w=w, h=h, cx=x + w // 2, cy=y + h // 2, exact=False)], \
                    text, where + " (accessibility tree; OCR could not read it)"
    except Exception:
        pass
    return hits, text, where


def _click_text(rest: str):
    hits, text, where = _find_text(rest)
    if not hits:
        raise StepError(f"text {text!r} not found {where}")
    h = hits[0]
    xy = screen.view().to_input(h["cx"], h["cy"])
    _probe_click(*xy, name=text)
    _state.hit["text"] = text
    inject.click(*xy)
    return f"clicked {h['text']!r} at {h['cx']},{h['cy']}" + (f" ({len(hits)} matches)" if len(hits) > 1 else "")


def _probe_control(p: dict, win, name: str):
    """Remember the control a click_control / expect_control found, and its window's title."""
    try:
        title = windows.find_window(win)["title"]
    except Exception:
        title = ""
    try:
        _state.hit = probe.control(p, title, name)
    except Exception:
        _state.hit = {"window": {"title": title}}


def _focus_text() -> str:
    from . import controls
    return controls.describe(controls.focused())


def _options(rest: str, *names: str) -> tuple[str, dict[str, int]]:
    """('Notepad pad=8') -> ('Notepad', {'pad': 8}): trailing NAME=N options of a step."""
    found = {}
    for name in names:
        m = re.search(rf"(?:^|\s){name}=(\d+)\s*$", rest)
        if m:
            found[name] = int(m.group(1))
            rest = rest[:m.start()].strip()
    return rest, found


def _split_in(rest: str) -> tuple[str, str | None]:
    """('only A, B in Notepad') -> ('only A, B', 'Notepad'); no 'in' -> (rest, None)."""
    m = re.search(r"(?:^|\s)in\s+(.+)$", rest)
    if not m:
        return rest.strip(), None
    return rest[:m.start()].strip(), m.group(1).strip().strip('"')


def _shot_step(cmd: str, rest: str) -> str:
    try:
        if cmd == "shot_region":
            path, tail = capture.split_path(rest)
            try:
                x, y, w, h = (float(a) for a in tail.split())
            except ValueError:
                raise StepError("shot_region needs PATH X Y W H")
            v = screen.view()
            x0, y0 = v.to_input(x, y)
            x1, y1 = v.to_input(x + w, y + h)
            img = capture.capture_region(x0, y0, x1 - x0, y1 - y0)
            return f"saved {capture.save_png(img, path)} ({img.width}x{img.height})"
        if cmd == "resize":
            tail, _ = _options(rest)
            tail, win = _split_in(tail)
            try:
                w, h = (int(a) for a in tail.split())
            except ValueError:
                raise StepError("resize needs W H [in WINDOW]")
            got = capture.resize_window(win, w, h)
            if (got["w"], got["h"]) != (w, h):
                raise StepError(f"the window is {got['w']}x{got['h']}, not {w}x{h} (minimum or maximum size?)")
            return f"{got['title']!r} is {w}x{h}"
        path, tail = capture.split_path(rest)
        tail, opts = _options(tail, "pad", "fps")
        tail, win = _split_in(tail)
        pad = opts.get("pad", 0)
        if cmd == "shot":
            img = capture.capture_window(win, pad)
            return f"saved {capture.save_png(img, path)} ({img.width}x{img.height})"
        if cmd == "bounds":
            import json
            only = [n.strip().strip('"') for n in tail[5:].split(",") if n.strip()] \
                if tail.lower().startswith("only ") else None
            if tail and only is None:
                raise StepError("bounds takes: PATH [only A, B] [in WINDOW] [pad=N]")
            try:
                data = capture.control_bounds(win, only, pad)
            except LookupError as e:
                raise StepError(str(e))
            path = os.path.abspath(os.path.expanduser(path))
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2, ensure_ascii=False)
                f.write("\n")
            return f"saved {path} ({len(data['controls'])} controls)"
        if cmd == "record_start":
            if tail:
                raise StepError("record_start takes: PATH [in WINDOW] [fps=N] [pad=N]")
            msg = capture.start_recording(path, window=win, fps=opts.get("fps", 15), pad=pad)
            _state.recording_started_here = True
            return msg
    except capture.CaptureError as e:
        raise StepError(str(e))
    raise StepError(f"unknown command {cmd!r}")


# How long expect_* checks keep retrying: apps update the screen asynchronously, so a
# check made right after a click may run before the next frame is painted.
EXPECT_TIMEOUT = float(os.environ.get("AUTOMONKEY_EXPECT_TIMEOUT", "3"))


def run_step(line: str) -> str:
    cmd = line.partition(" ")[0].lower()
    if not cmd.startswith("expect_") or cmd == "expect_change":
        return _run_step(line)
    deadline = time.monotonic() + EXPECT_TIMEOUT
    while True:
        try:
            return _run_step(line)
        except StepError:
            if time.monotonic() >= deadline:
                raise
            time.sleep(0.3)


def _run_step(line: str) -> str:
    cmd, _, rest = line.partition(" ")
    cmd = cmd.lower()
    args = rest.split()
    if cmd in INPUT_COMMANDS and _state.track_input:
        _state.before_input = screen.grab()
    if cmd == "click":
        x, y = _xy(args)
        button = args[2] if len(args) > 2 else "left"
        clicks = int(args[3]) if len(args) > 3 else 1
        _probe_click(x, y)
        inject.click(x, y, button=button, clicks=clicks)
    elif cmd == "dclick":
        _probe_click(*_xy(args))
        inject.click(*_xy(args), clicks=2)
    elif cmd == "rclick":
        _probe_click(*_xy(args))
        inject.click(*_xy(args), button="right")
    elif cmd == "mclick":
        inject.click(*_xy(args), button="middle")
    elif cmd == "move":
        inject.move_to(*_xy(args))
    elif cmd == "drag":
        if len(args) < 4:
            raise StepError("drag needs X1 Y1 X2 Y2")
        inject.drag([_xy(args), _xy(args, 2)], button=args[4] if len(args) > 4 else "left")
        return "dragged"
    elif cmd == "press":
        inject.press(args[0] if args else "left")
    elif cmd == "release":
        inject.release(args[0] if args else "left")
    elif cmd in ("path", "stroke"):
        pts = _points(args)
        inject.drag(pts, hold=0.1)
        return f"drew through {len(pts)} points"
    elif cmd in ("scroll", "hscroll"):
        if not args:
            raise StepError(f"{cmd} needs N")
        xy = _xy(args, 1) if len(args) >= 3 else (None, None)
        if xy[0] is not None:
            _probe_click(*xy, name="scroll")
        inject.scroll(int(args[0]), *xy, horizontal=cmd == "hscroll")
    elif cmd == "type":
        write(rest)
    elif cmd == "key":
        press(args)
    elif cmd == "hotkey":
        hotkey(*_keys(rest))
    elif cmd == "keydown":
        for k in _keys(rest):
            key_down(k)
            _state.keys_held.append(k)
    elif cmd == "keyup":
        for k in _keys(rest):
            key_up(k)
            if k in _state.keys_held:
                _state.keys_held.remove(k)
    elif cmd == "wait":
        time.sleep(float(args[0]) if args else 1.0)
    elif cmd == "stable":
        ok, t = screen.wait_stable(timeout=float(args[0]) if args else 15)
        return f"stable after {t:.1f}s" if ok else f"still changing after {t:.1f}s"
    elif cmd == "change":
        ok, t = screen.wait_change(timeout=float(args[0]) if args else 15)
        return f"changed after {t:.1f}s" if ok else f"no change within {t:.1f}s"
    elif cmd == "url":
        hotkey("ctrl", "l")
        time.sleep(0.15)
        write(rest)
        time.sleep(0.3)  # let the address bar's suggestion list catch up before Enter
        before = screen.grab()  # after typing, so the typed text alone doesn't count as "loaded"
        press("enter")
        changed, _ = screen.wait_change(before, timeout=30)
        if not changed:
            return "no visible change 30s after Enter (still loading, or not navigated)"
        ok, t = screen.wait_stable(timeout=20)
        return f"loaded{'' if ok else ' (still changing)'}"
    elif cmd == "launch":
        w = windows.launch(rest)
        reused = w.get("reused")
        w = windows.focus(w["id"])
        _probe_window(w)
        screen.wait_stable(timeout=20)
        if reused:
            # Stop before the next step can type into the user's own documents.
            raise StepError(f"{rest!r} reused the window {w['id']} {w['title']!r} that was already open (or "
                            "hidden): it may hold the user's own documents. Nothing more was done. Look at the "
                            "screenshot; open a fresh document in it first (e.g. hotkey ctrl+n), or ask the "
                            "user to close the app.")
        return f"window {w['id']} {w['title']!r}"
    elif cmd == "focus":
        w = windows.focus(rest)
        _probe_window(w)
        return f"focused {w['title']!r}"
    elif cmd == "maximize":
        w = windows.maximize(rest or None)
        _probe_window(w)
        screen.wait_stable(stable_for=0.5, timeout=5)
        return f"maximized {w['title']!r}"
    elif cmd == "close":
        w = windows.close(rest)
        _probe_window(w)
        return f"closed {w['title']!r}"
    elif cmd == "kill":
        w = windows.kill(rest)
        _probe_window(w)
        return f"ended the process of {w['title']!r} ({w['wm_class'] or 'pid ' + str(w.get('pid'))})"
    elif cmd == "monitor":
        index = int(args[0]) if args else 0
        x, y, w, h = screen.set_monitor(index)
        return f"now on monitor {index}: {w}x{h} at {x},{y} (take a new screenshot)"
    elif cmd == "click_text":
        return _click_text(rest)
    elif cmd == "wait_text":
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            hits, text, where = _find_text(rest)
            if hits:
                return f"text appeared {where}"
            time.sleep(0.5)
        raise StepError(f"text {text!r} did not appear {where} within 20s")
    elif cmd == "click_image":
        box = pyautogui.locate(rest, screen.grab(), grayscale=True)
        if not box:
            raise StepError(f"image {rest!r} not found on screen")
        cx, cy = screen.view().capture_to_image(box.left + box.width / 2, box.top + box.height / 2)
        xy = screen.view().to_input(cx, cy)
        _probe_click(*xy, name="image")
        _state.hit["source_image"] = os.path.abspath(os.path.expanduser(rest.strip().strip('"')))
        inject.click(*xy)
        return f"clicked image at {cx},{cy}"
    elif cmd == "click_control":
        from . import controls
        name, win = _name_in_window(rest)
        try:
            p = controls.find_clickable(win, name)
        except LookupError as e:
            raise StepError(str(e))
        x, y, w, h = p["rect"]
        _probe_control(p, win, name)
        inject.click(*screen.view().to_input(x + w / 2, y + h / 2))
        return f"clicked {controls.describe(p)}" + ("" if p["enabled"] else " (it is DISABLED)")
    elif cmd == "drag_control":
        from . import controls
        names, win = _name_in_window(rest)
        if " to " not in names:
            raise StepError("drag_control needs: SOURCE to TARGET [in WINDOW]")
        src_name, dst_name = (n.strip().strip('"') for n in names.split(" to ", 1))
        try:
            src = controls.find_clickable(win, src_name)
            dst = controls.find_clickable(win, dst_name)
            if src["screen_rect"] != controls.find(win, src_name)["screen_rect"]:
                # Scrolling the target into view moved the source: bring it back if both fit.
                src = controls.find_clickable(win, src_name)
                if dst["screen_rect"] != controls.find(win, dst_name)["screen_rect"]:
                    raise StepError(f"{src_name!r} and {dst_name!r} do not fit in the window together")
        except LookupError as e:
            raise StepError(str(e))
        ends = []
        for p in (src, dst):
            x, y, w, h = p["rect"]
            ends.append(screen.view().to_input(x + w / 2, y + h / 2))
        inject.drag(ends)
        return f"dragged {src_name!r} onto {dst_name!r}"
    elif cmd == "expect_order":
        from . import controls
        names, win = _name_in_window(rest)
        wanted = [n.strip().strip('"') for n in names.split(",") if n.strip()]
        boxes = []
        for n in wanted:
            p = controls.find(win, n)
            if not p["rect"]:
                raise StepError(f"control {n!r} has no on-screen box")
            boxes.append((p["rect"][1], p["rect"][0], n))
        actual = [n for _y, _x, n in sorted(boxes)]
        if actual != wanted:
            raise StepError(f"order on screen is {', '.join(actual)}; expected {', '.join(wanted)}")
        return "order ok"
    elif cmd == "focused":
        return _focus_text()
    elif cmd in ("clipped", "expect_no_clipped"):
        from . import controls
        found = controls.clipped(rest.strip() or windows.active_window()["id"])
        report = "clipped text:\n      " + "\n      ".join(found)
        if found and cmd == "expect_no_clipped":
            raise StepError(report)
        return report if found else "no clipped text found"
    elif cmd == "tab_order":
        n = int(args[0]) if args else 10
        back = len(args) > 1 and args[1].lower().startswith("shift")
        seen = [f"start: {_focus_text()}"]
        for i in range(1, n + 1):
            if back:
                hotkey("shift", "tab")
            else:
                press("tab")
            time.sleep(0.2)
            seen.append(f"{i}: {_focus_text()}")
        return "focus order:\n      " + "\n      ".join(seen)
    elif cmd == "expect_text":
        hits, text, where = _find_text(rest)
        if not hits:
            raise StepError(f"expected text {text!r} is not {where}")
        return f"text present {where} at {hits[0]['cx']},{hits[0]['cy']}"
    elif cmd == "expect_no_text":
        hits, text, where = _find_text(rest)
        if hits:
            raise StepError(f"text {text!r} is {where} (at {hits[0]['cx']},{hits[0]['cy']}) but should not be")
        return f"text absent {where}"
    elif cmd == "expect_window":
        try:
            w = windows.find_window(rest)
        except LookupError as e:
            raise StepError(str(e))
        _probe_window(w)
        return f"window {w['title']!r} exists"
    elif cmd == "expect_no_window":
        try:
            w = windows.find_window(rest)
        except LookupError:
            return "no such window"
        raise StepError(f"window {w['title']!r} exists but should not")
    elif cmd == "expect_focus":
        from . import controls
        f = controls.focused()
        want = controls.normalize(rest)
        # Qt ids are objectName paths ("...splitter.QWidget.nameEdit"): the last part matches too.
        wanted_id, auto_id = rest.strip().lower(), f["auto_id"].lower()
        if want not in controls.normalize(f["name"]) and wanted_id != auto_id \
                and not auto_id.endswith("." + wanted_id):
            raise StepError(f"focus is on {controls.describe(f)}, expected {rest!r}")
        return f"focus on {f['name']!r}"
    elif cmd == "expect_control":
        from . import controls
        name, win = _name_in_window(rest)
        try:
            p = controls.find(win, name)
        except LookupError as e:
            raise StepError(str(e))
        _probe_control(p, win, name)
        return f"found {controls.describe(p)}"
    elif cmd == "expect_change":
        if _state.before_input is None:
            raise StepError("expect_change needs an input step before it")
        ok, t = screen.wait_change(_state.before_input, timeout=float(args[0]) if args else 3)
        if not ok:
            raise StepError(f"the screen did not change within {t:.1f}s of the previous input step")
        return f"changed ({t:.1f}s)"
    elif cmd in ("shot", "shot_region", "bounds", "record_start", "resize"):
        return _shot_step(cmd, rest)
    elif cmd == "record_stop":
        try:
            msg = capture.stop_recording()
        except capture.CaptureError as e:
            raise StepError(str(e))
        _state.recording_started_here = False
        return msg
    elif cmd == "save":
        if not rest:
            raise StepError("save needs a file path")
        path = os.path.abspath(os.path.expanduser(rest.strip().strip('"')))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        screen.grab().save(path)
        return f"saved {path}"
    else:
        raise StepError(f"unknown command {cmd!r}")
    return "ok"


def _cleanup():
    """Never leave a mouse button or a modifier key held down after a script."""
    inject.release_all()
    for k in reversed(_state.keys_held):
        try:
            key_up(k)
        except Exception:
            pass
    _state.keys_held.clear()


# Screenshot taken at the moment a step failed (before any `finally:` steps ran), for
# bug reports; None after a successful run.
failure_image = None


def _remember(n: int, line: str, ok: bool, result: str, secs: float, final: bool = False):
    rec = {"n": n, "line": line, "ok": ok, "result": str(result), "secs": round(secs, 2)}
    if final:
        rec["finally"] = True
    if _state.hit:
        rec["hit"] = _state.hit
    step_records.append(rec)
    _state.hit = None


def run(script: str, settle: bool = True) -> tuple[list[str], bool]:
    """Run every step, stopping at the first failure. Returns (log, success).
    Steps after a line `finally:` always run, also after a failure (close the app under
    test there); a failing `finally:` step is logged but doesn't change the result.
    With `settle`, waits for the screen to stop changing after input steps."""
    global failure_image
    log, steps = [], split_script(script)
    split = next((i for i, s in enumerate(steps) if s.lower() == "finally:"), len(steps))
    main, final = steps[:split], steps[split + 1:]
    _state.recording_started_here = False
    _state.track_input = any(s.split()[0].lower() == "expect_change" for s in steps)
    _state.before_input = None
    failure_image = None
    step_records.clear()
    ok = True
    try:
        for n, line in enumerate(main, 1):
            t0 = time.monotonic()
            _state.hit = None
            try:
                result = run_step(line)
                log.append(f"{n}. {line} -> {result} ({time.monotonic() - t0:.1f}s)")
                _remember(n, line, True, result, time.monotonic() - t0)
            except pyautogui.FailSafeException:
                log.append(f"{n}. {line} -> ABORTED: mouse in a screen corner (fail-safe)")
                _remember(n, line, False, "ABORTED (fail-safe)", time.monotonic() - t0)
                return log, False  # the user wants control back: skip `finally:` too
            except Exception as e:  # report and stop; the AI decides what to do next
                log.append(f"{n}. {line} -> FAILED: {e}")
                _remember(n, line, False, f"FAILED: {e}", time.monotonic() - t0)
                if n < len(main):
                    log.append(f"   skipped {len(main) - n} remaining step(s)")
                ok = False
                try:
                    failure_image = screen.grab()
                except Exception:
                    pass
                break
    finally:
        _cleanup()
    if final:
        log.append("finally:")
        for n, line in enumerate(final, len(main) + 1):
            t0 = time.monotonic()
            _state.hit = None
            try:
                result = run_step(line)
                log.append(f"{n}. {line} -> {result}")
                _remember(n, line, True, result, time.monotonic() - t0, final=True)
            except Exception as e:
                log.append(f"{n}. {line} -> failed (ignored in finally): {e}")
                _remember(n, line, False, f"failed: {e}", time.monotonic() - t0, final=True)
        _cleanup()
    if _state.recording_started_here and capture.recording():
        try:
            log.append(f"record_stop (the script did not) -> {capture.stop_recording()}")
        except capture.CaptureError as e:
            log.append(f"record_stop (the script did not) -> failed: {e}")
        _state.recording_started_here = False
    last = steps[-1].split()[0].lower() if steps else ""
    if ok and settle and last in INPUT_COMMANDS:
        stable, t = screen.wait_stable(stable_for=0.6, timeout=10)
        log.append(f"settled in {t:.1f}s" if stable else f"screen still changing after {t:.1f}s")
    return log, ok
