# SPDX-License-Identifier: GPL-2.0-or-later
"""Capture actual Cinnamon actors with original icons for fictitious apps."""
import json
import time
from pathlib import Path

import cairo
from gi.repository import Gdk, Gtk, XApp

# White strokes on colored tiles in a 24 x 24 view box.
ICONS = [
    ("Mail", "3188db", "M5 7H19V17H5Z M5 7L12 13L19 7"),
    ("Player", "ad56d1", "M9 16V7L17 5V14 M9 16a2 2 0 1 1-4 0a2 2 0 1 1 4 0 M17 14a2 2 0 1 1-4 0a2 2 0 1 1 4 0"),
    ("Backup", "109d91", "M5 11A7 7 0 0 1 17 7L19 9M19 5V9H15 M19 13A7 7 0 0 1 7 17L5 15M5 19V15H9"),
    ("Timer", "ed8540", "M19 12A7 7 0 1 1 5 12A7 7 0 1 1 19 12 M12 8V12L15 14"),
    ("Notebook", "dfa428", "M6 5H18V19H6Z M9 9H15 M9 13H13"),
    ("Photos", "de566f", "M5 8H9L10 6H14L15 8H19V18H5Z M15 13a3 3 0 1 1-6 0a3 3 0 1 1 6 0"),
    ("Chat", "4ba968", "M5 6H19V16H11L7 19V16H5Z M9 10H15"),
    ("Downloads", "6173db", "M12 5V15 M7 10L12 15L17 10 M5 17V19H19V17"),
    ("Audio", "3279cd", "M5 10V14 M9 6V18 M13 9V15 M17 7V17"),
    ("Calendar", "dc5961", "M5 7H19V18H5Z M5 11H19 M9 5V8 M15 5V8 M9 14H11"),
    ("Vault", "169980", "M6 11H18V19H6Z M8 11V9A4 4 0 0 1 16 9V11 M12 14V16"),
    ("Console", "8460b4", "M5 7L10 12L5 17 M12 17H18"),
]


def capture_panels(set_colors, scale):
    # Show the same live tray twice. Smart Tray renders both color modes.
    root = Gdk.get_default_root_window()
    width, height = 320 * scale, 40 * scale
    preview = Gtk.OffscreenWindow()
    rows = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=scale)
    preview.add(rows)
    css = Gtk.CssProvider()
    css.load_from_data(f"""
        window {{ background-color: #3b4951; }}
        label {{
            background: linear-gradient(to right, #0b243c, #145262);
            color: white;
            font: bold {12 * scale}px Ubuntu;
            padding-left: {14 * scale}px;
        }}
    """.encode())
    preview.get_style_context().add_provider(css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
    for mode, title in [("color", "Original colors"), ("panel", "Grayscale on the panel")]:
        set_colors(mode)
        time.sleep(.5)
        panel = Gdk.pixbuf_get_from_window(root, root.get_width() - width, root.get_height() - height,
                                           width, height)
        row = Gtk.Box()
        label = Gtk.Label(label=title, xalign=0)
        label.get_style_context().add_provider(css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        label.set_size_request(162 * scale, -1)
        row.add(label)
        row.add(Gtk.Image.new_from_pixbuf(panel))
        rows.add(row)
    preview.show_all()
    while Gtk.events_pending():
        Gtk.main_iteration_do(False)
    preview.get_pixbuf().savev("artwork/grayscale.png", "png", [], [])
    preview.destroy()
    set_colors("color")


def capture(evaluate, wait, scale, set_colors, is_demo):
    # Xvfb has no desktop manager. Draw a plain, private backdrop.
    desktop = Gtk.Window()
    desktop.set_type_hint(Gdk.WindowTypeHint.DESKTOP)
    desktop.set_decorated(False)
    desktop.set_default_size(1280 * scale, 800 * scale)
    if is_demo:
        from demo import Demo
        demo = Demo(desktop, evaluate, set_colors, scale)

    def paint(widget, context):
        if is_demo:
            demo.paint(context)
            return True
        gradient = cairo.LinearGradient(950 * scale, 785 * scale, 1280 * scale, 555 * scale)
        gradient.add_color_stop_rgb(0, .08, .24, .38)
        gradient.add_color_stop_rgb(1, .14, .61, .65)
        context.set_source(gradient)
        context.paint()
        return True

    desktop.connect("draw", paint)
    desktop.show()
    icons = []
    for name, color, path in ICONS:
        svg = Path.home() / f"{name}.svg"
        svg.write_text(f'<svg xmlns="http://www.w3.org/2000/svg" width="96" height="96" viewBox="0 0 24 24">'
                       f'<rect width="24" height="24" rx="6" fill="#{color}"/>'
                       f'<path d="{path}" stroke="white" fill="none" stroke-width="1.8" '
                       'stroke-linecap="round" stroke-linejoin="round"/></svg>')
        icon = XApp.StatusIcon.new()
        icon.set_name(name)
        icon.set_icon_name(str(svg))
        icon.set_visible(True)
        icons.append(icon)

    names = [name.lower() for name, _, _ in ICONS]
    wait(lambda: evaluate("a.ordered(false).length") == len(names))
    for key, value in [("columns", 4), ("overflow-icon-size", 30), ("show-count", True),
                       ("icon-order", names), ("hidden-list", names[:8])]:
        evaluate(f'a.settings.setValue("{key}", {json.dumps(value)})')
    evaluate("a._placeAll()")
    wait(lambda: evaluate("a.ordered(true).length") == 8)
    time.sleep(1.5)
    evaluate("a.menu.open(false)")
    time.sleep(.6)
    if is_demo:
        demo.record()
        return

    def save_corner(path, width, height):
        window = Gdk.get_default_root_window()
        width, height = width * scale, height * scale
        shot = Gdk.pixbuf_get_from_window(window, window.get_width() - width, window.get_height() - height,
                                         width, height)
        shot.savev(path, "png", [], [])

    save_corner("smart-tray@miknatr/screenshot.png", 316, 225)

    evaluate("a.closeOverflow()")
    evaluate(f'a.settings.setValue("hidden-list", {json.dumps(names[8:])})')
    evaluate("a._placeAll()")
    wait(lambda: evaluate("a.ordered(false).length") == 8)
    capture_panels(set_colors, scale)

    # Keep a short list with visible examples of both switch states.
    active = ["audio", "backup", "calendar", "chat", "console", "vault"]
    del icon
    icons[:] = [client for client, name in zip(icons, names) if name in active]
    wait(lambda: evaluate("Object.keys(a.entries).length") == len(active))
    for key, value in [("icon-order", active), ("hidden-list", ["backup", "chat"])]:
        evaluate(f'a.settings.setValue("{key}", {json.dumps(value)})')
    evaluate("a._placeAll()")
    evaluate("a.menu.open(false)")
    evaluate("a.popup._page(true)")
    wait(lambda: evaluate("a.popup.editor.visible && a.popup.list.get_n_children() === 6"))
    time.sleep(.6)
    save_corner("artwork/manage-icons.png", 316, 312)
