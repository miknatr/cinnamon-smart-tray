// SPDX-License-Identifier: GPL-2.0-or-later
// Tray Overflow - https://github.com/electricar/tray-overflow
// Copyright (C) 2026 electricar
// Smart Tray is derived from Tray Overflow 2.1 and the Cinnamon tray applets.

const Cinnamon = imports.gi.Cinnamon;
const Gio = imports.gi.Gio;
const GLib = imports.gi.GLib;

const XAPP_PREFIX = "org.x.statusicon.";

// Relayed tray icons start without a name; they share this id until we know
// which app they belong to.
const UNTITLED = "untitled";

// Programs that only run an app; the app itself is found in comm/cmdline.
const GENERIC_EXES = ["electron", "node", "python", "python3", "java", "bash", "sh", "env", "bwrap"];

function decode(bytes) {
    if (typeof TextDecoder !== "undefined") return new TextDecoder().decode(bytes);
    return imports.byteArray.toString(bytes);
}

function readFile(path) {
    return new Promise(resolve => {
        Gio.File.new_for_path(path).load_contents_async(null, (file, res) => {
            try {
                let [ok, contents] = file.load_contents_finish(res);
                resolve(ok ? contents : null);
            } catch (e) {
                resolve(null);
            }
        });
    });
}

function readLink(path) {
    return new Promise(resolve => {
        Gio.File.new_for_path(path).query_info_async("standard::symlink-target",
            Gio.FileQueryInfoFlags.NOFOLLOW_SYMLINKS, GLib.PRIORITY_DEFAULT, null, (file, res) => {
                try {
                    resolve(file.query_info_finish(res).get_symlink_target());
                } catch (e) {
                    resolve(null);
                }
            });
    });
}

function dbusCall(bus, path, iface, method, params, replyType) {
    return new Promise(resolve => {
        try {
            Gio.DBus.session.call(bus, path, iface, method, params,
                replyType ? new GLib.VariantType(replyType) : null,
                Gio.DBusCallFlags.NONE, 1000, null, (conn, res) => {
                    try {
                        resolve(conn.call_finish(res).deep_unpack());
                    } catch (e) {
                        resolve(null);
                    }
                });
        } catch (e) {
            resolve(null);
        }
    });
}

function unpackVariant(v) {
    while (v instanceof GLib.Variant) v = v.deep_unpack();
    return v;
}

// Same normalisation Mint's tray service uses for icon names.
function sortableName(s) {
    return String(s).normalize("NFD").toLowerCase();
}

function isProgramId(id) {
    return id.startsWith("app:") || id.startsWith("flatpak:");
}

// Names that are only a temporary D-Bus connection, never stored.
function isUnstableName(name) {
    return name.startsWith(":") || /statusnotifieritem-\d+-\d+$/i.test(name);
}

function prettyName(id) {
    let n = id || "";
    if (n.startsWith("xembed:")) return n.substring(7);
    if (n.startsWith("app:")) return n.substring(4);
    if (n.startsWith("flatpak:")) {
        let parts = n.substring(8).split(".");
        return parts[parts.length - 1];           // dev.vencord.vesktop -> vesktop
    }
    if (n === UNTITLED) return "Unnamed icon";
    if (n.toLowerCase().startsWith(XAPP_PREFIX)) return n.substring(XAPP_PREFIX.length);
    return n;
}

/* Display names ("OBS Studio" instead of "studio") from the app list Cinnamon
 * keeps in memory for its menu. Matched by Flatpak id, desktop file name,
 * program name or window class. */
const LAUNCHER_EXES = ["flatpak", "env", "sh", "bash", "python", "python3", "java", "electron", "snap", "gtk-launch"];

function stripExtension(name) {
    return name.replace(/\.(py|bin|sh|appimage|exe)$/i, "");
}

class AppNames {
    constructor() {
        this._index = null;
    }

    invalidate() {
        this._index = null;
    }

    _build() {
        let index = new Map();
        let add = (key, name) => {
            if (key && name && !index.has(key)) index.set(key, name);
        };

        let apps = [];
        try {
            apps = Cinnamon.AppSystem.get_default().get_all();
        } catch (e) { /* no app list: fall back to plain names */ }

        for (let app of apps) {
            let name = app.get_name();
            add("id:" + (app.get_id() || "").toLowerCase().replace(/\.desktop$/, ""), name);
            try {
                add("id:" + (app.get_flatpak_app_id() || "").toLowerCase(), name);
            } catch (e) { /* older Cinnamon */ }

            let info = app.get_app_info();
            if (!info) continue;
            try {
                let exe = info.get_executable();
                let base = exe ? GLib.path_get_basename(exe).toLowerCase() : "";
                if (base && !LAUNCHER_EXES.includes(base)) add("exe:" + stripExtension(base), name);
            } catch (e) { /* ignore */ }
            try {
                let wmClass = info.get_startup_wm_class();
                if (wmClass) add("exe:" + wmClass.toLowerCase(), name);
            } catch (e) { /* ignore */ }
        }
        this._index = index;
    }

    lookup(id) {
        if (!id || id === UNTITLED) return null;
        if (!this._index) this._build();

        if (id.startsWith("flatpak:")) return this._index.get("id:" + id.substring(8)) || null;
        let key = stripExtension(id.startsWith("app:") ? id.substring(4) : id.toLowerCase());
        return this._index.get("id:" + key) || this._index.get("exe:" + key) || null;
    }
}

/* ------------------------------------------------------------------------
 * Which program is behind a tray icon
 *
 * Mint's tray service (xapp-sn-watcher) relays most apps' tray icons and
 * names each one after the app's tray title, its tray id or its connection,
 * switching between them while the app runs. The program behind the icon
 * never changes, so settings are stored under it ("app:cryptomator",
 * "flatpak:dev.vencord.vesktop").
 * ---------------------------------------------------------------------- */

async function pidForBusName(busName) {
    let m = busName.match(/statusnotifieritem-(\d+)-\d+$/i);
    if (m) return parseInt(m[1]);

    let reply = await dbusCall("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus",
        "GetConnectionUnixProcessID", new GLib.Variant("(s)", [busName]), "(u)");
    return reply ? reply[0] : 0;
}

// Flatpak apps talk to D-Bus through a shared helper; the sandbox info names the app.
async function flatpakAppId(pid) {
    let info = await readFile("/proc/" + pid + "/root/.flatpak-info");
    if (info) {
        try {
            let kf = new GLib.KeyFile();
            kf.load_from_bytes(new GLib.Bytes(info), GLib.KeyFileFlags.NONE);
            let name = kf.get_string("Application", "name");
            if (name) return name;
        } catch (e) { /* not a Flatpak */ }
    }

    let cgroup = await readFile("/proc/" + pid + "/cgroup");
    if (cgroup) {
        let m = decode(cgroup).match(/app-flatpak-([A-Za-z0-9._-]+?)-\d+\.scope/);
        if (m) return m[1];
    }
    return null;
}

function isGenericExe(name) {
    return !name || GENERIC_EXES.includes(name.replace(/[0-9.]+$/, ""));
}

async function programName(pid) {
    let base = "";

    let exe = await readLink("/proc/" + pid + "/exe");
    if (exe) base = GLib.path_get_basename(exe).replace(/ \(deleted\)$/, "");

    if (isGenericExe(base)) {
        let comm = await readFile("/proc/" + pid + "/comm");
        let c = comm ? decode(comm).trim() : "";
        if (c) base = c;
    }

    // Still generic (e.g. "electron", "python3")? Use the app path it runs.
    if (isGenericExe(base)) {
        let cmdline = await readFile("/proc/" + pid + "/cmdline");
        let args = cmdline ? decode(cmdline).split("\0").slice(1).filter(a => a && !a.startsWith("-")) : [];
        if (args.length) {
            let parts = args[0].split("/").filter(x => x);
            let name = parts.pop() || "";
            if (["app", "app.asar", "resources", "main.js", "index.js", "main.py", "__main__.py"].includes(name)) {
                name = parts.filter(x => x !== "resources").pop() || name;
            }
            name = name.replace(/\.(asar|py|jar|js)$/, "");
            if (name) base = name;
        }
    }
    return base.toLowerCase();
}

async function programIdForPid(pid) {
    if (!pid) return "";
    let fp = await flatpakAppId(pid);
    if (fp) return "flatpak:" + fp.toLowerCase();
    let prog = await programName(pid);
    return prog ? "app:" + prog : "";
}

// Map of every name Mint's tray service may use for an icon -> program id.
async function buildTrayProgramMap() {
    let reply = await dbusCall("org.kde.StatusNotifierWatcher", "/StatusNotifierWatcher",
        "org.freedesktop.DBus.Properties", "Get",
        new GLib.Variant("(ss)", ["org.kde.StatusNotifierWatcher", "RegisteredStatusNotifierItems"]), "(v)");
    let map = new Map();
    if (!reply) return map;

    let items = unpackVariant(reply[0]) || [];
    await Promise.all(items.map(async item => {
        let i = item.indexOf("/");
        let bus = i >= 0 ? item.substring(0, i) : item;
        let path = i >= 0 ? item.substring(i) : "/StatusNotifierItem";

        let prog = await programIdForPid(await pidForBusName(bus));
        if (!prog) return;

        let names = [bus];
        for (let prop of ["Id", "Title"]) {
            let r = await dbusCall(bus, path, "org.freedesktop.DBus.Properties", "Get",
                new GLib.Variant("(ss)", ["org.kde.StatusNotifierItem", prop]), "(v)");
            let v = r ? unpackVariant(r[0]) : null;
            if (typeof v === "string" && v) names.push(v);
        }
        for (let n of names) {
            if (!map.has(sortableName(n))) map.set(sortableName(n), prog);
        }
    }));
    return map;
}



// Steam sets the X11 class to steam_app_<shortcut id>. The id is local
// to this installation. Keep it as the key even when the title changes.
function legacyName(role, title) {
    let steam = /^steam_app_([0-9]+)$/.exec(role);
    if (!steam) return title || null;
    let prefix = "/steamapps/compatdata/" + steam[1] + "/pfx/drive_c/Program Files (x86)/Battle.net";
    for (let root of ["/.local/share/Steam", "/.steam/steam", "/.var/app/com.valvesoftware.Steam/data/Steam"]) {
        if (GLib.file_test(GLib.get_home_dir() + root + prefix, GLib.FileTest.IS_DIR))
            return "Battle.net";
    }
    return title || "Steam " + steam[1];
}

module.exports = {
    AppNames, UNTITLED, prettyName, isProgramId, isUnstableName, sortableName,
    programIdForPid, pidForBusName, buildTrayProgramMap, legacyName
};
