# Smart Tray for Cinnamon

Pin frequently used apps to the panel. Keep everything else in a compact grid behind one arrow. A hidden app stays there even when its icon changes.

![Smart Tray with eight hidden icons, the Manage icons button and four pinned icons](smart-tray@pl/screenshot.png)

**Cinnamon Spices publication is pending.** This checkout contains the complete applet, a per-user installer and isolated tests.

## Install

Use a regular user account on Linux Mint Cinnamon. You need Git to clone the repository, Bash and GNU coreutils to install it, and Cinnamon with its XApp libraries and introspection bindings to run it. The optional reload uses `gsettings` and `gdbus` from GLib.

```sh
git clone https://github.com/miknatr/cinnamon-smart-tray.git
cd cinnamon-smart-tray
./install.sh
```

In **Applets**, remove **System Tray**, **XApp Status Applet** and **Tray Overflow** from the panel if present. Add **Smart Tray**. Use panel edit mode to move the applet, then turn edit mode off to drag individual icons.

The installer copies the runtime into `${XDG_DATA_HOME:-$HOME/.local/share}/cinnamon/applets/smart-tray@pl/`. It requires no sudo, leaves the panel layout alone and makes no desktop calls by default.

### Import Tray Overflow preferences

Run `./install.sh --migrate` before adding Smart Tray for the first time. The installer copies a nonempty `tray-overflow@electricar/tray-overflow@electricar.json` from the Cinnamon profiles directory into a separate private file. Cinnamon upgrades the copy to the new schema at first load. The original stays in place. Visibility, sizing and other shared settings carry over. Tray Overflow’s rules for temporarily showing changed icons have no equivalent in Smart Tray.

Profiles live under `${XDG_CONFIG_HOME:-$HOME/.config}/cinnamon/spices/`. Existing Smart Tray settings take precedence, including a legacy profile under `~/.cinnamon/configs/`. Migration skips an existing profile even when you request it again.

## Use the tray

| Action | Result |
| --- | --- |
| Click the arrow | Open the grid. Click, double-click, right-click or scroll on an icon as its app allows. |
| Choose **Manage icons** | Toggle **Show on panel** for each app. Use **×** under **Not running** to forget a saved choice and position. |
| Drag with the left button | Swap two icons on the panel or in the grid. No modifier key is needed. |
| Drop on the arrow | Hide the dragged icon. Drag it back onto the tray to pin it. |
| Right-click the arrow | Show or hide all icons, forget inactive apps, or open **Configure**. |

New apps appear first in their group. Returning apps recover their slots even if you swapped other icons while they were closed. Apps sharing one identifier share a preference and position. Settings include hiding new icons, a custom panel button, the count, hover delays, icon size and maximum columns. Short menus fit their contents. Long lists and grids scroll at 75% of the current monitor height.

## Update or roll back

For a checkout tracking `main`, run `git pull --ff-only` and then `./install.sh --reload` from your Cinnamon session. If the applet is active, this requests a reload. Logging out and back in also loads the updated files. The UUID and the `hidden-list`, `shown-list` and `icon-order` settings stay the same.

To restore a previous build, check out its commit and rerun the installer. To switch trays, remove Smart Tray from the panel and restore both stock applets, or restore Tray Overflow alongside System Tray on X11. You can then move the installed Smart Tray directory out of Cinnamon’s applets folder. Keep its separate settings profile if you plan to return.

### Pinned installations

The stable runtime source is [`smart-tray@pl/files/smart-tray@pl/`](smart-tray@pl/files/smart-tray@pl/). The outer [`smart-tray@pl/`](smart-tray@pl/) directory is the full Spices submission. For a reproducible installation, set `SMART_TRAY_REV` to a reviewed full commit SHA and use a clean checkout.

```sh
git checkout --detach "${SMART_TRAY_REV:?Set SMART_TRAY_REV to the approved commit}"
test "$(git rev-parse HEAD)" = "$SMART_TRAY_REV" && ./install.sh
```

An installer can also invoke `/path/to/cinnamon-smart-tray/install.sh` from any working directory. Use `--migrate` only when import is desired and `--reload` only in the intended desktop session.

## Compatibility and troubleshooting

- **Tested** on Linux Mint 22.3, Cinnamon 6.6.9, X11 at 1× and 2× in Xvfb. The test simulates a Steam shortcut, Proton prefix and XEmbed client. Real Battle.net and Wayland have not been verified. XEmbed is disabled on Wayland.
- **Missing or duplicate icons** can indicate competing trays. Smart Tray yields XEmbed to System Tray and XApp icons to XApp Status Applet or Tray Overflow when configured together. Cinnamon may also dedicate an icon to a separate network or sound applet. After switching, restart the affected app if it hasn’t registered again.
- **Steam and Wine** clients need to publish an XEmbed icon on X11. Detection checks the standard native and Flatpak Steam locations for a Battle.net prefix. A custom library can leave a generic Steam label. Recreating a shortcut can change its ID.
- **Unnamed icons** may be waiting for a stable name. Restricted process information, shared launchers or changing titles can make recognition across restarts unreliable. Temporary IDs are kept in memory. Use **Manage icons** to forget stale IDs after closing the app.
- **Diagnostics** are off by default. Enable them under **Configure** and inspect Looking Glass. Smart Tray’s own diagnostics omit names, paths and IDs. Other desktop components may log them. Review logs before sharing.

See [development and review notes](DEVELOPMENT.md) for privacy details, tests, translations and upstream references.

## Credits and license

Based on [Tray Overflow 2.1](https://github.com/electricar/tray-overflow/tree/v2.1) by electricar and Cinnamon’s [System Tray](https://github.com/linuxmint/cinnamon/tree/master/files/usr/share/cinnamon/applets/systray@cinnamon.org) and [XApp Status Applet](https://github.com/linuxmint/cinnamon/tree/master/files/usr/share/cinnamon/applets/xapp-status@cinnamon.org). Smart Tray combines XApp and XEmbed, adds persistent drag ordering and provides a separate management view with one visibility switch per app.

[GPL-2.0-or-later](LICENSE). The applet includes its own copy of the license.
