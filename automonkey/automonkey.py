"""Python Automation using Mouse and Keyboard, for the masses
"""
from time import sleep
from sys import exit as end

from sys import platform

if platform == "win32":
    from os import startfile  # It is used
elif platform == "linux":
    from subprocess import call
    def startfile(file):
        call(["xdg-open", file])
elif platform == "darwin":
    from subprocess import call
    def startfile(file):
        call(["open", file])

from pyperclip import paste

from pyautogui import click  # It is used
from pyautogui import moveTo  # It is used
from pyautogui import mouseUp  # It is used
from pyautogui import confirm
from pyautogui import mouseDown  # It is used
from pyautogui import locateOnScreen
from pyautogui import leftClick as leftclick  # It is used
from pyautogui import rightClick as rightclick  # It is used
from pyautogui import middleClick as middleclick  # It is used
from pyautogui import doubleClick as doubleclick  # It is used
from pyautogui import tripleClick as tripleclick  # It is used
from keyboard import send as keys3  # works mostly on windows - TODO: Check difference to below
from keyboard import press_and_release as keys4  # works mostly on windows

from screeninfo import get_monitors

from .constants import MOUSE_ACTIONS
from .constants import WAIT_ACTIONS
from .constants import KEYBOARD_ACTIONS
from .constants import APPS_ACTIONS
from .constants import IMG_ACTIONS
from .constants import TEXT_ACTIONS
from .constants import CONTROL_ACTIONS
from .constants import COMMON_APPS

from .exceptions import AutoMonkeyNoAction
from .exceptions import AutoMonkeyNoTarget
from .exceptions import AutoMonkeyTextNotFound
from .exceptions import AutoMonkeyTimeout
from .exceptions import AutoMonkeyCancelled

from . import text_funcs
from .screen_funcs import window_rect, window_at, monitors, scale_at, window_point
from .text_funcs import click_text, doubleclick_text, rightclick_text, wait_text, waitwhile_text, find_text  # OCR

from .mouse_tracker import track_mouse
from .mouse_tracker import PositionTracker

from .key_funcs import write  # keyboard-layout aware
from .key_funcs import press as keys  # this normally is to be used for same key left, left, left
from .key_funcs import hotkey as keys2  # this is best solution, pass list to be unpacked with *list

if platform == "win32":
    from .app_funcs import open_app
    from .app_funcs import minimize
    from .app_funcs import maximize
    from .app_funcs import close
    from .app_funcs import restore
    from .app_funcs import focus
    from .app_funcs import msoffice_replace
    from .app_funcs import copy

from .mouse_funcs import movedown
from .mouse_funcs import moveleft
from .mouse_funcs import moveright
from .mouse_funcs import moveup
from .mouse_funcs import scrollup  # wheel notches, also on Windows
from .mouse_funcs import scrollright

from .img_funcs import _add_ext
from .img_funcs import is_on_screen
from .img_funcs import get_center
from .img_funcs import diagonal_point

from .utils import waitwhile
from .utils import waituntil
from .utils import _is_cancelled
from .utils import pastetext
from .utils import copy_from
from .utils import scrolldown
from .utils import scrollleft
from .utils import copy_from_to

if platform == "win32":
    from .pywinauto_funcs import get_window
    from .pywinauto_funcs import get_control
    from .pywinauto_funcs import start_app
    from .pywinauto_funcs import click_control
    from .pywinauto_funcs import double_click_control
    from .pywinauto_funcs import right_click_control
    from .pywinauto_funcs import type_in_control
    from .pywinauto_funcs import set_control_text
    from .pywinauto_funcs import get_control_text
    from .pywinauto_funcs import select_menu
    from .pywinauto_funcs import select_item
    from .pywinauto_funcs import check_control
    from .pywinauto_funcs import uncheck_control
    from .pywinauto_funcs import wait_control
    from .pywinauto_funcs import control_exists
    from .pywinauto_funcs import list_controls
else:  # linux: AT-SPI; macOS: the Accessibility API behind the same interface (macos.py)
    from .atspi_funcs import get_window
    from .atspi_funcs import get_control
    from .atspi_funcs import start_app
    from .atspi_funcs import click_control
    from .atspi_funcs import double_click_control
    from .atspi_funcs import right_click_control
    from .atspi_funcs import type_in_control
    from .atspi_funcs import set_control_text
    from .atspi_funcs import get_control_text
    from .atspi_funcs import select_menu
    from .atspi_funcs import select_item
    from .atspi_funcs import check_control
    from .atspi_funcs import uncheck_control
    from .atspi_funcs import wait_control
    from .atspi_funcs import control_exists
    from .atspi_funcs import list_controls


ALL_ACTIONS = MOUSE_ACTIONS + KEYBOARD_ACTIONS + WAIT_ACTIONS + APPS_ACTIONS + IMG_ACTIONS + CONTROL_ACTIONS + TEXT_ACTIONS

def _wait_for_target(target: any, skip: bool = False, confidence: float = 0.9,
                     timeout: float = None, cancel=None) -> bool:
    """Wait for an image target to be on screen.

    Returns True when found, False when skip is set and it is not there (checked once, no waiting).
    Raises AutoMonkeyTimeout after `timeout` seconds (default: wait forever) and
    AutoMonkeyCancelled when `cancel` (threading.Event or callable) is set."""
    if skip:
        return is_on_screen(target, confidence)
    waituntil(target, confidence=confidence, timeout=timeout, cancel=cancel)
    return True


def _prepare_step(raw_step: dict) -> dict:
    """Transform the raw step into a step that can be used by the script

    Args:
        raw_step (dict): The raw step from the json file

    Raises:
        AutoMonkeyNoAction: If the action is not supported
        AutoMonkeyNoTarget: If the target is not supported

    Returns:
        dict: The step that can be used by the script
    """
    step = dict(
        action=None,
        target=None,
        skip=False,
        wait=0,
        confidence=0.9,
        v_offset=0,
        h_offset=0,
        offset=None,
        monitor=1,
        timeout=None,
        region=None,
        window=None,
        scale=None,
        lang="eng",
        given=set(),
    )

    for arg_pair in raw_step.items():
        step["action"] = arg_pair[0] if arg_pair[0] in ALL_ACTIONS else step["action"]
        step["target"] = arg_pair[1] if arg_pair[0] in ALL_ACTIONS else step["target"]
        step["skip"] = bool(arg_pair[1]) if arg_pair[0] == 'skip' else step["skip"]
        step["wait"] = float(arg_pair[1]) if arg_pair[0] == 'wait' else step["wait"]
        step["confidence"] = float(arg_pair[1]) if arg_pair[0] == 'confidence' else step["confidence"]
        step["v_offset"] = int(arg_pair[1]) if arg_pair[0] == 'v_offset' else step["v_offset"]
        step["h_offset"] = int(arg_pair[1]) if arg_pair[0] == 'h_offset' else step["h_offset"]
        step["offset"] = str(arg_pair[1]) if arg_pair[0] == 'offset' else step["offset"]
        step["monitor"] = arg_pair[1] if arg_pair[0] == 'monitor' else step["monitor"]
        step["timeout"] = float(arg_pair[1]) if arg_pair[0] == 'timeout' else step["timeout"]
        step["region"] = tuple(int(v) for v in arg_pair[1]) if arg_pair[0] == 'region' else step["region"]
        step["window"] = arg_pair[1] if arg_pair[0] == 'window' else step["window"]
        step["scale"] = arg_pair[1] if arg_pair[0] == 'scale' else step["scale"]
        step["lang"] = str(arg_pair[1]) if arg_pair[0] == 'lang' else step["lang"]
        step["given"].add(arg_pair[0])

    if step["action"] not in ALL_ACTIONS:
        raise AutoMonkeyNoAction(step["action"])

    if step["target"] is None:
        raise AutoMonkeyNoTarget(step["target"])
    return step

def __run_1(step: dict, cancel=None):
    step["target"] = _add_ext(step["target"])
    if not _wait_for_target(step["target"], step["skip"], step["confidence"], step["timeout"], cancel):
        return

    bullseye = get_center(step["target"], step["confidence"])
    if bullseye is None:  # moved away between the wait and the click
        if step["skip"]:
            return
        raise AutoMonkeyTimeout(f"{step['target']!r} disappeared from the screen before the click")
    bullseye = diagonal_point(bullseye, step["h_offset"], step["v_offset"])
    if step["offset"] not in ("", None):
        globals()["_offset_clicks"](bullseye, step["target"], step["offset"], step["action"])
    else:
        globals()[step["action"]](bullseye)

def __run_text(step: dict):
    """click_text, wait_text, ... : the target is the text. confidence (0-1) is the OCR word
    confidence and only used when given (default: tesseract's own 0.30 cut-off); monitor is
    1-based like for the other actions and only used when given."""
    kw = dict(region=step["region"], lang=step["lang"],
              confidence=step["confidence"] if "confidence" in step["given"] else None,
              monitor=int(step["monitor"]) - 1 if "monitor" in step["given"] else None)
    action, text = step["action"], str(step["target"])
    try:
        if action in ("click_text", "doubleclick_text", "rightclick_text"):
            timeout = text_funcs.DEFAULT_TIMEOUT if step["timeout"] is None else step["timeout"]
            return globals()[action](text, timeout=timeout, h_offset=step["h_offset"],
                                     v_offset=step["v_offset"], offset=step["offset"], **kw)
        if action == "find_text":
            hits = text_funcs.find_text(text, timeout=step["timeout"] or 0, **kw)
            if not hits:
                raise AutoMonkeyTextNotFound(f"text {text!r} not found on screen")
            return hits
        timeout = 30.0 if step["timeout"] is None else step["timeout"]
        return globals()[action](text, timeout=timeout, **kw)
    except AutoMonkeyTextNotFound:
        if step["skip"]:
            return None
        raise


def __run_control(step: dict, cancel=None):
    kw = {"cancel": cancel} if cancel is not None and step["action"] == "wait_control" else {}
    if isinstance(step["target"], dict):
        globals()[step["action"]](**step["target"], **kw)
    elif isinstance(step["target"], (tuple, list)):
        globals()[step["action"]](*step["target"], **kw)
    else:
        globals()[step["action"]](step["target"], **kw)

def __run_2(step: dict, cancel=None):
    if step["action"] in CONTROL_ACTIONS:
        __run_control(step, cancel)
    elif step["action"] in ("waituntil", "waitwhile"):
        globals()[step["action"]](step["target"], confidence=step["confidence"],
                                  timeout=step["timeout"], cancel=cancel)
    elif step["action"] in ("keys2", "msoffice_replace"):
        globals()[step["action"]](*step["target"])
    elif step["action"] == "paste":
        pastetext(paste())
    elif step["action"] == "open_app":
        __run_3(step)
    else:
        globals()[step["action"]](step["target"])

def __run_3(step: dict):
    if step["target"].lower() in COMMON_APPS:
        globals()[step["action"]](COMMON_APPS[step["target"].lower()])
    else:
        globals()[step["action"]](step["target"])

def __monitors():
    monitors = {}
    for _, mon in enumerate(sorted([(mon.x, mon.y) for mon in get_monitors()], key=lambda tup: tup[0])):
        monitors[_] = (mon[0], mon[1])
    return monitors

def __target_1(step: dict):
    step["target"] = step["target"].split("+") if step["action"] in ("keys", "keys2") else step["target"]
    return step

def __target_window(step: dict):
    """A mouse action with a (x, y) target and `window`: x, y are relative to that window's
    top-left corner (times `scale`), turned into screen pixels now, when the step runs."""
    if (step["window"] is not None and step["action"] in MOUSE_ACTIONS
            and isinstance(step["target"], (tuple, list)) and len(step["target"]) == 2):
        wait = 10 if step["timeout"] is None else step["timeout"]
        try:
            step["target"] = tuple(window_point(step["window"], *step["target"],
                                                scale=step["scale"], timeout=wait))
        except LookupError as err:
            if step["skip"]:
                step["action"] = "skip"
            else:
                raise AutoMonkeyTimeout(str(err)) from err
    return step

def __target_2(step: dict):
    monitors = __monitors()
    try:
        if step["action"] in ("keys", "keys2") and isinstance(step["target"], tuple):
            step["target"] = (step["target"][0] + monitors[step["monitor"] - 1][0], step["target"][1]) if step["target"][0] < monitors[1][0] else step["target"]
            return step
    except IndexError:
        pass
    except KeyError:
        pass
    return step

def __run_1_cond(step: dict):
    return step["action"] in MOUSE_ACTIONS and not isinstance(step["target"], tuple) and not isinstance(step["target"], int)

def __debug_1(debug: bool, step: dict):
    if debug:
        print(step)

def chain(*steps: dict, debug=False, cancel=None):
    """Chain together a series of automation steps

    Args:
        *steps (dict): Unlimitted number of automation steps as dictionaries.
        Each automation step should be a dictionary with 1 or more pairs:
            - First pair is the Action - Target pair. The only mandatory pair.
              Example: dict(click: "image.jpg") or {"click": "image.jpg"}
            - Next possible pairs are optional:
                * skip (True/False) - optional. If True, the step will be skipped if the target is not found.
                * wait - Seconds to wait after performing the action. Defaults to zero.
                * confidence - optional. Used only for actions on images. Confidence on locating the image.
                  Defaults to 0.9
                * v_offset - optional. Vertical offset from the center of the target.
                * h_offset - optional. Horizontal offset from the center of the target.
                * offset - optional. Offset from the center of the target. Overrides v_offset and h_offset.
                * window, scale - optional, mouse actions with an (x, y) target: x, y are relative to the top-left
                  corner of the window whose title matches `window` (regex), multiplied by `scale`
                  (1.25 for coordinates measured at 125%, "auto" = the display scale there):
                  dict(click=(40, 30), window="Notepad", scale=1.25).
                * monitor - optional. Monitor number to perform the action on. Defaults to 1.
                * timeout - optional. Seconds to wait for an image target (and for waituntil / waitwhile)
                  before AutoMonkeyTimeout is raised. Default: wait forever (see `cancel`).
                * Text actions only (OCR, needs tesseract): timeout (seconds to wait for the text; click_text
                  10, wait_text 30), region (left, top, width, height) in screen pixels to search in,
                  lang (tesseract language, default "eng"), confidence (0-1, OCR word confidence),
                  offset/h_offset/v_offset like image actions (the offset is a box width/height from the text).

        Example of steps:
            chain(
                dict(write="this string", wait=0.5),
                dict(write="this other string"),
                dict(click="C:\\Folder1\\Folder2\\image.jpg", wait=2, confidence=0.8),
                debug=True)

        debug (bool, optional): Debug variable, if True will print each step. Defaults to False.
        cancel (threading.Event | callable, optional): lets another thread stop the chain. Checked
        between steps and while waiting for an image (waits, image targets, waituntil, waitwhile,
        wait_control); raises AutoMonkeyCancelled.

        Text actions (OCR): click_text, doubleclick_text, rightclick_text, wait_text, waitwhile_text and
        find_text take the text as target: dict(click_text="Save", timeout=5), dict(wait_text="Done",
        region=(0, 0, 800, 600)). find_text returns the matches (dicts with x, y, w, h, cx, cy) and chain
        returns one result per step (None for steps without a result). A text that is not found raises
        AutoMonkeyTextNotFound unless skip=True.

        Notes:
        1. To use the scroll functions you have to select the scrollable area first.
           The target is the number of wheel notches: dict(scrolldown=3)
        2. Horizontal scroll (left, right) needs an app that handles the horizontal wheel
        3. write, keys and keys2 work with any keyboard layout and PowerToys key remaps on Windows,
           and write types any character there (German, Chinese, ...). keys3/keys4 are not layout aware.
        4. startfile keeps the file opened only until the end of the chain.
           If you want to keep the file opened you need to perform other operations on it.
        5. When using startfile you are responsible for saving and closing the file.
        6. For the app functions (start, close, minimize, maximize, restore, focus) you need to provide the title of the window.add()
           You can also use regex to match the title.
        7. The control actions (click_control, type_in_control, ...) use pywinauto on Windows
           and AT-SPI on Linux (see docs/linux_atspi.md; macOS: docs/macos.md).
           The target is a tuple of arguments (window, control, ...) or a dict of keyword arguments:
               dict(click_control=("Notepad", "File")),
               dict(type_in_control=dict(window="Notepad", control={"control_type": "Document"}, text="hi")),

    """
    results = []
    for _ in steps:
        if _is_cancelled(cancel):
            raise AutoMonkeyCancelled("chain was cancelled")
        result = None
        step = _prepare_step(_)
        __debug_1(debug, step)

        step = __target_1(step)
        step = __target_window(step)
        if step["action"] == "skip":
            results.append(None)
            continue
        step = __target_2(step)

        if step["action"] in TEXT_ACTIONS:
            result = __run_text(step)
        elif __run_1_cond(step):
            __run_1(step, cancel)
        else:
            __run_2(step, cancel)

        results.append(result)
        sleep(step["wait"])
    return results
