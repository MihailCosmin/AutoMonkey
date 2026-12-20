"""The accessibility tree, for AI agents: what controls a window has, where they are
(in screenshot coordinates), which one has the keyboard focus.

Testing through the tree is how an agent can be *complete*: list every menu item,
button and link of a window, then click each one with the real mouse. Coordinates
are image pixels of the latest screenshot, like everywhere else in the AI layer.

Windows uses UI Automation (through pywinauto), Linux AT-SPI (atspi_tree.py). Apps expose
a tree when their toolkit supports it: Win32, WinForms, WPF, WinUI, Qt, GTK, Flutter,
Electron/Chromium, and egui with AccessKit (eframe's default). DearPyGui and other
canvas-drawn UIs expose nothing; use OCR (`find_text`) and screenshots for them.
"""
from __future__ import annotations

import ctypes
import re
import sys
import unicodedata

from . import screen, windows

# Control types worth listing when the agent asks for "what can I click?".
INTERACTIVE = {"Button", "MenuItem", "Hyperlink", "CheckBox", "RadioButton", "ComboBox", "Edit",
               "ListItem", "TabItem", "TreeItem", "Slider", "Spinner", "SplitButton", "MenuBar",
               "Menu", "DataItem", "Document", "ScrollBar", "Thumb", "HeaderItem"}


# Typographic characters apps use in labels ("Don’t save", “Open…”) and the plain ones
# an agent types.
_PLAIN = str.maketrans({"\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"', "\u2026": "...",
                        "\u2013": "-", "\u2014": "-", "\u00a0": " ", "&": None})


def normalize(name: str) -> str:
    """Lower-case, plain-ASCII punctuation, accents removed (OCR confuses e-diaeresis,
    e-acute and e-grave), mnemonic '&' removed, spaces collapsed."""
    text = unicodedata.normalize("NFKD", name.translate(_PLAIN))
    text = "".join(c for c in text if not unicodedata.combining(c))
    return " ".join(text.lower().split())


# A shortcut some toolkits append to a menu item's name: "Zoom In Ctrl++", "Quit Ctrl+Q", "Close Alt+F4".
_SHORTCUT = re.compile(r"\s+(?:(?:ctrl|control|alt|shift|meta|super|cmd|command|opt|option)\s*\+\s*)+\S+$",
                       re.I)

# Control type names (as `controls` prints them) accepted as "Type:Name" in find().
CONTROL_TYPES = {t.lower(): t for t in INTERACTIVE | {
    "Text", "Window", "Pane", "Group", "List", "Tab", "Tree", "Table", "ToolBar", "StatusBar", "Image",
    "ToolTip", "Separator", "Custom", "Menu", "Document"}}


def strip_shortcut(name: str) -> str:
    """The visible label of a menu item: the text before a tab, without a trailing shortcut."""
    return _SHORTCUT.sub("", name.split("\t")[0].strip())


def split_type(name: str) -> tuple[str, str | None]:
    """"MenuItem:Help" -> ("Help", "MenuItem"); a name whose prefix is no control type is unchanged."""
    head, sep, tail = name.partition(":")
    kind = CONTROL_TYPES.get(head.strip().lower())
    if sep and kind and tail.strip():
        return tail.strip(), kind
    return name, None


def _require_supported():
    if sys.platform not in ("win32", "linux"):
        raise RuntimeError("the accessibility helpers of the AI layer are implemented on Windows "
                           "(UI Automation) and Linux (AT-SPI) only")


def _root(window: str | int):
    if sys.platform != "win32":
        from . import atspi_tree
        w, top, _popups = atspi_tree.root(window)
        return w, top
    from pywinauto.uia_element_info import UIAElementInfo
    w = windows.find_window(window)
    return w, UIAElementInfo(w["id"])


def _props(ei) -> dict:
    """Cheap, exception-safe snapshot of one element."""
    def get(attr, default=None):
        try:
            return getattr(ei, attr)
        except Exception:
            return default
    r = get("rectangle")
    rect = screen_rect = None
    if r is not None and r.right > r.left and r.bottom > r.top:
        screen_rect = (r.left, r.top, r.right - r.left, r.bottom - r.top)  # physical screen pixels
        v = screen.view()
        x0, y0 = v.to_image(r.left, r.top)
        x1, y1 = v.to_image(r.right, r.bottom)
        rect = (x0, y0, x1 - x0, y1 - y0)
    return dict(type=get("control_type", "") or "", name=(get("name", "") or "").strip(),
                auto_id=get("automation_id", "") or "", enabled=get("enabled", True), rect=rect,
                screen_rect=screen_rect)


def _toggle(ei) -> str:
    if sys.platform != "win32":
        from . import atspi_tree
        return atspi_tree.toggle(ei)
    try:
        from pywinauto.controls.uiawrapper import UIAWrapper
        state = UIAWrapper(ei).get_toggle_state()
        return {0: "off", 1: "on", 2: "mixed"}.get(state, "")
    except Exception:
        return ""


def describe(p: dict, toggle: str = "") -> str:
    parts = [p["type"] or "?"]
    if p["name"]:
        parts.append(repr(p["name"]))
    if p["auto_id"]:
        parts.append(f"id={p['auto_id']}")
    if p["rect"]:
        x, y, w, h = p["rect"]
        parts.append(f"click {x + w // 2},{y + h // 2} (box {x},{y} {w}x{h})")
    else:
        parts.append("(no box: off screen or hidden)")
    if not p["enabled"]:
        parts.append("DISABLED")
    if toggle:
        parts.append(f"toggle={toggle}")
    return " ".join(parts)


def _popups(w: dict) -> list:
    """Top-level popups the window's process shows outside its own tree: Win32 and WinUI
    menus, dropdown lists, flyouts and owned dialogs. Qt and egui put open menus inside
    the window's tree, other toolkits make them separate top-level windows."""
    from pywinauto.uia_element_info import UIAElementInfo
    found = []
    try:
        tops = UIAElementInfo().children()
    except Exception:
        return found
    for top in tops:
        try:
            if top.process_id != w["pid"] or not top.handle or top.handle == w["id"]:
                continue
            owned = windows._root(top.handle) == windows._root(w["id"])
            style = ctypes.windll.user32.GetWindowLongW(top.handle, -16) & 0xFFFFFFFF  # GWL_STYLE
            popup = style & 0x80000000 and not style & 0x00C00000  # WS_POPUP without WS_CAPTION
            if owned or popup or top.control_type in ("Menu", "List", "ToolTip"):
                found.append(top)
        except Exception:
            continue
    return found


def walk(window: str | int, depth: int | None = None, interactive_only: bool = False):
    """Yield (level, element_info, props) for every element of the window and of its open
    popups (menus, dropdowns), depth first."""
    _require_supported()
    if sys.platform != "win32":
        from . import atspi_tree
        yield from atspi_tree.walk(window, depth, interactive_only, INTERACTIVE)
        return
    w, root = _root(window)
    stack = [(0, root)] + [(1, p) for p in reversed(_popups(w))]
    while stack:
        level, ei = stack.pop()
        p = _props(ei)
        if level and (not interactive_only or p["type"] in INTERACTIVE):
            yield level, ei, p
        if depth is None or level < depth:
            try:
                kids = ei.children()
            except Exception:
                kids = []
            stack.extend((level + 1, k) for k in reversed(kids))


def tree(window: str | int, depth: int | None = None, interactive_only: bool = False,
         max_items: int = 400) -> str:
    """Compact, indented control list with click points in screenshot coordinates."""
    w, _root_ei = _root(window)
    lines = [f"window {w['title']!r} [{w['wm_class']}]"]
    for n, (level, ei, p) in enumerate(walk(window, depth, interactive_only)):
        if n >= max_items:
            lines.append(f"... more than {max_items} controls; pass a smaller depth or interactive_only")
            break
        toggle = _toggle(ei) if p["type"] in ("CheckBox", "Button", "RadioButton", "MenuItem") else ""
        lines.append("  " * level + describe(p, toggle))
    if len(lines) == 1:
        lines.append("  (no accessible controls: the app draws its own UI without an accessibility tree; "
                     "use OCR and screenshots)")
    return "\n".join(lines)


def find(window: str | int, name: str, control_type: str | None = None) -> dict:
    """The control whose name matches `name` (exact, else case-insensitive substring),
    optionally of `control_type`. Visible, interactive, enabled matches win: a web form's
    <label for=...> has the same name as its field, and clicking the label does not open a
    <select>. `name` may start with a control type to tell apart controls that share a name
    (the menu bar's Help and a page's Help link): "MenuItem:Help", "Hyperlink:Help"."""
    _require_supported()
    return pick([p for _level, _ei, p in walk(window)], name, control_type, window)


def _visible_areas(window: str | int) -> list[tuple[int, int, int, int]]:
    """Screen rects (physical pixels) where the window's controls can be clicked: the
    window itself and its open popups (menus and dropdowns reach past the window)."""
    if sys.platform != "win32":
        from . import atspi_tree
        w, _top, popups = atspi_tree.root(window)
        areas = [(w["x"], w["y"], w["w"], w["h"])]
        for acc in popups:
            try:
                areas.append(atspi_tree.screen_extents(acc))
            except Exception:
                pass
        return areas
    w = windows.find_window(window)
    areas = [(w["x"], w["y"], w["w"], w["h"])]
    for ei in _popups(w):
        try:
            r = ei.rectangle
            areas.append((r.left, r.top, r.right - r.left, r.bottom - r.top))
        except Exception:
            pass
    return areas


def _inside(p: dict, areas: list[tuple[int, int, int, int]]) -> bool:
    if not p["screen_rect"]:
        return False
    x, y, w, h = p["screen_rect"]
    cx, cy = x + w / 2, y + h / 2
    return any(ax <= cx < ax + aw and ay <= cy < ay + ah for ax, ay, aw, ah in areas)


def _offscreen(ei) -> bool:
    """UI Automation's IsOffscreen: Chromium sets it for page elements scrolled out of view."""
    if sys.platform != "win32":
        return False
    try:
        return bool(ei.element.CurrentIsOffscreen)
    except Exception:
        return False


def _scroll_into_view(ei) -> bool:
    """Ask the app to scroll the element into view (UIA ScrollItemPattern, AT-SPI scroll_to)."""
    try:
        if sys.platform != "win32":
            from . import atspi_tree
            Atspi = atspi_tree._atspi()
            return bool(ei.scroll_to(Atspi.ScrollType.ANYWHERE))
        from pywinauto.controls.uiawrapper import UIAWrapper
        UIAWrapper(ei).iface_scroll_item.ScrollIntoView()
        return True
    except Exception:
        return False


def _snapshot(ei) -> dict:
    if sys.platform != "win32":
        from . import atspi_tree
        return atspi_tree.props(ei)
    return _props(ei)


def find_clickable(window: str | int, name: str) -> dict:
    """find(), then make sure the control's centre lies inside its window (or one of the
    window's open popups): a control scrolled out of view still reports a box (Chromium
    does), and clicking there hits the taskbar or another window. Such a control is
    scrolled into view first; LookupError if it stays outside."""
    _require_supported()
    pairs = [(ei, p) for _level, ei, p in walk(window)]
    p = pick([p for _ei, p in pairs], name, None, window)
    ei = next(e for e, q in pairs if q is p)
    areas = _visible_areas(window)
    if _inside(p, areas) and not _offscreen(ei):
        return p
    if _scroll_into_view(ei):
        import time
        for _ in range(10):  # smooth scrolling takes a moment
            time.sleep(0.1)
            q = _snapshot(ei)
            if _inside(q, areas):
                time.sleep(0.15)
                return _snapshot(ei)
    if _inside(p, areas):  # IsOffscreen without a way to scroll: the box is still in the window
        return p
    if not p["screen_rect"]:
        raise LookupError(f"control {name!r} has no on-screen box (hidden, collapsed or scrolled away)")
    x, y, w, h = p["screen_rect"]
    raise LookupError(f"control {name!r} is outside its window (centre {x + w // 2},{y + h // 2} in screen "
                      f"pixels) and could not be scrolled into view; scroll the window first")


def pick(items: list[dict], name: str, control_type: str | None = None, window: str | int = "") -> dict:
    """The best match of find() among already collected control snapshots."""
    if control_type is None:
        name, control_type = split_type(name)
    want = normalize(name)
    exact, partial = [], []
    for p in items:
        if control_type and p["type"].lower() != control_type.lower():
            continue
        nm = normalize(p["name"])
        # The visible text before a tab is the label; after it comes the shortcut ("Select All	Ctrl+A").
        label = normalize(strip_shortcut(p["name"]))
        auto_id = p["auto_id"].lower()
        # Qt reports objectName paths ("...splitter.QWidget.nameEdit"): match the last part too.
        if want in (nm, label) or auto_id == name.strip().lower() or auto_id.endswith("." + name.strip().lower()):
            exact.append(p)
        elif want and want in nm:
            partial.append(p)
    for group in (exact, partial):
        group.sort(key=lambda p: (p["rect"] is None, p["type"] not in INTERACTIVE, not p["enabled"]))
        if group:
            return group[0]
    kind = f" {control_type}" if control_type else ""
    raise LookupError(f"no{kind} control named {name!r} in window {window!r} (see `controls`)")


TEXTUAL = {"Text", "Button", "CheckBox", "RadioButton", "MenuItem", "TabItem", "ListItem", "HeaderItem",
           "Hyperlink", "TreeItem", "DataItem", "SplitButton"}


def clipped(window: str | int, max_items: int = 120) -> list[str]:
    """Labels whose visible text is cut off: the control's full name (from the
    accessibility tree) is compared with what OCR reads inside its box on screen. A
    clear, shorter prefix (or an ellipsis) means the text is clipped or elided.
    Controls whose name isn't their visible text (icon buttons) never match a prefix,
    so they are skipped rather than reported."""
    from . import ocr
    img = screen.grab()
    s = 1 / screen.view().scale
    found, checked = [], 0
    for _level, _ei, p in walk(window):
        if p["type"] not in TEXTUAL or not p["rect"] or len(normalize(p["name"])) < 6:
            continue
        checked += 1
        if checked > max_items:
            break
        x, y, w, h = p["rect"]
        crop = img.crop((round(x * s), round(y * s), round((x + w) * s), round((y + h) * s)))
        seen = normalize(ocr.read_image(crop))  # normalize() also folds line breaks
        full = normalize(p["name"])
        elided = seen.endswith("...") or seen.endswith("..")
        core = seen.rstrip(". ")
        if len(core) < 3 or not full.startswith(core[:max(3, len(core) - 2)]):
            continue
        if elided or len(core) < 0.85 * len(full):
            found.append(f"{describe(p)} shows only {seen!r}")
    return found


def focused() -> dict:
    """The element that has the keyboard focus, anywhere on the desktop."""
    _require_supported()
    if sys.platform != "win32":
        from . import atspi_tree
        return atspi_tree.focused()
    from pywinauto.uia_defines import IUIA
    from pywinauto.uia_element_info import UIAElementInfo
    return _props(UIAElementInfo(IUIA().iuia.GetFocusedElement()))
