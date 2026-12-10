"""Write what `act` ran as a CyberMonkey sequence file (AutoMonkey-N65).

CyberMonkey (a desktop automation editor) replays sequences with automonkey `chain()` only:
no model calls. Its file format is "cybermonkey" version 1 (CyberMonkey docs/file-format.md),
its agent keys (`source`, `note`, `review`, `agent_line`) are described in CyberMonkey
docs/agent-bridge.md. This module reads the session log that `act` writes
(~/.cache/automonkey/sessions/<date>.jsonl) and turns each command into one chain() step.

What makes the file better than converting the bare script text: while a step runs, `act`
records what it hit in screen pixels (probe.py): the window and the control under a click
and a crop of the screen around it. So a click becomes
  * a control selector {"window": <escaped title>, "control": {"control_type", "title",
    "auto_id"}} when the control has a name or an automation id,
  * with the crop as its image target (copied to images/ next to the file, relative path),
  * and coordinates relative to the window only when neither is there (then "review": true).

Usable without a screen: `convert(entries)` works on the log entries alone (tests).
"""
from __future__ import annotations

import datetime
import filecmp
import json
import os
import re
import shutil
from dataclasses import dataclass, field

SOURCE_TOOL = "automonkey-mcp"
URL_WAIT = 3.0       # after `url`: the agent waited for the page to load
LAUNCH_WAIT = 2.0    # after `launch`: the agent waited for the window
SETTLE_MIN = 0.5     # the shortest wait a `stable` / `change` becomes
NO_WINDOW = "SET THE WINDOW"  # matches no window: the run stops there and a person sets it

# Commands that only inspect, check or document: nothing to replay with chain().
INSPECT = {
    "expect_text": "a text check has no chain() action; add a wait_text step if the run must wait for it",
    "expect_no_text": "a text check has no chain() action",
    "expect_no_window": "a check that a window is gone has no chain() action",
    "expect_focus": "a focus check has no chain() action",
    "expect_order": "an order check has no chain() action",
    "expect_change": "a screen-change check has no chain() action",
    "expect_no_clipped": "a clipped-label check has no chain() action",
    "focused": "inspection only",
    "tab_order": "inspection only (it pressed Tab N times; add keys tab steps if the run needs them)",
    "clipped": "inspection only",
    "save": "an evidence screenshot",
    "shot": "a documentation screenshot",
    "shot_region": "a documentation screenshot",
    "bounds": "documentation (control boxes)",
    "record_start": "a documentation video",
    "record_stop": "a documentation video",
    "resize": "resizing a window has no chain() action",
}
# Mouse input chain() cannot replay.
UNSUPPORTED = {
    "mclick": "a middle click has no chain() action",
    "move": "moving the mouse to a point (hover) has no chain() action",
    "drag": "a drag has no chain() action",
    "path": "a freehand drag has no chain() action",
    "stroke": "a freehand drag has no chain() action",
    "press": "holding a mouse button has no chain() action",
    "release": "holding a mouse button has no chain() action",
    "drag_control": "a drag between controls has no chain() action",
}

_CONTROL_TYPES = None


def _split_type(name: str) -> tuple[str, str | None]:
    """"MenuItem:Help" -> ("Help", "MenuItem"), as click_control reads it."""
    global _CONTROL_TYPES
    if _CONTROL_TYPES is None:
        from .controls import CONTROL_TYPES
        _CONTROL_TYPES = CONTROL_TYPES
    head, sep, tail = name.partition(":")
    kind = _CONTROL_TYPES.get(head.strip().lower())
    if sep and kind and tail.strip():
        return tail.strip(), kind
    return name, None


def _split_script(script: str) -> list[str]:
    from .script import split_script
    return split_script(script)


def _name_in_window(rest: str) -> tuple[str, str | None]:
    m = re.match(r"(.+?)\s+in\s+(.+)$", rest)
    if m:
        return m.group(1).strip().strip('"'), m.group(2).strip().strip('"')
    return rest.strip().strip('"'), None


_LOG_LINE = re.compile(r"^\s*(\d+)\. (.*?) -> (.*?)(?: \((\d+(?:\.\d+)?)s\))?$")


def _records_from_log(entry: dict) -> list[dict]:
    """Step records for a log line written before steps were recorded: from its script and log."""
    results = {}
    for line in entry.get("log") or []:
        m = _LOG_LINE.match(line)
        if m:
            results[int(m.group(1))] = (m.group(3), float(m.group(4) or 0))
    out = []
    for n, line in enumerate(_split_script(entry.get("script", "")), 1):
        if line.lower() == "finally:":
            continue
        if n not in results:
            continue  # not run: after a failed step
        result, secs = results[n]
        ok = not result.startswith(("FAILED", "ABORTED", "failed"))
        out.append({"n": n, "line": line, "ok": ok, "result": result, "secs": secs})
    return out


def _settled(log: list) -> float:
    for line in log or []:
        m = re.match(r"^(?:settled in|screen still changing after) (\d+(?:\.\d+)?)s", line)
        if m:
            return float(m.group(1))
    return 0.0


# ---------------------------------------------------------------------- reading the log

def _session_dir() -> str:
    from . import SESSION_DIR
    return SESSION_DIR


def _parse_since(since: str | None, today: datetime.date) -> tuple[datetime.date, str]:
    """'14:05' -> (today, '14:05:00'); '2026-12-10' -> (that day, '00:00:00');
    '2026-12-10T14:05' or '2026-12-10 14:05:30' -> (that day, '14:05:00' / '14:05:30')."""
    if not since:
        return today, "00:00:00"
    text = since.strip()
    m = re.fullmatch(r"(\d{4}-\d{2}-\d{2})(?:[T ](\d{1,2}:\d{2}(?::\d{2})?))?", text)
    if m:
        day = datetime.date.fromisoformat(m.group(1))
        clock = m.group(2) or "00:00:00"
    elif re.fullmatch(r"\d{1,2}:\d{2}(?::\d{2})?", text):
        day, clock = today, text
    else:
        raise ValueError(f"since={since!r}: give HH:MM[:SS] (today) or YYYY-MM-DD[THH:MM[:SS]]")
    parts = [int(p) for p in clock.split(":")] + [0]
    return day, f"{parts[0]:02d}:{parts[1]:02d}:{parts[2]:02d}"


def read_entries(last_n: int | None = None, since: str | None = None, session_dir: str | None = None,
                 today: datetime.date | None = None) -> list[dict]:
    """The `act` calls of the session log, oldest first, each with "_date" (YYYY-MM-DD).
    since: from that time today (HH:MM[:SS]) or from that date and time; default: today.
    last_n: only the last n of those calls (failed ones count)."""
    folder = session_dir or _session_dir()
    today = today or datetime.date.today()
    day, clock = _parse_since(since, today)
    try:
        names = sorted(n for n in os.listdir(folder) if re.fullmatch(r"\d{4}-\d{2}-\d{2}\.jsonl", n))
    except OSError:
        names = []
    entries = []
    for name in names:
        date = name[:10]
        if not day.isoformat() <= date <= today.isoformat():
            continue
        with open(os.path.join(folder, name), encoding="utf-8-sig") as f:
            for line in f:
                if not line.strip():
                    continue
                try:
                    e = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(e, dict) or not isinstance(e.get("script"), str):
                    continue
                if date == day.isoformat() and str(e.get("time", "")) < clock:
                    continue
                e["_date"] = date
                entries.append(e)
    if last_n is not None:
        entries = entries[-last_n:] if last_n > 0 else []
    return entries


# ---------------------------------------------------------------------- the conversion

@dataclass
class Result:
    doc: dict
    images: list = field(default_factory=list)    # (source path, relative path in the file)
    skipped: list = field(default_factory=list)   # "<where>: <command>: <why>"
    review: list = field(default_factory=list)    # "step N: <why>"

    @property
    def steps(self) -> list:
        return self.doc["steps"]


def _esc(title: str) -> str:
    return re.escape(title)


class _Converter:
    def __init__(self, image_folder: str = "images"):
        self.image_folder = image_folder
        self.steps: list[dict] = []
        self.skipped: list[str] = []
        self.images: list[tuple[str, str]] = []
        self._image_names: dict[str, str] = {}
        self.window: str | None = None   # escaped title of the window the agent works in
        self.held: list[str] = []
        self.pending_wait = 0.0
        self.variables: set[str] = set()
        self.final = False

    # -------------------------------------------------------------- helpers

    def add(self, action: str, target, line: str, note: str = "", review: str = "", wait: float = 0.0,
            **keys) -> dict:
        step = {"type": "action", "action": action, "target": target}
        step.update({k: v for k, v in keys.items() if v not in (None, 0, "")})
        notes = [note] if note else []
        if self.pending_wait and not self.steps:
            notes.append(f"(The agent waited {self.pending_wait:g} s before this step.)")
        if self.final:
            notes.append("(After finally: the agent ran this also when a step before it failed.)")
        if review:
            notes.append("Review: " + review)
        if notes:
            step["note"] = " ".join(notes)
        if review:
            step["review"] = True
        step["agent_line"] = line
        self.pending_wait = 0.0
        self.steps.append(step)
        if wait:
            self.add_wait(wait)
        return step

    def add_wait(self, seconds: float):
        if seconds <= 0:
            return
        if not self.steps:
            self.pending_wait += seconds
            return
        step = self.steps[-1]
        current = step.get("wait", 0)
        current = current if isinstance(current, (int, float)) else 0
        step["wait"] = round(current + seconds, 2)
        # keep "wait" next to the target, before the agent keys
        for k in ("note", "review", "agent_line"):
            if k in step:
                step[k] = step.pop(k)

    def skip(self, where: str, line: str, why: str):
        self.skipped.append(f"{where}: {line}: {why}")

    def image(self, src: str, label: str) -> str | None:
        """The relative path the image `src` gets in the file's image folder."""
        if not src or not os.path.isfile(src):
            return None
        if src in self._image_names:
            return self._image_names[src]
        stem = re.sub(r"[^\w-]+", "_", label, flags=re.UNICODE).strip("_")[:40] or "image"
        ext = os.path.splitext(src)[1].lower() or ".png"
        name = f"step{len(self.steps) + 1}_{stem}{ext}"
        taken = {rel for _src, rel in self.images}
        n = 2
        rel = f"{self.image_folder}/{name}"
        while rel in taken:
            rel = f"{self.image_folder}/{os.path.splitext(name)[0]}_{n}{ext}"
            n += 1
        self.images.append((src, rel))
        self._image_names[src] = rel
        return rel

    def with_held(self, keys: list[str]) -> str:
        return "+".join(self.held + [k for k in keys if k not in self.held])

    # -------------------------------------------------------------- mouse steps

    def selector(self, hit: dict) -> tuple[dict | None, str]:
        """(selector, why it needs a review) from what a click hit."""
        ctl, win = hit.get("control") or {}, hit.get("window") or {}
        if not (ctl.get("title") or ctl.get("auto_id")):
            return None, ""
        title = win.get("title") or ""
        control = {k: ctl[k] for k in ("control_type", "title", "auto_id") if ctl.get(k)}
        review = ""
        if title:
            window = _esc(title)
        elif self.window and not win:
            window = self.window  # nothing recorded about the window: the one the agent works in
        else:
            # Unknown, or a window without a title (the taskbar, a tool window) that no title matches.
            window, review = NO_WINDOW, "the window of the control has no title: set it (Edit control)."
        sel = {"window": window, "control": control}
        point, rect = hit.get("point"), ctl.get("rect")
        if point and rect and rect[2] > 0 and rect[3] > 0:
            ax, ay = point[0] - rect[0], point[1] - rect[1]
            if 0 <= ax < rect[2] and 0 <= ay < rect[3] and \
                    (abs(ax - rect[2] / 2) > 2 or abs(ay - rect[3] / 2) > 2):
                sel["at"] = [ax, ay]
                if hit.get("scale"):
                    sel["scale"] = hit["scale"]
        if win.get("popup") and not review:
            review = ("the control is in a popup (menu or list) of the window: check that the selector finds "
                      "it, else use the image.")
        return sel, review

    def mouse(self, action: str, hit: dict, line: str, did: str, image_src: str | None = None,
              label: str = "click"):
        """One mouse step: selector + image, else window-relative coordinates (review)."""
        sel, review = self.selector(hit)
        img = hit.get("image") or {}
        target, offsets, why_no_image = None, {}, ""
        if image_src:
            rel = self.image(image_src, label)
            if rel:
                target = {"kind": "image", "path": rel}
        if target is None and img.get("path"):
            if img.get("plain"):
                why_no_image = "the screen around the point is a plain area (no usable picture)"
            else:
                rel = self.image(img["path"], label)
                if rel:
                    target = {"kind": "image", "path": rel}
                    h, v = (img.get("offset") or [0, 0])[:2]
                    offsets = {"h_offset": int(h), "v_offset": int(v)}
                    if hit.get("scale"):
                        target["scale"] = hit["scale"]
        note = did
        if sel is None and target is not None and not review and not image_src:
            review = ("no named control under the point: the step uses a picture of the screen there; check "
                      "that it is unique on the screen.")
        if sel is None and target is None:
            point = hit.get("point")
            if not point:
                self.skip("", line, "nothing was recorded to aim at (no control, picture or point)")
                return None
            target, review = self.coords(hit)
            if why_no_image:
                note += f" ({why_no_image})"
        return self.add(action, target, line, note, review, selector=sel, **offsets)

    def coords(self, hit: dict) -> tuple[dict, str]:
        x, y = hit["point"]
        win = hit.get("window") or {}
        if win.get("title") and win.get("rect") and not win.get("popup"):
            target = {"kind": "coords", "x": int(x - win["rect"][0]), "y": int(y - win["rect"][1]),
                      "window": _esc(win["title"])}
            if hit.get("scale"):
                target["scale"] = hit["scale"]
            return target, ("coordinates relative to the window (no named control and no usable picture there): "
                            "take an image or pick the control.")
        return {"kind": "coords", "x": int(x), "y": int(y)}, \
            "screen coordinates: they break when a window moves; take an image or pick the control."

    @staticmethod
    def _describe(hit: dict) -> str:
        ctl, win = hit.get("control") or {}, hit.get("window") or {}
        what = ""
        if ctl.get("title") or ctl.get("auto_id"):
            what = f"{ctl.get('control_type') or 'control'} {ctl.get('title') or ctl.get('auto_id')!r}"
        if win.get("title"):
            what += (" in " if what else "the window ") + repr(win["title"])
        return what

    # -------------------------------------------------------------- one step

    def step(self, rec: dict, where: str, view: dict | None):
        line = rec["line"]
        for name in re.findall(r"\$\{(\w+)\}", line):
            self.variables.add(name)
        cmd, _, rest = line.partition(" ")
        cmd, rest = cmd.lower(), rest.strip()
        args = rest.split()
        hit = rec.get("hit") or {}
        if not rec.get("ok", True):
            self.skip(where, line, f"the step failed ({rec.get('result', '')})")
            return
        if cmd in ("click", "dclick", "rclick"):
            button = args[2].lower() if cmd == "click" and len(args) > 2 else "left"
            try:
                clicks = int(args[3]) if cmd == "click" and len(args) > 3 else 1
            except ValueError:
                clicks = 1
            if cmd == "dclick":
                clicks = 2
            if cmd == "rclick":
                button = "right"
            if button == "middle":
                self.skip(where, line, UNSUPPORTED["mclick"])
                return
            action = "rightclick" if button == "right" else {2: "doubleclick", 3: "tripleclick"}.get(clicks, "click")
            if not hit.get("point"):
                hit = self.hit_from_view(args, view)
                if hit is None:
                    self.skip(where, line, "no view recorded to turn screenshot pixels into screen pixels")
                    return
            what = self._describe(hit)
            did = f"The agent {'right-' if button == 'right' else ''}clicked" + \
                  (f" {clicks} times" if clicks > 1 else "") + (f" {what}." if what else ".")
            self.mouse(action, hit, line, did, label=(hit.get("control") or {}).get("title") or "click")
        elif cmd in ("scroll", "hscroll"):
            try:
                notches = int(args[0])
            except (IndexError, ValueError):
                self.skip(where, line, f"{cmd} needs N")
                return
            if cmd == "scroll":
                action = "scrollup" if notches > 0 else "scrolldown"
            else:
                action = "scrollright" if notches > 0 else "scrollleft"
            review = ""
            note = ""
            if len(args) >= 3:
                what = self._describe(hit)
                note = f"The agent scrolled over {what}." if what else "The agent scrolled at a point."
                review = "this step scrolls where the mouse is: put a click before it if the place matters."
            self.add(action, {"kind": "number", "value": abs(notches)}, line, note, review)
        elif cmd == "type":
            self.add("write", {"kind": "text", "text": rest}, line)
        elif cmd == "key":
            for key in args:
                self.add("keys", {"kind": "text", "text": self.with_held([key.lower()])}, line)
        elif cmd == "hotkey":
            keys = [k.strip().lower() for k in re.split(r"[+\s]+", rest) if k.strip()]
            if keys:
                self.add("keys", {"kind": "text", "text": self.with_held(keys)}, line)
        elif cmd == "keydown":
            for key in (k.strip().lower() for k in re.split(r"[+\s]+", rest) if k.strip()):
                if key not in self.held:
                    self.held.append(key)
        elif cmd == "keyup":
            for key in (k.strip().lower() for k in re.split(r"[+\s]+", rest) if k.strip()):
                if key in self.held:
                    self.held.remove(key)
        elif cmd == "wait":
            try:
                self.add_wait(float(args[0]) if args else 1.0)
            except ValueError:
                self.skip(where, line, "wait needs seconds")
        elif cmd in ("stable", "change"):
            m = re.search(r"(\d+(?:\.\d+)?)s", rec.get("result", ""))
            self.add_wait(max(float(m.group(1)) if m else rec.get("secs", 1.0), SETTLE_MIN))
        elif cmd == "url":
            self.add("keys", {"kind": "text", "text": "ctrl+l"}, line, wait=0.2)
            self.add("write", {"kind": "text", "text": rest}, line, wait=0.3)
            self.add("keys", {"kind": "text", "text": "enter"}, line,
                     f"The agent waited for the page to load; this step waits {URL_WAIT:g} s (longer for a slow "
                     f"page, or add a waituntil step with an image of the loaded page).", wait=URL_WAIT)
        elif cmd == "launch":
            title = (hit.get("window") or {}).get("title")
            note = f"The app opened the window {title!r}." if title else ""
            self.add("open_app", {"kind": "text", "text": rest}, line, note, wait=LAUNCH_WAIT)
            self.window = _esc(title) if title else None
        elif cmd in ("focus", "maximize", "close", "kill"):
            self.window_step(cmd, rest, line, hit)
        elif cmd == "monitor":
            if not rec.get("hit") and view is None:
                self.skip(where, line, "coordinates after it may be on another monitor")
        elif cmd == "click_control":
            self.click_control(rest, line, hit)
        elif cmd == "click_image":
            src = hit.get("source_image") or rest.strip().strip('"')
            what = self._describe(hit)
            did = "The agent clicked this image" + (f" ({what})." if what else ".")
            if not os.path.isfile(src):
                if hit.get("point"):
                    self.mouse("click", hit, line, did + f" ({src} is gone: the step uses a crop.)")
                else:
                    self.skip(where, line, f"the image {src} is not there any more")
                return
            if not hit:
                hit = {}
            self.mouse("click", hit, line, did, image_src=src, label=os.path.splitext(os.path.basename(src))[0])
        elif cmd in ("click_text", "wait_text"):
            self.text_step(cmd, rest, line, hit)
        elif cmd == "expect_window":
            title = (hit.get("window") or {}).get("title")
            self.add("wait_control", {"kind": "control", "kwargs": {"window": _esc(title) if title else rest}}, line,
                     "The agent checked that this window is open; the step waits for it.")
        elif cmd == "expect_control":
            name, window = _name_in_window(rest)
            name, kind = _split_type(name)
            ctl = hit.get("control") or {}
            control = {k: ctl[k] for k in ("control_type", "title", "auto_id") if ctl.get(k)} or \
                {"title": name, **({"control_type": kind} if kind else {})}
            title = (hit.get("window") or {}).get("title")
            window = _esc(title) if title else (window or self.window)
            review = "" if window else "set the window (the agent used the active window)."
            self.add("wait_control", {"kind": "control", "kwargs": {"window": window or NO_WINDOW,
                                                                     "control": control}}, line,
                     "The agent checked that this control is there; the step waits for it.", review)
        elif cmd == "finally:":
            self.final = True
        elif cmd in INSPECT:
            self.skip(where, line, INSPECT[cmd])
        elif cmd in UNSUPPORTED:
            self.skip(where, line, UNSUPPORTED[cmd])
        else:
            self.skip(where, line, "unknown command")

    @staticmethod
    def hit_from_view(args: list[str], view: dict | None) -> dict | None:
        """Screen point of screenshot coordinates, for a log line without recorded hits."""
        try:
            x, y = float(args[0]), float(args[1])
            (ox, oy), (iw, ih), (sw, sh) = view["origin"], view["image"], view["input"]
            return {"point": [ox + round(x * sw / iw), oy + round(y * sh / ih)]}
        except (TypeError, KeyError, ValueError, IndexError, ZeroDivisionError):
            return None

    def window_step(self, cmd: str, rest: str, line: str, hit: dict):
        title = (hit.get("window") or {}).get("title")
        arg = rest.strip().strip('"')
        by_title = bool(arg) and not arg.isdigit() and not arg.lower().endswith(".exe")
        if title:
            target = _esc(title)
        elif by_title:
            target = arg
        elif not arg and self.window:
            target = self.window
        else:
            target = arg or NO_WINDOW
        review = "" if (title or by_title or (not arg and self.window)) else \
            "type the window title (a regular expression, matched anywhere in the title)."
        note = f"The agent {'ended the process of' if cmd == 'kill' else cmd + 'd'} {title!r}." if title else ""
        if cmd == "kill":
            note += " This step closes its window."
        action = {"focus": "focus", "maximize": "maximize", "close": "close", "kill": "close"}[cmd]
        self.add(action, {"kind": "text", "text": target}, line, note.strip(), review)
        if cmd in ("focus", "maximize") and target != NO_WINDOW:
            self.window = target

    def click_control(self, rest: str, line: str, hit: dict):
        name, window = _name_in_window(rest)
        name, kind = _split_type(name)
        if not (hit.get("control") or {}).get("title") and not (hit.get("control") or {}).get("auto_id"):
            control = {"title": name, **({"control_type": kind} if kind else {})}
            hit = dict(hit, control=dict(hit.get("control") or {}, **control))
        if not (hit.get("window") or {}).get("title") and window:
            hit = dict(hit, window={"title": window})
        what = self._describe(hit)
        self.mouse("click", hit, line, f"The agent clicked {what}." if what else "The agent clicked a control.",
                   label=name)

    def text_step(self, cmd: str, rest: str, line: str, hit: dict):
        text, anywhere = rest, False
        if text.lower().startswith("screen:"):
            text, anywhere = text[7:].strip(), True
        if cmd == "click_text":
            sel, _ = self.selector(hit)
            img = hit.get("image") or {}
            if sel or (img.get("path") and not img.get("plain")):
                what = self._describe(hit)
                self.mouse("click", hit, line, f"The agent clicked the text {text!r} (found by OCR)" +
                           (f": {what}." if what else "."), label=text)
                return
            review = "" if anywhere else ("the agent looked in the active window only; the step reads the whole "
                                          "screen: check that the text is not elsewhere too.")
            self.add("click_text", {"kind": "text", "text": text}, line,
                     f"The agent clicked the text {text!r}; the step finds it with OCR (Tesseract).", review)
        else:
            review = "" if anywhere else ("the agent looked in the active window only; the step reads the whole "
                                          "screen.")
            self.add("wait_text", {"kind": "text", "text": text}, line,
                     f"The agent waited for the text {text!r} (OCR, up to 20 s); the step waits for it with OCR "
                     f"(Tesseract).", review)

    # -------------------------------------------------------------- whole entries

    def entry(self, e: dict, label: str):
        records = e.get("steps") or _records_from_log(e)
        self.final = False
        view = e.get("view")
        for rec in records:
            self.final = bool(rec.get("finally"))
            self.step(rec, f"{label} step {rec.get('n', '?')}", view)
        self.final = False
        self.held = []  # act releases held keys at the end of every script
        if e.get("ok", True):
            self.add_wait(_settled(e.get("log")))


def convert(entries: list[dict], include_failed: bool = False, image_folder: str = "images") -> Result:
    """A CyberMonkey document from session log entries (oldest first)."""
    conv = _Converter(image_folder)
    used = []
    for e in entries:
        label = " ".join(p for p in (e.get("_date", ""), str(e.get("time", ""))) if p) or "act call"
        if not e.get("ok", True) and not include_failed:
            first = "; ".join(_split_script(e.get("script", ""))[:3])
            conv.skipped.append(f"{label}: a failed act call ({first}) was left out")
            continue
        used.append((label, e))
        conv.entry(e, label)
    if conv.pending_wait and not conv.steps:
        conv.skipped.append(f"wait: {conv.pending_wait:g} s with no step to wait after")
    source = {"tool": SOURCE_TOOL, "made_by": "save_sequence",
              "converted": datetime.datetime.now().replace(microsecond=0).isoformat()}
    if used:
        source["from"] = sorted({f"{e.get('_date', '')}.jsonl" for _l, e in used if e.get("_date")})
        source["entries"] = [label for label, _e in used]
        views = [e["view"] for _l, e in used if isinstance(e.get("view"), dict)]
        if views:
            source["view"] = views[0]
    doc = {"format": "cybermonkey", "version": 1, "source": source}
    if conv.variables:
        doc["version"] = 3
        doc["variables"] = [{"name": n, "value": "", "param": True} for n in sorted(conv.variables)]
        source["variables"] = sorted(conv.variables)
    doc["steps"] = conv.steps
    review = [f"step {i}: {s['note'].split('Review: ', 1)[-1]}" for i, s in enumerate(conv.steps, 1)
              if s.get("review")]
    return Result(doc, conv.images, conv.skipped, review)


def write(result: Result, path: str, overwrite: bool = False) -> str:
    """Write the document and copy its images next to it. Returns the absolute path."""
    path = os.path.abspath(os.path.expanduser(path))
    if os.path.exists(path) and not overwrite:
        raise FileExistsError(f"{path} exists; pass overwrite=true to replace it")
    folder = os.path.dirname(path)
    os.makedirs(folder, exist_ok=True)
    renames = {}
    for src, rel in result.images:
        dest = os.path.join(folder, *rel.split("/"))
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        final_rel, n = rel, 2
        # Never replace a different picture: another sequence in this folder may use it.
        while os.path.exists(dest) and not filecmp.cmp(src, dest, shallow=False):
            stem, ext = os.path.splitext(rel)
            final_rel = f"{stem}_{n}{ext}"
            dest = os.path.join(folder, *final_rel.split("/"))
            n += 1
        shutil.copyfile(src, dest)
        if final_rel != rel:
            renames[rel] = final_rel
    if renames:
        for s in result.steps:
            t = s.get("target") or {}
            if t.get("kind") == "image" and t.get("path") in renames:
                t["path"] = renames[t["path"]]
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(result.doc, f, indent=2, ensure_ascii=False)
        f.write("\n")
    return path


def save(path: str, last_n: int | None = None, since: str | None = None, include_failed: bool = False,
         overwrite: bool = False, session_dir: str | None = None) -> str:
    """Read the session log, convert, write. Returns a report for the agent."""
    entries = read_entries(last_n=last_n, since=since, session_dir=session_dir)
    if not entries:
        raise ValueError("no act calls recorded for that range (the session log is in "
                         f"{session_dir or _session_dir()})")
    result = convert(entries, include_failed=include_failed)
    if not result.steps:
        raise ValueError("nothing to write: none of the act calls had a step chain() can replay" +
                         ("\nnot converted:\n  " + "\n  ".join(result.skipped) if result.skipped else ""))
    out = write(result, path, overwrite=overwrite)
    used = result.doc["source"].get("entries", [])
    lines = [f"wrote {out}: {len(result.steps)} steps from {len(used)} act call(s)"
             + (f" ({used[0]} .. {used[-1]})" if used else "")
             + (f", {len(result.images)} image(s) in {os.path.join(os.path.dirname(out), 'images')}"
                if result.images else "")
             + f", CyberMonkey format version {result.doc['version']}."]
    if result.review:
        lines.append(f"{len(result.review)} step(s) marked for review:")
        lines.extend("  " + r for r in result.review)
    if result.skipped:
        lines.append("not converted:")
        lines.extend("  " + s for s in result.skipped)
    lines.append("Open it in CyberMonkey (File > Open) to review, debug and replay it.")
    return "\n".join(lines)
