# Control actions on Linux (AT-SPI)

Design notes, findings and verification for the AT-SPI backend (`automonkey/atspi_funcs.py`).
The finished tasks themselves are in `tasklist.json` (group "Linux AT-SPI: ...", ids N1-N50);
this file keeps the background that used to sit between them in `DONE.md`.

_Collected from the earlier plan `pywinauto_for_linux.md` on 22.10.2026._

Goal: the control actions from `automonkey/pywinauto_funcs.py` (`click_control`, `type_in_control`, ...)
work on Linux with the same names and arguments, so a `chain` script runs on both systems.

Linux equivalent of the Windows accessibility tree: **AT-SPI**, used through `gi.repository.Atspi` (PyGObject).
pywinauto itself has no released Linux backend, so we write our own thin layer.

Known limits:
- Apps must expose accessibility (GTK, GNOME, LibreOffice, Firefox: yes; Qt: needs `QT_LINUX_ACCESSIBILITY_ALWAYS_ON=1`;
  Chrome/Electron: needs `--force-renderer-accessibility`; self-drawn UIs: no).
- Wayland: see [wayland.md](wayland.md). On GNOME and KDE Plasma the desktop portal gives mouse, keyboard and screen (N72); the findings below
  about input that only reaches XWayland describe desktops without it.
- PyGObject usually comes from the distro (`python3-gi`, `gir1.2-atspi-2.0`), not from pip.

## 1. Research and setup

### Findings (spiked 2026-10-13, Debian 13 trixie / labwc / PyGObject 3.50 / AT-SPI 2.56)

- **Role names** (`Accessible.get_role_name()`) differ from the doc's draft guess — confirmed
  empirically, not from spec: push button → `"button"` (not `"push button"`), check box →
  `"check box"`, combo box → `"combo box"`, menu bar → `"menu bar"`, menu → `"menu"`, menu item →
  `"menu item"`, text entry → `"text"`. Section 3's mapping table should use these.
- **Invoke action name is `"click"` uniformly** for buttons, check boxes, and menu items — one
  action index (0) covers `click_control(invoke=True)`, `check_control`/`uncheck_control`, and
  `select_menu`.
- **`Atspi.Accessible.get_text(start, end)` is broken/deprecated in this PyGObject binding** —
  calling it as an instance method either raises `TypeError` or returns the `Accessible` object
  itself instead of a string, depending on call shape. Use the interface-style call instead:
  `Atspi.Text.get_text(accessible, start, end)`. `set_text_contents(string)` as an instance
  method works fine (`EditableText` interface).
- **Check box toggle**: `Atspi.Action.do_action(checkbox, 0)` flips `Atspi.StateType.CHECKED` as
  expected; read the state with `checkbox.get_state_set().contains(Atspi.StateType.CHECKED)`
  before deciding whether to act, to make `check_control`/`uncheck_control` idempotent.
- **Combo box selection gotcha**: a GTK combo box exposes its popup as a child with role
  `"menu"`, containing `"menu item"` children for each option, and the combo's own accessible
  `name` mirrors the current value. `Atspi.Selection.select_child()` on that popup does **not**
  commit the real GTK selection (combo's name stays unchanged). What works is calling
  `Atspi.Action.do_action(item, 0)` (`"click"`) directly on the target menu-item child — that
  both commits the selection and updates the combo's displayed name. `select_item` should walk
  to the matching item and click it, not use the `Selection` interface.
- **Menu item activation doesn't require first opening the menu** — calling `do_action` directly
  on a deeply nested menu item (e.g. `File → Save As...`) fires it immediately, no need to
  simulate opening each level first. Simplifies `select_menu`.
- Spike scripts used for all of the above are throwaway (not checked into the repo); the
  concrete findings above are what's load-bearing for section 2–4's implementation.

## 2. Backend structure

Verified (2026-10-13, this box): `import automonkey` picks `atspi_funcs` automatically on
Linux; `CONTROL_ACTIONS` unchanged; all 16 functions raise `NotImplementedError` cleanly when
called with a valid backend, and `ValueError` when called with `"uia"`/`"win32"`. Existing test
suite unaffected (`tests/test_pywinauto_funcs.py`'s one pre-existing Linux failure — no
`pywinauto` installed — reproduces identically on unmodified `main`; that's the section 6
skip-on-Linux gap, not something this phase introduced).

## 3. Finding windows and controls

**Bug caught and fixed while testing:** an unknown `control_type` in a dict is supposed to raise
`ValueError` (clear config-error signal), but the first version resolved the role lookup *inside*
the per-node predicate passed to `_find_all` - which wraps predicates in a broad `except Exception:
pass` to tolerate individual nodes misbehaving. That swallowed the `ValueError` and turned it into
a confusing `LookupError: Control not found`. Fixed by resolving `control_type` -> roles once in
`get_control`, before the search loop, so validation errors propagate instead of being treated as
"this one node didn't match."

Verified against the phase-1 hand-written GTK3 test app (still running, same box): `get_window`
by regex, `get_control` by dict (`title`+`control_type`, `control_type` alone, `title_re`,
`auto_id` falling back to name, `found_index`) and by string (exact, name+suffix, substring) all
return the expected node; an unknown `control_type` raises `ValueError`; a genuinely missing
control raises `LookupError` listing the real control names present. Confirmed the phase-4 stub
functions (e.g. `click_control`) now resolve the real control via `get_control` and only then hit
their `NotImplementedError` - i.e. phase 3 is already load-bearing for phase 4 without any changes
to those stub bodies.

## 4. Actions

**Real bug caught and fixed while testing (not AT-SPI specific):** `utils.copy()` (shared by
both backends' `get_control_text`) called two clipboard backends unconditionally - if either
raised, the whole call crashed, losing the control value that had already been successfully
read. It did raise here: pyperclip's auto-detected "gtk" backend does a legacy `import gtk`,
which PyGObject's compatibility shim turns into an `AttributeError` (not `ImportError`, so
pyperclip's own guard doesn't catch it) once anything has already done `from gi.repository
import X` in-process - which `atspi_funcs.py` always does. Fixed by making `copy()` try each
backend independently and swallow a failing one, so a dead clipboard backend can no longer
crash an unrelated control-read/write action, on either platform.

**Confirmed empirically, not assumed (2026-10-13, this box, a fresh GTK3 test app instance):**
- `click_control(invoke=True)`, `check_control`/`uncheck_control`, `set_control_text`/
  `get_control_text`, `select_item` (by text and by index), and `select_menu` all work exactly
  as implemented, verified by reading back real widget state after each call (checkbox
  `CHECKED` state, combo box display name, status label text) - not just "no exception raised."
- **The Wayland mouse/keyboard limitation is real and was isolated precisely**: the same test
  app launched natively (`GDK_BACKEND` unset, true Wayland) silently fails to receive
  `type_in_control`'s literal keystrokes - pyautogui's XTest-based injection can only reach
  Xwayland clients, never a native-Wayland surface, so the keys go nowhere. Relaunching the
  *identical* app with `GDK_BACKEND=x11` (forcing it through Xwayland) made `type_in_control`
  and a direct `_click_at_extents()` call (bypassing the session-wide Wayland guard on purpose,
  to test the mechanism itself) both work correctly - confirmed via the entry's text and the
  check box's `CHECKED` state actually changing. This is the same root cause as the documented
  "mouse clicks ... do not work" limit, now shown to apply to keyboard injection too, and
  confirmed to be about the client's backend (Xwayland vs native-Wayland), not about which
  compositor/session is running.
- `double_click_control`/`right_click_control` go through the same fallback-and-warn path on a
  Wayland session (verified: both raised the expected `UserWarning` and completed without error).
- `start_app` found a freshly launched `zenity` dialog by matching its PID against
  `Atspi.get_desktop(0)`'s applications.
- Full test suite still shows only the pre-existing, unrelated `test_pywinauto_funcs.py` failure
  (no `pywinauto` on Linux - the section 6 skip-on-Linux gap).

## 5. Environment handling

Verified (2026-10-13, this box): reproduced the bus-abort scenario in an isolated subprocess
to confirm the fatal-abort behavior is real (not theoretical) before designing around it;
confirmed the fix raises a clean, catchable `ConnectionError` instead, with the process
staying alive; confirmed normal operation (healthy bus) is unaffected; confirmed the
toolkit-accessibility warning fires with the exact expected text when the gsetting is
temporarily flipped to `false` (and restored it afterward); confirmed the Qt/Chrome/Electron
hint appears for a genuinely childless GTK window (`get_control`, `select_menu`,
`list_controls` all show it) and does *not* appear for the normal GTK test app (which has
children). `_default_display_env` confirmed to set the exact right value when
`DBUS_SESSION_BUS_ADDRESS` is unset. Full test suite still shows only the pre-existing,
unrelated `test_pywinauto_funcs.py` failure.

## 6. Tests

Verified (2026-10-13, this box): all 31 new unit tests pass; full suite went from
**1 failed, 16 passed, 1 skipped** (start of this phase) to **38 passed, 13 skipped, 0
failed**. Confirmed the integration tests correctly skip by default and also correctly
skip (not error) with `AUTOMONKEY_ATSPI_INTEGRATION=1` set but the target apps absent.
`.github/workflows/python-package.yml` parses as valid YAML with the expected step order
(the workflow was removed on 17.11.2026: CI is local only, see CONTRIBUTING.rst).

## 7. Packaging and docs

Verified (2026-10-13, this box): `setup.py` still compiles; the new MCP `list_controls`
tool imports, registers, and returns a real control tree when called against a live
window; full test suite unaffected (38 passed, 13 skipped, 0 failed, same as end of
section 6).

## Final review: running the integration tests for real

`gnome-calculator` and `gnome-text-editor` got installed on this box after section 6, so
`tests/test_atspi_integration.py` could finally run for real instead of only by analogy
to `mousepad`. Both tests initially failed - not because the AT-SPI logic was wrong, but
because they exercised three more real, previously-undiscovered issues:

- **`start_app` could make a caller's own script appear to hang.** `subprocess.Popen(args)`
  didn't redirect the spawned app's stdin/stdout/stderr or detach its session, so the
  spawned (possibly long-running, GUI) process kept the caller's own stdout pipe open.
  Reproduced directly: a script that launched `gnome-calculator` and then just printed
  text would "hang" from the outside (nothing ever reads EOF) even though every line it
  printed had already run. **Fixed**: `stdin/stdout/stderr=subprocess.DEVNULL,
  start_new_session=True`.
- **Rapid-fire `do_action` calls can outrun the app.** `Atspi.Action.do_action()` returns
  once the D-Bus call completes, not once the target app has processed the resulting GTK
  signal. Clicking gnome-calculator's "5", "+", "3" with no delay between them dropped
  "3" entirely (display read back "5+", not "5+3") - confirmed by adding a ~0.3s sleep
  between clicks, which fixed it every time. This wasn't a bug in `click_control`/
  `_invoke`/`_do_action_named` themselves (each call did exactly what it should); it's an
  inherent async-timing property of AT-SPI actions against a live app, so the fix belongs
  in the caller (the integration test now sleeps between clicks), not the library -
  forcing an unconditional delay into every `click_control` call would be the wrong
  tradeoff for callers that don't need it.
- **`Component.grab_focus()` fails app-wide on `gnome-text-editor` (GTK4)** - confirmed
  on a plain button too, not just the text widget, so it's a toolkit/app-level AT-SPI
  gap, not something wrong with how we were calling it. Previously `_grab_focus` treated
  any `grab_focus()` failure as fatal. **Fixed**: fall back to a real mouse click on the
  control's extents (the same mechanism `click_control(invoke=False)` already uses) to
  establish focus the way a real user would - works wherever mouse clicks do (X11/
  Xwayland; same Wayland caveat as everywhere else). Confirmed the fallback is what
  actually made `type_in_control`/`set_control_text` work against this app.
- Also hit, while debugging, the **exact Wayland keyboard-injection limitation already
  documented in sections 4/6** a third time: `gnome-text-editor` launched natively
  (Wayland) never received `type_in_control`'s keystrokes at all; the identical app
  forced through Xwayland (`GDK_BACKEND=x11`) worked immediately, `_grab_focus` fallback
  included. Not a new finding, but a third independent confirmation of the same root
  cause (pyautogui/XTest can only reach Xwayland clients) - the integration test passes
  as written under `xvfb` (a real X11 server, not Wayland at all; the GitHub CI of that
  time ran it so, now `xvfb-run -a dbus-run-session -- pytest ...` by hand), so
  this distinction doesn't apply there; it only shows up when running these tests by hand
  on a native-Wayland desktop like this one.
- Minor test-hygiene fix alongside these: `_stop()`'s plain `kill` occasionally wasn't
  enough to make `gnome-calculator` actually exit before the next test started - added a
  SIGKILL fallback after a short wait.

Verified (2026-10-13, this box, real `gnome-calculator`/`gnome-text-editor`): both
integration tests pass (`GDK_BACKEND=x11`, matching what an `xvfb` run provides
automatically); full suite still 38 passed, 13 skipped, 0 failed; no leftover GUI
processes after a run.

## The AI layer's accessibility helpers on Linux (26.10.2026)

`automonkey/ai/controls.py` (the `controls` tool and the script verbs `click_control`,
`drag_control`, `expect_control`, `expect_order`, `focused`, `expect_focus`, `tab_order`,
`clipped` / `expect_no_clipped`) used to be UI Automation only. On Linux they now go through
`automonkey/ai/atspi_tree.py`:

- **Window -> tree.** `windows.list_windows()` now carries the X11 window's `pid`
  (`wmctrl -lGpx`). The AT-SPI top-level is the showing child of an application with that
  pid whose name equals the window title (else contains it, else the one whose extents are
  closest to the X11 geometry). Other showing top-levels of the same process with a popup
  role (`window`, `popup-menu`, `menu`, `tool-tip`, `dialog`, ...) are walked too, like
  owned popups on Windows: GTK menus and combo lists are separate top-levels; Qt puts open
  menus inside the window's tree.
- **Hidden subtrees are skipped.** An element without `SHOWING` is left out together with
  everything under it. Qt keeps closed menus (`popup-menu` with extents at 0,0), the list of
  a closed combo box (whose items even claim `SHOWING`) and so on in the tree; skipping them
  gives the Windows behaviour: a menu's items are listed while it is open.
- **Boxes.** `Component.get_extents(SCREEN)` is in input pixels on X11 and Xwayland and is
  mapped to screenshot pixels with `screen.view().to_image`, like the UIA rectangles.
  Native Wayland windows report window-relative extents; they cannot be driven anyway.
- **Types.** AT-SPI role nicks map to the UIA control type names (`push-button` ->
  `Button`, `label` -> `Text`, `text` -> `Edit` when `EDITABLE`, a named GTK `menu` ->
  `MenuItem`, ...), so `INTERACTIVE`, `TEXTUAL` and scripts are the same on both systems.
  Qt's accessible id is the objectName path (`QApplication.TargetWindow.splitter.QWidget.nameEdit`),
  as in UIA; `find` and now also `expect_focus` accept its last part.
- **Focus.** AT-SPI has no "focused element" call. `focused()` takes the active X11
  window's pid (`xdotool getactivewindow getwindowpid`), walks that application's showing
  top-levels (the `ACTIVE` one first) and returns the `FOCUSED` element. Two Qt quirks: the
  widget behind an open menu stays `FOCUSED` (a focused menu item wins), and a list's
  current item stays `FOCUSED` after Tab left the list (an item only counts when its
  list/tree/table is focused too).
- **`launch`** sets `QT_LINUX_ACCESSIBILITY_ALWAYS_ON=1` and removes `NO_AT_BRIDGE`, and
  runs a Windows venv command line (`.venv\Scripts\pythonw.exe tests\apps\qt_target.py`)
  as `.venv/bin/python tests/apps/qt_target.py`, so the `.amk` scripts in `tests/ui/` run
  unchanged on both systems.
- **Gotcha: registry daemon not running.** On cosmin-314 (Ubuntu GNOME, X11 on `:1`)
  `at-spi-dbus-bus.service` had been started with `DISPLAY=:0` (the GDM login screen), so
  every activation of `at-spi2-registryd` died with "Could not open X display" and the
  desktop listed no applications ("Couldn't get application list"). Fix:
  `systemctl --user restart at-spi-dbus-bus.service` (the user manager's environment has the
  right `DISPLAY`), then restart the apps. `atspi_tree.root` names this fix when the
  desktop is empty.

Verified (26.10.2026, cosmin-314, Ubuntu 24.04 GNOME on X11, AT-SPI 2.52, PySide6 6.12):
`tests/ui/qt_target_smoke.amk` passes (24 steps: click_control, menus, dialogs,
drag_control, expect_order); the three `tests/ui/bugs/*.amk` fail on exactly their bug
(Export opens nothing; Tab goes from User to OK; the status label shows only
"ready - all systems o..."); `tab_order` forwards and with shift; `controls` on the window
in 0.35 s. Opt-in test: `AUTOMONKEY_ATSPI_INTEGRATION=1 pytest tests/test_atspi_integration.py -k qt_target`.

### GTK 3, GTK 4 and Electron (14.11.2026, rpi4-sd, Ubuntu aarch64, Xvfb + openbox, AT-SPI 2)

Targets: `tests/apps/gtk_target.py` (GTK 3.24; `--gtk4` for GTK 4.22) and `tests/apps/web_target.html`
in Electron 37 with `--no-sandbox --force-renderer-accessibility`. No unmapped role nicks occurred in
any of them. GTK 3 and 4 exposed their trees without `toolkit-accessibility`.

Fixed in `automonkey/ai/atspi_tree.py` / `controls.py`:
- **GTK 4 boxes:** `get_extents(SCREEN)` is 0,0 for every element on X11; `screen_extents()` uses the
  WINDOW extents plus the top-level's X11 client origin (Xlib `translate_coords`; `wmctrl`/`xdotool`
  are 1,22 off under openbox).
- **`root()`** waits up to 3 s for the tree (GTK 4 registers it after the window maps) and walks an
  unnamed showing top-level `frame` of the same process as a popup (Chromium's open menu).
- **`walk()`** skips a `label` child named like its parent (GTK 4 puts one in each button, check box
  and menu item; it made `clipped` OCR the wrong area).
- **`controls.find()`** prefers interactive types among equal matches (`click_control Colour` hits the
  `<select>`, not its `<label for>`). Also affects Windows.

Works unchanged: GTK 3 menus and combo popups (separate top-levels walked as popups), dialogs,
`focused`/`tab_order`, `clipped`; Electron menus, `<select>` lists, dialogs, focus, Tab order.

Not fixed (toolkit limits; see task "GTK 4 / GTK 3 AT-SPI gaps"):
- GTK 3 focused combo box: no element has FOCUSED, so `focused`/`tab_order` report the window.
- GTK 3 entry has no accessible name (needs a label with `mnemonic_widget`).
- GTK 4: FOCUSED stays on the startup entry in the main window; PopoverMenu items have no names and
  boxes ~10-15 px off, combo popover items are unnamed panels, the combo shows no value. Use `click_text`.
- Electron: the page tree fills lazily, `controls`/`clipped` right after `launch` may see it incomplete
  (`wait 2` first); menu-bar `Help` and a page link `Help` collide in `click_control`; menu item names
  carry the shortcut (`Zoom In Ctrl++`), only substring match finds them; needs `--no-sandbox`
  without a setuid chrome-sandbox.

