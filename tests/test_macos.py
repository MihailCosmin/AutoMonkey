"""automonkey.macos against stand-ins for ApplicationServices, Quartz and AppKit. Nothing here ran on a Mac:
the stand-ins behave as Apple's documentation says, pyobjc's way (the out argument comes back after the error)."""
import sys
from types import SimpleNamespace as Obj

import pytest
from PIL import Image

from automonkey import atspi_funcs as af
from automonkey import macos, screen_funcs


class Element:
    """One AXUIElement."""

    def __init__(self, role, title=None, rect=(0, 0, 0, 0), children=(), actions=(), **more):
        self.attributes = {"AXRole": role, "AXTitle": title, "AXPosition": Obj(x=rect[0], y=rect[1]), "AXSize": Obj(width=rect[2], height=rect[3]),
                           "AXChildren": list(children), **{f"AX{k}": v for k, v in more.items()}}
        self.actions, self.done, self.pid = list(actions), [], 7
        for child in self.attributes["AXChildren"]:
            child.attributes["AXParent"] = self


class Mac:
    """The program "Notes" with one window and a menu bar."""

    def __init__(self):
        self.save = Element("AXButton", "Save", (20, 200, 80, 30), actions=["AXShowMenu", "AXPress"], Identifier="save")
        self.field = Element("AXTextField", None, (20, 60, 200, 24), Description="Name", Value="old")
        self.agree = Element("AXCheckBox", "Agree", (20, 100, 80, 20), actions=["AXPress"], Value=0)
        self.rows = [Element("AXRow", None, (20, 130 + 20 * n, 200, 20), [Element("AXCell", None, (20, 130 + 20 * n, 200, 20), [
            Element("AXStaticText", None, (20, 130 + 20 * n, 60, 20), Value=text)])], Selected=False) for n, text in enumerate(("One", "Two"))]
        group = Element("AXGroup", None, (10, 50, 380, 200), [self.field, self.agree, Element("AXTable", None, (20, 130, 200, 40), self.rows), self.save])
        self.window = Element("AXWindow", "My notes", (0, 25, 400, 300), [group], Main=True, Minimized=False)
        self.item = Element("AXMenuItem", "Save As…", actions=["AXCancel", "AXPick", "AXPress"])
        self.bar = Element("AXMenuBar", None, (0, 0, 800, 24), [Element("AXMenuBarItem", "File", (0, 0, 40, 24), [
            Element("AXMenu", None, (0, 24, 100, 50), [self.item])], ["AXPress"])])
        self.program = Element("AXApplication", "Notes", (0, 0, 0, 0), [self.window, self.bar], Windows=[self.window], MenuBar=self.bar, Frontmost=False)
        self.trusted, self.screen, self.asked, self.typed = True, True, [], []

    # ApplicationServices

    kAXTrustedCheckOptionPrompt = "prompt"
    kAXValueCGPointType, kAXValueCGSizeType = 1, 2

    def AXIsProcessTrusted(self):
        return self.trusted

    def AXIsProcessTrustedWithOptions(self, options):
        self.asked.append(options)
        return self.trusted

    def AXUIElementCreateApplication(self, pid):
        assert pid == 7
        return self.program

    def AXUIElementSetMessagingTimeout(self, *_args):
        return 0

    def AXUIElementCopyAttributeValue(self, element, name, _out):
        value = element.attributes.get(name)
        return (-25212, None) if value is None else (0, value)

    def AXUIElementSetAttributeValue(self, element, name, value):
        element.attributes[name] = value
        return 0

    def AXUIElementCopyActionNames(self, element, _out):
        return 0, element.actions

    def AXUIElementPerformAction(self, element, name):
        element.done.append(name)
        if element is self.agree:
            element.attributes["AXValue"] = 1 - element.attributes["AXValue"]
        return 0

    def AXUIElementGetPid(self, element, _out):
        return 0, element.pid

    def AXValueGetValue(self, value, _kind, _out):
        return True, value

    def AXUIElementCopyElementAtPosition(self, element, x, y, _out):
        hit = element
        while True:
            for child in reversed(hit.attributes["AXChildren"]):
                at, size = child.attributes["AXPosition"], child.attributes["AXSize"]
                if at.x <= x < at.x + size.width and at.y <= y < at.y + size.height:
                    hit = child
                    break
            else:
                return 0, hit

    # Quartz

    kCGWindowListOptionOnScreenOnly, kCGWindowListExcludeDesktopElements, kCGNullWindowID, kCGHIDEventTap = 1, 16, 0, 0

    def CGPreflightScreenCaptureAccess(self):
        return self.screen

    def CGRequestScreenCaptureAccess(self):
        self.asked.append("screen")

    def CGGetActiveDisplayList(self, *_args):
        return 0, (1, 2), 2

    def CGDisplayBounds(self, display):
        return Obj(origin=Obj(x=0.0, y=0.0), size=Obj(width=1440.0, height=900.0)) if display == 1 else Obj(
            origin=Obj(x=-1920.0, y=0.0), size=Obj(width=1920.0, height=1080.0))

    def CGWindowListCopyWindowInfo(self, *_args):
        box = {"X": 0, "Y": 25, "Width": 400, "Height": 300}
        return [{"kCGWindowLayer": 25, "kCGWindowBounds": box, "kCGWindowOwnerName": "Clock"},
                {"kCGWindowLayer": 0, "kCGWindowBounds": box, "kCGWindowName": "My notes", "kCGWindowOwnerName": "Notes", "kCGWindowOwnerPID": 7}]

    def CGEventCreateKeyboardEvent(self, _source, _code, down):
        return Obj(down=down)

    def CGEventKeyboardSetUnicodeString(self, event, length, text):
        event.text = (length, text)

    def CGEventPost(self, _tap, event):
        self.typed.append((event.down, *event.text))


@pytest.fixture(name="mac")
def _mac(monkeypatch):
    mac = Mac()
    app = Obj(activationPolicy=lambda: 0, processIdentifier=lambda: 7, localizedName=lambda: "Notes", bundleURL=lambda: Obj(path=lambda: "/Applications/Notes.app"))
    agent = Obj(activationPolicy=lambda: 2, processIdentifier=lambda: 8)
    monkeypatch.setitem(sys.modules, "ApplicationServices", mac)
    monkeypatch.setitem(sys.modules, "Quartz", mac)
    monkeypatch.setitem(sys.modules, "AppKit", Obj(NSWorkspace=Obj(sharedWorkspace=lambda: Obj(runningApplications=lambda: [agent, app]))))
    monkeypatch.setattr(macos, "_allowed", set())
    monkeypatch.setattr(sys, "platform", "darwin")
    af._ROLE_TO_CONTROL_TYPE_CACHE.clear()
    yield mac
    af._ROLE_TO_CONTROL_TYPE_CACHE.clear()


def test_a_missing_permission_is_asked_for_and_named(mac):
    mac.trusted = mac.screen = False
    with pytest.raises(macos.PermissionMissing, match="Privacy & Security > Accessibility"):
        af.get_window("notes", timeout=0)
    with pytest.raises(macos.PermissionMissing, match="Screen & System Audio Recording"):
        macos.screenshot()
    assert {"prompt": True} in mac.asked and "screen" in mac.asked


def test_controls_are_found_and_used(mac, monkeypatch):
    clicks = []
    monkeypatch.setattr(af.pyautogui, "click", lambda x, y, **_more: clicks.append((x, y)))
    af.click_control("My notes", "Save")
    assert clicks == [(60, 215)]
    af.click_control("My notes", {"auto_id": "save"}, invoke=True)
    assert mac.save.done == ["AXPress"]
    af.set_control_text("My notes", {"control_type": "Edit"}, "new")
    assert af.get_control_text("My notes", "Name") == "new"
    af.check_control("My notes", "Agree")
    af.check_control("My notes", "Agree")
    assert mac.agree.done == ["AXPress"]
    with pytest.raises(LookupError, match="Closest names seen.*Save"):
        af.get_control("My notes", "Nope", timeout=0)
    assert af.control_exists("My notes", {"control_type": "Button", "title": "Save"})


def test_typing_focuses_the_field(mac, monkeypatch):
    monkeypatch.setattr(af, "write", lambda text, interval: mac.typed.append(text))
    af.type_in_control("My notes", "Name", "anna")
    assert mac.field.attributes["AXFocused"] is True and mac.program.attributes["AXFrontmost"] is True
    assert mac.window.done == ["AXRaise"] and mac.typed == ["anna"]


def test_menus_are_those_of_the_program(mac):
    af.select_menu("My notes", "File->Save As…")
    assert mac.item.done == ["AXPress"]


def test_rows_have_the_name_of_their_text(mac):
    table = macos.Accessible(mac.rows[0].attributes["AXParent"])
    assert [table.get_child_at_index(n).get_name() for n in range(table.get_child_count())] == ["One", "Two"]
    assert macos.Atspi.Selection.select_child(table, 1) and mac.rows[1].attributes["AXSelected"] is True
    assert table.get_child_at_index(1).get_index_in_parent() == 1


def test_the_control_under_a_point(mac):
    node, path = af.get_window("My notes", timeout=0), []
    while (child := node.get_accessible_at_point(60, 215)) is not None:
        path.append(child.get_role())
        node = child
    assert path == ["PANEL", "PUSH_BUTTON"] and node.element is mac.save


def test_windows_and_monitors(mac):
    assert screen_funcs.window_rect("notes$") == (0, 25, 400, 325)
    assert screen_funcs.window_at(10, 30) == ("My notes", (0, 25, 400, 325)) and screen_funcs.window_at(900, 30) is None
    assert macos.monitors() == [(-1920, 0, 1920, 1080), (0, 0, 1440, 900)]


def test_a_retina_picture_is_scaled_to_points(mac, monkeypatch):
    def run(args, **_more):
        assert args[:4] == ["/usr/sbin/screencapture", "-x", "-R", "0,0,1440,900"]
        Image.new("RGB", (2880, 1800), "red").save(args[4])
    monkeypatch.setattr(macos.subprocess, "run", run)
    assert macos.screenshot().size == (1440, 900)


def test_text_is_typed_as_characters(mac):
    macos.type_char("ț")
    macos.type_char("😀")
    assert mac.typed == [(True, 1, "ț"), (False, 1, "ț"), (True, 2, "😀"), (False, 2, "😀")]


def test_start_app_by_name(mac, monkeypatch):
    started = []
    monkeypatch.setattr(macos.shutil, "which", lambda _name: None)
    monkeypatch.setattr(macos.subprocess, "run", lambda args, **_more: started.append(args) or Obj(returncode=0))
    assert af.start_app("/Applications/Notes.app", timeout=1).get_name() == "Notes"
    assert started == [["/usr/bin/open", "-a", "/Applications/Notes.app"]]
