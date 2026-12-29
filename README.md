# Smart Tray for Cinnamon

Pin frequently used apps to the panel. Keep everything else in a compact grid behind one arrow. A hidden app stays there even when its icon changes.

![Flameshot swaps places with Steam in the grid, moves to the panel, swaps with Slack and returns to the grid when dropped on the arrow. Grayscale applies first to the panel, then to both groups.](artwork/smart-tray.gif)

**Cinnamon Spices publication is pending.** This checkout contains the complete applet, a per-user installer and isolated tests.

## Install

Use a regular user account on Linux Mint with **Cinnamon 6.6 or later**. You need Git to clone the repository, Bash and GNU coreutils to install it, and the XApp libraries and introspection bindings to run it. The optional reload uses `gsettings` and `gdbus` from GLib.

```sh
git clone https://github.com/miknatr/cinnamon-smart-tray.git
cd cinnamon-smart-tray
./install.sh
```

In **Applets**, remove **System Tray**, **XApp Status Applet** and **Tray Overflow** from the panel if present. Add **Smart Tray**. Use panel edit mode to move the applet, then turn edit mode off to drag individual icons.

The installer copies the runtime into `${XDG_DATA_HOME:-$HOME/.local/share}/cinnamon/applets/smart-tray@miknatr/`. It requires no sudo, leaves the panel layout alone and makes no desktop calls by default.

Smart Tray follows your desktop language and falls back to English. It includes [translations](smart-tray@miknatr/files/smart-tray@miknatr/po/) for Chinese (Simplified and Traditional), Czech, Dutch, French, German, Greek, Hungarian, Italian, Japanese, Korean, Polish, Portuguese (Portugal and Brazil), Russian, Spanish, Swedish, Turkish and Ukrainian.

For a translated interface, install `gettext` before running `./install.sh`. If `msgfmt` is missing, the installer skips translation compilation. You can rerun it after installing `gettext`.

### Switch from an earlier Smart Tray UUID

Cinnamon treats `smart-tray@miknatr` as a separate applet. Before adding it to the panel, run the following command from the new checkout to keep your hidden icons, pinned icons and saved order.

```sh
./install.sh --migrate-smart-tray
```

The installer looks for a single previous `smart-tray@*` profile in Cinnamon’s current and legacy settings folders. It leaves the original intact, skips an existing destination and stops if the source is ambiguous. In **Applets**, remove the old Smart Tray from the panel, then add the new one. Both have the same display name, so check the UUID. A reload alone cannot switch UUIDs.

### Import Tray Overflow preferences

Run `./install.sh --migrate` before adding Smart Tray for the first time. The installer copies a nonempty `tray-overflow@electricar/tray-overflow@electricar.json` from the Cinnamon profiles directory into a separate private file. Cinnamon upgrades the copy to the new schema at first load. The original stays in place. Visibility, sizing and other shared settings carry over. Tray Overflow’s rules for temporarily showing changed icons have no equivalent in Smart Tray.

Profiles live under `${XDG_CONFIG_HOME:-$HOME/.config}/cinnamon/spices/`. Existing Smart Tray settings take precedence, including a legacy profile under `~/.cinnamon/configs/`. Migration skips an existing profile even when you request it again.

## Use the tray

| Action | Result |
| --- | --- |
| Click the arrow | Open the grid. Click, double-click, right-click or scroll on an icon as its app allows. |
| Choose **Manage icons** | Toggle **Show on panel** for each app. Use **×** under **Not running** to forget a saved choice and position. |
| Drag with the left button | Swap two icons on the panel or in the grid. Press **Esc** during a drag to cancel it. |
| Drop on the arrow | Hide the dragged icon. Drag it back onto the tray to pin it. |
| Right-click the arrow | Show or hide all icons, forget inactive apps, or open **Configure**. |

With the popup open, press **Tab** to focus the first hidden icon. Use **Tab**, **Shift+Tab** or the arrow keys to move. **F6** switches between the popup and the panel. **Enter** (including keypad Enter) or **Space** activates the focused icon like a left-click. **Esc** closes the popup.

In **Manage icons**, the list scrolls to keep the focused row visible. After you forget an app, focus moves to a nearby visibility switch. Pressing **Enter** again toggles that switch.

New apps appear first in their group. **Hide new icons by default** puts an app in the grid the first time Smart Tray sees it. Switching this option on or off leaves known apps where they are. Returning apps recover their slots even if you swapped other icons while they were closed. Apps sharing one identifier share a preference and position.

You can customize the panel button, count, hover delays, icon size and maximum columns. Short menus fit their contents. Long lists and grids scroll at 75% of the current monitor height.

Some apps send only text, such as **15°C**. On a vertical panel or in the grid, Smart Tray shows up to five characters directly. For longer or multiline values, hover over the information icon to read the full text.

<p>
  <img src="smart-tray@miknatr/screenshot.png" width="376" alt="Eight hidden icons above Telegram, Slack, CopyQ and Whisperio on the panel">
  <img src="artwork/manage-icons.png" width="264" alt="Manage icons with Show on panel enabled for CopyQ, Slack, Telegram and Whisperio and disabled for 1Password and Flameshot">
</p>

### Grayscale icons

Grayscale reduces visual noise on a busy panel. You can keep the grid in color so apps are still easy to recognize when you open it.

![The same panel from Flameshot to Whisperio in original colors on top and grayscale below](artwork/grayscale.png)

Right-click the arrow and open **Configure → Icon colors**. Choose **Grayscale on the panel** or **Grayscale on the panel and in the grid**. Both work even when an app only provides a color icon. Labels, menus, switches and the screen recording indicator keep their colors.

**Original colors** is the default. Use it if you rely on colored alerts or need to distinguish states such as connected and disconnected.

## Update or roll back

For updates within the same UUID, run `git pull --ff-only` on `main` and then `./install.sh --reload` from your Cinnamon session. If the applet is active, this requests a reload. Logging out and back in also loads the updated files. Updates preserve `hidden-list`, `shown-list` and `icon-order`.

To restore a previous build, check out its commit and rerun the installer. To switch trays, remove Smart Tray from the panel and restore both stock applets, or restore Tray Overflow alongside System Tray on X11. You can then move the installed Smart Tray directory out of Cinnamon’s applets folder. Keep its separate settings profile if you plan to return.

### Pinned installations

The stable runtime source is [`smart-tray@miknatr/files/smart-tray@miknatr/`](smart-tray@miknatr/files/smart-tray@miknatr/). The outer [`smart-tray@miknatr/`](smart-tray@miknatr/) directory is the full Spices submission. For a reproducible installation, set `SMART_TRAY_REV` to a reviewed full commit SHA and use a clean checkout.

```sh
git checkout --detach "${SMART_TRAY_REV:?Set SMART_TRAY_REV to the approved commit}"
test "$(git rev-parse HEAD)" = "$SMART_TRAY_REV" && ./install.sh
```

An installer can also invoke `/path/to/cinnamon-smart-tray/install.sh` from any working directory. For an optional import, choose `--migrate-smart-tray` for a previous Smart Tray profile or `--migrate` for Tray Overflow. Use `--reload` only in the intended desktop session.

## Compatibility and troubleshooting

- **Tested** with Cinnamon 6.6.9 and 6.8.7 on X11 at 1× and 2× in isolated Xvfb sessions. Nested Wayland sessions with Xwayland disabled covered XApp clicks, dragging, visibility, reloads and moving the panel between virtual 1× and 2× displays. A full Wayland desktop on physical displays still needs testing.
- **Missing or duplicate icons** can indicate competing trays. Smart Tray yields XEmbed to a running System Tray and XApp icons to a running XApp Status Applet or Tray Overflow. Cinnamon may also dedicate an icon to a separate network or sound applet. After switching, restart the affected app if it hasn’t registered again.
- **Forget inactive apps** skips entries under **Not managed by Smart Tray**. Smart Tray keeps these settings until it can tell whether the apps are running. This includes saved XEmbed icons on Wayland.
- **Steam and Wine** clients need to publish an XEmbed icon on X11. Detection checks the user's XDG data directory and standard Steam and Flatpak paths for a Battle.net prefix. A custom library can leave a generic Steam label. Recreating a shortcut can change its ID. The automated test uses a simulated shortcut and prefix. A separate check with Battle.net confirmed grid scaling and the right-click menu on X11 at 2×.
- **Unnamed icons** may be waiting for a stable name. Restricted process information, shared launchers or changing titles can make recognition across restarts unreliable. Temporary IDs are kept in memory. Use **Manage icons** to forget stale IDs after closing the app.
- **Sharing settings** can reveal app identifiers. Review the exported file first, especially if you used an earlier build that could save window titles.
- **Diagnostics** are off by default. Enable them under **Configure** and inspect Looking Glass. Smart Tray’s own diagnostics omit names, paths and IDs. Other desktop components may log them. Review logs before sharing.

See [development and review notes](DEVELOPMENT.md) for privacy details, tests, translations and upstream references.

## Credits and license

Based on [Tray Overflow 2.1](https://github.com/electricar/tray-overflow/tree/v2.1) by electricar and Cinnamon’s [System Tray](https://github.com/linuxmint/cinnamon/tree/master/files/usr/share/cinnamon/applets/systray@cinnamon.org) and [XApp Status Applet](https://github.com/linuxmint/cinnamon/tree/master/files/usr/share/cinnamon/applets/xapp-status@cinnamon.org). Smart Tray combines XApp and XEmbed, adds persistent drag ordering and provides a separate management view with one visibility switch per app.

[GPL-2.0-or-later](LICENSE). The applet includes its own copy of the license.
