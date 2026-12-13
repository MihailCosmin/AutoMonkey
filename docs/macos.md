# macOS

**Never run on a Mac yet.** The code follows Apple's and pyobjc's documentation and is tested against stand-ins only
(`tests/test_macos.py`). Expect things to fix, and please report them.

- **Permissions:** macOS asks for **Accessibility** (mouse, keys, controls) and **Screen & System Audio Recording** (pictures, window titles), in
  System Settings > Privacy & Security, for the program that runs Python. AutoMonkey checks them before the first action and raises
  `macos.PermissionMissing` with the place in the settings. `automonkey.macos.permissions()` tells what is allowed, `automonkey.macos.ask()` lets
  macOS ask.
- **Coordinates** are points; screenshots of a Retina display are scaled down to points.
- **Typing** sends characters, whatever the layout. Shortcuts are named as they are on the Mac: `command+c`, not `ctrl+c`.
- **Controls** use the Accessibility API through the same code as Linux (`automonkey/macos.py` gives it the interface of AT-SPI). Names, control
  types and `auto_id` (AXIdentifier) work as there; `select_menu` uses the program's menu bar; `start_app("TextEdit")` takes a name, an `.app` or a
  command.
- Not there: the window functions (`focus`, `close`, `minimize`, ...), the MCP server's window tools and video.
- Needs `pyobjc-framework-Quartz`, `pyobjc-framework-ApplicationServices` and `pyobjc-framework-Cocoa` (installed by pip).
