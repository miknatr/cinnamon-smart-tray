# Development and review

The applet has one runtime source tree in [smart-tray@miknatr/files/smart-tray@miknatr](smart-tray@miknatr/files/smart-tray@miknatr). Only the outer [smart-tray@miknatr](smart-tray@miknatr) folder goes to Cinnamon Spices. Keep the installer, tests, CI and artwork sources at repository level.

## Run the checks

Use Bash, Node.js, Python 3 with Pillow, gettext and ShellCheck for the fast checks. Node only parses the JavaScript. Cinnamon runs it with CJS.

```sh
shellcheck install.sh tests/*.sh
tests/check.sh
```

The CI workflow runs these checks and verifies pinned copies of the Spices validator and [Linux Mint's Pattern Check](https://github.com/linuxmint/github-actions/tree/afae8d45735b1de9f93936ec668d4336e022a64e/pattern-checker) against SHA-256 checksums. Run `tests/pattern-check.sh` to scan the entire submission locally, including uncommitted changes. It needs Git, curl, tar and Python 3 with PyYAML. It downloads the scanner and uses `--path` to run all 90 rules without contacting the GitHub API. Any match, including a warning, fails the check. Review upstream changes before updating the revision and checksum.

Run the desktop tests separately on a Cinnamon installation. On Mint 22.3 they use Xvfb, xauth, xdotool, dbus-run-session, Mesa software rendering, Python 3 with PyGObject, GTK 3 and XApp introspection, and the Mint-Y-Dark-Aqua and Mint-Y-Aqua themes.

```sh
tests/smart-tray.sh
SCALE=2 tests/smart-tray.sh
tests/smart-tray.sh --wayland
tests/smart-tray.sh --wayland-mixed
```

The shell wrapper clears the inherited session environment, creates a temporary home, runtime and XDG directories, selects the keyfile settings backend and starts Xvfb with a private session bus. All installer calls, including reloads, run inside that session. The wrapper also shadows the `pkill` command Cinnamon normally uses for an old indicator service. The Python driver controls only the nested Cinnamon instance through its session bus. Use the wrapper for all runs.

The X11 tests cover migration, repeated installs, stock tray coexistence and switching, XApp and XEmbed input, hover, tooltip markup, double-clicking, swaps, pinning, inactive slots, changing names and artwork, temporary IDs, bulk actions, menu sizing, panel orientation and interrupted drags. They open real GTK menus, hold and cancel secondary clicks, restart Cinnamon with both clients running and switch from a dark theme to a light one. The 2× run uses a non-default `XDG_DATA_HOME`. The driver waits for Cinnamon to finish startup and save settings before comparing profiles across reloads.

The settings tests write a complete profile and notify Cinnamon over D-Bus as its settings editor does on reset and import. They check the panel order, grid cells and visibility switches while the editor is open. The recorder test shows both Smart Tray’s indicator and the stock indicator, then compares their drawing areas without starting a recording.

The keyboard tests move focus between the grid and the panel, activate both kinds of icon and check that focus follows the visible order after a swap. A panel drag uses Cinnamon’s modal focus stack only after the pointer crosses the drag threshold. The test presses Esc over a valid target and checks that the next Esc reaches the previously focused window.

The editor test uses 40 inactive apps. It tabs backwards to the last row, updates an active app’s preview and checks that focus stays visible. After removing the last row it presses Enter again and verifies that the nearby visibility switch toggles. A separate test forgets 100 inactive apps, counts one settings update per changed list and checks that repeating the action causes no further writes.

The role tests rename both a native XApp and a relayed icon to a role claimed by a dedicated applet and back again. They check that Smart Tray yields the icon and restores it with its saved position and visibility. The text indicator tests switch between artwork and a short label in the grid and on a vertical panel, then check the full plain-text value alongside a client-supplied formatted tooltip.

The file icon check measures the image inside its tile on the panel and in the grid. Cinnamon 6.6 scales the requested size internally. On 6.8, Smart Tray follows the [stock XApp renderer](https://github.com/linuxmint/cinnamon/blob/8e123101a08df2dffbc07ecc3503d09f8836f46f/files/usr/share/cinnamon/applets/xapp-status%40cinnamon.org/applet.js#L222-L280) and passes the pixel size to the texture cache. A correctly sized tile can still contain an undersized image.

A test notifier on the private bus supplies a bogus PID in its title. The applet must recognize the actual bus owner instead. The Steam case uses a GTK status icon with a Steam window class and an empty Battle.net directory in a synthetic prefix. It does not start Steam, Wine, Proton or Battle.net.

The XEmbed test draws a fixed 16px magenta square in the top left of the client window. It counts rendered pixels in the grid after moving the icon, reopening the popup and restarting Cinnamon. It also checks the screen coordinates received by the client on right-click. On Cinnamon 6.6, unmapping the original tray actor can disconnect its compositor source. Smart Tray keeps that actor mapped and transparent, and displays a clone of the same source in the active tile.

On Cinnamon 6.8, a burst of tray redisplays can leave a new XEmbed actor without a compositor source. The applet attaches it on the next idle iteration so the compositor can process the previous window unmap. Removal cancels pending attachment. The X11 suite checks actual pixels again after ten consecutive redisplays and after reinstallation.

**Icon colors** uses Clutter’s desaturation effect on the XApp image holder and the XEmbed clone. This keeps changes in brightness within the original artwork and leaves the recording indicator, labels and controls outside the effect. The X11 tests send settings notifications and measure RGB channel differences in both views, including after artwork changes and moves.

The Wayland test runs Cinnamon as a nested compositor inside Xvfb with Xwayland disabled. It verifies XApp registration, the management page, visibility changes, artwork updates, color effect placement after a reload and the absence of an XEmbed dispatcher. It sends pointer input through the compositor window to click a panel icon and drag a grid icon onto the panel. The `--wayland-mixed` variant sets up two virtual Muffin displays at 1× and 2×. It moves the panel to the second display and back, checking the file icon size, popup location and pointer coordinates on each display.

## Assets and translations

The [capture driver](tests/screenshot.py) runs XApp test clients in the private Cinnamon desktop. It uses Mint-Y-Sand, the stock green Linux Mint wallpaper and the installed Flameshot, CopyQ and Blueman icons. Recording the [README demo](artwork/smart-tray.gif) also requires FFmpeg with X11 capture, Python Cairo and the Ubuntu font. The driver drags Flameshot with the X11 pointer, checks the resulting order and switches color modes. Edit `STEPS` in [tests/demo.py](tests/demo.py) to change the captions drawn on the wallpaper during recording.

Both commands accept an optional directory of local tray icons. Use the lowercase app names from `GRID` and `PANEL` with a `.png`, `.svg` or `-symbolic.svg` suffix. For example, `copyq.png` overrides the theme icon and `telegram-symbolic.svg` uses Cinnamon's symbolic rendering. Without these files, the examples use the installed theme. System Reports and Update Manager fill the slots for ZapZap and Whisperio if their icons are unavailable.

```sh
SCALE=2 tests/smart-tray.sh --screenshot /path/to/tray-icons
SCALE=2 tests/smart-tray.sh --demo /path/to/tray-icons
```

The PNGs show the [grid](smart-tray@miknatr/screenshot.png), [visibility switches](artwork/manage-icons.png) and [same eight pinned icons in color and grayscale](artwork/grayscale.png). Only the grid screenshot ships with the Spices submission. Keep the source icons outside the repository. Check for notification badges, personal details and image metadata before committing.

The applet icon comes from [artwork/icon.svg](artwork/icon.svg). Render it with the system SVG loader.

```sh
/usr/bin/python3 - <<'PY'
import gi
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import GdkPixbuf
icon = GdkPixbuf.Pixbuf.new_from_file("artwork/icon.svg")
icon.savev("smart-tray@miknatr/files/smart-tray@miknatr/icon.png", "png", [], [])
PY
```

Use the UUID gettext domain, complete strings and `ngettext` for plurals. The upstream tool extracts metadata and settings as well as JavaScript. Regenerate the template from the standalone repository root using a separate upstream checkout. Install Cinnamon’s `cinnamon-xlet-makepot`, Python polib, intltool and gettext first.

Keep one [catalog](smart-tray@miknatr/files/smart-tray@miknatr/po/) per locale. Match the filename to the gettext language code, such as `pt.po` or `pt_BR.po`, and preserve the `%s` and `%d` placeholders. The local installer compiles all catalogs with `msgfmt`. With a custom `XDG_DATA_HOME`, it also installs copies in `~/.local/share/locale` for Cinnamon settings. Keep compiled files out of the submission. Run `tests/check.sh` to compare each catalog with the template and check installation, language headers and plural forms.

```sh
upstream=$(mktemp -d)
git clone --depth 1 --filter=blob:none --sparse https://github.com/linuxmint/cinnamon-spices-applets.git "$upstream"
git -C "$upstream" sparse-checkout set .github
"$upstream/cinnamon-spices-makepot" smart-tray@miknatr
git diff -- smart-tray@miknatr/files/smart-tray@miknatr/po
cp -R smart-tray@miknatr "$upstream/"
(cd "$upstream" && ./validate-spice smart-tray@miknatr)
```

Check the full upstream tree with `git -C "$upstream" ls-tree --name-only HEAD` before proposing a new UUID. A sparse working directory alone is insufficient. The review used [Spices revision 409a87c](https://github.com/linuxmint/cinnamon-spices-applets/tree/409a87c960aa71861275e169dc6f6e9eccbc7258). No existing applet used `smart-tray@miknatr`.

## Manual review notes

- **Submission rules.** Follow the [project structure](https://github.com/linuxmint/cinnamon-spices-applets/blob/master/README.md) and [contribution guide](https://github.com/linuxmint/cinnamon-spices-applets/blob/master/.github/CONTRIBUTING.md). Use one applet per change and prefix both the commit and pull request titles with `Smart Tray: `. The runtime is self-contained. There are no downloads, shell commands, compiled translations, background updater or external installation links in the submission.
- **Validator.** The [official script](https://github.com/linuxmint/cinnamon-spices-applets/blob/master/validate-spice) checks required files, the author field, the single folder under `files/`, ASCII metadata, the matching UUID, forbidden fields, a square icon and translation layout and syntax. It requires a screenshot. The 128 × 128 icon and 644 × 430 screenshot are project choices. Inspect assets, behavior and identifier uniqueness separately.
- **State and identification.** Runtime writes go through Cinnamon AppletSettings. For registered StatusNotifierItems matching an icon, the session bus supplies the PID. Async reads use the Linux cgroup, executable basename and, for launchers, short process name. No command lines, environments, process-root files or PID suffixes from titles are used. Missing information falls back to native names or temporary IDs. Flatpak recognition depends on identifying the scope in the cgroup. Some generic launchers may need their visibility set again. The only Steam checks are directory metadata queries under the standard per-user Steam roots for the matching numeric shortcut.
- **Lifecycle.** Following the [review guidance](https://github.com/linuxmint/cinnamon-spices-applets/blob/master/.github/copilot-instructions.md), external signals are tracked or explicitly disconnected. Removal cancels pending D-Bus and file work, timers and grabs. Entry identity and sequence checks reject late results. Cinnamon’s texture loader uses a handle check so stale results cannot replace a newer icon or access a destroyed holder.
- **Desktop integration.** XEmbed depends on Cinnamon’s status icon dispatcher and the stock tray’s `global.trayReloading` flag. Cinnamon retains the X11 selection across applet changes. The flag tells System Tray to reuse that manager, including when its addition precedes Smart Tray’s settings callback. Smart Tray delivers paired XEmbed button events on release so the client can open a menu without a desktop-wide modal grab. App menus rely on the popup manager’s private `_ungrab` and `_grab` methods. If unavailable, Smart Tray closes the popup. These interfaces merit retesting on new Cinnamon versions. No Cinnamon handlers, prototypes or keybindings are replaced.
- **Module loading.** Cinnamon 6.8 uses the native per-extension importer. On 6.6 the injected loader is needed to invalidate local modules during an upgrade. The directory importer can keep the old module in memory across reloads. The integration tests mark the loaded drag class and assert that reinstallation replaces it.
- **Test environment.** The minimum Cinnamon version is 6.6. The 6.6.9 runs used Linux Mint 22.3. The 6.8.7 runs used an isolated Cinnamon process with Muffin 6.8.9, CJS 140.3 and matching libraries extracted from Linux Mint and Ubuntu packages on the same host. Both versions ran under Xvfb at 1× and 2× on X11 and in nested Wayland with a single display and with two displays at different scales. This covers the shell, without testing a full distribution upgrade.
- **Additional X11 checks.** Separate 2× sessions on both versions tested CopyQ, a minimal Electron tray client and a PyQt client in a Flatpak sandbox. The popup menus opened and the icons returned after reloading the applet. The anonymous Electron item stayed temporary. The Flatpak test exercised the name fallback without a desktop-managed Flatpak scope. These clients are separate from the automated suite.
- **Installation and Wayland checks.** In a temporary profile, Cinnamon’s Spices manager installed the applet from a local folder, compiled all 19 catalogs and installed an update. A separate GTK client using the Wayland backend with no X11 display received clicks on its XApp icon in the panel and grid on both virtual displays. These checks used the local package and a nested compositor. The online catalog and physical Wayland displays remain untested.
- **Human checks before submission.** Review the complete applet, image and attribution. Repeat input and menu checks with real applications, including Battle.net via Steam and Proton at 2×, and check XApp pointer input in a native Wayland session. Check other themes, monitor configurations and Cinnamon versions before expanding compatibility claims. Refresh upstream guidance and run the current validator again.

## Provenance

The original visibility model, XApp handling, app lookup, options and popup menu handoff derive from [Tray Overflow v2.1](https://github.com/electricar/tray-overflow/tree/v2.1) by electricar, commit `f9e7838ca12ed8968da3b6c8f996a81b798649a2`. Its source declares GPL-2.0-or-later. The license text matches the bundled copy. The original copyright notices remain in the derived modules.

The XApp renderer, recorder indicator and event handling follow Cinnamon’s [XApp Status Applet](https://github.com/linuxmint/cinnamon/tree/8e123101a08df2dffbc07ecc3503d09f8836f46f/files/usr/share/cinnamon/applets/xapp-status@cinnamon.org). The X11 dispatcher, icon ownership and forwarding follow [System Tray](https://github.com/linuxmint/cinnamon/tree/8e123101a08df2dffbc07ecc3503d09f8836f46f/files/usr/share/cinnamon/applets/systray@cinnamon.org). Cinnamon’s [copyright file](https://github.com/linuxmint/cinnamon/blob/8e123101a08df2dffbc07ecc3503d09f8836f46f/debian/copyright) lists GPL-2+ for these files.

The Smart Tray icon is original. The README captures show Cinnamon's Mint-Y-Dark-Aqua theme and Sele's `sele_ring_green.jpg` wallpaper from Linux Mint. The app icons come from the applications and installed icon themes, including Papirus's `slack-indicator.svg`. The applet uses the desktop’s symbolic icons at runtime and bundles no third-party theme or icon files.
