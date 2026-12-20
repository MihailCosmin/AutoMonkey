"""Mouse, keyboard and screen on a Wayland desktop, through the desktop portal.

Wayland lets no program read the screen or send input by itself. The desktop does both on
its behalf after the user has agreed in a dialog: org.freedesktop.portal.RemoteDesktop for
the input, its ScreenCast streams (PipeWire) for the picture. GNOME and KDE Plasma have that
portal; wlroots desktops (sway, labwc, Hyprland) have not, and there everything stays as it
was: input reaches X11 (XWayland) programs only.

install() replaces the functions pyautogui and pyscreeze call for the mouse, the keys, the
screen size and screenshots (and screeninfo.get_monitors), so every action of AutoMonkey
works unchanged. Nothing is asked before the first of them is used.

Coordinates are pixels of the picture, like everywhere else in AutoMonkey: the desktop's own
(logical) coordinates times its highest display scale.

The dialog: switch on "Allow Remote Interaction" and share ALL monitors. The answer is kept
(the desktop gives a token, saved in ~/.local/state/automonkey/wayland-portal), so it is asked
once per program; revoke it in the desktop's settings.

Needs python3-gi, and for pictures gir1.2-gst-plugins-base-1.0 and gstreamer1.0-pipewire (not from pip).
AUTOMONKEY_WAYLAND=off leaves the portal alone (default: auto).

What Wayland does not tell: where the mouse is (position() is where AutoMonkey moved it last, so
the fail-safe corner does not stop a run: use the desktop's own stop button, the coloured sign in
GNOME's top bar) and where the windows of native Wayland programs are.
"""
from __future__ import annotations

import atexit
import ctypes
import ctypes.util
import os
import sys
import threading
import time

PORTAL = "org.freedesktop.portal.Desktop"
PATH = "/org/freedesktop/portal/desktop"
REMOTE = "org.freedesktop.portal.RemoteDesktop"
CAST = "org.freedesktop.portal.ScreenCast"
REQUEST = "org.freedesktop.portal.Request"
KEYBOARD, POINTER = 1, 2
MONITOR = 1
HIDDEN_CURSOR = 1
UNTIL_REVOKED = 2

ASK_TIMEOUT = 120.0  # seconds the user has to answer the dialog
FRAME_TIMEOUT = 10.0  # seconds until the first picture
FRAME_RATE = 15  # pictures a second at most: the streams stay open while the program runs
NOTCH_PAUSE = 0.01
WARM_UP = 0.3
IN_USE = 60.0  # a session that ends this soon after it was used was stopped by the user, and is not opened again by the same step

BUTTONS = {"left": 0x110, "right": 0x111, "middle": 0x112, 1: 0x110, 2: 0x112, 3: 0x111}

KEYSYMS = {
    "enter": 0xFF0D, "return": 0xFF0D, "\n": 0xFF0D, "\r": 0xFF0D, "tab": 0xFF09, "\t": 0xFF09, "space": 0x20, "backspace": 0xFF08,
    "\b": 0xFF08, "esc": 0xFF1B, "escape": 0xFF1B, "delete": 0xFFFF, "del": 0xFFFF, "insert": 0xFF63, "home": 0xFF50, "end": 0xFF57,
    "pageup": 0xFF55, "pgup": 0xFF55, "pagedown": 0xFF56, "pgdn": 0xFF56, "left": 0xFF51, "up": 0xFF52, "right": 0xFF53, "down": 0xFF54,
    "shift": 0xFFE1, "shiftleft": 0xFFE1, "shiftright": 0xFFE2, "ctrl": 0xFFE3, "ctrlleft": 0xFFE3, "ctrlright": 0xFFE4,
    "alt": 0xFFE9, "altleft": 0xFFE9, "altright": 0xFFEA, "option": 0xFFE9, "win": 0xFFEB, "winleft": 0xFFEB, "winright": 0xFFEC,
    "command": 0xFFEB, "super": 0xFFEB, "capslock": 0xFFE5, "numlock": 0xFF7F, "scrolllock": 0xFF14, "pause": 0xFF13,
    "printscreen": 0xFF61, "prntscrn": 0xFF61, "prtsc": 0xFF61, "prtscr": 0xFF61, "print": 0xFF61, "apps": 0xFF67, "help": 0xFF6A,
    "multiply": 0xFFAA, "add": 0xFFAB, "separator": 0xFFAC, "subtract": 0xFFAD, "decimal": 0xFFAE, "divide": 0xFFAF,
    "volumemute": 0x1008FF12, "volumedown": 0x1008FF11, "volumeup": 0x1008FF13,
    **{f"num{n}": 0xFFB0 + n for n in range(10)}, **{f"f{n}": 0xFFBD + n for n in range(1, 25)},
}


class WaylandError(RuntimeError):
    """The desktop portal cannot do what was asked."""


class WaylandDenied(WaylandError):
    """The user did not allow it, or took the permission back."""


class PositionUnknown(LookupError):
    """The window belongs to a native Wayland program: no program is told where it is on the screen."""


def is_session(environ=None, platform: str | None = None) -> bool:
    """True in a Wayland session."""
    environ = os.environ if environ is None else environ
    return ((platform or sys.platform).startswith("linux") and bool(environ.get("WAYLAND_DISPLAY"))
            and environ.get("XDG_SESSION_TYPE", "").lower() != "x11")


def token_path() -> str:
    state = os.environ.get("XDG_STATE_HOME") or os.path.join(os.path.expanduser("~"), ".local", "state")
    return os.path.join(state, "automonkey", "wayland-portal")


_xkb = None


def keysym(key: str) -> int:
    """The X keysym of a pyautogui key name or of one character."""
    if key in KEYSYMS:
        return KEYSYMS[key]
    if len(key) != 1:
        named = KEYSYMS.get(key.lower())
        if named is None:
            raise ValueError(f"unknown key {key!r}")
        return named
    code = ord(key)
    if 0x20 <= code <= 0x7E or 0xA0 <= code <= 0xFF:
        return code
    global _xkb  # pylint: disable=global-statement
    if _xkb is None:
        try:
            _xkb = ctypes.CDLL(ctypes.util.find_library("xkbcommon") or "libxkbcommon.so.0").xkb_utf32_to_keysym
            _xkb.argtypes, _xkb.restype = (ctypes.c_uint32,), ctypes.c_uint32
        except (OSError, AttributeError):
            _xkb = False
    return (_xkb(code) if _xkb else 0) or 0x01000000 + code  # layouts name some letters by their old keysym (abreve)


class Stream:
    """One shared monitor: where it is (the desktop's coordinates) and its newest picture."""

    def __init__(self, node: int, position, size):
        self.node = node
        self.x, self.y = position
        self.width, self.height = size
        self.pixels = (self.width, self.height)
        self.pipeline = self.sink = None

    @property
    def scale(self) -> float:
        return self.pixels[0] / self.width if self.width else 1.0


def _gst():
    try:
        import gi  # pylint: disable=import-outside-toplevel
        gi.require_version("Gst", "1.0")
        from gi.repository import Gst  # pylint: disable=import-outside-toplevel
    except (ImportError, ValueError) as err:
        raise WaylandError("pictures of a Wayland screen need GStreamer: sudo apt install gir1.2-gst-plugins-base-1.0 "
                           "gstreamer1.0-pipewire (or your distribution's packages)") from err
    if not Gst.is_initialized():
        Gst.init(None)
    if Gst.ElementFactory.find("pipewiresrc") is None:
        raise WaylandError("pictures of a Wayland screen need GStreamer's PipeWire plugin: sudo apt install gstreamer1.0-pipewire "
                           "(or your distribution's package)")
    return Gst


class Portal:
    """One remote desktop session with the desktop. Opened by the first call that needs it; safe to use from several threads."""

    def __init__(self):
        from gi.repository import Gio, GLib  # pylint: disable=import-outside-toplevel
        self.Gio, self.GLib = Gio, GLib
        self._lock = threading.RLock()
        self._bus = self._session = None
        self._streams, self._pictures = [], False
        self._count = 0
        self._mutter = self._gone = False
        self._context, self._used = None, 0.0
        self.mouse = None

    # the bus

    def _connect(self):
        if self._bus is None or self._bus.is_closed():
            address = self.Gio.dbus_address_get_for_bus_sync(self.Gio.BusType.SESSION, None)
            flags = self.Gio.DBusConnectionFlags
            self._bus = self.Gio.DBusConnection.new_for_address_sync(
                address, flags.AUTHENTICATION_CLIENT | flags.MESSAGE_BUS_CONNECTION, None, None)
            self._bus.set_exit_on_close(False)
        return self._bus

    def _send(self, interface, method, signature, values, timeout=10.0):
        return self._connect().call_sync(PORTAL, PATH, interface, method, self.GLib.Variant(signature, values), None,
                                         self.Gio.DBusCallFlags.NONE, int(timeout * 1000), None)

    def available(self) -> bool:
        """Whether the desktop lets programs control the mouse and the keyboard."""
        try:
            with self._lock:
                answer = self._send("org.freedesktop.DBus.Properties", "Get", "(ss)", (REMOTE, "AvailableDeviceTypes")).unpack()[0]
        except self.GLib.Error:
            return False
        return answer & (KEYBOARD | POINTER) == KEYBOARD | POINTER

    def _ask(self, interface, method, signature, values, options, timeout=10.0):
        """A portal method that answers later, with the Response signal of a Request object."""
        GLib = self.GLib
        self._count += 1
        token = f"automonkey{os.getpid()}_{self._count}"
        bus, box = self._connect(), []
        path = f"/org/freedesktop/portal/desktop/request/{bus.get_unique_name()[1:].replace('.', '_')}/{token}"
        context = GLib.MainContext.new()
        context.push_thread_default()  # the signal comes here, whatever main loop the program has
        try:
            seen = bus.signal_subscribe(PORTAL, REQUEST, "Response", path, None, self.Gio.DBusSignalFlags.NONE,
                                        lambda *args: box.append(args[5].unpack()))
            try:
                options = {"handle_token": GLib.Variant("s", token), **options}
                self._send(interface, method, signature, (*values, options))
                end = time.monotonic() + timeout
                while not box:
                    if time.monotonic() >= end:
                        try:
                            bus.call_sync(PORTAL, path, REQUEST, "Close", None, None, self.Gio.DBusCallFlags.NONE, 2000, None)
                        except GLib.Error:
                            pass
                        raise WaylandDenied("nobody answered the desktop's question whether this program may control the mouse and the "
                                            f"keyboard within {timeout:.0f} s")
                    if not context.iteration(False):
                        time.sleep(0.01)
            finally:
                bus.signal_unsubscribe(seen)
        finally:
            context.pop_thread_default()
        code, results = box[0]
        if code == 1:
            raise WaylandDenied("the desktop asked whether this program may control the mouse and the keyboard, and the answer was no")
        if code:
            raise WaylandError(f"the desktop portal ended {method} without an answer")
        return results

    # the session

    def _ended(self) -> bool:
        while self._context.iteration(False):
            pass
        return self._gone

    def _watch(self, session):
        """Notice when the user or the desktop ends the session."""
        self._gone, self._context = False, self.GLib.MainContext.new()

        def closed(*_args):
            self._gone = True
        self._context.push_thread_default()
        try:
            self._bus.signal_subscribe(PORTAL, "org.freedesktop.portal.Session", "Closed", session, None,
                                       self.Gio.DBusSignalFlags.NONE, closed)
        finally:
            self._context.pop_thread_default()

    def _open(self):
        now = time.monotonic()
        if self._session is not None:
            if not self._ended():
                self._used = now
                return
            stopped = now - self._used < IN_USE
            self.close()
            if stopped:
                raise WaylandDenied("the remote control was ended in the desktop (its stop button, or the screen was locked)")
        Variant = self.GLib.Variant
        try:
            made = self._ask(REMOTE, "CreateSession", "(a{sv})", (), {"session_handle_token": Variant("s", f"automonkey{os.getpid()}_{time.time_ns()}")})
            session = made["session_handle"]
            options = {"types": Variant("u", KEYBOARD | POINTER), "persist_mode": Variant("u", UNTIL_REVOKED)}
            token = self._token()
            if token:
                options["restore_token"] = Variant("s", token)
            self._ask(REMOTE, "SelectDevices", "(oa{sv})", (session,), options)
            self._ask(CAST, "SelectSources", "(oa{sv})", (session,), {"types": Variant("u", MONITOR), "multiple": Variant("b", True),
                                                                  "cursor_mode": Variant("u", HIDDEN_CURSOR)})
            started = self._ask(REMOTE, "Start", "(osa{sv})", (session, ""), {}, ASK_TIMEOUT)
        except self.GLib.Error as err:
            raise WaylandError(f"the desktop portal refused: {err.message}") from None
        if started.get("devices", 0) & (KEYBOARD | POINTER) != KEYBOARD | POINTER:
            self._close_session(session)
            raise WaylandDenied('the mouse and the keyboard were not allowed: switch on "Allow Remote Interaction" in the desktop\'s dialog')
        streams = [Stream(node, more.get("position", (0, 0)), more.get("size", (0, 0))) for node, more in started.get("streams", [])]
        if not streams:
            self._close_session(session)
            if token:  # kept for monitors that are no longer there: the desktop does not ask then
                self._keep_token("")
                self._open()
                return
            raise WaylandDenied("no monitor was shared: choose all monitors in the desktop's dialog")
        self._keep_token(started.get("restore_token", ""))
        self._session, self._streams, self._pictures = session, streams, False
        self._used = time.monotonic()
        self._watch(session)
        self._mutter = self._bus.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "NameHasOwner",
                                           Variant("(s)", ("org.gnome.Mutter.RemoteDesktop",)), None, self.Gio.DBusCallFlags.NONE, 5000,
                                           None).unpack()[0]
        try:
            self._start_pictures()
        except WaylandError:
            if any(not stream.width for stream in streams):
                raise  # the size comes with the pictures
            # the mouse and the keyboard work without them; screenshot() says what is missing
        # Without another keyboard or mouse, programs see these two only once they were used, and miss that first event.
        for method, signature, values in (("NotifyPointerMotion", "dd", (0.0, 0.0)), ("NotifyKeyboardKeysym", "iu", (KEYSYMS["shift"], 1)),
                                          ("NotifyKeyboardKeysym", "iu", (KEYSYMS["shift"], 0))):
            try:
                self._send(REMOTE, method, f"(oa{{sv}}{signature})", (session, {}, *values))
            except self.GLib.Error:
                break  # what comes next says why
        time.sleep(WARM_UP)

    def _start_pictures(self):
        if self._pictures:
            return
        Gst = _gst()
        for stream in self._streams:
            answer, files = self._connect().call_with_unix_fd_list_sync(
                PORTAL, PATH, CAST, "OpenPipeWireRemote", self.GLib.Variant("(oa{sv})", (self._session, {})), None,
                self.Gio.DBusCallFlags.NONE, 10000, None, None)
            descriptor = files.get(answer.unpack()[0])
            stream.pipeline = Gst.parse_launch(
                f"pipewiresrc fd={descriptor} path={stream.node} always-copy=true do-timestamp=true ! "
                f"video/x-raw,format=(string){{BGRx,BGRA,RGBx,RGBA}},max-framerate=(fraction){FRAME_RATE}/1 ! "
                "appsink name=sink max-buffers=1 drop=true sync=false enable-last-sample=true")
            stream.sink = stream.pipeline.get_by_name("sink")
            stream.pipeline.set_state(Gst.State.PLAYING)
        for stream in self._streams:
            picture = self._picture(stream)
            stream.pixels = picture.size
            if not stream.width:
                stream.width, stream.height = picture.size
        self._pictures = True

    def _picture(self, stream):
        """The monitor as it is now, a PIL image."""
        from PIL import Image  # pylint: disable=import-outside-toplevel
        Gst = _gst()
        end = time.monotonic() + FRAME_TIMEOUT
        while True:
            sample = stream.sink.get_property("last-sample")
            if sample is not None:
                break
            problem = stream.pipeline.get_bus().pop_filtered(Gst.MessageType.ERROR)
            if problem is not None or time.monotonic() >= end:
                why = problem.parse_error()[0].message if problem is not None else f"nothing within {FRAME_TIMEOUT:.0f} s"
                raise WaylandError(f"no picture of the screen came from PipeWire: {why}")
            time.sleep(0.02)
        about = sample.get_caps().get_structure(0)
        width, height, kind = about.get_value("width"), about.get_value("height"), about.get_value("format")
        buffer = sample.get_buffer()
        ok, data = buffer.map(Gst.MapFlags.READ)
        if not ok:
            raise WaylandError("the picture of the screen could not be read")
        try:
            return Image.frombuffer("RGB", (width, height), bytes(data.data), "raw", kind[:3] + "X", data.size // height, 1)
        finally:
            buffer.unmap(data)

    def _token(self) -> str:
        try:
            with open(token_path(), encoding="ascii") as file:
                return file.read().strip()
        except (OSError, UnicodeDecodeError):
            return ""

    def _keep_token(self, token: str):
        """The token works once: each start gives the next one."""
        path = token_path()
        try:
            if not token:
                if os.path.exists(path):
                    os.remove(path)
                return
            os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
            with open(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="ascii") as file:
                file.write(token)
        except OSError:
            pass  # it is asked again next time

    def _close_session(self, session):
        try:
            self._bus.call_sync(PORTAL, session, "org.freedesktop.portal.Session", "Close", None, None,
                                self.Gio.DBusCallFlags.NONE, 2000, None)
        except self.GLib.Error:
            pass

    def close(self):
        """End the session: the desktop's sign that something controls it goes away."""
        with self._lock:
            for stream in self._streams:
                if stream.pipeline is not None:
                    stream.pipeline.set_state(_gst().State.NULL)
            session, self._session, self._streams, self._pictures = self._session, None, [], False
            if session is not None:
                self._close_session(session)

    def _notify(self, method, signature, *values):
        """One input event."""
        with self._lock:
            self._open()
            try:
                self._send(REMOTE, method, f"(oa{{sv}}{signature})", (self._session, {}, *values))
            except self.GLib.Error as err:
                self.close()
                raise WaylandError(f"the desktop refused the input: {err.message}") from None

    # the screen

    @property
    def scale(self) -> float:
        """Pixels of the pictures for one unit of the desktop's coordinates."""
        return max((stream.scale for stream in self._streams), default=1.0)

    def monitors(self) -> list:
        """(left, top, width, height) of every shared monitor in pixels, left to right."""
        with self._lock:
            self._open()
            factor = self.scale
            return sorted(tuple(round(v * factor) for v in (s.x, s.y, s.width, s.height)) for s in self._streams)

    def size(self) -> tuple:
        monitors = self.monitors()
        return max(m[0] + m[2] for m in monitors), max(m[1] + m[3] for m in monitors)

    def screenshot(self, region=None):
        """PIL image of all monitors, or of (left, top, width, height)."""
        from PIL import Image  # pylint: disable=import-outside-toplevel
        with self._lock:
            self._open()
            self._start_pictures()
            factor = self.scale
            places = [(round(s.x * factor), round(s.y * factor), round(s.width * factor), round(s.height * factor)) for s in self._streams]
            pictures = [self._picture(s) for s in self._streams]
        pictures = [p if p.size == place[2:] else p.resize(place[2:], Image.LANCZOS) for p, place in zip(pictures, places)]
        if len(pictures) == 1 and places[0][:2] == (0, 0):
            whole = pictures[0]
        else:
            whole = Image.new("RGB", (max(p[0] + p[2] for p in places), max(p[1] + p[3] for p in places)))
            for picture, place in zip(pictures, places):
                whole.paste(picture, place[:2])
        if region is not None:
            left, top, width, height = (int(v) for v in region)
            whole = whole.crop((left, top, left + width, top + height))
        return whole

    # the mouse

    def position(self) -> tuple:
        if self.mouse is None:
            left, top, width, height = self.monitors()[0]
            return left + width // 2, top + height // 2
        return self.mouse

    def move(self, x, y):
        with self._lock:
            self._open()
            factor = self.scale
            width, height = self.size()
            x, y = min(max(int(x), 0), width - 1), min(max(int(y), 0), height - 1)
            at_x, at_y = x / factor, y / factor

            def away(stream):
                return (max(stream.x - at_x, 0, at_x - stream.x - stream.width + 1)
                        + max(stream.y - at_y, 0, at_y - stream.y - stream.height + 1))
            stream = min(self._streams, key=away)
            unit = stream.scale if self._mutter else 1.0  # GNOME counts in the pixels of the picture, not as the portal says
            self._notify("NotifyPointerMotionAbsolute", "udd", stream.node,
                         min(max(at_x - stream.x, 0.0), stream.width - 1.0) * unit, min(max(at_y - stream.y, 0.0), stream.height - 1.0) * unit)
            self.mouse = (x, y)

    def button(self, button, down: bool):
        if self.mouse is None:
            self.move(*self.position())
        code = BUTTONS.get(button)
        if code is None:
            raise ValueError(f"unknown mouse button {button!r}")
        self._notify("NotifyPointerButton", "iu", code, int(down))

    def scroll(self, notches: int, horizontal: bool = False):
        """Positive: up, or to the right."""
        if self.mouse is None:
            self.move(*self.position())
        notches = int(notches)
        step = (1 if notches > 0 else -1) * (1 if horizontal else -1)
        for _ in range(abs(notches)):
            self._notify("NotifyPointerAxisDiscrete", "ui", int(horizontal), step)
            time.sleep(NOTCH_PAUSE)

    # the keyboard

    def key(self, key: str, down: bool):
        self._notify("NotifyKeyboardKeysym", "iu", keysym(key), int(down))

    def type(self, char: str):
        """Press and release the key of one character."""
        with self._lock:
            self.key(char, True)
            self.key(char, False)


# ---------------------------------------------------------------- what AutoMonkey uses

_portal = None
_decided = False
_deciding = threading.Lock()


def portal():
    """The portal of this desktop, or None where AutoMonkey goes without it (no Wayland, no such portal, AUTOMONKEY_WAYLAND=off)."""
    global _portal, _decided  # pylint: disable=global-statement
    if _decided:
        return _portal
    with _deciding:
        if not _decided:
            if is_session() and (os.environ.get("AUTOMONKEY_WAYLAND") or "auto").strip().lower() != "off":
                try:
                    found = Portal()
                    _portal = found if found.available() else None
                except Exception:  # pylint: disable=broad-except  no python3-gi, no session bus
                    _portal = None
                if _portal is not None:
                    atexit.register(_portal.close)
            _decided = True
    return _portal


def forget():
    """Ask again next time, for example to share a monitor that was added later."""
    if _portal is not None:
        _portal.close()
    try:
        os.remove(token_path())
    except FileNotFoundError:
        pass


def active() -> bool:
    """True when input and pictures go through the desktop portal."""
    return portal() is not None


def x11_windows() -> list:
    """[(title, (left, top, right, bottom))] of the X11 (XWayland) windows with their frames, bottom to top, in AutoMonkey's pixels."""
    try:
        from Xlib import X, display  # pylint: disable=import-outside-toplevel
        screen = display.Display()
    except Exception:  # pylint: disable=broad-except  no XWayland
        return []
    factor = portal().scale if active() else 1.0
    out = []
    try:
        root = screen.screen().root
        listed = (root.get_full_property(screen.intern_atom("_NET_CLIENT_LIST_STACKING"), X.AnyPropertyType)
                  or root.get_full_property(screen.intern_atom("_NET_CLIENT_LIST"), X.AnyPropertyType))
        for number in listed.value if listed else ():
            try:
                window = screen.create_resource_object("window", number)
                if window.get_attributes().map_state != X.IsViewable:
                    continue
                name = window.get_full_property(screen.intern_atom("_NET_WM_NAME"), X.AnyPropertyType)
                title = name.value if name else window.get_wm_name() or ""
                if isinstance(title, bytes):
                    title = title.decode("utf-8", "replace")
                size, at = window.get_geometry(), window.translate_coords(root, 0, 0)
                border = window.get_full_property(screen.intern_atom("_NET_FRAME_EXTENTS"), X.AnyPropertyType)
                left, right, top, bottom = border.value if border is not None and len(border.value) == 4 else (0, 0, 0, 0)
                rect = (-at.x - left, -at.y - top, -at.x + size.width + right, -at.y + size.height + bottom)
                out.append((title, tuple(round(v * factor) for v in rect)))
            except Exception:  # pylint: disable=broad-except  it has just closed
                continue
    finally:
        screen.close()
    return out


class _NoDisplay:
    """Stands in for the X11 display pyautogui opens when it is imported, on a desktop without XWayland."""

    importing = True

    def __init__(self, *_args, **_kwargs):
        pass

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        if not _NoDisplay.importing:
            raise WaylandError("this needs the desktop's portal for remote control (GNOME, KDE Plasma) or XWayland, and there is neither")
        return lambda *_args, **_kwargs: _Anything()


class _Anything:
    """What the stand-in display hands out while pyautogui is imported: every attribute (width_in_pixels, ...) is 1."""

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        return 1


def _any_cookie(xauth):
    """python3-xlib finds the login of an X server by the host's name; GNOME's XWayland is listed under none. Look at the number alone."""
    strict = xauth.Xauthority.get_best_auth

    def get_best_auth(self, family, address, dispno, *more):
        try:
            return strict(self, family, address, dispno, *more)
        except Exception:  # pylint: disable=broad-except
            wanted = dispno if isinstance(dispno, bytes) else str(dispno).encode()
            for _family, _address, number, name, data in self.entries:
                if name == b"MIT-MAGIC-COOKIE-1" and number in (wanted, b""):
                    return name, data
            raise
    xauth.Xauthority.get_best_auth = get_best_auth


def _import_pyautogui():
    """import pyautogui, which stops on many Wayland desktops: it opens the X11 display at once."""
    try:
        from Xlib import display, xauth  # pylint: disable=import-outside-toplevel
        _any_cookie(xauth)
    except ImportError:
        import pyautogui  # pylint: disable=import-outside-toplevel
        return pyautogui
    whole, named = display.Display, os.environ.get("DISPLAY")
    try:
        if not named:
            raise OSError("no DISPLAY")
        whole().close()
    except Exception:  # pylint: disable=broad-except
        display.Display = _NoDisplay
        os.environ["DISPLAY"] = named or ":0"
    try:
        import pyautogui  # pylint: disable=import-outside-toplevel
    finally:
        display.Display, _NoDisplay.importing = whole, False
        if not named:
            os.environ.pop("DISPLAY", None)
    return pyautogui


_installed = False


def install():
    """Import pyautogui and make it, pyscreeze and screeninfo work through the portal when the desktop has it. Asks nothing yet."""
    global _installed  # pylint: disable=global-statement
    if _installed or not is_session():
        return
    _installed = True
    pyautogui = _import_pyautogui()
    import pyscreeze  # pylint: disable=import-outside-toplevel
    import screeninfo  # pylint: disable=import-outside-toplevel

    low = pyautogui.platformModule

    def through(name, ours, owner=low):
        before = getattr(owner, name)

        def call(*args, **kwargs):
            found = portal()
            return before(*args, **kwargs) if found is None else ours(found, *args, **kwargs)
        call.__name__ = name
        call.__doc__ = before.__doc__
        setattr(owner, name, call)
        return call

    def click(found, x, y, button):
        found.move(x, y)
        found.button(button, True)
        found.button(button, False)

    def button(down):
        def press(found, x, y, which):
            found.move(x, y)
            found.button(which, down)
        return press

    def scroll(horizontal):
        def turn(found, clicks, x=None, y=None):
            if x is not None and y is not None and (x, y) != found.position():
                found.move(x, y)
            found.scroll(clicks, horizontal)
        return turn

    def screenshot(found, imageFilename=None, region=None, **_more):  # pylint: disable=invalid-name  pyscreeze's names
        picture = found.screenshot(region)
        if imageFilename is not None:
            picture.save(imageFilename)
        return picture

    through("_position", lambda found: found.position())
    through("_size", lambda found: found.size())
    through("_moveTo", lambda found, x, y: found.move(x, y))
    through("_click", click)
    through("_mouseDown", button(True))
    through("_mouseUp", button(False))
    through("_mouse_is_swapped", lambda found: False)
    through("_scroll", scroll(False))
    through("_vscroll", scroll(False))
    through("_hscroll", scroll(True))
    through("_keyDown", lambda found, key: found.key(key, True))
    through("_keyUp", lambda found, key: found.key(key, False))
    pyautogui.screenshot = through("screenshot", screenshot, pyscreeze)

    def get_monitors(found, *_args, **_kwargs):
        return [screeninfo.Monitor(x=x, y=y, width=w, height=h, name=f"monitor {n}", is_primary=n == 1)
                for n, (x, y, w, h) in enumerate(found.monitors(), 1)]
    through("get_monitors", get_monitors, screeninfo)
