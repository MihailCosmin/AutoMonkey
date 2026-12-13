"""A native GTK 4 window with a red button and an entry that writes what it gets into the file argv[1]."""
import sys

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gdk, Gtk  # noqa: E402

LOG = open(sys.argv[1], "w", buffering=1, encoding="utf-8")


def build(app):
    window = Gtk.ApplicationWindow(application=app, title="AutoMonkey probe", default_width=500, default_height=200)
    css = Gtk.CssProvider()
    css.load_from_data("button.red {background: #f00; color: #f00; min-height: 60px; border: none; border-radius: 0; box-shadow: none;}")
    Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), css, 800)
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    button = Gtk.Button(label="Red")
    button.add_css_class("red")
    button.connect("clicked", lambda _button: print("clicked", file=LOG))
    entry = Gtk.Entry()
    entry.connect("changed", lambda e: print("entry", e.get_text(), file=LOG))
    box.append(button)
    box.append(entry)
    window.set_child(box)
    window.present()


application = Gtk.Application(application_id="com.automonkey.probe")
application.connect("activate", build)
application.run([])
