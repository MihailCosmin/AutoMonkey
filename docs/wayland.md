# Linux desktops on Wayland

Wayland lets no program read the screen or send input by itself. On **GNOME** and **KDE Plasma** AutoMonkey asks the desktop for it, through
the portal for remote control (`org.freedesktop.portal.RemoteDesktop`, with the pictures of its PipeWire streams). Every action works as on
X11: clicks, typing, images, OCR, `monitor`, offsets. On **wlroots** desktops (sway, labwc on the Raspberry Pi, Hyprland) there is no such
portal: there only programs that run on X11 (XWayland) get input, as before.

Tried on GNOME 46 (Ubuntu 24.04): one and two monitors, display scales 100, 150 and 200 %, GTK 3 and GTK 4 programs. KDE Plasma could not be tried to the end yet: in WSL (no DRM render node) KWin 5.27
gives the portal session (mouse and keyboard) but only empty pictures, and KWin 6.6 has no OpenGL and so no screen cast at all. `tools/kde_wayland_session.sh`
starts a headless KDE session on a real Linux machine for `tests/test_wayland.py`.

## Setup

```bash
sudo apt install python3-gi gir1.2-atspi-2.0 at-spi2-core gir1.2-gst-plugins-base-1.0 gstreamer1.0-pipewire wl-clipboard
```

Ubuntu and Fedora desktops have most of it. `python3-gi` belongs to the distribution's Python: create a venv with `--system-site-packages`.

## The question of the desktop

The first action that needs the mouse, the keyboard or a picture shows the desktop's dialog:

1. choose **all** monitors,
2. switch on **Allow Remote Interaction**,
3. leave **Remember this selection** on, then **Share**.

The answer is kept: the desktop gives a token, which is saved in `~/.local/state/automonkey/wayland-portal` (readable by you only), and the
dialog does not come again. `automonkey.wayland.forget()` makes it come again, for example after another monitor was connected. `import
automonkey` asks for nothing.

**To stop a run**, click the coloured sign in GNOME's top bar: the next action raises `wayland.WaylandDenied`. The fail-safe corner of the
screen does not work, because no program is told where the mouse is: `position()` is where AutoMonkey moved it last.

`AUTOMONKEY_WAYLAND=off` leaves the portal alone.

## What is different

- **The place of a window** is known only for X11 programs. `window_rect` and clicks relative to a window raise `wayland.PositionUnknown` for
  the others, `window_at` does not see them. Use images, texts or controls, or start the program on X11 (`GDK_BACKEND=x11`,
  `QT_QPA_PLATFORM=xcb`, `--ozone-platform=x11`).
- **Controls** of such native windows: `click_control` runs the control's own action instead of a mouse click, `right_click_control` focuses it
  and presses the menu key, `double_click_control` raises `NotImplementedError`. `type_in_control` goes to the field with the Tab key when the
  program refuses the focus (GTK 4 does), which needs the window in front.
- **Typing:** ASCII goes key by key (the active layout needs Latin letters); a text with other characters (`ă`, `ß`, `漢`) is pasted through the
  clipboard.
- **Coordinates** are pixels of the screenshot. With different display scales all monitors count in the pixels of the sharpest one.
- `start_recording` (video) needs X11.

## How it works

`automonkey/wayland.py`: one portal session per process. `install()` replaces the functions pyautogui, pyscreeze and screeninfo call underneath,
before anything imports them; where the desktop has no portal they call the originals. It also repairs `import pyautogui` on GNOME, which
fails there because python3-xlib cannot log in to XWayland. The pointer's place is sent in the portal's units, on GNOME (Mutter) in pixels of
the picture. Tests: `tests/test_wayland.py`; `AUTOMONKEY_WAYLAND_INTEGRATION=1` adds a real desktop.
