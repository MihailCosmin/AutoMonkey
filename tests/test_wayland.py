"""automonkey.wayland without a desktop: a portal that only writes down what it is sent.

The last test is for a real one (GNOME or KDE Plasma on Wayland): AUTOMONKEY_WAYLAND_INTEGRATION=1 opens a
window, clicks and types in it. The desktop asks for the permission the first time."""
import os
import subprocess
import sys
import threading
import time

import pytest
from PIL import Image

from automonkey import atspi_funcs, key_funcs, screen_funcs, wayland


class Recorder(wayland.Portal):
    def __init__(self, *streams, mutter=False):  # pylint: disable=super-init-not-called
        self._lock, self._mutter, self.mouse, self.sent = threading.RLock(), mutter, None, []
        self._streams = []
        for number, (x, y, width, height, scale) in enumerate(streams, 1):
            stream = wayland.Stream(number, (x, y), (width, height))
            stream.pixels = (width * scale, height * scale)
            self._streams.append(stream)

    def _open(self):
        pass

    def _start_pictures(self):
        pass

    def _picture(self, stream):
        return Image.new("RGB", tuple(int(v) for v in stream.pixels), (stream.node * 50, 0, 0))

    def _notify(self, method, _signature, *values):
        self.sent.append((method.replace("Notify", ""), *values))


@pytest.mark.parametrize("environ, wanted", [
    ({"WAYLAND_DISPLAY": "wayland-0", "XDG_SESSION_TYPE": "wayland"}, True), ({"WAYLAND_DISPLAY": "wayland-0"}, True),
    ({"WAYLAND_DISPLAY": "wayland-0", "XDG_SESSION_TYPE": "x11"}, False), ({"DISPLAY": ":0"}, False)])
def test_is_session(environ, wanted):
    assert wayland.is_session(environ, "linux") is wanted
    assert not wayland.is_session(environ, "win32")


def test_keysym():
    assert [wayland.keysym(k) for k in ("a", "A", "enter", "\n", "F5", "ß", "volumeup")] == [0x61, 0x41, 0xFF0D, 0xFF0D, 0xFFC2, 0xDF, 0x1008FF13]
    assert wayland.keysym("漢") == 0x01000000 + ord("漢")
    with pytest.raises(ValueError, match="unknown key"):
        wayland.keysym("nokey")


def test_coordinates_are_those_of_the_sharpest_monitor():
    portal = Recorder((0, 0, 1280, 800, 2), (1280, 0, 1280, 1024, 1))
    assert portal.monitors() == [(0, 0, 2560, 1600), (2560, 0, 2560, 2048)]
    assert portal.size() == (5120, 2048)
    portal.move(200, 100)
    portal.move(2560 + 200, 100)
    portal.move(99999, -5)
    assert portal.sent == [("PointerMotionAbsolute", 1, 100, 50), ("PointerMotionAbsolute", 2, 100, 50), ("PointerMotionAbsolute", 2, 1279, 0)]
    assert portal.position() == (5119, 0)


def test_gnome_counts_in_pixels_of_the_picture():
    portal = Recorder((0, 0, 1280, 800, 2), (1280, 0, 1280, 1024, 1), mutter=True)
    portal.move(200, 100)
    portal.move(2560 + 200, 100)
    assert portal.sent == [("PointerMotionAbsolute", 1, 200, 100), ("PointerMotionAbsolute", 2, 100, 50)]


def test_screenshot_puts_the_monitors_together():
    portal = Recorder((0, 0, 100, 80, 2), (100, 0, 50, 50, 1))
    picture = portal.screenshot()
    assert picture.size == (300, 160)
    assert [picture.getpixel(p)[0] for p in ((199, 10), (201, 10), (201, 120))] == [50, 100, 0]
    assert portal.screenshot((190, 0, 20, 10)).size == (20, 10)


def test_buttons_and_wheel(monkeypatch):
    monkeypatch.setattr(wayland, "NOTCH_PAUSE", 0)
    portal = Recorder((0, 0, 100, 80, 1))
    portal.button("right", True)  # the first one says where the mouse is
    portal.scroll(2)
    portal.scroll(-1, horizontal=True)
    assert portal.sent == [("PointerMotionAbsolute", 1, 50, 40), ("PointerButton", 0x111, 1), ("PointerAxisDiscrete", 0, -1),
                           ("PointerAxisDiscrete", 0, -1), ("PointerAxisDiscrete", 1, -1)]
    with pytest.raises(ValueError, match="button"):
        portal.button("side", True)


@pytest.fixture(name="portal")
def _portal(monkeypatch):
    portal = Recorder((0, 0, 1280, 800, 1))
    monkeypatch.setattr(wayland, "_portal", portal)
    monkeypatch.setattr(wayland, "_decided", True)
    monkeypatch.setattr(wayland, "is_session", lambda *_args: True)
    return portal


@pytest.mark.skipif(sys.platform == "win32", reason="Windows has its own write()")
def test_write_types_ascii_and_pastes_the_rest(portal, monkeypatch):
    import pyperclip
    copied, pressed = [], []
    monkeypatch.setattr(pyperclip, "copy", copied.append)
    monkeypatch.setattr(key_funcs.pyautogui, "hotkey", lambda *keys: pressed.append(keys))
    monkeypatch.setattr(key_funcs, "_CLIPBOARD_PAUSE", 0)
    key_funcs.write("ab\tȚară x", interval=0)
    assert [e[1] for e in portal.sent if e[2]] == [0x61, 0x62, 0xFF09]
    assert copied == ["Țară x"] and pressed == [("ctrl", "v")]


def test_the_place_of_a_native_window_is_unknown(portal, monkeypatch):
    monkeypatch.setattr(wayland, "x11_windows", lambda: [("Old program", (10, 20, 110, 220))])
    monkeypatch.setattr(atspi_funcs, "get_window", lambda window, timeout: (_ for _ in ()).throw(LookupError()) if window == "None" else window)
    monkeypatch.setattr(atspi_funcs, "_safe_name", str)
    monkeypatch.setattr(screen_funcs.sys, "platform", "linux")
    assert screen_funcs.window_rect("Old") == (10, 20, 110, 220)
    assert screen_funcs.window_rect("None") is None
    with pytest.raises(wayland.PositionUnknown, match="GDK_BACKEND=x11"):
        screen_funcs.window_rect("Native")


def test_the_token_is_kept_for_the_user_only(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    portal = Recorder()
    assert portal._token() == ""
    portal._keep_token("abc")
    assert portal._token() == "abc"
    if sys.platform != "win32":
        assert os.stat(wayland.token_path()).st_mode & 0o077 == 0
    portal._keep_token("")
    assert not os.path.exists(wayland.token_path())


def test_the_stand_in_display_has_a_screen():
    """pyautogui reads screen().width_in_pixels while it is imported on a desktop without XWayland."""
    display = wayland._NoDisplay()  # pylint: disable=protected-access
    assert display.screen().width_in_pixels == 1
    with pytest.raises(AttributeError):
        display.screen().__wrapped__  # pylint: disable=expression-not-assigned


@pytest.mark.skipif(os.environ.get("AUTOMONKEY_WAYLAND_INTEGRATION") != "1", reason="opt-in: needs a Wayland desktop with a user")
def test_a_real_desktop(tmp_path, monkeypatch):
    import numpy
    import pyautogui
    import pyperclip
    import automonkey
    monkeypatch.setattr(wayland, "_decided", False)
    pyperclip.set_clipboard("wl-clipboard")
    log = tmp_path / "log"
    probe = subprocess.Popen([sys.executable, os.path.join(os.path.dirname(__file__), "apps", "wayland_probe.py"), str(log)])
    try:
        assert wayland.active()
        time.sleep(4)
        pyautogui.press("esc")  # GNOME starts in its overview
        time.sleep(1)
        picture = numpy.asarray(pyautogui.screenshot()).astype(int)
        ys, xs = numpy.nonzero((picture[..., 0] > 240) & (picture[..., 1] < 15) & (picture[..., 2] < 15))
        automonkey.chain({"click": (int(xs.max()) - 3, int(ys.max()) - 3)}, {"wait": 0.5, "click": (int(xs.min()) + 3, int(ys.min()) + 3)})
        automonkey.type_in_control("AutoMonkey probe", {"control_type": "Edit"}, "Țară x")
        time.sleep(1)
        lines = log.read_text(encoding="utf-8").splitlines()
        assert lines.count("clicked") == 2 and lines[-1] == "entry Țară x"
    finally:
        probe.kill()
