# SPDX-License-Identifier: GPL-2.0-or-later
import json
import os
import sys
import subprocess
import time
from pathlib import Path
import gi
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("XApp", "1.0")
from gi.repository import Gdk, GdkPixbuf, Gio, GLib, Gtk, XApp

root = Path.home()
if not (os.environ.get("GSETTINGS_BACKEND") == "keyfile" and
        os.environ.get("DBUS_SESSION_BUS_ADDRESS") and
        (root / "bin/pkill").is_symlink() and (root / "bin/pkill").resolve() == Path("/usr/bin/true")):
    sys.exit("Run tests/smart-tray.sh to create a private Cinnamon session.")
scale = int(os.environ["SCALE"])
config = root / ".config/cinnamon/spices/smart-tray@miknatr/smart-tray@miknatr.json"
old = config.parents[1] / "tray-overflow@electricar/tray-overflow@electricar.json"
original = old.read_bytes()
subprocess.run(["./install.sh"], check=True)
assert not config.exists()
subprocess.run(["./install.sh", "--migrate"], check=True)
assert config.read_bytes() == original and config.stat().st_mode & 0o777 == 0o600
Gio.Settings.new("org.cinnamon.desktop.interface").set_uint("scaling-factor", scale)
Gio.Settings.new("org.cinnamon.theme").set_string("name", "Mint-Y-Dark-Aqua")
settings = Gio.Settings.new("org.cinnamon")
settings.set_strv("enabled-applets", ["panel1:right:0:smart-tray@miknatr:1"])
Gio.Settings.sync()
bus = Gio.bus_get_sync(Gio.BusType.SESSION)
events = []
log = root / "cinnamon.log"


def evaluate(expr):
    js = """(() => {
        let a = imports.ui.appletManager.getRunningInstancesForUuid('smart-tray@miknatr')[0];
        let legacy = a && [...a._legacy.values()][0];
        return (""" + expr + ");})()"
    reply = bus.call_sync("org.Cinnamon", "/org/Cinnamon", "org.Cinnamon", "Eval",
                          GLib.Variant("(s)", [js]), None, Gio.DBusCallFlags.NONE, 2000, None)
    ok, value = reply.unpack()
    assert ok, (expr, value)
    return json.loads(value) if value else None


def wait(check, timeout=6):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        while Gtk.events_pending():
            Gtk.main_iteration_do(False)
        if check():
            return
        time.sleep(0.04)
    raise AssertionError(f"condition timed out at line {check.__code__.co_firstlineno}, events = {events}")


def screen_center(actor):
    # A newly mapped grid can have a degenerate transform for the first frame.
    point = evaluate("((w) => (w === global.stage || (w.mapped && w.has_allocation() && w.width > 0)) && "
                     f"w.get_transformed_position().map((n,i) => Math.round(n+w.get_size()[i]/2)))({actor})")
    return point if point and None not in point else None


def centre(actor):
    point = screen_center(actor)
    if not point:
        wait(lambda: screen_center(actor))
        point = screen_center(actor)
    return list(map(str, point))


def click(actor, button=1):
    subprocess.run(["xdotool", "mousemove", *centre(actor), "click", str(button)], check=True)


def drag(source, target):
    subprocess.run(["xdotool", "mousemove", *centre(source), "mousedown", "1",
                    "sleep", "0.12", "mousemove", *centre(target), "sleep", "0.12", "mouseup", "1"], check=True)
    wait(lambda: not evaluate("a.drag.active"))


def order(hidden=False):
    return evaluate(f"a.ordered({json.dumps(hidden)}).map(e => e.id)")


def panel_icon(index):
    return f"a.ordered(false)[{index}].icon.actor"


def check_file_icon(icon):
    # The tile can have the correct size even when the image is half-size.
    wait(lambda: evaluate(f"!!{icon}.icon_holder.child?.mapped && {icon}.icon_holder.child.height > 0"))
    width, height, size = evaluate(f"((i) => [i.icon_holder.child.width, i.icon_holder.child.height, "
                                   f"i.proxy.icon_size])({icon})")
    assert width == height == size * scale, (width, height, size, scale)


def check_legacy_scale():
    def painted():
        point = screen_center("legacy.icon.actor")
        if not point:
            return False
        x, y = point
        size = evaluate("a.overflowIconSize") * scale
        image = Gdk.pixbuf_get_from_window(Gdk.get_default_root_window(), x - size // 2, y - size // 2, size, size)
        data = image.get_pixels()
        stride = image.get_rowstride()
        pixels = sum(data[row * stride:row * stride + size * 3].count(b"\xff\x00\xff") for row in range(size))
        return pixels >= (size - 2) ** 2

    # A full-size actor can still show the raw 16px X11 window in one corner.
    wait(painted)


def menu_size(scroll="scroll"):
    return evaluate("((adj) => [a.menu.actor.height, adj.upper, adj.page_size])"
                    f"(a.popup.{scroll}.get_vscroll_bar().get_adjustment())")


def wait_for_save():
    # Cinnamon 6.8 batches changes and replaces the file asynchronously.
    # Compare the full profile, including the three per-app lists.
    wait(lambda: json.loads(config.read_bytes()) == evaluate("a.settings.settingsData"))


def set_colors(mode):
    # Configure writes the profile before delivering a settings notification.
    wait_for_save()
    profile = json.loads(config.read_bytes())
    profile["icon-color-mode"]["value"] = mode
    config.write_text(json.dumps(profile, indent=4))
    payload = json.dumps(json.dumps(mode))
    evaluate(f'a.settings.remoteUpdate("icon-color-mode", {payload})')
    assert evaluate("a.iconColorMode") == mode


def check_colors(actor, grayscale):
    # Exclude hover and padding. A blank or missing icon must fail too.
    def painted():
        point = screen_center(actor)
        if not point:
            return False
        x, y = point
        side = 16 * scale
        image = Gdk.pixbuf_get_from_window(Gdk.get_default_root_window(),
                                           x - side // 2, y - side // 2, side, side)
        data = image.get_pixels()
        rgb = zip(data[::3], data[1::3], data[2::3])
        bright = [max(p) - min(p) for p in rgb if max(p) > 85]
        return len(bright) > side and (max(bright) < 10 if grayscale else max(bright) > 50)

    wait(painted)


def reinstall():
    wait_for_save()
    before = config.read_bytes()
    # A new applet instance alone is insufficient. A cached drag module
    # would keep the previous implementation after an in-place upgrade.
    evaluate("a.testInstance = a.drag.constructor.testModule = true")
    subprocess.run(["./install.sh", "--migrate", "--reload"], check=True)
    wait(lambda: evaluate("!!a && !a.testInstance && !a._removed"))
    assert evaluate("!a.drag.constructor.testModule")
    wait(lambda: evaluate("a.ordered(true).length + a.ordered(false).length >= 2"))
    wait_for_save()
    assert config.read_bytes() == before and old.read_bytes() == original


def move_to(actor):
    subprocess.run(["xdotool", "mousemove", *centre(actor)], check=True)


def start_drag(actor):
    move_to(actor)
    subprocess.run(["xdotool", "mousedown", "1", "mousemove", *centre("global.stage")], check=True)
    wait(lambda: evaluate("!!a.drag.clone"))


def hold_legacy(button):
    before = len(legacy_buttons)
    move_to("legacy.icon.actor")
    subprocess.run(["xdotool", "mousedown", str(button)], check=True)
    wait(lambda: evaluate("a.drag.entry === legacy && a.drag.device.get_grabbed_actor() === legacy.icon.actor"))
    assert not evaluate("!!a.drag.clone || !!a._handoff")
    assert len(legacy_buttons) == before and not legacy_menu.get_mapped()
    return before


def release(button):
    subprocess.run(["xdotool", "mouseup", str(button)], check=True)
    wait(lambda: not evaluate("a.drag.active"))


def check_legacy_menu(in_popup):
    before = hold_legacy(3)
    x, y = map(int, centre("legacy.icon.actor"))
    release(3)
    wait(lambda: legacy_menu.get_mapped() and len(legacy_buttons) >= before + 2)
    assert legacy_buttons[before:] == [("press", 3), ("release", 3)], legacy_buttons
    # Check the root coordinates the app actually receives, including after a swap.
    rx, ry = press_positions[-1]
    assert abs(x - rx) <= 1 and abs(y - ry) <= 1, (x, y, rx, ry)
    if in_popup:
        wait(lambda: evaluate("a._handoff?.menuSeen"))
    subprocess.run(["xdotool", "key", "Escape"], check=True)
    wait(lambda: not legacy_menu.get_mapped() and evaluate("!a._handoff"))
    assert evaluate("!a.menu.isOpen || a.menuManager.grabbed")


def register_notifier(title):
    # A synthetic relay on the private bus. Its title contains a bogus PID.
    # Give this Python process a distinct short name for the launcher fallback.
    Path("/proc/self/comm").write_text("tray-helper")
    interfaces = Gio.DBusNodeInfo.new_for_xml("""
        <node>
          <interface name="org.kde.StatusNotifierWatcher">
            <property name="RegisteredStatusNotifierItems" type="as" access="read"/>
          </interface>
          <interface name="org.kde.StatusNotifierItem">
            <property name="Id" type="s" access="read"/>
            <property name="Title" type="s" access="read"/>
          </interface>
        </node>""").interfaces
    item = bus.get_unique_name() + "/StatusNotifierItem"
    bus.register_object("/StatusNotifierWatcher", interfaces[0], None,
                        lambda *_: GLib.Variant("as", [item]), None)
    bus.register_object("/StatusNotifierItem", interfaces[1], None,
                        lambda *_: GLib.Variant("s", title), None)
    Gio.bus_own_name_on_connection(bus, "org.kde.StatusNotifierWatcher",
                                   Gio.BusNameOwnerFlags.NONE, None, None)


def start_shell():
    backend = ["--wayland", "--nested", "--no-x11"] if wayland else ["--x11"]
    return subprocess.Popen(["cinnamon", *backend, "--sm-disable"], stdout=log.open("a"), stderr=subprocess.STDOUT)


def wait_for_desktop(offset=0):
    # Cinnamon claims its bus name before Eval is ready.
    wait(lambda: b"Loaded applet smart-tray@miknatr" in log.read_bytes()[offset:], timeout=10)
    wait(lambda: evaluate("!!a"))
    wait(lambda: evaluate("imports.ui.main.runState === imports.ui.main.RunState.RUNNING"), timeout=10)
    assert evaluate("global.ui_scale") == scale


def check_log():
    errors = ["JS ERROR", "St:ERROR", "Cjs-CRITICAL", "Clutter-CRITICAL", "Gjs-CRITICAL",
              "St-CRITICAL", "na_tray_manager_manage_screen: assertion", "Unknown tag 'IMAGE'"]
    text = log.read_text()
    for error in errors:
        assert error not in text, error


def check_wayland():
    # Xvfb hosts the nested compositor. XApp communicates over the private
    # session bus, so this test needs neither Xwayland nor simulated input.
    assert evaluate("imports.gi.Meta.is_wayland_compositor() && !a.dispatcher && a._legacy.size === 0")
    icons = []
    for name in ["test-icon", "new-item"]:
        icon = XApp.StatusIcon.new()
        icon.set_name(name)
        icon.set_icon_name("folder")
        icon.set_visible(True)
        icons.append(icon)
    wait(lambda: order(True) == ["test-icon"] and order() == ["new-item"])
    evaluate("a.menu.open(false)")
    wait(lambda: evaluate("a.popup.home.visible && a.menu.isOpen"))
    evaluate("a.popup._page(true)")
    wait(lambda: evaluate("a.popup.editor.visible"))
    evaluate("a.setAllHidden(false)")
    wait(lambda: len(order()) == 2)
    evaluate("a.closeOverflow()")
    evaluate("a._setHidden('new-item', true)")
    wait(lambda: order(True) == ["new-item"])
    icons[1].set_icon_name("user-home")
    wait(lambda: evaluate("a.ordered(true)[0]?.icon.proxy.icon_name === 'user-home'"))
    set_colors("panel")
    reinstall()
    wait(lambda: order() == ["test-icon"] and order(True) == ["new-item"])
    for group, enabled in [("false", True), ("true", False)]:
        view = f"a.ordered({group})[0].icon.icon_holder"
        assert evaluate(f"!!{view}.get_effect('smart-tray-grayscale')") == enabled
    assert evaluate("!a.dispatcher && a._legacy.size === 0")
    check_log()
    print("PASS: nested Wayland, XApp icons, visibility, management, artwork, color settings, reload, XEmbed disabled")


wayland = sys.argv[1:] == ["--wayland"]
fake_name = "org.kde.StatusNotifierItem-99999999-1"
register_notifier(fake_name)
shell = start_shell()
try:
    wait_for_desktop()
    if wayland:
        check_wayland()
        sys.exit(0)
    if sys.argv[1:] in (["--screenshot"], ["--demo"]):
        from screenshot import capture
        capture(evaluate, wait, scale, set_colors if sys.argv[1] == "--demo" else None)
        check_log()
        sys.exit(0)
    GLib.set_prgname("steam_app_1234")
    Gdk.set_program_class("steam_app_1234")
    # Like Proton, draw a fixed square from the top left of the XEmbed window.
    square = GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, False, 8, 16, 16)
    square.fill(0xff00ffff)
    legacy = Gtk.StatusIcon.new_from_pixbuf(square)
    plug = next(w for w in Gtk.Window.list_toplevels() if isinstance(w, Gtk.Plug))
    plug.get_child().set_halign(Gtk.Align.START)
    plug.get_child().set_valign(Gtk.Align.START)
    legacy_buttons = []
    press_positions = []
    legacy.connect("button-press-event", lambda _, e: press_positions.append((e.x_root, e.y_root)))
    legacy.connect("button-press-event", lambda _, e: legacy_buttons.append(("press", e.button)))
    legacy.connect("button-release-event", lambda _, e: legacy_buttons.append(("release", e.button)))
    legacy_menu = Gtk.Menu()
    legacy_menu.append(Gtk.MenuItem(label="Open test game"))
    # GTK routes the second half of a right click to the newly opened menu.
    legacy_menu.connect("button-release-event", lambda _, e: legacy_buttons.append(("release", e.button)))
    legacy_menu.show_all()
    legacy.connect("popup-menu", lambda *_: legacy_menu.popup_at_pointer(Gtk.get_current_event()))
    legacy.connect("activate", lambda *_: events.append("click"))
    legacy.connect("scroll-event", lambda *_: events.append("scroll"))
    native = XApp.StatusIcon.new()
    native.set_name("test-icon")
    file_icon = str(Path("smart-tray@miknatr/files/smart-tray@miknatr/icon.png").resolve())
    native.set_icon_name(file_icon)
    native.set_tooltip_text("CopyQ <IMAGE>")
    native.set_visible(True)
    native.connect("button-release-event", lambda *_: events.append("xapp"))
    scrolls = []
    native.connect("scroll-event", lambda *_: scrolls.append(1))
    wait(lambda: evaluate("legacy?.name === 'Battle.net' && a.ordered(true).length === 1"))
    assert evaluate("legacy.icon.inOverflow") is False
    wait(lambda: evaluate("legacy.icon.actor.mapped && legacy.icon.actor.width > 0"))
    check_legacy_menu(in_popup=False)
    before_middle = hold_legacy(2)
    release(2)
    wait(lambda: len(legacy_buttons) >= before_middle + 2)
    assert legacy_buttons[before_middle:] == [("press", 2), ("release", 2)], legacy_buttons
    click("legacy.icon.actor")
    wait(lambda: "click" in events)
    time.sleep(.45)
    click("a._chevron")
    time.sleep(.25)
    hidden = "a.ordered(true)[0].icon"
    assert evaluate(f"{hidden}.actor.height") >= 22 * scale
    check_file_icon(hidden)
    xapp_view = hidden + ".icon_holder"
    assert evaluate("a.iconColorMode") == "color"
    check_colors(xapp_view, False)
    check_colors("legacy.icon.slot", False)
    set_colors("panel")
    check_colors("legacy.icon.slot", True)
    check_colors(xapp_view, False)
    set_colors("all")
    check_colors(xapp_view, True)
    native.set_icon_name("folder")
    wait(lambda: evaluate(f"{hidden}.proxy.icon_name === 'folder'"))
    check_colors(xapp_view, True)
    native.set_icon_name(file_icon)
    check_file_icon(hidden)
    check_colors(xapp_view, True)
    set_colors("color")
    check_colors(xapp_view, False)
    check_colors("legacy.icon.slot", False)
    move_to(hidden + ".actor")
    wait(lambda: evaluate(f"{hidden}._tooltip.visible"))
    click(hidden + ".actor", 4)
    wait(lambda: len(scrolls) == 1)
    native.set_icon_name("folder-open")
    native.set_name("test-icon (busy)")
    wait(lambda: evaluate("a.ordered(true)[0]?.role === 'test-icon (busy)'"))
    time.sleep(.4)
    assert order(True) == ["test-icon"]
    native.set_name("test-icon")
    click(hidden + ".actor")
    wait(lambda: "xapp" in events and not evaluate("a.menu.isOpen"))
    # Exercise a real GTK menu and the popup pointer handoff.
    menu = Gtk.Menu()
    menu.append(Gtk.MenuItem(label="Open test folder"))
    menu.show_all()
    native.set_secondary_menu(menu)
    evaluate("a.menu.open(false)")
    time.sleep(.25)
    click(hidden + ".actor", 3)
    wait(lambda: menu.get_mapped() and evaluate("a._handoff?.menuSeen"))
    menu.popdown()
    wait(lambda: evaluate("!a._handoff"))
    assert evaluate("!a.menu.isOpen || a.menuManager.grabbed")
    native.set_secondary_menu(None)
    evaluate("a.closeOverflow()")
    # XApp can handle the secondary click internally.
    assert events[2:] in ([], ["xapp"])
    del events[2:]
    evaluate("a.menu.open(false)")
    evaluate("a.popup._page(true)")
    time.sleep(.25)
    height, content, viewport = menu_size()
    assert height < 300 * scale and content <= viewport
    click("a.popup.list.get_first_child().get_first_child()")
    wait(lambda: evaluate("legacy.icon.inOverflow && a.popup.editor.visible"))
    click("a.popup.list.get_last_child().get_last_child()")
    wait(lambda: not evaluate("a._isHidden('inactive')"))
    evaluate("a.popup._page(false)")
    time.sleep(.25)
    check_legacy_scale()
    set_colors("all")
    check_colors("legacy.icon.slot", True)
    evaluate("a._setHidden(legacy.id, false)")
    check_colors("legacy.icon.slot", True)
    evaluate("a._setHidden(legacy.id, true)")
    check_colors("legacy.icon.slot", True)
    set_colors("panel")
    check_legacy_scale()
    set_colors("color")
    expected = order(True)[::-1]
    legacy_id = evaluate("legacy.id")
    drag("legacy.icon.actor", "a.ordered(true).find(e => !e.legacy).icon.actor")
    assert order(True) == expected
    time.sleep(.2)
    assert evaluate(f"a.popup.layoutManager.get_child_at({expected.index(legacy_id)},0) === legacy.icon.actor")
    assert events == ["click", "xapp"]
    click("legacy.icon.actor", 4)
    wait(lambda: "scroll" in events)
    # Leaving the icon with a secondary button held never starts a drag.
    # Escape cancels the pending click before the physical button is released.
    before = hold_legacy(3)
    move_to("global.stage")
    assert not evaluate("!!a.drag.clone")
    subprocess.run(["xdotool", "key", "Escape"], check=True)
    wait(lambda: evaluate("!a.menu.actor.mapped && !a.drag.active"))
    release(3)
    assert len(legacy_buttons) == before and not legacy_menu.get_mapped()
    evaluate("a.menu.open(false)")
    wait(lambda: evaluate("legacy.icon.actor.mapped"))
    check_legacy_scale()
    check_legacy_menu(in_popup=True)
    evaluate("a.closeOverflow()")
    set_colors("all")
    for _ in range(10):
        evaluate("a.dispatcher.redisplay()")
        assert evaluate("a._legacy.size === 1 && legacy.icon.inOverflow")
    evaluate("a.menu.open(false)")
    check_colors("legacy.icon.slot", True)
    set_colors("color")
    check_legacy_scale()
    evaluate("a.closeOverflow()")
    wait_for_save()
    evaluate("global.settings.set_strv('enabled-applets', ['panel1:right:0:systray@cinnamon.org:2'])")
    wait(lambda: evaluate("!a"))
    time.sleep(1.3)
    evaluate("global.settings.set_strv('enabled-applets', ['panel1:right:0:smart-tray@miknatr:3'])")
    wait(lambda: evaluate("legacy?.icon.inOverflow") and len(order(True)) == 2)
    assert order(True) == expected
    # Leave stock tray actors alone when both providers are enabled.
    evaluate("global.settings.set_strv('enabled-applets', ['panel1:right:0:smart-tray@miknatr:3', "
             "'panel1:right:1:systray@cinnamon.org:4', 'panel1:right:2:xapp-status@cinnamon.org:5'])")
    wait(lambda: evaluate("!a.dispatcher && !a._legacy.size && !a.ordered(true).length"))
    time.sleep(1.5)
    evaluate("global.settings.set_strv('enabled-applets', ['panel1:right:0:smart-tray@miknatr:3'])")
    wait(lambda: order(True) == expected and evaluate("legacy?.name === 'Battle.net'"))
    reinstall()
    wait(lambda: order(True) == expected)
    evaluate("a.menu.open(false)")
    check_legacy_scale()
    evaluate("a.closeOverflow()")

    # Restart Cinnamon with both clients still running. They must re-register
    # with the new shell and keep the order saved by the old instance.
    wait_for_save()
    shell.terminate()
    shell.wait(timeout=5)
    log_start = log.stat().st_size
    shell = start_shell()
    wait_for_desktop(log_start)
    wait(lambda: order(True) == expected and evaluate("legacy?.name === 'Battle.net'"))

    evaluate("a.menu.open(false)")
    check_legacy_scale()
    evaluate("a.closeOverflow()")

    # Keep both providers populated through a switch to Cinnamon's light theme.
    Gio.Settings.new("org.cinnamon.theme").set_string("name", "Mint-Y-Aqua")
    Gio.Settings.sync()
    wait(lambda: evaluate("imports.ui.main.themeManager.themeDirectory?.endsWith('/Mint-Y-Aqua/cinnamon')"))
    wait(lambda: order(True) == expected)

    # The new app sorts last alphabetically but must appear first on the panel.
    evaluate("a.setAllHidden(false)")
    newcomer = XApp.StatusIcon.new()
    newcomer.set_name("zzz-new")
    newcomer.set_icon_name(file_icon)
    newcomer.set_visible(True)
    newcomer.connect("button-press-event", lambda *_: events.append("new-press"))
    newcomer.connect("button-release-event", lambda *_: events.append("new-release"))
    wait(lambda: len(order()) == 3)
    assert order() == ["zzz-new", *expected]
    check_file_icon("a.ordered(false)[0].icon")
    time.sleep(.25)
    drag(panel_icon(0), panel_icon(2))
    assert order() == [expected[1], expected[0], "zzz-new"]
    assert evaluate("a.ordered(false).every((e,i) => a.manager_container.get_child_at_index(i+1) === e.icon.actor)")
    assert events == ["click", "xapp", "scroll"]
    time.sleep(.2)
    click(panel_icon(2))
    wait(lambda: events[-2:] == ["new-press", "new-release"])

    click("a.ordered(false).find(e => e.id === 'test-icon').icon.actor", 5)
    wait(lambda: len(scrolls) == 2)

    # Close the middle app, swap its neighbours and make sure its slot survives.
    if order()[1] != legacy_id:
        drag("legacy.icon.actor", panel_icon(1))
    assert order() == ["test-icon", legacy_id, "zzz-new"]
    # A disappearing XEmbed icon must drop its hold without forwarding a click.
    before = hold_legacy(3)
    legacy.set_visible(False)
    wait(lambda: evaluate("a._legacy.size === 0 && !a.drag.active"))
    release(3)
    assert len(legacy_buttons) == before and not legacy_menu.get_mapped()
    time.sleep(.2)
    drag(panel_icon(0), panel_icon(1))
    assert order() == ["zzz-new", "test-icon"]
    legacy.set_visible(True)
    wait(lambda: len(order()) == 3)
    assert order() == ["zzz-new", legacy_id, "test-icon"]

    # Drag across the panel/popup boundary in both directions.
    time.sleep(.2)
    set_colors("panel")
    check_colors("a.ordered(false)[0].icon.icon_holder", True)
    drag(panel_icon(0), "a._chevron")
    assert order(True) == ["zzz-new"]
    time.sleep(.2)
    click("a._chevron")
    time.sleep(.25)
    check_colors("a.ordered(true)[0].icon.icon_holder", False)
    drag("a.ordered(true)[0].icon.actor", "legacy.icon.actor")
    assert order() == ["zzz-new", legacy_id, "test-icon"]
    evaluate("a.closeOverflow()")
    check_colors("a.ordered(false)[0].icon.icon_holder", True)
    set_colors("color")
    time.sleep(.2)
    drag(panel_icon(0), "global.stage")
    assert order() == ["zzz-new", legacy_id, "test-icon"]
    assert events.count("new-press") == events.count("new-release") == 1
    # A slight movement during a click must still activate the app exactly once.
    subprocess.run(["xdotool", "mousemove", *centre(panel_icon(0)), "mousedown", "1",
                    "mousemove_relative", "2", "0", "mouseup", "1"], check=True)
    wait(lambda: events.count("new-release") == 2)
    assert events.count("new-press") == 2
    subprocess.run(["xdotool", "mousemove", *centre("legacy.icon.actor"),
                    "click", "--repeat", "2", "--delay", "100", "1"], check=True)
    wait(lambda: events.count("click") == 3)
    start_drag("legacy.icon.actor")
    legacy.set_visible(False)
    wait(lambda: evaluate("!a._legacy.size && !a.drag.active && !a.drag.clone"))
    subprocess.run(["xdotool", "mouseup", "1"], check=True)
    assert events.count("click") == 3

    # Hover opening/closing and a reload while the pointer is grabbed.
    evaluate('a.settings.setValue("open-on-hover", true)')
    move_to("a._chevron")
    wait(lambda: evaluate("a.menu.isOpen"))
    move_to("global.stage")
    wait(lambda: not evaluate("a.menu.isOpen"))
    evaluate('a.settings.setValue("open-on-hover", false)')
    start_drag(panel_icon(0))
    reinstall()
    subprocess.run(["xdotool", "mouseup", "1"], check=True)
    assert order() == ["zzz-new", "test-icon"]
    time.sleep(.3)
    click(panel_icon(0))
    wait(lambda: events.count("new-release") == 3)

    # Open from the context menu path with enough rows to exceed 75% of 800px.
    evaluate('a.settings.setValue("shown-list", Array.from({length: 40}, (_, i) => "app-" + i))')
    evaluate("a.popup._page(true)")
    evaluate("a.menu.open(false)")
    time.sleep(.25)
    height, content, viewport = menu_size()
    assert 590 * scale <= height <= 600 * scale and content > viewport, (height, content, viewport,
        evaluate("[a.menu.isOpen, a.popup.editor.visible, a.popup.scroll.style]"))
    evaluate("a.closeOverflow()")
    reinstall()
    # Temporary names, including a status notifier name containing a PID,
    # cannot create permanent preferences or leak into diagnostic messages.
    evaluate('a.settings.setValue("debug-log", true)')
    pending = XApp.StatusIcon.new()
    pending.set_name(":999.987")
    pending.set_icon_name("folder")
    pending.set_visible(True)
    wait(lambda: any(name.startswith(":pending-") for name in order(True)))
    temporary_id = next(name for name in order(True) if name.startswith(":pending-"))
    evaluate("a.setAllHidden(true)")
    evaluate(f"a._setHidden({json.dumps(temporary_id)}, false)")
    wait(lambda: temporary_id in order())
    pending.set_name(fake_name)
    wait(lambda: "app:tray-helper" in order())
    pending.set_name("other title")
    wait(lambda: evaluate("Object.values(a.entries).some(e => e.role === 'other title')"))
    assert "app:tray-helper" in order()
    wait_for_save()
    saved = json.loads(config.read_text())
    for key in ["hidden-list", "shown-list", "icon-order"]:
        assert not set(saved[key]["value"]) & {"untitled", temporary_id, ":999.987", fake_name.lower(), "other title"}
    assert not any("Smart Tray:" in line and any(word in line for word in
                   [fake_name, "tray-helper", ":999.987", "other title"]) for line in log.read_text().splitlines())

    # Cap the hidden grid too, even with one column at maximum icon size.
    evaluate('a.settings.setValue("columns", 1)')
    evaluate('a.settings.setValue("overflow-icon-size", 48)')
    evaluate('a.settings.setValue("hide-new-icons", true)')
    extra = []
    for i in range(10):
        icon = XApp.StatusIcon.new()
        icon.set_name(f"sample-{i}")
        icon.set_icon_name("folder")
        icon.set_visible(True)
        extra.append(icon)
    wait(lambda: len(order(True)) >= 12)
    evaluate("a.menu.open(false)")
    time.sleep(.35)
    height, content, viewport = menu_size("gridScroll")
    assert 550 * scale < height <= 600 * scale and content > viewport, (height, content, viewport)
    evaluate("a.closeOverflow()")
    evaluate("a.setAllHidden(false)")
    wait(lambda: len(order()) == 13)
    # Move the actual panel and check how Cinnamon reorients the applet.
    evaluate("global.settings.set_strv('panels-enabled', ['1:0:left'])")
    wait(lambda: evaluate("!!a?.manager_container.vertical && a.ordered(false).length === 13"))
    evaluate("global.settings.set_strv('panels-enabled', ['1:0:bottom'])")
    wait(lambda: evaluate("!!a && !a.manager_container.vertical && a.ordered(false).length === 13"))
    check_log()
    print("PASS: XApp, XEmbed, icon colors, clicks, scrolling, panel and popup drag, new and returning apps, "
          "visibility, forget, redisplay, tray switch, reload, identity, hover, GTK menus, cancelled holds, "
          "Cinnamon restart, dark and light themes, scale, orientation")
except Exception:
    print(log.read_text()[-5000:])
    raise
finally:
    shell.terminate()
    shell.wait(timeout=5)
