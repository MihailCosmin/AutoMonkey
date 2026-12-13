"""Where things are on screen: window rectangles, the window under a point, monitors and
their display scale. Physical pixels throughout (the process is per-monitor DPI aware, see
automonkey/__init__.py), the same coordinates as screenshots and mouse clicks.

Windows uses pywinauto/ctypes, Linux uses X11 (wmctrl/xwininfo, AT-SPI when those tools are
missing; see docs/linux_atspi.md). On Wayland only the windows of X11 programs (XWayland)
have a known place; see docs/wayland.md.
"""
import re
import shutil
import sys
import time

from screeninfo import get_monitors

from . import wayland


def _windows_rect_of(hwnd):
    """Visible frame of a window (without the invisible resize border Windows adds)."""
    import ctypes
    from ctypes import wintypes
    rect = wintypes.RECT()
    # DWMWA_EXTENDED_FRAME_BOUNDS = 9: same rectangle UIA reports for the window.
    if ctypes.windll.dwmapi.DwmGetWindowAttribute(wintypes.HWND(hwnd), 9, ctypes.byref(rect),
                                                  ctypes.sizeof(rect)) != 0:
        ctypes.windll.user32.GetWindowRect(wintypes.HWND(hwnd), ctypes.byref(rect))
    return rect.left, rect.top, rect.right, rect.bottom


def _x11_windows():
    """Visible top-level X11 windows as [(title, (left, top, right, bottom))], bottom to top
    when the window manager publishes its stacking order. None when wmctrl/xdotool are missing
    or there is no X11 display. GTK4 apps report AT-SPI window extents relative to their own
    window (always at 0,0, seen with gnome-calculator on X11), so X11 is the position source."""
    if wayland.is_session():
        return wayland.x11_windows()
    if not (shutil.which("wmctrl") and shutil.which("xdotool")):
        return None
    from .ai import windows as _w
    try:
        wins = _w.list_windows()
    except Exception:  # pylint: disable=broad-except
        return None
    order = {}
    if shutil.which("xprop"):
        out = _w._run("xprop", "-root", "_NET_CLIENT_LIST_STACKING")  # pylint: disable=protected-access
        for n, wid in enumerate(re.findall(r"0x[0-9a-fA-F]+", out)):
            order[int(wid, 16)] = n
    wins.sort(key=lambda w: order.get(w["id"], -1))
    return [(w["title"], (w["x"], w["y"], w["x"] + w["w"], w["y"] + w["h"])) for w in wins]


def _raise_if_native(funcs, window):
    """Wayland: say that a window is there but nobody is told where, instead of waiting for it."""
    try:
        found = funcs._safe_name(funcs.get_window(window, timeout=0))  # pylint: disable=protected-access
    except Exception:  # pylint: disable=broad-except  no such window, or no AT-SPI
        return
    raise wayland.PositionUnknown(
        f"the position of {found!r} is not known: Wayland tells it to no program. Start the program on X11 "
        "(GDK_BACKEND=x11, QT_QPA_PLATFORM=xcb, --ozone-platform=x11), or use an image, a text or a control instead of a "
        "place in the window")


def window_rect(window, timeout: float = 0, backend: str = None):
    """Screen rectangle (left, top, right, bottom) of the first visible top-level window
    whose title matches `window` (regex, anywhere in the title, like get_window), or None
    when there is none within `timeout` seconds (0 = look once). Raises wayland.PositionUnknown for
    the window of a native Wayland program."""
    if sys.platform == "win32":
        from . import pywinauto_funcs as funcs
        kw = {"backend": backend} if backend else {}
        try:
            spec = funcs.get_window(window, timeout=max(timeout, 0.01), **kw)
            r = spec.rectangle()
        except Exception:  # pylint: disable=broad-except  # not found, or it went away
            return None
        return r.left, r.top, r.right, r.bottom
    if sys.platform == "darwin" or sys.platform.startswith("linux"):
        from . import atspi_funcs as funcs
        deadline = time.monotonic() + timeout
        while True:
            x11 = _x11_windows()
            if x11 is not None:
                for title, rect in reversed(x11):  # topmost first
                    if re.search(window, title):
                        return rect
                if wayland.is_session():
                    _raise_if_native(funcs, window)
            else:
                try:
                    win = funcs.get_window(window, timeout=0)
                    return funcs._atspi_rect(win)  # pylint: disable=protected-access
                except Exception:  # pylint: disable=broad-except
                    pass
            if time.monotonic() >= deadline:
                return None
            time.sleep(0.25)
    raise NotImplementedError(f"window_rect is not implemented on {sys.platform}")


def window_at(x: int, y: int):
    """(title, (left, top, right, bottom)) of the top-level window under the screen point
    (x, y), or None when the point is on the bare desktop."""
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes
        user32 = ctypes.windll.user32
        user32.WindowFromPoint.argtypes = [wintypes.POINT]
        user32.WindowFromPoint.restype = wintypes.HWND
        user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
        user32.GetAncestor.restype = wintypes.HWND
        hwnd = user32.WindowFromPoint(wintypes.POINT(int(x), int(y)))
        if not hwnd:
            return None
        hwnd = user32.GetAncestor(hwnd, 2) or hwnd  # GA_ROOT: the top-level window
        buf = ctypes.create_unicode_buffer(512)
        user32.GetWindowTextW(hwnd, buf, 512)
        return buf.value, _windows_rect_of(hwnd)
    if sys.platform == "darwin":
        from . import macos
        for title, (l, t, r, b), _pid in macos.windows():  # topmost first
            if l <= x < r and t <= y < b:
                return title, (l, t, r, b)
        return None
    if sys.platform.startswith("linux"):
        x11 = _x11_windows()
        if x11 is not None:
            for title, (l, t, r, b) in reversed(x11):  # topmost first
                if l <= x < r and t <= y < b:
                    return title, (l, t, r, b)
            return None
        from . import atspi_funcs as funcs
        Atspi = funcs._atspi()  # pylint: disable=protected-access
        best = None
        for win in funcs._iter_top_level_windows():  # pylint: disable=protected-access
            if not funcs._is_showing(Atspi, win):  # pylint: disable=protected-access
                continue
            try:
                l, t, r, b = funcs._atspi_rect(win)  # pylint: disable=protected-access
            except Exception:  # pylint: disable=broad-except
                continue
            if l <= x < r and t <= y < b:
                area = (r - l) * (b - t)
                if best is None or area < best[0]:  # a dialog over a maximized window
                    best = (area, funcs._safe_name(win), (l, t, r, b))  # pylint: disable=protected-access
        return None if best is None else best[1:]
    raise NotImplementedError(f"window_at is not implemented on {sys.platform}")


def _monitor_scale(left: int, top: int, width: int, height: int):
    """Display scale of the monitor (1.0 = 100%, 1.25 = 125%); None where it is not known."""
    if sys.platform != "win32":
        return None
    import ctypes
    from ctypes import wintypes
    try:
        user32 = ctypes.windll.user32
        user32.MonitorFromPoint.argtypes = [wintypes.POINT, wintypes.DWORD]
        user32.MonitorFromPoint.restype = wintypes.HANDLE
        hmon = user32.MonitorFromPoint(wintypes.POINT(left + width // 2, top + height // 2), 2)
        dpi_x, dpi_y = ctypes.c_uint(), ctypes.c_uint()
        # MDT_EFFECTIVE_DPI = 0
        if ctypes.windll.shcore.GetDpiForMonitor(hmon, 0, ctypes.byref(dpi_x), ctypes.byref(dpi_y)) != 0:
            return None
        return round(dpi_x.value / 96, 2)
    except (AttributeError, OSError):
        return None


def monitors():
    """Every monitor as (number, left, top, width, height, scale), numbered from 1 left to
    right like the `monitor` option of chain(). scale is the display scale (1.25 = 125%)
    on Windows, None on Linux."""
    found = sorted(get_monitors(), key=lambda m: (m.x, m.y))
    return [(n, m.x, m.y, m.width, m.height, _monitor_scale(m.x, m.y, m.width, m.height))
            for n, m in enumerate(found, 1)]


def scale_at(x: int, y: int):
    """Display scale of the monitor under the screen point (x, y); None when unknown
    (Linux) or when the point is on no monitor."""
    for _, left, top, width, height, scale in monitors():
        if left <= x < left + width and top <= y < top + height:
            return scale
    return None


def window_point(window, x, y, scale=None, timeout: float = 10):
    """Screen point of (x, y) given relative to the top-left corner of `window`.
    scale multiplies x and y first (1.25 for coordinates measured at 125%; "auto" = the
    display scale where the window is; default 1). Raises LookupError if the window is not
    there within `timeout` seconds."""
    deadline = time.monotonic() + timeout
    while True:
        rect = window_rect(window)
        if rect is not None:
            break
        if time.monotonic() >= deadline:
            raise LookupError(f"no visible window matching {window!r} after {timeout}s")
        time.sleep(0.2)
    if scale == "auto":
        scale = scale_at(rect[0], rect[1]) or 1.0
    scale = 1.0 if scale is None else float(scale)
    return rect[0] + round(x * scale), rect[1] + round(y * scale)
