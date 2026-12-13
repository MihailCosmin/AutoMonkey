"""macOS: permissions, screen, typing and windows, and the controls of other programs.

NEVER RUN ON A MAC YET: written from Apple's and pyobjc's documentation and tested against stand-ins
(tests/test_macos.py). Reports are welcome.

Coordinates are points, as the mouse uses them on macOS; screenshots of a Retina display, which have
two pixels for a point, are scaled down to points, so a place found in a picture can be clicked.

Controls: `Atspi` below gives the Accessibility API (AXUIElement) the interface of Linux's AT-SPI
bindings, as far as atspi_funcs.py uses it, so the control actions are the same code on both.

macOS asks the user for two permissions, for the program that runs Python (the terminal, or the
packaged app), in System Settings > Privacy & Security: Accessibility (mouse, keys, controls) and
Screen & System Audio Recording (pictures, window titles). Without them it ignores input silently
and gives pictures of the bare desktop, so both are checked first.
"""
from __future__ import annotations

import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import time

TIMEOUT = 2.0  # seconds one program has to answer a question about its controls


class PermissionMissing(PermissionError):
    """macOS does not let this program control the computer or see the screen yet."""


def _services():
    import ApplicationServices  # pylint: disable=import-outside-toplevel
    return ApplicationServices


def _quartz():
    import Quartz  # pylint: disable=import-outside-toplevel
    return Quartz


# ---------------------------------------------------------------- permissions

def permissions() -> dict:
    """{"accessibility": bool, "screen": bool}; asks nothing."""
    return {"accessibility": bool(_services().AXIsProcessTrusted()), "screen": bool(_quartz().CGPreflightScreenCaptureAccess())}


def ask() -> dict:
    """Let macOS show its questions for what is missing; they take effect after a restart of the program."""
    now = permissions()
    if not now["accessibility"]:
        services = _services()
        services.AXIsProcessTrustedWithOptions({services.kAXTrustedCheckOptionPrompt: True})
    if not now["screen"]:
        _quartz().CGRequestScreenCaptureAccess()
    return now


_allowed = set()


def require(what: str):
    """Raise PermissionMissing, and let macOS ask, when "accessibility" or "screen" is not allowed."""
    if what in _allowed:
        return
    if ask()[what]:
        _allowed.add(what)
        return
    place = {"accessibility": "Accessibility", "screen": "Screen & System Audio Recording"}[what]
    raise PermissionMissing(f"macOS does not allow this yet: switch this program on in System Settings > Privacy & Security > {place}, "
                            "then start it again")


# ---------------------------------------------------------------- screen

def monitors() -> list:
    """(left, top, width, height) of every display in points, the main one at 0, 0; left to right."""
    quartz = _quartz()
    _error, displays, count = quartz.CGGetActiveDisplayList(16, None, None)
    out = []
    for display in list(displays)[:count]:
        bounds = quartz.CGDisplayBounds(display)
        out.append((int(bounds.origin.x), int(bounds.origin.y), int(bounds.size.width), int(bounds.size.height)))
    return sorted(out)


def screenshot(region=None):
    """PIL image of (left, top, width, height) in points; without region the main display, as pyautogui takes it."""
    from PIL import Image  # pylint: disable=import-outside-toplevel
    require("screen")
    if region is None:
        region = next((m for m in monitors() if m[:2] == (0, 0)), None) or monitors()[0]
    left, top, width, height = (int(v) for v in region)
    handle, path = tempfile.mkstemp(suffix=".png")
    os.close(handle)
    try:
        subprocess.run(["/usr/sbin/screencapture", "-x", "-R", f"{left},{top},{width},{height}", path], check=True, capture_output=True)
        with Image.open(path) as file:
            picture = file.convert("RGB")
    finally:
        os.remove(path)
    return picture if picture.size == (width, height) else picture.resize((width, height), Image.LANCZOS)


def windows() -> list:
    """[(title, (left, top, right, bottom), pid)] of the windows on the screen, front to back. Without the
    permission for the screen the title is the program's name."""
    quartz = _quartz()
    found = quartz.CGWindowListCopyWindowInfo(
        quartz.kCGWindowListOptionOnScreenOnly | quartz.kCGWindowListExcludeDesktopElements, quartz.kCGNullWindowID) or []
    out = []
    for window in found:
        if window.get("kCGWindowLayer", 0) != 0:  # the menu bar, the Dock, overlays
            continue
        box = window["kCGWindowBounds"]
        left, top = int(box["X"]), int(box["Y"])
        out.append((str(window.get("kCGWindowName") or window.get("kCGWindowOwnerName") or ""),
                    (left, top, left + int(box["Width"]), top + int(box["Height"])), int(window.get("kCGWindowOwnerPID", 0))))
    return out


# ---------------------------------------------------------------- keyboard

def type_char(char: str):
    """One character, whatever the keyboard layout."""
    quartz = _quartz()
    for down in (True, False):
        event = quartz.CGEventCreateKeyboardEvent(None, 0, down)
        quartz.CGEventKeyboardSetUnicodeString(event, len(char.encode("utf-16-le")) // 2, char)
        quartz.CGEventPost(quartz.kCGHIDEventTap, event)


_installed = False


def install():
    """Make pyautogui, pyscreeze and screeninfo work in points and check the permissions."""
    global _installed  # pylint: disable=global-statement
    if _installed or sys.platform != "darwin":
        return
    _installed = True
    import pyautogui  # pylint: disable=import-outside-toplevel
    import pyscreeze  # pylint: disable=import-outside-toplevel
    import screeninfo  # pylint: disable=import-outside-toplevel

    def shot(imageFilename=None, region=None, **_more):  # pylint: disable=invalid-name  pyscreeze's names
        picture = screenshot(region)
        if imageFilename is not None:
            picture.save(imageFilename)
        return picture
    pyscreeze.screenshot = pyautogui.screenshot = shot

    def get_monitors(*_args, **_kwargs):
        return [screeninfo.Monitor(x=x, y=y, width=w, height=h, name=f"monitor {n}", is_primary=(x, y) == (0, 0))
                for n, (x, y, w, h) in enumerate(monitors(), 1)]
    screeninfo.get_monitors = get_monitors

    low = pyautogui.platformModule
    for name in ("_moveTo", "_dragTo", "_click", "_multiClick", "_mouseDown", "_mouseUp", "_scroll", "_hscroll", "_vscroll",
                 "_keyDown", "_keyUp"):
        def checked(*args, _before=getattr(low, name), **kwargs):
            require("accessibility")
            return _before(*args, **kwargs)
        setattr(low, name, checked)


# ---------------------------------------------------------------- controls, with the interface of AT-SPI

ROLES = {
    "AXApplication": "APPLICATION", "AXWindow": "FRAME", "AXSheet": "DIALOG", "AXDrawer": "DIALOG", "AXButton": "PUSH_BUTTON",
    "AXMenuButton": "PUSH_BUTTON", "AXDisclosureTriangle": "TOGGLE_BUTTON", "AXCheckBox": "CHECK_BOX", "AXRadioButton": "RADIO_BUTTON",
    "AXPopUpButton": "COMBO_BOX", "AXComboBox": "COMBO_BOX", "AXTextField": "TEXT", "AXTextArea": "TEXT", "AXStaticText": "LABEL",
    "AXWebArea": "DOCUMENT_WEB", "AXMenuBar": "MENU_BAR", "AXMenuBarItem": "MENU", "AXMenu": "POPUP_MENU", "AXMenuItem": "MENU_ITEM",
    "AXList": "LIST", "AXTable": "TABLE", "AXOutline": "TREE", "AXRow": "LIST_ITEM", "AXCell": "TABLE_CELL", "AXTabGroup": "PAGE_TAB_LIST",
    "AXGroup": "PANEL", "AXSplitGroup": "SPLIT_PANE", "AXScrollArea": "SCROLL_PANE", "AXScrollBar": "SCROLL_BAR", "AXToolbar": "TOOL_BAR",
    "AXImage": "IMAGE", "AXLink": "LINK", "AXSlider": "SLIDER", "AXProgressIndicator": "PROGRESS_BAR",
}
SUBROLES = {"AXDialog": "DIALOG", "AXSystemDialog": "DIALOG", "AXTabButton": "PAGE_TAB", "AXSecureTextField": "PASSWORD_TEXT"}
ACTIONS = {"AXPress": "click", "AXPick": "activate", "AXOpen": "open", "AXConfirm": "activate", "AXShowMenu": "menu"}
_FIRST = list(ACTIONS)


class _Rect:
    def __init__(self, x, y, width, height):
        self.x, self.y, self.width, self.height = x, y, width, height


class _States:
    """The states of one control, each looked up when it is asked for."""

    def __init__(self, node):
        self.node = node

    def contains(self, state: str) -> bool:
        node = self.node
        if state in ("SHOWING", "VISIBLE"):
            if node.get_role() in ("FRAME", "DIALOG"):
                return not node.ax("AXMinimized") and not node.get_application().ax("AXHidden")
            rect = node.get_extents()
            return rect.width > 0 and rect.height > 0
        if state in ("ENABLED", "SENSITIVE"):
            return node.ax("AXEnabled") is not False
        if state == "ACTIVE":
            return bool(node.ax("AXMain")) and bool(node.get_application().ax("AXFrontmost"))
        if state == "CHECKED":
            return node.ax("AXValue") in (1, True)
        if state == "MULTI_LINE":
            return node.ax("AXRole") == "AXTextArea"
        return bool(node.ax({"FOCUSED": "AXFocused", "SELECTED": "AXSelected", "EXPANDED": "AXExpanded"}.get(state, "")))


class Accessible:
    """One AXUIElement with the methods of Atspi.Accessible."""

    def __init__(self, element):
        self.element = element

    def __eq__(self, other):
        return isinstance(other, Accessible) and self.element == other.element

    def __hash__(self):
        return hash(self.element)

    def ax(self, name: str):
        """An attribute, None when the control has none."""
        if not name:
            return None
        error, value = _services().AXUIElementCopyAttributeValue(self.element, name, None)
        return None if error else value

    def set(self, name: str, value) -> bool:
        return _services().AXUIElementSetAttributeValue(self.element, name, value) == 0

    # what it is

    def get_role(self) -> str:
        return SUBROLES.get(self.ax("AXSubrole") or "") or ROLES.get(self.ax("AXRole") or "", "UNKNOWN")

    def get_role_name(self) -> str:
        return self.get_role().lower().replace("_", " ")

    def get_name(self) -> str:
        if self.ax("AXRole") == "AXStaticText":
            return str(self.ax("AXValue") or self.ax("AXTitle") or "")
        name = self.ax("AXTitle") or self.ax("AXDescription")
        if not name:
            label = self.ax("AXTitleUIElement")
            name = Accessible(label).ax("AXValue") if label is not None else ""
        if not name and self.ax("AXRole") in ("AXRow", "AXCell"):  # lists name the text in a row, not the row
            name = next(filter(None, (Accessible(child).get_name() for child in self.ax("AXChildren") or [])), "")
        return str(name or "")

    def get_accessible_id(self) -> str:
        return str(self.ax("AXIdentifier") or "")

    def get_attributes(self) -> dict:
        return {}

    def get_process_id(self) -> int:
        error, pid = _services().AXUIElementGetPid(self.element, None)
        return 0 if error else int(pid)

    def get_toolkit_name(self) -> str:
        return "AX"

    def get_toolkit_version(self) -> str:
        return ""

    def get_state_set(self) -> _States:
        return _States(self)

    def get_extents(self, _coordinates=None) -> _Rect:
        services = _services()
        position, size = self.ax("AXPosition"), self.ax("AXSize")
        if position is None or size is None:
            return _Rect(0, 0, 0, 0)
        _ok, point = services.AXValueGetValue(position, services.kAXValueCGPointType, None)
        _ok, extent = services.AXValueGetValue(size, services.kAXValueCGSizeType, None)
        return _Rect(int(point.x), int(point.y), int(extent.width), int(extent.height))

    def get_component_iface(self):
        return self

    # the tree: programs, their windows, the controls in them; the menu bar is a child of the main window

    def _children(self) -> list:
        role = self.ax("AXRole")
        if role == "AXApplication":
            return list(self.ax("AXWindows") or [])
        children = list(self.ax("AXChildren") or [])
        if role == "AXWindow" and self.ax("AXMain"):
            menus = self.get_application().ax("AXMenuBar")
            children += [menus] if menus is not None else []
        return children

    def get_child_count(self) -> int:
        self._listed = self._children()  # pylint: disable=attribute-defined-outside-init  for get_child_at_index right after it
        return len(self._listed)

    def get_child_at_index(self, index: int):
        listed = getattr(self, "_listed", None)
        if listed is None:
            listed = self._children()
        return Accessible(listed[index]) if 0 <= index < len(listed) else None

    def get_parent(self):
        parent = self.ax("AXParent")
        return Accessible(parent) if parent is not None else None

    def get_index_in_parent(self) -> int:
        parent = self.get_parent()
        return parent._children().index(self.element) if parent is not None else -1  # pylint: disable=protected-access

    def get_application(self):
        return Accessible(_application(self.get_process_id()))

    def get_accessible_at_point(self, x: int, y: int, _coordinates=None):
        """The child the point is in, as AT-SPI gives it: one level down."""
        error, hit = _services().AXUIElementCopyElementAtPosition(_application(self.get_process_id()), float(x), float(y), None)
        node = Accessible(hit) if not error and hit is not None else None
        for _ in range(64):
            if node is None or node == self:
                return None
            parent = node.get_parent()
            if parent == self:
                return node
            node = parent
        return None

    # what it can do

    def _actions(self) -> list:
        error, names = _services().AXUIElementCopyActionNames(self.element, None)
        return [] if error else sorted(names or [], key=lambda n: _FIRST.index(n) if n in _FIRST else len(_FIRST))

    def get_n_actions(self) -> int:
        return len(self._actions())

    def grab_focus(self) -> bool:
        node = self
        while node is not None and node.get_role() not in ("FRAME", "DIALOG", "APPLICATION"):
            node = node.get_parent()
        self.get_application().set("AXFrontmost", True)
        if node is not None and node.get_role() != "APPLICATION":
            _services().AXUIElementPerformAction(node.element, "AXRaise")
            if node == self:
                return True
        return self.set("AXFocused", True)

    # its text

    def is_text(self) -> bool:
        return self.get_role() in ("TEXT", "PASSWORD_TEXT", "LABEL") or isinstance(self.ax("AXValue"), str)

    def get_character_count(self) -> int:
        return len(str(self.ax("AXValue") or ""))

    def set_text_contents(self, text: str) -> bool:
        return self.set("AXValue", text)


def _application(pid: int):
    services = _services()
    element = services.AXUIElementCreateApplication(pid)
    services.AXUIElementSetMessagingTimeout(element, TIMEOUT)
    return element


def _running() -> list:
    """The programs with a window or a menu bar of their own (NSRunningApplication)."""
    from AppKit import NSWorkspace  # pylint: disable=import-outside-toplevel
    return [app for app in NSWorkspace.sharedWorkspace().runningApplications() if app.activationPolicy() == 0]


class _Desktop:
    def __init__(self):
        self._pids = [app.processIdentifier() for app in _running()]

    def get_child_count(self) -> int:
        return len(self._pids)

    def get_child_at_index(self, index: int):
        return Accessible(_application(self._pids[index]))


class _Names(type):
    """Role.PUSH_BUTTON is "PUSH_BUTTON": every name of AT-SPI exists."""

    def __getattr__(cls, name):
        if name.startswith("_"):
            raise AttributeError(name)
        return name


class Atspi:
    """Stands in for gi.repository.Atspi."""

    class Role(metaclass=_Names):
        pass

    class StateType(metaclass=_Names):
        pass

    class CoordType(metaclass=_Names):
        pass

    class Action:
        @staticmethod
        def get_action_name(node, index: int) -> str:
            name = node._actions()[index]  # pylint: disable=protected-access
            return ACTIONS.get(name, name)

        @staticmethod
        def do_action(node, index: int) -> bool:
            return _services().AXUIElementPerformAction(node.element, node._actions()[index]) == 0  # pylint: disable=protected-access

    class Text:
        @staticmethod
        def get_text(node, start: int, end: int) -> str:
            return str(node.ax("AXValue") or "")[start:end]

    class Selection:
        @staticmethod
        def select_child(node, index: int) -> bool:
            child = node.get_child_at_index(index)
            return child is not None and (child.set("AXSelected", True) or child.get_n_actions() > 0 and Atspi.Action.do_action(child, 0))

    @staticmethod
    def get_desktop(_number: int) -> _Desktop:
        return _Desktop()


def _program(path: str) -> str:
    """/Applications/TextEdit.app: textedit"""
    name = os.path.basename(path.rstrip("/")).lower()
    return name[:-4] if name.endswith(".app") else name


def start_app(command: str, timeout: float = 10) -> Accessible:
    """Start a program by its command, its .app or its name ("TextEdit") and return it."""
    require("accessibility")
    args = shlex.split(command)
    if not args:
        raise ValueError("no command to start")
    process = None
    if shutil.which(args[0]) and not args[0].endswith(".app"):
        process = subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    else:
        found = subprocess.run(["/usr/bin/open", "-a", command], capture_output=True, text=True, check=False)
        if found.returncode:
            raise FileNotFoundError(f"{command!r} could not be started: {found.stderr.strip()}")
    name = _program(command)
    end = time.monotonic() + timeout
    while True:
        for app in _running():
            path = app.bundleURL().path() if app.bundleURL() else ""
            named = {str(app.localizedName() or "").lower(), _program(path)}
            if app.processIdentifier() == process.pid if process else name in named:
                return Accessible(_application(app.processIdentifier()))
        if time.monotonic() >= end:
            raise LookupError(f"{command!r} did not appear within {timeout}s")
        time.sleep(0.2)
