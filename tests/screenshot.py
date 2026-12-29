# SPDX-License-Identifier: GPL-2.0-or-later
"""Capture Smart Tray in the private Cinnamon session with native app icons."""
import json
import time
from pathlib import Path

from gi.repository import Gdk, GdkPixbuf, Gtk, XApp

# XApp clients can publish a theme name or a file. Use a reviewed copy of
# file-backed tray artwork when available, without connecting to a live tray.
GRID = [
    ("Flameshot", "flameshot"),
    ("Steam", "steam"),
    ("1Password", "1password"),
    ("ZapZap", "com.rtosta.zapzap"),
    ("Insync", "insync"),
    ("TeamViewer", "teamviewer"),
    ("MEGAsync", "mega"),
    ("Bluetooth", "blueman-tray-symbolic"),
]
PANEL = [
    ("Telegram", "org.telegram.desktop"),
    ("Slack", "com.slack.Slack"),
    ("CopyQ", "copyq"),
    ("Whisperio", "whisperio"),
]


def icon_source(directory, theme, name, themed):
    if directory:
        for suffix in (".png", ".svg", "-symbolic.svg"):
            path = Path(directory) / (name.lower() + suffix)
            if path.is_file():
                return name, str(path.resolve())
    info = theme.lookup_icon(themed, 64, Gtk.IconLookupFlags.FORCE_SVG)
    # These two clients normally supply their own files. Keep the demo
    # runnable with Mint's system icons when those files aren't available.
    if not info and name in ("ZapZap", "Whisperio"):
        name = "MintReport" if name == "ZapZap" else "MintUpdate"
        info = theme.lookup_icon(name.lower(), 64, 0)
    if not info:
        raise FileNotFoundError(f"Missing {themed}. Supply {name.lower()}.png in the icon directory.")
    return name, info.get_filename()


def capture_panels(set_colors, scale):
    # Both rows come directly from Smart Tray. Keep the comparison at native size.
    root = Gdk.get_default_root_window()
    width, height = 322 * scale, 40 * scale
    preview = Gtk.OffscreenWindow()
    rows = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    preview.add(rows)
    css = Gtk.CssProvider()
    css.load_from_data(b"separator { background: #414147; }")
    divider = Gtk.Separator()
    divider.set_size_request(-1, scale)
    divider.get_style_context().add_provider(css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
    for mode in ("color", "panel"):
        set_colors(mode)
        time.sleep(.5)
        panel = Gdk.pixbuf_get_from_window(root, root.get_width() - width, root.get_height() - height,
                                           width, height)
        if mode == "panel":
            rows.add(divider)
        rows.add(Gtk.Image.new_from_pixbuf(panel))
    preview.show_all()
    while Gtk.events_pending():
        Gtk.main_iteration_do(False)
    preview.get_pixbuf().savev("artwork/grayscale.png", "png", [], [])
    preview.destroy()
    set_colors("color")


def capture(evaluate, wait, scale, set_colors, is_demo, directory=None):
    # Xvfb has no desktop manager. Use the stock Mint wallpaper.
    desktop = Gtk.Window()
    desktop.set_type_hint(Gdk.WindowTypeHint.DESKTOP)
    desktop.set_decorated(False)
    desktop.set_default_size(1280 * scale, 800 * scale)
    wallpaper = GdkPixbuf.Pixbuf.new_from_file_at_scale(
        "/usr/share/backgrounds/linuxmint/sele_ring_green.jpg", -1, 800 * scale, True)
    desktop.add(Gtk.Image.new_from_pixbuf(wallpaper))
    desktop.show_all()

    # Xvfb has no settings daemon to select Cinnamon's icon theme for GTK.
    theme = Gtk.IconTheme.new()
    theme.set_custom_theme("Mint-Y-Sand")
    sources = [icon_source(directory, theme, name, themed) for name, themed in GRID + PANEL]
    icons = {}
    for name, source in sources:
        icon = XApp.StatusIcon.new()
        icon.set_name(name)
        icon.set_icon_name(source)
        icon.set_visible(True)
        icons[name.lower()] = icon
    del icon

    names = list(icons)
    grid, panel = names[:len(GRID)], names[len(GRID):]
    wait(lambda: evaluate("a.ordered(false).length") == len(icons))
    for key, value in [("columns", 4), ("overflow-icon-size", 28), ("show-count", False),
                       ("icon-order", names), ("hidden-list", grid)]:
        evaluate(f'a.settings.setValue("{key}", {json.dumps(value)})')
    evaluate("a._placeAll()")
    wait(lambda: evaluate("a.ordered(true).length") == len(grid))
    time.sleep(1.5)
    evaluate("a.menu.open(false)")
    time.sleep(.6)
    if is_demo:
        from demo import Demo
        Demo(desktop, evaluate, set_colors, scale).record()
        return

    def save_corner(path, width, height):
        window = Gdk.get_default_root_window()
        width, height = width * scale, height * scale
        shot = Gdk.pixbuf_get_from_window(window, window.get_width() - width, window.get_height() - height,
                                         width, height)
        shot.savev(path, "png", [], [])

    save_corner("smart-tray@miknatr/screenshot.png", 322, 215)

    evaluate("a.closeOverflow()")
    # Leave the monochrome indicators out of the color comparison.
    evaluate(f'a.settings.setValue("hidden-list", {json.dumps([grid[3], grid[7], *panel[:2]])})')
    evaluate("a._placeAll()")
    wait(lambda: evaluate("a.ordered(false).length") == len(grid))
    capture_panels(set_colors, scale)

    # Keep a short list with visible examples of both switch states.
    hidden = ["1password", "flameshot"]
    active = hidden + panel
    icons = {name: icons[name] for name in active}
    wait(lambda: evaluate("Object.keys(a.entries).length") == len(active))
    for key, value in [("icon-order", active), ("hidden-list", hidden)]:
        evaluate(f'a.settings.setValue("{key}", {json.dumps(value)})')
    evaluate("a._placeAll()")
    evaluate("a.menu.open(false)")
    evaluate("a.popup._page(true)")
    wait(lambda: evaluate("a.popup.editor.visible && a.popup.list.get_n_children() === 6"))
    time.sleep(.6)
    save_corner("artwork/manage-icons.png", 322, 307)
