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
capture_mode = len(sys.argv) > 1 and sys.argv[1] in ("--screenshot", "--demo")
applets = ["panel1:right:0:smart-tray@miknatr:1"]
if capture_mode:
    applets.append("panel1:right:1:spacer@cinnamon.org:2")
    Gio.Settings.new("org.cinnamon.desktop.interface").set_int("cursor-size", 18)
settings.set_strv("enabled-applets", applets)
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
    # The proxy size and texture can arrive in either order after a panel move.
    wait(lambda: evaluate(f"((i) => i.icon_holder.child?.mapped && i.icon_holder.child.height > 0 && "
                          f"i.icon_holder.child.height === i.proxy.icon_size * global.ui_scale)({icon})"))
    width, height, size = evaluate(f"((i) => [i.icon_holder.child.width, i.icon_holder.child.height, "
                                   f"i.proxy.icon_size])({icon})")
    assert width == height == size * scale, (width, height, size, scale)


def check_recorder_size():
    # Show just the actors so Cinnamon allocates both drawing areas without recording.
    stock = "imports.ui.appletManager.getRunningInstancesForUuid('xapp-status@cinnamon.org')[0]"
    indicators = f"[a._recorder, {stock}?._recording_indicator]"
    wait(lambda: evaluate(f"{indicators}.every(i => !!i)"))
    assert not evaluate("imports.ui.main.screenRecorder.recording")
    evaluate(f"{indicators}.forEach(i => i.actor.show())")
    try:
        wait(lambda: evaluate(f"{indicators}.every(i => i._indicator.mapped && i._indicator.has_allocation())"))
        actual, expected = evaluate(f"{indicators}.map(i => i._indicator.get_size())")
        assert actual == expected and actual[0] == actual[1] > 0, (actual, expected, scale)
    finally:
        evaluate(f"{indicators}.forEach(i => i.actor.hide())")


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


def set_remote(key, value):
    # Configure writes the profile before delivering a settings notification.
    wait_for_save()
    profile = json.loads(config.read_bytes())
    profile[key]["value"] = value
    config.write_text(json.dumps(profile, indent=4))
    payload = json.dumps(json.dumps(value))
    evaluate(f"a.settings.remoteUpdate({json.dumps(key)}, {payload})")


def set_colors(mode):
    set_remote("icon-color-mode", mode)
    assert evaluate("a.iconColorMode") == mode


def check_external_settings():
    def load_profile(data):
        # Reset and import write the whole profile and notify Cinnamon with an empty key.
        config.write_text(data)
        bus.call_sync("org.Cinnamon", "/org/Cinnamon", "org.Cinnamon", "updateSetting",
                      GLib.Variant("(ssss)", [config.stem, config.stem, "", '""']),
                      None, Gio.DBusCallFlags.NONE, 2000, None)
        assert evaluate("a.settings.settingsData") == json.loads(data)

    wait_for_save()
    saved = config.read_text()
    hidden = order(True)
    evaluate("a.menu.open(false)")
    evaluate("a.popup._page(true)")
    switches = "a.popup.list.get_children().map(row => row.get_first_child()?.accessible_name)"
    before = evaluate(switches)

    profile = json.loads(saved)
    for key in ["hidden-list", "shown-list", "icon-order"]:
        profile[key]["value"] = profile[key]["default"]
    load_profile(json.dumps(profile))
    assert set(order()) == set(hidden) and evaluate("a.popup.empty.visible")
    wait(lambda: all(name.endswith(", shown on panel") for name in evaluate(switches)))

    # Changing just the order must move the actors too.
    profile["icon-order"]["value"] = order()[::-1]
    load_profile(json.dumps(profile))
    assert evaluate("a.ordered(false).every((e,i) => a.manager_container.get_child_at_index(i+1) === e.icon.actor)")
    profile["shown-list"]["value"] = ["inactive"]
    load_profile(json.dumps(profile))
    wait(lambda: len(evaluate(switches)) > len(before))
    profile["hidden-list"]["value"] = [hidden[0]]
    load_profile(json.dumps(profile))
    assert order(True) == [hidden[0]]

    load_profile(saved)
    assert order(True) == hidden and evaluate("a._chevronCount.text === '2'")
    assert evaluate("a.ordered(true).every((e,i) => a.popup.layoutManager.get_child_at(i,0) === e.icon.actor)")
    wait(lambda: evaluate(switches) == before)
    evaluate("a.closeOverflow()")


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


def press_key(name, focus=None):
    subprocess.run(["xdotool", "key", name], check=True)
    if focus:
        wait(lambda: evaluate(f"global.stage.key_focus === {focus}"))


def check_keyboard():
    tile = "a.ordered(true)[0].icon.actor"
    pinned = "legacy.icon.actor"
    assert evaluate(f"{tile}.can_focus && {tile}.accessible_name === 'test-icon'")
    assert evaluate(f"{pinned}.can_focus && {pinned}.accessible_name === 'Battle.net'")
    click("a._chevron")
    wait(lambda: evaluate("a.menu.isOpen && !a.menu.animating"))
    press_key("Tab", tile)
    press_key("ctrl+Return", tile)
    press_key("F6", pinned)
    press_key("F6", tile)
    press_key("Return")
    wait(lambda: "xapp" in events and not evaluate("a.menu.isOpen"))
    assert events == ["xapp"]
    # A pointer click on a pinned icon still just dismisses the open popup.
    click("a._chevron")
    wait(lambda: evaluate("a.menu.isOpen && !a.menu.animating"))
    click(pinned)
    wait(lambda: not evaluate("a.menu.isOpen"))
    assert not legacy_buttons
    click("a._chevron")
    wait(lambda: evaluate("a.menu.isOpen && !a.menu.animating"))
    press_key("F6", pinned)
    press_key("Left", "a._chevron")
    press_key("Right", pinned)
    press_key("space")
    wait(lambda: len(legacy_buttons) >= 2 and not evaluate("a.menu.isOpen"))
    assert legacy_buttons == [("press", 1), ("release", 1)]
    assert events == ["xapp", "click"]
    events.clear()


def check_editor(native):
    # Enough rows to scroll. A focused forget button must be visible before
    # Enter can remove anything, even when tabbing backwards from the header.
    evaluate("a.popup._forgetInactive()")
    evaluate('a.settings.setValue("shown-list", Array.from({length: 40}, (_, i) => "app-" + i))')
    native.set_icon_name("folder")
    wait(lambda: evaluate("a.ordered(false).some(e => e.id === 'test-icon' && e.proxy.icon_name === 'folder')"))
    evaluate("a.popup._page(true)")
    evaluate("a.menu.open(false)")
    wait(lambda: 590 * scale <= menu_size()[0] <= 600 * scale)
    height, content, viewport = menu_size()
    assert content > viewport > 0, (height, content, viewport)
    last = "a.popup.list.get_last_child()"
    visible = """((f, s) => {
        if (!f || !s.contains(f) || !f.mapped) return false;
        let y = Math.round(f.get_transformed_position()[1] - s.get_transformed_position()[1]);
        return y >= 0 && y + f.height <= s.height;
    })(global.stage.key_focus, a.popup.scroll)"""
    press_key("Shift+Tab", last + ".get_last_child()")
    wait(lambda: evaluate(visible))
    press_key("Shift+Tab", last + ".get_first_child()")
    wait(lambda: evaluate(visible))
    press_key("Tab", last + ".get_last_child()")

    # Artwork changes must not rebuild the editor or move its focus.
    preview = "a.popup.list.get_first_child().get_first_child().child.get_first_child()"
    assert evaluate(preview + ".icon_name") == "folder"
    scroll = "a.popup.scroll.get_vscroll_bar().get_adjustment().value"
    offset = evaluate(scroll)
    native.set_icon_name("user-home")
    wait(lambda: evaluate(preview + ".icon_name") == "user-home")
    assert evaluate(scroll) == offset and evaluate(visible)
    assert evaluate(f"global.stage.key_focus === {last}.get_last_child()")

    press_key("Return")
    wait(lambda: evaluate("a._getList('shown-list').length === 39"))
    wait(lambda: evaluate(f"global.stage.key_focus === {last}.get_first_child()") and evaluate(visible))
    # A second Enter toggles the new row instead of forgetting the next app.
    press_key("Return")
    wait(lambda: evaluate("a._getList('shown-list').length === 38 && a._getList('hidden-list').length === 1"))
    assert evaluate("a.menu.isOpen && a.popup.editor.visible") and evaluate(visible)
    evaluate("a.closeOverflow()")


def check_bulk_cleanup():
    # Count settings updates, not elapsed time. On 6.6 each update writes the
    # entire profile. The second cleanup should have nothing left to save.
    before = order()
    writes = evaluate("""(() => {
        let s = a.settings, ids = Array.from({length: 100}, (_, i) => 'old-' + i);
        s.setValue('hidden-list', ids.slice(0, 50));
        s.setValue('shown-list', ['test-icon', ...ids.slice(50)]);
        s.setValue('icon-order', [...a.ordered(false).map(e => e.id), ...ids]);
        let calls = [], original = s.setValue;
        s.setValue = (key, value) => { calls.push(key); original.call(s, key, value); };
        try {
            a.popup._forgetInactive();
            a.popup._forgetInactive();
        } finally {
            s.setValue = original;
        }
        return calls;
    })()""")
    assert sorted(writes) == ["hidden-list", "icon-order", "shown-list"], writes
    assert evaluate("a._getList('hidden-list')") == []
    assert evaluate("a._getList('shown-list')") == ["test-icon"]
    assert evaluate("a._getList('icon-order')") == before


def check_renamed_role(client, name, app_id):
    saved = evaluate("['hidden-list', 'shown-list', 'icon-order'].map(k => a._getList(k))")
    evaluate("imports.ui.main.systrayManager.registerTrayIconReplacement('claimed', 'tray-review')")
    client.set_name("Claimed")
    wait(lambda: app_id not in order() + order(True))
    evaluate(f"a.popup._forgetInactive('{app_id}')")
    client.set_name(name)
    wait(lambda: app_id in order())
    assert evaluate("['hidden-list', 'shown-list', 'icon-order'].map(k => a._getList(k))") == saved
    evaluate("imports.ui.main.systrayManager.unregisterTrayIconReplacement('tray-review')")


def check_text_indicator(client, hidden):
    icon = f"a.ordered({json.dumps(hidden)}).find(e => e.id === 'sample-0').icon"
    client.set_label("15°C")
    client.set_icon_name("")
    short = (f"{icon}.label.mapped && {icon}.label.text === '15°C' && !{icon}.icon_holder.mapped && "
             f"!{icon}.label.clutter_text.get_layout().is_ellipsized()")
    wait(lambda: evaluate(short))
    client.set_icon_name("folder")
    wait(lambda: evaluate(f"{icon}.icon_holder.mapped && !{icon}.label.mapped"))
    client.set_icon_name("")
    wait(lambda: evaluate(short))
    # The label is plain text even if the client's own tooltip contains markup.
    value = "15°C <inside> & <b>outside</b>"
    client.set_label(value)
    client.set_tooltip_text("<b>Details</b>")
    wait(lambda: evaluate(f"{icon}.icon_holder.mapped && !{icon}.label.mapped && "
                          f"{icon}._tooltip._tooltip.text") == value + "\nDetails")
    assert evaluate(f"{icon}.actor.get_accessible().accessible_description") == value
    client.set_label("15°C")
    wait(lambda: evaluate(short))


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


def check_mixed_displays(client):
    # The nested compositor uses logical coordinates on 6.8 and physical ones on 6.6.
    assert evaluate("global.display.get_n_monitors() === 2 && "
                    "[0,1].every(i => global.display.get_monitor_scale(i) === i + 1)")
    path = Path(os.environ["XDG_DATA_HOME"]) / "cinnamon/applets/smart-tray@miknatr/icon.png"
    client.set_icon_name(str(path))
    wait(lambda: evaluate("a.ordered(false).find(e => e.id === 'test-icon').proxy.icon_name") == str(path))
    for monitor in (1, 0):
        evaluate(f"global.settings.set_strv('panels-enabled', ['1:{monitor}:bottom'])")
        wait(lambda: evaluate(f"a?.panel.monitorIndex === {monitor} && a.ordered(false).length === 2"))
        for hidden in (False, True):
            if hidden:
                evaluate("a._setHidden('test-icon', true)")
                evaluate("a.menu.open(false)")
            icon = f"a.ordered({json.dumps(hidden)}).find(e => e.id === 'test-icon').icon"
            actor = icon + ".actor"
            wait(lambda: evaluate(f"{actor}.mapped && {actor}.has_allocation() && "
                                  f"imports.ui.main.layoutManager.findMonitorForActor({actor})?.index === {monitor}"))
            check_file_icon(icon)
            # On 6.8 the texture loader also tracks the output's resource scale.
            if isinstance(evaluate(f"{actor}.get_resource_scale()"), (int, float)):
                wait(lambda: evaluate(f"{icon}._fileScale") == monitor + 1)
            move_to(actor)
            wait(lambda: evaluate("global.get_pointer().slice(0, 2)") == screen_center(actor))
        evaluate("a.closeOverflow()")
        evaluate("a._setHidden('test-icon', false)")
    print("PASS: file icon size, popup position and pointer on 1× and 2× Wayland monitors")


def check_wayland():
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

    # Xvfb hosts the nested compositor at (0, 0). Check the mapping and
    # wait for Cinnamon's reload highlight to stop intercepting clicks.
    move_to(panel_icon(0))
    wait(lambda: evaluate("global.get_pointer().slice(0, 2)") == screen_center(panel_icon(0)))
    wait(lambda: evaluate("global.stage.get_actor_at_pos(imports.gi.Clutter.PickMode.REACTIVE, "
                          f"...global.get_pointer().slice(0, 2)) === {panel_icon(0)}"))
    icons[0].connect("button-press-event", lambda *_: events.append("press"))
    icons[0].connect("button-release-event", lambda *_: events.append("release"))
    icons[1].connect("button-press-event", lambda *_: events.append("grid-press"))
    click(panel_icon(0))
    wait(lambda: events == ["press", "release"])
    pointer = "imports.gi.Clutter.get_default_backend().get_default_seat().get_pointer()"
    idle = f"!a.drag.active && !{pointer}.get_grabbed_actor()"
    assert evaluate(idle)
    click("a._chevron")
    wait(lambda: evaluate("a.menu.isOpen && !a.menu.animating && a.popup.home.visible"))
    drag("a.ordered(true)[0].icon.actor", panel_icon(0))
    assert order() == ["new-item", "test-icon"] and order(True) == []
    assert evaluate(idle) and events == ["press", "release"]
    if mixed:
        evaluate("a.closeOverflow()")
        check_mixed_displays(icons[0])
    check_log()
    print("PASS: nested Wayland, XApp icons, click, drag, visibility, management, artwork, color settings, "
          "reload, XEmbed disabled")


mixed = sys.argv[1:] == ["--wayland-mixed"]
wayland = mixed or sys.argv[1:] == ["--wayland"]
if mixed:
    os.environ.update(MUFFIN_DEBUG_NUM_DUMMY_MONITORS="2", MUFFIN_DEBUG_DUMMY_MONITOR_SCALES="1,2",
                      MUFFIN_DEBUG_DUMMY_MODE_SPECS="1920x1200")
fake_name = "org.kde.StatusNotifierItem-99999999-1"
register_notifier(fake_name)
shell = start_shell()
try:
    wait_for_desktop()
    if wayland:
        check_wayland()
        sys.exit(0)
    if capture_mode:
        from screenshot import capture
        capture(evaluate, wait, scale, set_colors, sys.argv[1] == "--demo", *sys.argv[2:])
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
    check_keyboard()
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
    assert evaluate(f"{hidden}.actor.accessible_name") == "test-icon (busy)"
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
    # Tab follows the swapped order. Activate the XEmbed tile without hovering it.
    move_to("a._chevron")
    press_key("Tab", "a.ordered(true)[0].icon.actor")
    press_key("Right", "a.ordered(true)[1].icon.actor")
    if expected[0] == legacy_id:
        press_key("Left", "legacy.icon.actor")
    before = len(legacy_buttons)
    press_key("KP_Enter")
    wait(lambda: len(legacy_buttons) >= before + 2 and not evaluate("a.menu.isOpen"))
    assert legacy_buttons[before:] == [("press", 1), ("release", 1)]
    assert events.pop() == "click"
    click("a._chevron")
    wait(lambda: evaluate("a.menu.isOpen && !a.menu.animating"))
    click("legacy.icon.actor", 4)
    wait(lambda: "scroll" in events)
    # Leaving the icon with a secondary button held never starts a drag.
    # Escape cancels the pending click before the physical button is released.
    press_key("Tab", "a.ordered(true)[0].icon.actor")
    before = hold_legacy(3)
    press_key("Return", "a.ordered(true)[0].icon.actor")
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

    # Saved trays on a disconnected monitor cannot take either protocol.
    assert evaluate("global.display.get_n_monitors() === 1")
    evaluate("global.settings.set_strv('panels-enabled', ['1:0:bottom', '2:1:bottom'])")
    evaluate("global.settings.set_strv('enabled-applets', ['panel1:right:0:smart-tray@miknatr:1', "
             "'panel2:right:1:systray@cinnamon.org:6', 'panel2:right:2:xapp-status@cinnamon.org:7'])")
    trays = "['systray@cinnamon.org', 'xapp-status@cinnamon.org']"
    instances = f"{trays}.map(uuid => imports.ui.appletManager.getRunningInstancesForUuid(uuid)[0])"
    wait(lambda: evaluate(f"{trays}.every(uuid => imports.ui.extension.getExtension(uuid))"))
    assert evaluate(f"{instances}.every(tray => !tray)")
    evaluate("a.menu.open(false)")
    assert order(True) == expected and evaluate("!!a.dispatcher && !a.popup.notice.visible")
    check_legacy_scale()

    # Add and remove the panel without changing the applet definitions.
    # The stock XApp applet treats the literal <IMAGE> in our tooltip as markup.
    native.set_tooltip_text("CopyQ")
    evaluate("global.settings.set_strv('panels-enabled', ['1:0:bottom', '2:0:top'])")
    wait(lambda: evaluate("!a.dispatcher && !a.ordered(true).length && a.popup.notice.visible"))
    wait(lambda: evaluate(f"{instances}[0].button_box.get_n_children() === 1 && "
                          f"Object.keys({instances}[1].statusIcons).length === 1"))
    evaluate("global.settings.set_strv('panels-enabled', ['1:0:bottom'])")
    wait(lambda: order(True) == expected and evaluate("!!a.dispatcher && !a.popup.notice.visible"))
    check_legacy_scale()
    evaluate("a.closeOverflow()")

    evaluate("global.settings.set_strv('enabled-applets', ['panel1:right:0:systray@cinnamon.org:2'])")
    wait(lambda: evaluate("!a"))
    time.sleep(1.3)
    evaluate("global.settings.set_strv('enabled-applets', ['panel1:right:0:smart-tray@miknatr:3'])")
    wait(lambda: evaluate("legacy?.icon.inOverflow") and len(order(True)) == 2)
    assert order(True) == expected

    # Leave stock tray actors and their live preferences alone during handover.
    evaluate("a._setHidden('test-icon', false)")
    lists = "['hidden-list', 'shown-list', 'icon-order'].map(k => a._getList(k))"
    saved = evaluate(lists)
    evaluate("a._setHidden('inactive', true)")
    evaluate("a._setHidden('xembed:inactive', false)")
    with_inactive = evaluate(lists)
    forget = ("a._applet_context_menu._getMenuItems().find(item => item.label?.text === 'All icons')"
              ".menu._getMenuItems().find(item => item.label?.text === 'Forget inactive apps')")
    # Keep an old forget button to simulate a click before the next list refresh.
    evaluate("a.popup._page(true)")
    evaluate("a.popup._page(false)")
    evaluate("global.settings.set_strv('enabled-applets', ['panel1:right:0:smart-tray@miknatr:3', "
             "'panel1:right:1:systray@cinnamon.org:4', 'panel1:right:2:xapp-status@cinnamon.org:5'])")
    wait(lambda: evaluate("!a.dispatcher && !a._legacy.size && !a.ordered(false).length && !a.ordered(true).length"))
    time.sleep(1.5)
    check_recorder_size()
    evaluate("a.popup.list.get_last_child().get_last_child().emit('clicked', 1)")
    assert evaluate(lists) == with_inactive
    evaluate("a._applet_context_menu.open(false)")
    assert not evaluate(f"{forget}.actor.reactive")
    # Even direct activation must recheck ownership.
    evaluate(f"{forget}.activate(null)")
    assert evaluate(lists) == with_inactive
    evaluate("a.popup._page(true)")
    assert evaluate("a.popup.list.get_first_child().text === 'Not managed by Smart Tray'")
    assert evaluate("a.popup.list.get_children().every(row => row.text !== 'Not running' && "
                    "row.get_last_child()?.style_class !== 'smart-tray-forget')")
    evaluate("a.popup._page(false)")

    # With XApp still delegated, only the inactive legacy preference can go.
    evaluate("global.settings.set_strv('enabled-applets', ['panel1:right:0:smart-tray@miknatr:3', "
             "'panel1:right:2:xapp-status@cinnamon.org:5'])")
    wait(lambda: order(True) == [legacy_id] and not order())
    evaluate("a._applet_context_menu.open(false)")
    assert evaluate(f"{forget}.actor.reactive")
    evaluate(f"{forget}.activate(null)")
    assert evaluate(lists) == [with_inactive[0], saved[1], saved[2]]
    evaluate("global.settings.set_strv('enabled-applets', ['panel1:right:0:smart-tray@miknatr:3'])")
    wait(lambda: order() == ["test-icon"])
    # A dedicated panel applet can claim one live icon even without another tray.
    evaluate("imports.ui.main.systrayManager.registerTrayIconReplacement('test-icon', 'tray-test')")
    assert not order()
    evaluate(f"{forget}.activate(null)")
    assert evaluate(lists) == saved
    evaluate("imports.ui.main.systrayManager.unregisterTrayIconReplacement('tray-test')")
    check_renamed_role(native, "test-icon", "test-icon")
    native.set_tooltip_text("CopyQ <IMAGE>")
    evaluate("a._setHidden('test-icon', true)")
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

    # Write through the shell's keyfile backend. A separate process can
    # overwrite the current panel layout with a stale copy during a theme change.
    layout = evaluate("global.settings.get_strv('enabled-applets')")
    evaluate("imports.gi.Gio.Settings.new('org.cinnamon.theme').set_string('name', 'Mint-Y-Aqua')")
    wait(lambda: evaluate("imports.ui.main.themeManager.themeDirectory?.endsWith('/Mint-Y-Aqua/cinnamon')"))
    assert evaluate("global.settings.get_strv('enabled-applets')") == layout
    wait(lambda: order(True) == expected)
    check_external_settings()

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

    # Only zzz-new has a saved slot without an explicit visibility choice.
    evaluate("a._setHidden('test-icon', true)")
    set_remote("hide-new-icons", True)
    assert evaluate("a.hideNewIcons")
    assert order() == ["zzz-new", legacy_id] and order(True) == ["test-icon"]
    reinstall()
    wait(lambda: order() == ["zzz-new", legacy_id] and order(True) == ["test-icon"])
    set_remote("hide-new-icons", False)
    assert not evaluate("a._hasSettings('zzz-new')")
    evaluate("a._setHidden('test-icon', false)")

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

    # Cancel over a valid drop target while a client has keyboard focus.
    keys = []
    window = Gtk.Window()
    window.connect("key-press-event", lambda _, event: keys.append(event.keyval))
    window.show_all()
    wait(lambda: window.is_active())
    start_drag(panel_icon(0))
    move_to("a._chevron")
    wait(lambda: evaluate("a.drag._highlight === a._chevron"))
    evaluate("a.testPointer = a.drag.device")
    key_handler = evaluate("global.stage.connect('key-press-event', (_, e) => "
                           "{ a.testKey = e.get_key_symbol(); return false; })")
    subprocess.run(["xdotool", "key", "a"], check=True)
    wait(lambda: evaluate("a.testKey === imports.gi.Clutter.KEY_a"))
    evaluate(f"global.stage.disconnect({key_handler})")
    assert evaluate("a.drag.active")
    subprocess.run(["xdotool", "key", "Escape"], check=True)
    wait(lambda: evaluate("!a.drag.active && !a.drag.clone && !a.drag._highlight"))
    assert evaluate("!a.testPointer.get_grabbed_actor() && !imports.ui.main.modalCount")
    release(1)
    assert Gdk.KEY_Escape not in keys
    subprocess.run(["xdotool", "key", "Escape"], check=True)
    wait(lambda: Gdk.KEY_Escape in keys)
    window.destroy()
    assert order() == ["zzz-new", legacy_id, "test-icon"]
    assert not evaluate("a.menu.isOpen")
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
    assert not evaluate("imports.ui.main.modalCount")
    subprocess.run(["xdotool", "mouseup", "1"], check=True)
    assert order() == ["zzz-new", "test-icon"]
    time.sleep(.3)
    click(panel_icon(0))
    wait(lambda: events.count("new-release") == 3)

    check_editor(native)
    check_bulk_cleanup()
    reinstall()

    # XApp can publish a title from the start, even without a user action.
    # Neither the tray lookup nor its timeout may save it as an identifier.
    titles = ["alice@example.org", "Budget.final.pdf", "Mail (12 unread)", "Project notes — Editor"]
    private_icons = []
    before = config.read_bytes()
    for title in titles:
        icon = XApp.StatusIcon.new()
        icon.set_name(title)
        icon.set_icon_name("folder")
        icon.set_visible(True)
        private_icons.append(icon)
    wait(lambda: len(order()) + len(order(True)) == 2 + len(titles))
    temporary = order(True)
    assert len(set(temporary)) == len(titles) and all(key.startswith(":pending-") for key in temporary)
    for key in temporary:
        evaluate(f"a._setHidden({json.dumps(key)}, false)")
    assert not order(True)
    wait_for_save()
    assert config.read_bytes() == before

    # Only the new stable ID and its chosen visibility should survive a reload.
    private_icons[0].set_name("org.example.Mail")
    wait(lambda: "org.example.mail" in order())
    reinstall()
    wait(lambda: len(order(True)) == len(titles) - 1)
    assert "org.example.mail" in order()
    wait_for_save()
    expected_profile = json.loads(before)
    expected_profile["icon-order"]["value"].insert(0, "org.example.mail")
    expected_profile["shown-list"]["value"].append("org.example.mail")
    assert json.loads(config.read_bytes()) == expected_profile
    del icon, private_icons
    wait(lambda: len(order()) == 2 and not order(True))

    # Temporary names, including a status notifier name containing a PID,
    # cannot create permanent preferences or leak into diagnostic messages.
    set_remote("hide-new-icons", True)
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
    check_renamed_role(pending, "other title", "app:tray-helper")
    wait_for_save()
    saved = json.loads(config.read_text())
    for key in ["hidden-list", "shown-list", "icon-order"]:
        assert not set(saved[key]["value"]) & {"untitled", temporary_id, ":999.987", fake_name.lower(), "other title"}
    assert not any("Smart Tray:" in line and any(word in line for word in
                   [fake_name, "tray-helper", ":999.987", "other title"]) for line in log.read_text().splitlines())

    # Cap the hidden grid too, even with one column at maximum icon size.
    evaluate('a.settings.setValue("columns", 1)')
    evaluate('a.settings.setValue("overflow-icon-size", 48)')
    extra = []
    for i in range(10):
        icon = XApp.StatusIcon.new()
        icon.set_name(f"sample-{i}")
        icon.set_icon_name("folder")
        icon.set_visible(True)
        extra.append(icon)
    wait(lambda: len(order(True)) >= 12)
    set_remote("hide-new-icons", False)
    assert len(order(True)) == 12 and order() == ["app:tray-helper"]
    evaluate("a.menu.open(false)")
    time.sleep(.35)
    height, content, viewport = menu_size("gridScroll")
    assert 550 * scale < height <= 600 * scale and content > viewport, (height, content, viewport)
    check_text_indicator(extra[0], True)
    press_key("Shift+Tab", "a.popup.home.get_last_child()")
    press_key("Shift+Tab", "a.ordered(true).at(-1).icon.actor")
    wait(lambda: evaluate("a.popup.gridScroll.get_vscroll_bar().get_adjustment().value > 0"))
    press_key("Escape")
    wait(lambda: not evaluate("a.menu.isOpen"))
    evaluate("a.setAllHidden(false)")
    wait(lambda: len(order()) == 13)
    # Move the actual panel and check how Cinnamon reorients the applet.
    evaluate("global.settings.set_strv('panels-enabled', ['1:0:left'])")
    wait(lambda: evaluate("!!a?.manager_container.vertical && a.ordered(false).length === 13"))
    check_text_indicator(extra[0], False)
    evaluate("global.settings.set_strv('panels-enabled', ['1:0:bottom'])")
    wait(lambda: evaluate("!!a && !a.manager_container.vertical && a.ordered(false).length === 13"))
    check_log()
    print("PASS: XApp, XEmbed, icon colors, keyboard, clicks, scrolling, panel and popup drag, new and returning apps, "
          "visibility, forget, redisplay, tray switch, reload, identity, hover, GTK menus, cancelled holds, "
          "Cinnamon restart, dark and light themes, scale, orientation, editor focus and previews, "
          "bulk cleanup, role changes, text indicators")
except Exception:
    print(log.read_text()[-5000:])
    raise
finally:
    shell.terminate()
    shell.wait(timeout=5)
