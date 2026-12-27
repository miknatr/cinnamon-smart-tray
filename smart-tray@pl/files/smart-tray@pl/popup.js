// SPDX-License-Identifier: GPL-2.0-or-later
const Applet = imports.ui.applet;
const AppletManager = imports.ui.appletManager;
const PopupMenu = imports.ui.popupMenu;
const Mainloop = imports.mainloop;
const Main = imports.ui.main;
const Tooltips = imports.ui.tooltips;
const St = imports.gi.St;
const Clutter = imports.gi.Clutter;
const Gio = imports.gi.Gio;
const GLib = imports.gi.GLib;
const Gtk = imports.gi.Gtk;
const {UNTITLED, prettyName, isUnstableName} = require("./identity");

const CENTER = Clutter.ActorAlign.CENTER;

function glyph(name, size = 16) {
    return new St.Icon({icon_name: name + "-symbolic", icon_type: St.IconType.SYMBOLIC,
        icon_size: size, y_align: CENTER});
}

function label(text) {
    return new St.Label({text, y_align: CENTER, x_expand: true});
}

function button(name, child, style, onClick) {
    let actor = new St.Button({child, style_class: style, can_focus: true,
        track_hover: true, x_fill: true, accessible_name: name});
    actor.connect("clicked", onClick);
    return actor;
}

function preview(app) {
    let name = app.entry?.proxy?.icon_name;
    if (name && name.includes("/")) {
        let gicon = new Gio.FileIcon({file: Gio.File.new_for_path(name)});
        return new St.Icon({gicon, icon_size: 18, y_align: CENTER});
    }
    let theme = Gtk.IconTheme.get_default();
    let fallback = app.id.startsWith("xembed:steam_app_") ? "applications-games" : "application-x-executable";
    for (let candidate of [name, prettyName(app.id), fallback]) {
        if (candidate && theme.has_icon(candidate)) {
            return new St.Icon({icon_name: candidate, icon_size: 18, y_align: CENTER,
                icon_type: candidate.endsWith("-symbolic") ? St.IconType.SYMBOLIC : St.IconType.FULLCOLOR});
        }
    }
    return glyph("view-grid", 18);
}

class TrayPopup {
    constructor(applet) {
        this.applet = applet;
        this.manager = new PopupMenu.PopupMenuManager(applet);
        this.menu = new Applet.AppletPopupMenu(applet, applet.orientation);
        // Anchor to the arrow even when many applications are pinned.
        this.menu.sourceActor = applet._chevron;
        this.menu.setCustomStyleClass("smart-tray");
        this.manager.addMenu(this.menu);

        this.home = new St.BoxLayout({vertical: true});
        this.menu.addActor(this.home);
        this.notice = label("Remove the other tray from the panel");
        this.notice.style_class = "smart-tray-note";
        this.notice.hide();
        this.home.add_actor(this.notice);

        this.layoutManager = new Clutter.GridLayout({column_spacing: 2, row_spacing: 2});
        this.grid = new St.Widget({layout_manager: this.layoutManager, x_align: CENTER});
        this.home.add_actor(this.grid);
        this.empty = label("No hidden icons");
        this.empty.style_class = "smart-tray-empty";
        this.home.add_actor(this.empty);

        this.home.add_actor(new St.Widget({style_class: "smart-tray-line"}));
        let footer = new St.BoxLayout({style_class: "smart-tray-bar"});
        footer.add_actor(glyph("preferences-system", 15));
        footer.add_actor(label("Manage icons"));
        footer.add_actor(glyph("go-next", 14));
        this.home.add_actor(button("Manage icons", footer, "smart-tray-link", () => this._page(true)));

        this.editor = new St.BoxLayout({vertical: true, visible: false, style_class: "smart-tray-editor"});
        this.menu.addActor(this.editor);
        let back = new St.BoxLayout({style_class: "smart-tray-bar"});
        back.add_actor(glyph("go-previous"));
        back.add_actor(label("Show on panel"));
        this.editor.add_actor(button("Back to hidden icons", back, "smart-tray-link smart-tray-title",
            () => this._page(false)));
        this.editor.add_actor(new St.Widget({style_class: "smart-tray-line"}));

        this.scroll = new St.ScrollView({x_fill: true, y_fill: true});
        this.scroll.set_policy(St.PolicyType.NEVER, St.PolicyType.AUTOMATIC);
        this.scroll.set_clip_to_allocation(true);
        this.list = new St.BoxLayout({vertical: true});
        this.scroll.add_actor(this.list);
        this.editor.add_actor(this.scroll);
        let bar = this.scroll.get_vscroll_bar();
        bar.connect("scroll-start", () => { this.menu.passEvents = true; });
        bar.connect("scroll-stop", () => { this.menu.passEvents = false; });

        this.menu.connect("open-state-changed", (_, open) => {
            applet._cancelHoverOpen();
            if (open) {
                this.notice.visible = ["systray@cinnamon.org", "xapp-status@cinnamon.org", "tray-overflow@electricar"].some(uuid =>
                    AppletManager.getRunningInstancesForUuid(uuid).length > 0);
                if (this.editor.visible) this._sizeEditor();
                if (applet.openOnHover) applet._startLeaveWatch();
            } else {
                applet._stopLeaveWatch();
                this.menu.passEvents = false;
                if (this.editor.visible) this._page(false);
            }
        });

        let ctx = applet._applet_context_menu;
        ctx.addAction("Manage icons", () => {
            ctx.close(false);
            this._page(true);
            this.menu.open(false);
        });
        let actions = new PopupMenu.PopupSubMenuMenuItem("All icons");
        actions.menu.addAction("Show all on panel", () => applet.setAllHidden(false));
        actions.menu.addAction("Hide all", () => applet.setAllHidden(true));
        actions.menu.addAction("Forget inactive apps", () => {
            for (let app of this.apps()) if (!app.entry) applet._forgetId(app.id);
        });
        ctx.addMenuItem(actions);
        this.layout();
    }

    layout() {
        let a = this.applet;
        let icons = a.ordered(true).filter(e => e.icon.isVisible);
        // A maximum of five columns gives six icons two rows of three.
        let rows = Math.max(1, Math.ceil(icons.length / a.columns));
        let columns = Math.ceil(icons.length / rows);
        // Removing and immediately reattaching a mapped XEmbed actor can
        // lose the compositor's clone. Move existing cells in place.
        let keep = new Set(icons.map(e => e.icon.actor));
        for (let child of this.grid.get_children()) {
            if (!keep.has(child)) this.grid.remove_child(child);
        }
        icons.forEach((entry, i) => {
            let actor = entry.icon.actor;
            let x = i % columns, y = Math.floor(i / columns);
            if (!actor.get_parent()) {
                this.layoutManager.attach(actor, x, y, 1, 1);
            } else {
                let cell = this.layoutManager.get_child_meta(this.grid, actor);
                if (cell.left_attach !== x) cell.left_attach = x;
                if (cell.top_attach !== y) cell.top_attach = y;
            }
        });
        this.grid.visible = icons.length > 0;
        this.empty.visible = icons.length === 0;
        a._chevronTooltip.set_text(icons.length === 1 ? "1 hidden icon" : icons.length + " hidden icons");
        a._chevronCount.set_text(String(icons.length));
        a._chevronCount.visible = a.showCount && icons.length > 0;
    }

    apps() {
        let a = this.applet;
        let apps = new Map();
        for (let entry of Object.values(a.entries)) {
            if (!entry.icon) continue;
            let name = a._displayName(entry.id);
            let native = entry.proxy?.name;
            if (native && native.toLowerCase() === name) name = native;
            apps.set(entry.id, {id: entry.id, entry, name});
        }
        for (let id of [...a._getList("hidden-list"), ...a._getList("shown-list"), ...a._getList("icon-order")]) {
            if (!apps.has(id) && id !== UNTITLED && !isUnstableName(id))
                apps.set(id, {id, name: a._displayName(id)});
        }
        return [...apps.values()].sort((x, y) => Number(!x.entry) - Number(!y.entry) ||
            GLib.utf8_collate(x.name.toLowerCase(), y.name.toLowerCase()));
    }

    _page(edit) {
        if (this.menu.isOpen) this.menu.actor.grab_key_focus();
        this.home.visible = !edit;
        this.editor.visible = edit;
        if (edit) {
            if (this.menu.isOpen) this._sizeEditor();
            this._fill();
            this.scroll.get_vscroll_bar().get_adjustment().value = 0;
        }
    }

    _sizeEditor() {
        // Measure after opening, when Cinnamon has applied the menu theme.
        let monitor = Main.layoutManager.findMonitorForActor(this.applet.actor);
        this.scroll.hide();
        let [, header] = this.menu.actor.get_preferred_height(-1);
        let available = Math.floor((monitor.height * 0.75 - header) / global.ui_scale);
        this.scroll.style = "max-height: " + Math.max(1, available) + "px;";
        this.scroll.show();
    }

    refresh() {
        if (this.pending || !this.editor.visible) return;
        this.pending = Mainloop.idle_add(() => {
            this.pending = 0;
            if (this.editor.visible) this._fill();
            return GLib.SOURCE_REMOVE;
        });
    }

    _fill() {
        let apps = this.apps();
        // Keep the focus and scroll position stable while switches move
        // icons between the panel and the grid.
        let key = JSON.stringify(apps.map(app => [app.id, app.name, app.entry?.key, app.entry?.proxy?.icon_name]));
        if (key === this._key) {
            for (let update of this._switches) update();
            return;
        }
        this._key = key;
        if (this.menu.isOpen) this.menu.actor.grab_key_focus();
        this.list.destroy_all_children();
        this._switches = [];
        if (!apps.length) this.list.add_actor(label("No tray icons yet"));
        let inactive = false;
        for (let app of apps) {
            if (!app.entry && !inactive) {
                inactive = true;
                let section = label("Not running");
                section.style_class = "smart-tray-note";
                this.list.add_actor(section);
            }
            this.list.add_actor(this._row(app));
        }
    }

    _row(app) {
        let a = this.applet;
        let row = new St.BoxLayout();
        let content = new St.BoxLayout({style_class: "smart-tray-bar"});
        let icon = preview(app);
        if (!app.entry) icon.opacity = 140;
        content.add_actor(icon);
        content.add_actor(label(app.name));
        let track = new St.Bin({style_class: "smart-tray-track", y_align: CENTER,
            child: new St.Widget({style_class: "smart-tray-knob"})});
        content.add_actor(track);

        let toggle = button(app.name, content, "smart-tray-row", () => {
            a._setHidden(app.id, !a._isHidden(app.id));
            update();
        });
        toggle.x_expand = true;
        let update = () => {
            let shown = !a._isHidden(app.id);
            track.set_alignment(shown ? St.Align.END : St.Align.START, St.Align.MIDDLE);
            track.change_style_pseudo_class("checked", shown);
            toggle.accessible_name = app.name + (shown ? ", shown on panel" : ", hidden");
        };
        update();
        this._switches.push(update);
        row.add_actor(toggle);
        if (!app.entry) {
            let forget = button("Forget " + app.name, glyph("window-close", 14), "smart-tray-forget", () => {
                if (Object.values(a.entries).some(e => e.id === app.id)) return;
                a._forgetId(app.id);
                this.refresh();
            });
            let tip = new Tooltips.Tooltip(forget, "Forget " + app.name);
            forget.connect("destroy", () => tip.destroy());
            row.add_actor(forget);
        }
        return row;
    }

    destroy() {
        if (this.pending) Mainloop.source_remove(this.pending);
        this.manager.removeMenu(this.menu);
        this.menu.destroy();
    }
}

module.exports = {TrayPopup};
