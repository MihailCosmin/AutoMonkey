"""MCP server exposing AutoMonkey to Claude (or any MCP client).

The repo's .mcp.json starts it through mcp_launch.py, which finds the venv on any OS.
Register it by hand with Claude Code (from the repo root):
    claude mcp add automonkey -- python3 "$PWD/automonkey/ai/mcp_launch.py"
"""
from __future__ import annotations

import contextlib
import io

from mcp.server.mcpserver import Image, MCPServer

from . import act as _act
from . import history as _history
from . import observe, ocr, screen, window_list
from . import replay as _replay
from .script import __doc__ as SCRIPT_DOC
from .. import list_controls as _list_controls

INSTRUCTIONS = f"""Control this computer's screen, mouse and keyboard.

Workflow: call `act` with a whole script of steps; it returns a log, a summary of what
changed on screen, and a fresh screenshot -- you rarely need a separate `screenshot`
call. Batch everything you are confident about into one `act` call; only stop to look
when the next step depends on what appears.

Coordinates are ALWAYS pixels of the latest screenshot image you were shown (the
server converts to real screen pixels). The red ring marks the mouse pointer.

For testing an app the way a user would: `controls(window, interactive_only=True)` lists
every menu, button, link and field with its click point - go through ALL of them.
`tab_order N` checks keyboard navigation, `expect_*` steps turn a script into a check, and
every script you run is recorded: `history` returns them ready to save as a .amk
regression script, `replay` runs a saved one. `save_sequence` writes what act ran as a
forceRPA sequence (control selectors and pictures of what each click hit), which a
person reviews and replays without a model.

Tips: use `url` instead of clicking the address bar; `launch` an app rather than
clicking desktop icons; `zoom` to read small text precisely; `grid=100` overlays
labelled lines when you need exact coordinates; dismiss unexpected popups with
`key escape`. OCR tools (find_text/read_text/click_text) are
{'available' if ocr.available() else 'NOT available yet (tesseract not found); they start working without a restart once it is installed'}.

Action script language:
{SCRIPT_DOC}"""

mcp = MCPServer("automonkey", instructions=INSTRUCTIONS)


def _img(pil) -> Image:
    return Image(data=screen.to_png(pil), format="png")


@mcp.tool()
def act(script: str, screenshot: bool = True, grid: int = 0) -> list:
    """Run an action script (one command per line or ';'-separated), wait for the screen to
    settle, then return the step log, what changed, and a screenshot.

    Commands: click X Y [button] [N] | dclick X Y | rclick X Y | mclick X Y | move X Y |
    drag X1 Y1 X2 Y2 [button] | path/stroke X1 Y1 X2 Y2 .. | press/release [BUTTON] |
    scroll N [X Y] | hscroll N [X Y] | type TEXT | key K [K..] | hotkey ctrl+l | keydown K | keyup K |
    wait S | stable [T] | change [T] | url ADDRESS | launch CMD | focus WINDOW | maximize [WINDOW] |
    close WINDOW | kill WINDOW (only apps you launched) | monitor N | click_text TEXT |
    wait_text TEXT | click_image PATH | click_control NAME [in WINDOW] |
    drag_control NAME to NAME [in WINDOW] | focused | tab_order N [shift] | clipped [WINDOW] |
    expect_text TEXT | expect_no_text TEXT | expect_window TITLE | expect_no_window TITLE |
    expect_focus NAME | expect_control NAME [in WINDOW] | expect_order A, B, C [in WINDOW] |
    expect_change [T] | expect_no_clipped [WINDOW] | save PATH |
    resize W H [in WINDOW] | shot PATH [in WINDOW] [pad=N] | shot_region PATH X Y W H |
    bounds PATH [only A, B] [in WINDOW] | record_start PATH [in WINDOW] [fps=N] | record_stop
    Text steps look in the active window only ("screen: TEXT" searches everywhere).
    expect_* steps retry for 3 s and stop the script when they fail; steps after a line
    `finally:` always run (close the app under test there).

    Example: "launch notepad; type Hello; expect_text Hello; hotkey ctrl+a; key delete"
    Set screenshot=false when you don't need to look (saves tokens); grid=100 adds a grid."""
    text, img = _act(script, screenshot=screenshot, grid=grid)
    return [text, _img(img)] if img is not None else [text]


@mcp.tool()
def screenshot(grid: int = 0) -> list:
    """Take a screenshot. grid=N overlays labelled lines every N pixels for precise coordinates."""
    text, img = observe(grid=grid)
    return [text, _img(img)]


@mcp.tool()
def zoom(x: int, y: int, width: int, height: int, grid: int = 0) -> list:
    """Enlarged full-resolution view of a screenshot region (screenshot coordinates), for small
    text or precise targeting. Grid labels, if requested, use the same screenshot coordinates."""
    return [f"zoom of x={x}..{x + width} y={y}..{y + height}", _img(screen.zoom(x, y, width, height, grid))]


@mcp.tool()
def windows() -> str:
    """List open windows ('*' = active) with ids, titles and their screenshot-coordinate bounds."""
    return window_list()


@mcp.tool()
def list_controls(window: str, depth: int = None) -> str:
    """List a window's controls via the OS accessibility tree (pywinauto on Windows,
    AT-SPI on Linux; the Accessibility API on macOS, untested) - role, name and the dict to pass as
    `control` to click/type/etc. Use this instead of screenshots/OCR when the app exposes
    an accessibility tree (most GTK/Qt/native apps do; Electron needs
    --force-renderer-accessibility, canvas-drawn UIs don't expose one at all).

    window: title of the top-level window, regex matched anywhere in the title.
    depth: how many levels deep to go (default: all).
    On Windows prefer `controls`, which is shorter and gives click points."""
    # pywinauto prints the tree; stdout is the MCP protocol stream, so capture it.
    with contextlib.redirect_stdout(io.StringIO()):
        return _list_controls(window, depth)


@mcp.tool()
def controls(window: str, interactive_only: bool = True, depth: int = None, max_items: int = 400) -> str:
    """Every control of a window from the accessibility tree, with the click point of each
    in screenshot coordinates, DISABLED / toggle states, and automation ids (UI Automation on
    Windows, AT-SPI on Linux).

    Use it to test COMPLETELY: list the interactive controls (menus, buttons, links, fields,
    tabs, list items), then exercise each one with `act` (click_control NAME, or click X Y).
    Menus only show their items while open: open the menu, then call this again.
    window: title substring, process name (e.g. "notepad.exe") or window id."""
    from . import controls as _controls
    return _controls.tree(window, depth=depth, interactive_only=interactive_only, max_items=max_items)


@mcp.tool()
def replay(path: str, variables: dict[str, str] | None = None) -> list:
    """Run a saved .amk regression script (action-script steps, '#' comments, expect_* checks).
    variables: values for the script's ${NAME} placeholders, e.g. {"OUT": "docs/shots"}
    (the CLI's `replay --var NAME=VALUE`).
    Returns PASSED/FAILED with the step log; on failure also a screenshot, and the
    full-resolution screen is saved next to the script as <name>.failure.png."""
    ok, log, img = _replay(path, variables=variables)
    return [log, _img(img)] if img is not None else [log]


@mcp.tool()
def history(n: int = 20) -> str:
    """The last n action scripts run today (with ok/FAILED), as .amk text. Copy the steps
    that reproduce a bug into a regression file (add expect_* checks), then `replay` it."""
    return _history(n)


@mcp.tool()
def save_sequence(path: str, last_n: int = None, since: str = None, include_failed: bool = False,
                  overwrite: bool = False) -> str:
    """Save what `act` ran as a forceRPA sequence file (.json), so the workflow can be
    reviewed in forceRPA (File > Open) and replayed with automonkey chain() without a model.

    Each command becomes one step. Clicks become a control selector (window title + the
    control's type, name and automation id, recorded under the click while act ran) with a
    picture of the screen there as image target (saved in images/ next to the file);
    coordinates, relative to the window, only when neither exists. Steps that need a person
    get "review": true and a note; commands with no chain() action (checks, drags,
    screenshots) are listed in the answer.

    path: the .json file to write. last_n: only the last n act calls (count the calls of
    the workflow, failed ones included). since: from that time today ("14:05") or a date and
    time ("2026-12-10T14:05"). Default: every act call today. include_failed: keep the steps
    of failed act calls that ran before their failure. overwrite: replace an existing file."""
    from . import sequence
    try:
        return sequence.save(path, last_n=last_n, since=since, include_failed=include_failed, overwrite=overwrite)
    except (ValueError, OSError) as e:
        return f"not saved: {e}"


@mcp.tool()
def find_text(text: str, whole_screen: bool = False) -> str:
    """Locate text in the active window (the Text interface of its text controls, else OCR) (whole_screen=true: everywhere, which also
    matches text in other windows, e.g. a terminal). Returns boxes and click points in
    screenshot coordinates."""
    from .script import _text_scope
    query, region, where = _text_scope(("screen: " if whole_screen else "") + text)
    hits = None
    if region is not None:
        from . import texttree, windows
        hits = texttree.find(windows.active_window()["id"], query, region)
    hits = hits or ocr.find_text(query, region=region)
    if not hits:
        return f"{text!r} not found {where}"
    return "\n".join(f"{h['text']!r} click at {h['cx']},{h['cy']} (box x={h['x']} y={h['y']} w={h['w']} h={h['h']})"
                     for h in hits[:10])


@mcp.tool()
def read_text(x: int = 0, y: int = 0, width: int = 0, height: int = 0) -> str:
    """Read the text of the active window (or of a region in screenshot coordinates): from the
    Text interface of its text controls when they have one, else by OCR of the screen. Cheaper
    than a screenshot when you only need to read."""
    from . import texttree, windows
    try:
        region = (x, y, width, height) if width and height else None
        if region is None:
            w = windows.active_window()
            if not w.get("minimized"):
                v = screen.view()
                x0, y0 = v.to_image(w["x"], w["y"])
                x1, y1 = v.to_image(w["x"] + w["w"], w["y"] + w["h"])
                region = (x0, y0, x1 - x0, y1 - y0)
        text = texttree.read(windows.active_window()["id"], region)
    except LookupError:
        text = None
    return text or ocr.read_text(x, y, width, height) or "(no text found)"


def main():
    mcp.run()


if __name__ == "__main__":
    main()
