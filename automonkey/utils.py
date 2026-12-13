from sys import platform
from time import sleep, monotonic

from pyperclip import copy as copy1

from pyperclip import paste

from pyautogui import click
from pyautogui import moveTo
from pyautogui import mouseUp
from pyautogui import mouseDown
from .mouse_funcs import scrollup  # wheel notches, also on Windows
from .mouse_funcs import scrollright
from .key_funcs import hotkey as keys2  # keyboard-layout aware

from .img_funcs import is_on_screen
from .exceptions import AutoMonkeyCancelled, AutoMonkeyTimeout

SHORTCUT_KEY = 'command' if platform == 'darwin' else 'ctrl'  # of copy, paste, select all

def copy(text: str):
    """Copy text to the clipboard with pyperclip, swallowing a failing backend
    (e.g. pyperclip's auto-detected "gtk" backend raises AttributeError
    (not ImportError, so pyperclip's own guard doesn't catch it) once gi.repository
    has been imported in-process, which the AT-SPI backend (atspi_funcs.py) does).

    Args:
        text (str): text to be copied to clipboard
    """
    for copy_fn in (copy1,):
        try:
            copy_fn(text)
        except Exception:  # pylint: disable=broad-except
            pass


def clear_clipboard():
    """Try to clear the clipboard by copying an empty string
    Might not work in all cases, for example: in environments
    with shared/multiple clipboards.
    """
    for _ in range(0, 10):
        copy('')


def copy_from_to(*args) -> str:
    """This function will copy text from one point to another.
    Args:
        point1 (PyAutoGUI point): PyAutoGUI start point (from)
        point2 (PyAutoGUI point): PyAutoGUI end point (to)

    Returns:
        str: The copied text
    """
    if len(args) == 1:
        assert isinstance(args[0][0], tuple), "The argument must be a tuple. First point tuple"
        assert isinstance(args[0][1], tuple), "The argument must be a tuple. Second point tuple"
        assert isinstance(args[0][0][0], int), "The argument must be an integer. First point X"
        assert isinstance(args[0][0][1], int), "The argument must be an integer. First point Y"
        assert isinstance(args[0][1][0], int), "The argument must be an integer. Second point X"
        assert isinstance(args[0][1][1], int), "The argument must be an integer. Second point Y"
        point1 = (args[0][0][0], args[0][0][1])
        point2 = (args[0][1][0], args[0][1][1])
    elif len(args) == 2:
        assert isinstance(args[0], tuple), "The argument must be a tuple. First point tuple"
        assert isinstance(args[1], tuple), "The argument must be a tuple. Second point tuple"
        assert isinstance(args[0][0], int), "The argument must be an integer. First point X"
        assert isinstance(args[0][1], int), "The argument must be an integer. First point Y"
        assert isinstance(args[1][0], int), "The argument must be an integer. Second point X"
        assert isinstance(args[1][1], int), "The argument must be an integer. Second point Y"
        point1 = args[0]
        point2 = args[1]

    mouseDown(point1)
    moveTo(point2)
    mouseUp()
    clear_clipboard()

    while str(paste()) == '':
        keys2(SHORTCUT_KEY, 'c')

    copied = paste()
    print(copied)
    copy(copied)
    return copied


def copy_from(point) -> str:
    """This function will copy text from one point to the end of line.
    This function uses select all functionality (ctrl+a) and as such
    it should be used only when you are sure ctrl+a will select only
    the content you want.
    Args:
        point (PyAutoGUI point): PyAutoGUI start point (from)
    Returns:
        [string]: The copied text.
    """

    clear_clipboard()
    click(point)
    sleep(0.2)
    keys2(SHORTCUT_KEY, 'a')
    sleep(0.2)

    while str(paste()) == '':
        keys2(SHORTCUT_KEY, 'c')

    copied = paste()
    copy(copied)

    return copied

def pastetext(text: str):
    """Copy the text and paste it in the applicable place
    This type of text output can be used when write or type are not capable
    of writting special characters. For example German or Chinese characters.
    In those cases a simple solution would be to copy the text and just paste it in the
    where needed.

    Args:
        text (str): text to be output
    """

    temp_clipboard = paste()
    while paste() != text:
        copy(text)
    keys2(SHORTCUT_KEY, 'v')
    copy(temp_clipboard)


def scrolldown(clicks: int):
    """Scroll down a given number of clicks
    Note: You have to select the scrollable area first

    Args:
        clicks (int): number of clicks
    """
    scrollup(-clicks)


def scrollleft(clicks: int):
    """Scroll left a given number of clicks
    Note: You have to select the scrollable area first

    Args:
        clicks (int): number of clicks
    """
    scrollright(-clicks)


def _is_cancelled(cancel) -> bool:
    """cancel is None, a threading.Event or a callable returning a truthy value."""
    if cancel is None:
        return False
    if hasattr(cancel, "is_set"):
        return cancel.is_set()
    return bool(cancel())


def _poll(img: str, want_present: bool, confidence: float, timeout, cancel):
    end = None if timeout is None else monotonic() + timeout
    while is_on_screen(img, confidence) != want_present:
        if _is_cancelled(cancel):
            raise AutoMonkeyCancelled(f"wait for {img!r} was cancelled")
        if end is not None and monotonic() >= end:
            verb = "appear on" if want_present else "disappear from"
            raise AutoMonkeyTimeout(f"{img!r} did not {verb} the screen within {timeout:g} s")
        sleep(0.1)
    if _is_cancelled(cancel):
        raise AutoMonkeyCancelled(f"wait for {img!r} was cancelled")


def waitwhile(img: str, confidence: float = 0.9, timeout: float = None, cancel=None):
    """While an image is on screen wait
    For example a loading window.

    Args:
        img (str): image location path + name
        confidence (float, optional): match confidence (0-1). Defaults to 0.9.
        timeout (float, optional): seconds; raises AutoMonkeyTimeout. Default: wait forever.
        cancel (threading.Event | callable, optional): when set / truthy the wait stops
            with AutoMonkeyCancelled (to stop it from another thread).
    """
    _poll(img, False, confidence, timeout, cancel)


def waituntil(img: str, confidence: float = 0.9, timeout: float = None, cancel=None):
    """Wait until an image appears on screen
    For example wait for a software to start

    Args:
        img (str): image location path + name
        confidence (float, optional): match confidence (0-1). Defaults to 0.9.
        timeout (float, optional): seconds; raises AutoMonkeyTimeout. Default: wait forever.
        cancel (threading.Event | callable, optional): when set / truthy the wait stops
            with AutoMonkeyCancelled (to stop it from another thread).
    """
    _poll(img, True, confidence, timeout, cancel)
