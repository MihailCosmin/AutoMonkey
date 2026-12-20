#!/bin/bash
# Starts a headless KDE Plasma (kwin_wayland --virtual) session with its portal, for tests/test_wayland.py (AUTOMONKEY_WAYLAND_INTEGRATION=1).
# Run as a normal user on Linux, not root; usage: tools/kde_wayland_session.sh [SCALE]; then: . /tmp/amenv; unset DISPLAY.
# KWin 6 needs a DRM render node (/dev/dri/renderD*) for OpenGL and so for screen casting; WSL has none, KWin 5.27 gives empty frames there.
export XDG_RUNTIME_DIR=/run/user/$(id -u)
mkdir -p $XDG_RUNTIME_DIR; chmod 700 $XDG_RUNTIME_DIR
export XDG_CURRENT_DESKTOP=KDE XDG_SESSION_TYPE=wayland KDE_FULL_SESSION=true
pkill -u $(id -u) kwin_wayland; pkill -u $(id -u) pipewire; pkill -u $(id -u) wireplumber; pkill -u $(id -u) -f xdg-desktop; pkill -u $(id -u) dbus-daemon; rm -f $XDG_RUNTIME_DIR/wayland-0*; sleep 1
eval $(dbus-launch --sh-syntax)
echo "export DBUS_SESSION_BUS_ADDRESS='$DBUS_SESSION_BUS_ADDRESS'; export XDG_RUNTIME_DIR=$XDG_RUNTIME_DIR XDG_CURRENT_DESKTOP=KDE WAYLAND_DISPLAY=wayland-0 XDG_SESSION_TYPE=wayland" > /tmp/amenv
setsid nohup pipewire >/tmp/pw.log 2>&1  &
setsid nohup wireplumber >/tmp/wp.log 2>&1  &
sleep 2
KWIN_COMPOSE=${KC:-O2} KWIN_WAYLAND_NO_PERMISSION_CHECKS=1 QT_LOGGING_RULES="kwin_*.debug=true;kwin_*.warning=true;qt.qpa.*=false" setsid nohup kwin_wayland --virtual --socket wayland-0 --width ${W:-1280} --height ${H:-800} --scale ${1:-1} --no-lockscreen --no-global-shortcuts >/tmp/kwin.log 2>&1  &
sleep 3
export WAYLAND_DISPLAY=wayland-0; dbus-update-activation-environment WAYLAND_DISPLAY XDG_CURRENT_DESKTOP XDG_SESSION_TYPE XDG_RUNTIME_DIR KDE_FULL_SESSION
setsid nohup /usr/libexec/xdg-desktop-portal -r >/tmp/xdp.log 2>&1  &
sleep 3
echo started
