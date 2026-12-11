[![Donate](https://img.shields.io/badge/Donate-PayPal-green.svg)](https://www.paypal.com/donate/?hosted_button_id=5Q6TUMXS2QJW4)
[![](https://snyk.io/test/github/MihailCosmin/AutoMonkey/badge.svg)](https://snyk.io/test/github/MihailCosmin/AutoMonkey)
[![visitors](https://visitor-badge.laobi.icu/badge?page_id=MihailCosmin.AutoMonkey)](https://github.com/MihailCosmin/AutoMonkey)

# AutoMonkey
<img alt="AutoMonkey" src="https://github.com/MihailCosmin/AutoMonkey/raw/06181954fa23605583d61843226f5f3997157435/img/monkey.ico" width="100px" height="100px"/>

Python Automation using Mouse and Keyboard, for the masses

# Installation

1. From <a href="https://pypi.org/project/AutoMonkey/">pypi</a>:

```
pip install AutoMonkey
```

2. From <a href="https://github.com/MihailCosmin/AutoMonkey">github</a>:

```
pip install git+https://github.com/MihailCosmin/AutoMonkey
```

# Dependencies
#### Automonkey is based on:
- <a href="https://github.com/asweigart/pyautogui">pyautogui</a>

#### Other dependencies:
- PyScreeze
- pyperclip
- keyboard
- screeninfo
- pywin32 (Windows only)
- pillow
- opencv-python-headless (no Qt; its wheel bundles FFmpeg, which is LGPL)
- numpy
- pytesseract
- <a href="https://github.com/pywinauto/pywinauto">pywinauto</a> (Windows only, for the control actions)

The control actions (`get_window`, `click_control`, `type_in_control`, ...) are **not** Windows-only:
on Linux the same functions run on AT-SPI, with identical names and arguments, so a `chain` script
needs no changes between the two. Windows gets pywinauto from pip (above); Linux uses distro packages
instead of pip - `python3-gi`, `gir1.2-atspi-2.0`, `at-spi2-core` on Debian/Ubuntu/Raspberry Pi OS -
plus accessibility enabled (`gsettings set org.gnome.desktop.interface toolkit-accessibility true`).
Setup, the `control_type` → AT-SPI role mapping and the known Wayland limits are in
*Control actions* → *Linux (AT-SPI)* under Usage. macOS is not implemented yet.

# Usage
Main function to be used is "chain"  

This will allow you to "chain" together most of the other functions of automonkey.  
Which in turn will enable you to create sequences of mouse and/or keyboard actions in order to automate any given task.

A step can have this structure:

```python

dict(
    <action> = <target>,  # action can be any of the automonkey functions, target on which the action will be performed
    wait = 1,  # wait is an optional parameter, which will wait for the given amount of seconds before executing the next step
    skip = False,  # if True, will skip this step
    confidence = 0.9, # confidence is an optional parameter, Used only for actions on images. Confidence on locating the image.
    v_offset = 0,  # v_offset is an optional parameter, Used only for actions on images. Vertical offset from the center of the image.
    h_offset = 0,  # h_offset is an optional parameter, Used only for actions on images. Horizontal offset from the center of the image.
    offset = 0, # offset is an optional parameter, Used only for actions on images. Offset from the center of the image.
    monitor = 0,  # monitor is an optional parameter, Used only for actions on images. Monitor on which to search for the image.
)

or 

{
    "<action>": "<target>",  # action can be any of the automonkey functions, target on which the action will be performed
    "wait": 1,  # wait is an optional parameter, which will wait for the given amount of seconds before executing the next step
    "skip": False,  # if True, will skip this step
    "confidence": 0.9, # confidence is an optional parameter, Used only for actions on images. Confidence on locating the image.
    "v_offset": 0,  # v_offset is an optional parameter, Used only for actions on images. Vertical offset from the center of the image.
    "h_offset": 0,  # h_offset is an optional parameter, Used only for actions on images. Horizontal offset from the center of the image.
    "offset": 0, # offset is an optional parameter, Used only for actions on images. Offset from the center of the image.
    "monitor": 0,  # monitor is an optional parameter, Used only for actions on images. Monitor on which to search for the image.
}
```

1. You can connect multiple mouse actions together by using the "chain" function. Just by doing this you can generally automate most of the tasks you would do on a daily basis.

    There are 2 main ways to click, either by giving the coordinates of the position where to click or by giving the filename of the image you want to click on

    1.1. Clicking by coordinates
        
    
    1.1.1. In order to find the coordinates of a position on the screen you can use the "track_mouse" function or the PositionTracker class

    ```python
        from automonkey import track_mouse
        track_mouse()
    ```

    <img alt="track_mouse" src="https://github.com/MihailCosmin/AutoMonkey/raw/1fa19ba4517875d00c08cf320e628669d60714dc/demo/track_mouse.gif" width="416px" height="304px"/>


    ```python
        from automonkey import PositionTracker
        tracker = PositionTracker()
        tracker.start()
    ```

    <img alt="PositionTracker" src="https://github.com/MihailCosmin/AutoMonkey/raw/1fa19ba4517875d00c08cf320e628669d60714dc/demo/PositionTracker.gif" width="918px" height="574px"/>

    1.2.1. Now that you have the coordinates of the position you want to click on, you can use the "chain" function to click on it


    ```python
        from automonkey import chain
        chain(  
            dict(click=(780, 1175), wait=1),  
            dict(click=(444, 194), wait=1),  
            dict(click=(1892, 110), wait=1),  
            debug=True  
        )
    ```

    <img alt="click" src="https://github.com/MihailCosmin/AutoMonkey/raw/1fa19ba4517875d00c08cf320e628669d60714dc/demo/click.gif" width="960px" height="576px"/>

    1.2. Clicking by image

    1.2.1. To click on an image you first need to make a screenshot of the area you want to click on and save it somewhere on your computer.
        For this you can use any screenshot tool you want, or you could use monkeyshot: https://github.com/MihailCosmin/monkeyshot
        For example you can make a screenshot of the Edge icon from your toolbar, then we can click on it by using the "chain" function.

    <img alt="edge_toolbar" src="https://github.com/MihailCosmin/AutoMonkey/raw/25eaed263793bf548d42f616e241f435baa9d719/demo/edge_toolbar.jpg" width="33px" height="33px"/>

    1.2.2. Now that we have the image we want to click on, we can use the "chain" function to click on it

    ```python
        chain(
            dict(click="demo/edge_toolbar.jpg"),
            dict(click="demo/google_create_account", wait=1),
            dict(click="demo/personal_use", wait=1),
            debug=True
        )
    ```

    <img alt="click_image" src="https://github.com/MihailCosmin/AutoMonkey/raw/1fa19ba4517875d00c08cf320e628669d60714dc/demo/click_image.gif" width="918px" height="600px"/>

    1.3. All mouse actions:

        * click
        * rightclick
        * leftclick
        * doubleclick
        * tripleclick
        * scrollup
        * scrolldown
        * scrollleft
        * scrollright

2. You can also connect multiple keyboard actions together by using the "chain" function.

    2.1. Write text - This doesn't work well with non-english character. For this you can use the "pastetext" function.

    ```python
        chain(
            dict(click="demo/notepad.jpg"),
            dict(write="Hello World!"),
            debug=True
        )
    ```

    <img alt="write" src="https://github.com/MihailCosmin/AutoMonkey/raw/1fa19ba4517875d00c08cf320e628669d60714dc/demo/write.gif" width="918px" height="600px"/>

    2.2. Paste text - This works well with non-english characters

    ```python
        chain(
            dict(click="demo/notepad.jpg"),
            dict(pastetext="Straße"),
            debug=True
        )
    ```

    2.3. Key combinations

    ```python
        chain(
            dict(click="demo/notepad.jpg", wait=1),
            dict(write="Hello World!", wait=1),
            dict(keys2="ctrl+a", wait=1),
            dict(keys2="ctrl+x", wait=1),
            dict(keys2="alt+f4", wait=1),  # close notepad
            debug=True
        )
    ```

    <img alt="keys" src="https://github.com/MihailCosmin/AutoMonkey/raw/1fa19ba4517875d00c08cf320e628669d60714dc/demo/keys.gif" width="918px" height="600px"/>

    2.4. All key actions:

        * write
        * pastetext
        * keys
        * keys2 - best option overall for key combinations
        * keys3
        * keys4
        * copy
        * paste

3. Wait actions:

    3.1. Wait until an image appears on the screen
    This can used when you are waiting for a window to finish loading completely and you don't know exactly how long that would take.

    ```python
        chain(
            dict(click="demo/notepad.jpg"),
            dict(waituntil="demo/notepad_opened.jpg", wait=1),
            dict(write="Hello World!", wait=1),
            debug=True
        )
    ```

    3.2. Wait while an image is on the screen

4. App (window) actions:

    4.1. Open an app

    ```python
        chain(
            dict(open_app="notepad++.exe", wait=1),
            dict(waituntil="demo/notepad_opened.jpg", wait=1),
            dict(write="Hello World!", wait=1),
            debug=True
        )
    ```

    4.2. Close an app

    ```python
        chain(
            dict(open_app="notepad++.exe", wait=1),
            dict(write="Hello World!", wait=1),
            dict(close="Notepad", wait=1),
            debug=True
        )
    ```

    4.3. Minimize an app

    ```python
        chain(
            dict(open_app="notepad++.exe", wait=1),
            dict(write="Hello World!", wait=1),
            dict(minimize="Notepad", wait=1),
            debug=True
        )
    ```

    4.4. Maximize an app

    ```python
        chain(
            dict(open_app="notepad++.exe", wait=1),
            dict(write="Hello World!", wait=1),
            dict(maximize="Notepad", wait=1),
            debug=True
        )
    ```

    4.5. Restore an app

    ```python
        chain(
            dict(open_app="notepad++.exe", wait=1),
            dict(write="Hello World!", wait=1),
            dict(minimize="Notepad", wait=1),
            dict(restore="Notepad", wait=1),
            debug=True
        )
    ```

    4.6. All app actions:

        * open_app
        * close
        * startfile
        * focus
        * minimize
        * maximize
        * restore
        * msoffice_replace
        * copy_from
        * copy_from_to

5. Image actions

    5.1 count_img. With this function you can count how many times one image appears on the screen.

    ```python
        chain(
            dict(count_img="demo/M.jpg", wait=1),  # The result will be copied to the clipboard
            dict(open_app="notepad++.exe", wait=1),
            dict(paste="", wait=1),  # with paste we can paste the text from the clipboard
            debug=True
        )
    ```

    5.2. get_text_from_region

    ```python
        chain(
            dict(get_text_from_region=((136, 121), (189, 140)), wait=1),  # The text will be copied to the clipboard
            dict(open_app="notepad++.exe", wait=1),
            dict(paste="", wait=1),  # with paste we can paste the text from the clipboard
            debug=True
        )
    ```

    5.3. Text on screen (OCR): click_text, doubleclick_text, rightclick_text, wait_text, waitwhile_text, find_text

    Find a label by reading the screen, for places with no image to match and no accessibility
    tree (remote desktops, canvas apps). Needs the optional `tesseract` program (Windows:
    `winget install UB-Mannheim.TesseractOCR`; Linux: `sudo apt install tesseract-ocr`); without it
    the step stops with a message that names the command. The target is the text (case-insensitive,
    may be several words). Options: `timeout` (seconds; click_text 10, wait_text 30), `region`
    (left, top, width, height in screen pixels), `monitor` (1-based), `lang` (tesseract language),
    `confidence` (0-1, OCR word confidence), `skip`, and `offset` / `h_offset` / `v_offset` like image actions.
    A text that is not found raises `AutoMonkeyTextNotFound` (not with `skip=True`).
    `find_text` returns the matches (dicts with `text`, `x`, `y`, `w`, `h`, `cx`, `cy`), and `chain`
    returns one result per step. The same functions can be called directly (`from automonkey import click_text`).

- **Window and monitor geometry** (physical pixels, Windows and Linux):
  `window_rect(window, timeout=0)` -> `(left, top, right, bottom)` of the first visible window whose
  title matches (regex), or `None`; `window_at(x, y)` -> `(title, rect)` of the window under a screen
  point; `monitors()` -> `[(number, left, top, width, height, scale)]` numbered from 1 left to right
  like `monitor` (scale 1.25 = 125% on Windows, `None` on Linux); `scale_at(x, y)`. In `chain`, a mouse
  step with `window` takes its `(x, y)` relative to that window (times `scale`, a number or `"auto"`):
  `dict(click=(40, 30), window="Notepad", scale=1.25)`.

    ```python
        chain(
            dict(click_text="Save as", timeout=5, region=(0, 0, 800, 600)),
            dict(wait_text="Saved", timeout=20),
            dict(click_text="Name:", offset="right"),   # click the field next to its label
            dict(waitwhile_text="Loading"),
        )
    ```

6. Control actions (Windows: <a href="https://github.com/pywinauto/pywinauto">pywinauto</a>; Linux: AT-SPI; macOS: not implemented yet)

    These find buttons, text boxes and menus through the OS accessibility tree instead of
    coordinates or images, so they keep working when the resolution, theme or window position changes.
    Same function names and arguments on both OSes - a `chain` script using them needs no changes
    to run on either one; only the `backend` argument's value differs (`"uia"`/`"win32"` on Windows,
    `"atspi"` on Linux).

    Every function takes the window title (regex, matched anywhere in the title, like focus/close)
    and a control:
    * a "best match" name: `"Save"`, `"SaveButton"`, `"Edit"`
    * or a dict of search criteria: `{"title": "Save", "control_type": "Button"}`, `{"auto_id": "num7Button"}`

    6.1 Windows (pywinauto)

    Optional for all: `backend="uia"` (default, modern apps) or `"win32"` (older apps), `timeout=10` seconds.

    In chain the target is a tuple of arguments or a dict of keyword arguments:

    ```python
        from automonkey import chain, list_controls

        list_controls("Calculator")  # prints the controls and the names you can use

        chain(
            dict(open_app="calc", wait=1),
            dict(wait_control="Calculator"),
            dict(click_control=("Calculator", {"auto_id": "num7Button"})),
            dict(click_control=("Calculator", {"auto_id": "plusButton"})),
            dict(click_control=("Calculator", {"auto_id": "num5Button"})),
            dict(click_control=dict(window="Calculator", control={"auto_id": "equalButton"}, invoke=True)),
            dict(get_control_text=("Calculator", {"auto_id": "CalculatorResults"})),  # copied to the clipboard
        )

        chain(
            dict(open_app="notepad", wait=1),
            dict(type_in_control=dict(window=" - Notepad$", control={"control_type": "Document"}, text="Hello (world)!")),
            dict(select_menu=(" - Notepad$", "Edit->Select all")),
        )
    ```

    Available functions:
    * start_app - start an application with pywinauto
    * click_control, double_click_control, right_click_control - `invoke=True` presses it without moving the mouse
    * type_in_control - types the text as it is; `literal=False` for pywinauto key syntax (`{ENTER}`, `^a`);
      `pause=0.05` if a slow app loses characters
    * set_control_text, get_control_text
    * select_menu - path separated by `->`, e.g. `"File->Save As..."`
    * select_item - item of a combo box / list
    * check_control, uncheck_control
    * wait_control, control_exists
    * list_controls
    * get_window, get_control - return the pywinauto objects for anything else

    6.2 Linux (AT-SPI)

    Setup (distro packages, not pip - PyGObject needs system build dependencies pip can't
    guarantee): on Debian/Ubuntu/Raspberry Pi OS,

    ```bash
        sudo apt-get install python3-gi gir1.2-atspi-2.0 at-spi2-core
        gsettings set org.gnome.desktop.interface toolkit-accessibility true
    ```

    The `toolkit-accessibility` key only affects apps started *after* it's enabled -
    restart anything already running. Apps must also not have `NO_AT_BRIDGE=1` set in
    their environment, which silently disables AT-SPI registration.

    Not every app exposes an accessibility tree: GTK, GNOME and LibreOffice apps and
    Firefox work out of the box; Qt apps need `QT_LINUX_ACCESSIBILITY_ALWAYS_ON=1` in
    their environment before they start; Chrome/Electron apps need the
    `--force-renderer-accessibility` flag; self-drawn/custom-rendered UIs (games,
    canvas-based apps) can't expose one at all.

    `control_type` maps to an AT-SPI role, not quite the same names pywinauto uses on
    Windows - confirmed against real GTK widgets, not just the spec (a push button's role
    is `BUTTON`, not `PUSH_BUTTON`, for instance):

    | control_type | AT-SPI role(s) |
    | --- | --- |
    | `Button` | `BUTTON`, `PUSH_BUTTON`, `TOGGLE_BUTTON` |
    | `CheckBox` | `CHECK_BOX` |
    | `RadioButton` | `RADIO_BUTTON` |
    | `ComboBox` | `COMBO_BOX` |
    | `Edit` | `TEXT`, `ENTRY`, `PASSWORD_TEXT` (also a plain GTK text editor's main area - see note below) |
    | `Document` | `DOCUMENT_TEXT`, `DOCUMENT_FRAME`, `DOCUMENT_WEB`, ... (LibreOffice/WebKit-style content) |
    | `Static` | `LABEL` |
    | `MenuItem` | `MENU_ITEM`, `CHECK_MENU_ITEM`, `RADIO_MENU_ITEM`, `TEAROFF_MENU_ITEM` |
    | `Menu` | `MENU`, `POPUP_MENU` |
    | `MenuBar` | `MENU_BAR` |
    | `List` | `LIST`, `LIST_BOX` |
    | `ListItem` | `LIST_ITEM` |
    | `Tab` / `TabControl` | `PAGE_TAB` / `PAGE_TAB_LIST` |
    | `Window` / `Dialog` | `FRAME` / `DIALOG` |

    `auto_id` matches the AT-SPI accessible-id or an `"id"` attribute if the app sets one
    (most GTK apps don't), falling back to the accessible name otherwise.

    Known Wayland limits: AT-SPI tree reading and actions (`invoke=True`, `check_control`,
    `select_menu`, ...) work the same as on X11/Xwayland. What doesn't: mouse clicks
    (`click_control(invoke=False)`) and keyboard injection (`type_in_control`) only reach
    apps running under Xwayland - a native-Wayland client never receives them at all, no
    matter what has focus (confirmed directly: the identical app forced through Xwayland
    via `GDK_BACKEND=x11` works, the native-Wayland instance silently doesn't). Raising/
    activating a window doesn't work either. `click_control(invoke=False)` detects a
    Wayland session and falls back to `invoke=True` with a warning; `type_in_control` has
    no such fallback - use `invoke=True`-based actions where possible, or run the target
    app under Xwayland (`GDK_BACKEND=x11` for GTK apps) if it must be driven by mouse/
    keyboard injection on Wayland.

    ```python
        from automonkey import chain, list_controls

        list_controls("Calculator")  # prints the controls and the names you can use

        chain(
            # a short wait after each click matters here: Atspi.Action.do_action() returns
            # once the D-Bus call completes, not once the app has processed the resulting
            # GTK signal - clicking straight through with no pause silently drops presses
            # (confirmed directly while building this).
            dict(start_app="gnome-calculator", wait=1),
            dict(wait_control="Calculator"),
            dict(click_control=dict(window="Calculator", control={"title": "7", "control_type": "Button"}, invoke=True), wait=0.3),
            dict(click_control=dict(window="Calculator", control={"title": "+", "control_type": "Button"}, invoke=True), wait=0.3),
            dict(click_control=dict(window="Calculator", control={"title": "5", "control_type": "Button"}, invoke=True), wait=0.3),
            dict(click_control=dict(window="Calculator", control={"title": "=", "control_type": "Button"}, invoke=True), wait=0.3),
            dict(get_control_text=("Calculator", {"control_type": "Edit"})),  # copied to the clipboard
        )

        chain(
            # control_type "Edit" (AT-SPI role "text"), not "Document": gnome-text-editor's
            # main area is a plain GtkSourceView widget, same as most GTK text editors -
            # "Document*" roles are for LibreOffice/WebKit-style content, confirmed against
            # a GtkSourceView-based app while building this.
            dict(start_app="gnome-text-editor", wait=1),
            dict(type_in_control=dict(window="Text Editor", control={"control_type": "Edit"}, text="Hello (world)!")),
            dict(get_control_text=("Text Editor", {"control_type": "Edit"})),  # copied to the clipboard
        )
    ```

    `select_menu` isn't shown against gnome-text-editor above: it's a modern GNOME app
    with no traditional File/Edit menu bar at all (confirmed - zero AT-SPI menu-role nodes
    anywhere in its tree), not an AT-SPI limitation. It works the same way as on Windows
    against any app that does have one, e.g. `select_menu("Mousepad", "File->Save As...")`.

    Same available functions as the Windows list above (`backend="atspi"`, the default on
    Linux, instead of `"uia"`/`"win32"`); `get_window`/`get_control` return `Atspi.Accessible`
    objects instead of pywinauto wrappers for anything not covered here.

    See `docs/linux_atspi.md` in the repo for the full implementation notes (role
    mapping, best-match lookup, the AT-SPI-bus-down detection, known gotchas found while
    building this) if you need to go beyond what's documented above.


# Visual testing with Claude

AutoMonkey's AI layer (`automonkey/ai`) lets Claude test desktop apps the way a user does.
The MCP server in `automonkey/ai/mcp_server.py` gives Claude these tools:

- `act`: run many steps at once (clicks, keys, drags, text, checks) and get back a log, what changed, and a screenshot.
- `screenshot` and `zoom`: look at the screen, or closer at a region.
- `windows`: list open windows.
- `controls`: list a window's controls with their click points (Windows, UI Automation).
- `find_text` (active window) and `read_text` (screen or region): first the Text interface of the window's text controls (AT-SPI on Linux, UI Automation TextPattern on Windows, `automonkey/ai/texttree.py`), OCR when no control has the text. `wait_text`, `click_text` and `expect_text` do the same.
- `history`: the scripts Claude ran today; `replay`: run a saved `.amk` script.
- `save_sequence`: write what `act` ran as a forceRPA sequence (see below).

## The visual-testing skill

The `visual-testing` skill in `skills/visual-testing/` tells Claude how to test an app completely.

The user pass with AutoMonkey is the most important part: Claude goes through every menu,
button, link, field, drag, key combo, dialog, tab order and clipped text in the running app.

Headless framework tests are the second layer, for CI: egui_kittest, pytest-qt, Flutter
goldens and `integration_test`. References for each framework are in
`skills/visual-testing/references/`.

## Install

```
python -m venv .venv
.venv\Scripts\pip install -e .[ai]
```

On Linux use `.venv/bin/pip`. Install tesseract for OCR: `winget install UB-Mannheim.TesseractOCR`
on Windows, `sudo apt install tesseract-ocr` on Linux. Then register the skill and the server:

```
.venv\Scripts\python -m automonkey.ai install-claude
```

This copies the skill into the Claude Code config folder (`$CLAUDE_CONFIG_DIR` or `~/.claude`)
and registers the MCP server for all projects with `claude mcp add --scope user`.

## Regression scripts

Every script Claude runs is logged, and `history` returns them. Save the steps that
reproduce a bug as `tests/ui/bugs/<name>.amk`, with `expect_*` checks for the correct
behaviour and a `finally:` block that closes the app:

```
launch .venv\Scripts\pythonw.exe app.py
click_control Edit
click_control Preferences...
key tab
expect_focus Email
finally:
kill My App
```

Run them with `python -m automonkey.ai replay tests/ui/*.amk tests/ui/bugs/*.amk`. The exit
code is 1 if any script fails, and a `<name>.failure.png` screenshot is saved next to a
failing script.

## Sequences for forceRPA (`save_sequence`)

Once Claude has worked out a workflow with `act`, `save_sequence(path, last_n=None, since=None)`
(CLI: `python -m automonkey.ai save-sequence flow.json [--last N] [--since 14:05]`) writes it as
a forceRPA sequence (format `forcerpa`, version 1; version 3 when a step uses `${NAME}`).
forceRPA opens it (File > Open); a person reviews it there and replays it with automonkey
`chain()` only, with no model calls. (forceRPA was called CyberMonkey until 11.12.2026; it still reads
files marked `cybermonkey`, but CyberMonkey builds read only that marker, not `forcerpa`.)

While `act` runs a click (`click`, `dclick`, `rclick`, `click_text`, `click_image`,
`click_control`), it records in screen pixels what the click is about to hit
(`automonkey/ai/probe.py`, about 80 ms per click): the top-level window, the named control under
the point (UI Automation on Windows, AT-SPI on Linux; an unnamed element's interactive parent)
and a crop of the full-resolution screen (the control's box when it is at most 240 x 80 pixels
at 100 %, else 60 x 30 around the point). Every session line
(`~/.cache/automonkey/sessions/<date>.jsonl`) now also carries `view` (`origin`, `image`,
`input`: the screenshot the coordinates were in) and `steps` (per step: `line`, `ok`,
`result`, `secs` and that `hit`). Crops are kept 30 days in `sessions/images/<date>/`;
`AUTOMONKEY_RECORD_HITS=0` turns the recording off.

Each command becomes one `chain()` step:

| Command | Step |
|---|---|
| a click with a named control under it | `click` / `doubleclick` / `tripleclick` / `rightclick` with a `selector` (`window`: the escaped title, `control`: `control_type`, `title`, `auto_id`; `at` when the click was off-centre) and the crop as image target in `images/` next to the file (relative path, `h_offset` / `v_offset` to the point) |
| a click with no named control | the crop as image target, `review` (check that it is unique) |
| a click on a plain area, or with no crop | coordinates relative to the window (`window`, `scale`), else screen coordinates; `review` |
| `click_image PATH` | the image (copied to `images/`) plus the selector when there is one |
| `click_text TEXT` | like a click (selector, crop); else a `click_text` step (OCR), `review` without `screen:` |
| `wait_text TEXT` | `wait_text` (OCR), `review` without `screen:` |
| `type`, `key`, `hotkey`, `keydown`/`keyup` | `write`, one `keys` per key, held keys joined (`shift+left`) |
| `wait`, `stable`, `change`, the settle time | the `wait` of the step before |
| `url` | `keys ctrl+l`, `write`, `keys enter` (3 s) |
| `launch` / `focus` / `maximize` / `close` / `kill` | `open_app` (2 s) / `focus` / `maximize` / `close` with the window title found |
| `expect_window`, `expect_control` | `wait_control` |
| drags, `move`, `mclick`, checks, screenshots, `tab_order` | not converted; listed in the answer |

Every step has `agent_line` (the command) and usually a `note`; steps a person must check have
`review: true`, a `Review: ...` note and are listed in the answer. The file's `source` says
`automonkey-mcp`, the session files and act calls it came from, and the view. Failed act calls
are left out (`include_failed` keeps their steps before the failure). The file is not
overwritten without `overwrite`, and a different picture of the same name in `images/` is never
replaced (the new one gets `_2`). Code: `automonkey/ai/sequence.py`; tests:
`tests/test_sequence.py`. forceRPA's side: its `docs/agent-bridge.md` and `docs/file-format.md`.

## Screenshots, control boxes and video for user manuals

The force apps generate their manual pictures (force-libs `docs/user-manuals.md`); the
`automonkey` driver of the shot runner uses these tools. They work at native resolution (the
pictures Claude looks at are downscaled) on Windows and on Linux X11/Xvfb.

| Step (in an `.amk` script) | CLI | Result |
|---|---|---|
| `resize 1280 800 in My App` | `resize 1280 800 --window "My App"` | the visible frame is exactly that size (error if the app's minimum size is bigger) |
| `shot out/a.png in My App [pad=8]` | `capture out/a.png --window "My App" [--pad 8]` | PNG of ONE window, no shadow, no other windows (it is raised first) |
| `shot_region out/b.png X Y W H` | `capture out/b.png --region X Y W H` | PNG of a region (script: image pixels of the last screenshot; CLI: screen pixels) |
| `bounds out/a.json only Save, File in My App` | `bounds out/a.json --window "My App" --only Save File` | JSON boxes of the named controls, relative to the `shot` PNG |
| `record_start out/t.mp4 in My App [fps=15]` ... `record_stop` | `record out/t.mp4 --window "My App" --seconds 10` | video of the window's area: `.mp4` (H.264), `.webm` (VP9), `.gif` |

`bounds` JSON: `{"window": {...}, "size": {"w","h"}, "controls": [{"name","type","id","enabled","x","y","w","h"}]}`
with pixel boxes ready for numbered callouts; a name that is not found stops the script (so a
renamed button breaks the build, not the manual). Without `only` every named control is listed.
Names are the same as `click_control` (`MenuItem:Help`, automation ids and Qt object names work).

Recording uses ffmpeg (`winget install Gyan.FFmpeg`, `sudo apt install ffmpeg`, or
`AUTOMONKEY_FFMPEG=<path>`): gdigrab on Windows, x11grab on Linux (X11 only). The rectangle is the
window's position when recording starts, so do not move the window. A script that forgets
`record_stop` gets it at its end.

Replay for a runner: `python -m automonkey.ai replay shots/*.amk --var OUT=docs/manual/shots --json report.json --no-failure-shot`.
`${OUT}` in the scripts is replaced; the exit code is 0 all passed, 1 a script failed, 2 a script
could not be read (or a capture command could not run); `report.json` lists every script with its log.
Linux X11 needs `xdotool`, `wmctrl` and, for AT-SPI control boxes, the packages of `docs/linux_atspi.md`.

## What makes it reliable on Windows

- Real input through SendInput: drags and strokes reach WinUI and canvas apps
  (pyautogui's SetCursorPos moves never did).
- Per-monitor DPI awareness; any monitor (`monitor N`).
- Focus that is verified, with a clear message for elevated windows.
- Text checks limited to the active window, retried for 3 s.
- `launch` refuses to continue in an already-open window that may hold the user's documents.
- Keys reach remote desktops. The RDP client (mstsc) forwards scan codes, so when its window
  is in front `key`, `hotkey`, `keydown` and `keyup` are sent as scan codes only (arrows as
  extended keys, letters on the window's keyboard layout, no PowerToys remap undone) and
  `type` as Unicode, which arrives unchanged whatever the remote layout. Before, Left arrived
  as numpad 4 (a '4' with Num Lock on) and PowerToys' y<->z correction swapped y and z there.
  `AUTOMONKEY_KEYS=scancode` does the same for other remote viewers and VMs, `=vk` never.
- Typing stops when another program takes the foreground in the middle of a step (the user
  clicked elsewhere): the rest is not typed into that window.
- Screenshots copy only the monitor (or region) they need: Pillow's `all_screens` grab copied
  the whole desktop each time (88 ms for a 1920x1080 monitor on three screens, now 33 ms).

## Self-test apps

- `tests/apps/qt_target.py`: PySide6, with three deliberate bugs.
- `tests/apps/egui_target`: egui 0.37, with egui_kittest tests.

`tests/ui/qt_target_smoke.amk` passes; `tests/ui/bugs/*.amk` fail until the deliberate bugs are fixed.

# Frequently Asked Questions:

1. I made an image but it doesn't click on it.

    A: Make sure you have not changed resolution of your screen or the theme (dark/light) of the window.


2. Keys combination using "keys" function doesn't work.

    A: Try other keys functions. Preferably "keys2". Other options "keys3", "keys4".
