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
from gi.repository import Gdk, Gio, GLib, Gtk, XApp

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


def wait(check):
    deadline = time.monotonic() + 6
    while time.monotonic() < deadline:
        while Gtk.events_pending():
            Gtk.main_iteration_do(False)
        if check():
            return
        time.sleep(0.04)
    raise AssertionError(f"condition timed out at line {check.__code__.co_firstlineno}, events = {events}")


def centre(actor):
    pair = evaluate("((w) => w.get_transformed_position().map((n,i) => "
                    f"Math.round(n+w.get_size()[i]/2)))({actor})")
    return list(map(str, pair))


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


def menu_size(scroll="scroll"):
    return evaluate("((adj) => [a.menu.actor.height, adj.upper, adj.page_size])"
                    f"(a.popup.{scroll}.get_vscroll_bar().get_adjustment())")


def reinstall():
    before = config.read_bytes()
    evaluate("a.testInstance = true")
    subprocess.run(["./install.sh", "--migrate", "--reload"], check=True)
    wait(lambda: evaluate("!!a && !a.testInstance && !a._removed"))
    wait(lambda: evaluate("a.ordered(true).length + a.ordered(false).length >= 2"))
    assert config.read_bytes() == before and old.read_bytes() == original


def move_to(actor):
    subprocess.run(["xdotool", "mousemove", *centre(actor)], check=True)


def start_drag(actor):
    move_to(actor)
    subprocess.run(["xdotool", "mousedown", "1", "mousemove", *centre("global.stage")], check=True)
    wait(lambda: evaluate("!!a.drag.clone"))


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


fake_name = "org.kde.StatusNotifierItem-99999999-1"
register_notifier(fake_name)
shell = subprocess.Popen(["cinnamon", "--x11", "--sm-disable"], stdout=log.open("w"), stderr=subprocess.STDOUT)
try:
    wait(lambda: bus.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus",
         "NameHasOwner", GLib.Variant("(s)", ["org.Cinnamon"]), None, Gio.DBusCallFlags.NONE, 1000, None).unpack()[0])
    wait(lambda: "Loaded applet smart-tray@miknatr" in log.read_text())
    wait(lambda: evaluate("!!a"))
    assert evaluate("global.ui_scale") == scale
    if sys.argv[1:] == ["--screenshot"]:
        from screenshot import capture
        capture(evaluate, wait, scale)
        sys.exit(0)
    GLib.set_prgname("steam_app_1234")
    Gdk.set_program_class("steam_app_1234")
    legacy = Gtk.StatusIcon.new_from_icon_name("applications-games")
    legacy.connect("activate", lambda *_: events.append("click"))
    legacy.connect("popup-menu", lambda *_: events.append("menu"))
    legacy.connect("scroll-event", lambda *_: events.append("scroll"))
    native = XApp.StatusIcon.new()
    native.set_name("test-icon")
    native.set_icon_name("folder")
    native.set_tooltip_text("CopyQ <IMAGE>")
    native.set_visible(True)
    native.connect("button-release-event", lambda *_: events.append("xapp"))
    scrolls = []
    native.connect("scroll-event", lambda *_: scrolls.append(1))
    wait(lambda: evaluate("legacy?.name === 'Battle.net' && a.ordered(true).length === 1"))
    assert evaluate("legacy.icon.inOverflow") is False
    time.sleep(1.3)  # Let Cinnamon finish animating the panel into place.
    click("legacy.icon.actor")
    wait(lambda: "click" in events)
    time.sleep(.45)
    click("a._chevron")
    time.sleep(.25)
    hidden = "a.ordered(true)[0].icon"
    assert evaluate(f"{hidden}.actor.height") >= 22 * scale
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
    expected = order(True)[::-1]
    legacy_id = evaluate("legacy.id")
    drag("legacy.icon.actor", "a.ordered(true).find(e => !e.legacy).icon.actor")
    assert order(True) == expected
    time.sleep(.2)
    assert evaluate(f"a.popup.layoutManager.get_child_at({expected.index(legacy_id)},0) === legacy.icon.actor")
    assert events == ["click", "xapp"]
    click("legacy.icon.actor", 4)
    wait(lambda: "scroll" in events)
    click("legacy.icon.actor", 3)
    wait(lambda: "menu" in events)
    evaluate("a.closeOverflow()")
    for _ in range(10):
        evaluate("a.dispatcher.redisplay()")
        assert evaluate("a._legacy.size === 1 && legacy.icon.inOverflow")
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

    # The new app sorts last alphabetically but must appear first on the panel.
    evaluate("a.setAllHidden(false)")
    newcomer = XApp.StatusIcon.new()
    newcomer.set_name("zzz-new")
    newcomer.set_icon_name("folder")
    newcomer.set_visible(True)
    newcomer.connect("button-press-event", lambda *_: events.append("new-press"))
    newcomer.connect("button-release-event", lambda *_: events.append("new-release"))
    wait(lambda: len(order()) == 3)
    assert order() == ["zzz-new", *expected]
    time.sleep(.25)
    drag(panel_icon(0), panel_icon(2))
    assert order() == [expected[1], expected[0], "zzz-new"]
    assert evaluate("a.ordered(false).every((e,i) => a.manager_container.get_child_at_index(i+1) === e.icon.actor)")
    assert events == ["click", "xapp", "scroll", "menu"]
    time.sleep(.2)
    click(panel_icon(2))
    wait(lambda: events[-2:] == ["new-press", "new-release"])

    click("a.ordered(false).find(e => e.id === 'test-icon').icon.actor", 5)
    wait(lambda: len(scrolls) == 2)

    # Close the middle app, swap its neighbours and make sure its slot survives.
    if order()[1] != legacy_id:
        drag("legacy.icon.actor", panel_icon(1))
    assert order() == ["test-icon", legacy_id, "zzz-new"]
    legacy.set_visible(False)
    wait(lambda: evaluate("a._legacy.size === 0"))
    time.sleep(.2)
    drag(panel_icon(0), panel_icon(1))
    assert order() == ["zzz-new", "test-icon"]
    legacy.set_visible(True)
    wait(lambda: len(order()) == 3)
    assert order() == ["zzz-new", legacy_id, "test-icon"]

    # Drag across the panel/popup boundary in both directions.
    time.sleep(.2)
    drag(panel_icon(0), "a._chevron")
    assert order(True) == ["zzz-new"]
    time.sleep(.2)
    click("a._chevron")
    time.sleep(.25)
    drag("a.ordered(true)[0].icon.actor", "legacy.icon.actor")
    assert order() == ["zzz-new", legacy_id, "test-icon"]
    evaluate("a.closeOverflow()")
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
    errors = ["JS ERROR", "St:ERROR", "Cjs-CRITICAL", "Clutter-CRITICAL", "Gjs-CRITICAL",
              "St-CRITICAL", "na_tray_manager_manage_screen: assertion", "Unknown tag 'IMAGE'"]
    for error in errors:
        assert error not in log.read_text(), error
    print("PASS: XApp, XEmbed, clicks, scrolling, panel and popup drag, new and returning apps, "
          "visibility, forget, redisplay, tray switch, reload, identity, hover, menus, scale, orientation")
except Exception:
    print(log.read_text()[-5000:])
    raise
finally:
    shell.terminate()
    shell.wait(timeout=5)
