# Smart Tray

Keep frequently used apps on the panel and tuck the rest behind one arrow. Hidden icons stay hidden when their artwork or status changes. You can still click, right-click, double-click and scroll on them if the app supports those actions.

## Set up the panel

Open **Applets**. Remove **System Tray**, **XApp Status Applet** and **Tray Overflow** from the panel if present, then add **Smart Tray**. A second tray can take ownership of some icons. To switch back, remove Smart Tray and restore the two Cinnamon applets, or use Tray Overflow alongside System Tray on X11.

Smart Tray handles XApp status icons and, on X11, legacy XEmbed icons including Wine and Proton clients. The X11 tray is disabled on Wayland. Tested with Cinnamon 6.6.9 and 6.8.7 on X11 at 1× and 2×. A nested Wayland session was used to check XApp visibility and reloads.

## Organize your icons

- Click the arrow to open the hidden grid. Select **Manage icons** and toggle **Show on panel** for each app. Use **×** under **Not running** to forget its preference and position.
- With panel edit mode off, drag one icon onto another using the left button to swap them within the panel or grid. Drop on the arrow to hide an icon. Drag from the grid back onto the tray to pin it.
- New apps appear first. Returning apps recover their saved slots even if you moved other icons while they were away. Icons sharing an app identifier share its switch and position.
- Right-click the arrow for **All icons** and **Configure**. Choose the button, hidden count, hover delays, icon size, maximum columns and whether to hide new icons. Ctrl+right-click a panel icon to reach the applet menu.

For example, start with icons A, B and C in that order. Close B, drag A onto C, then reopen B. The order is now C, B, A.

Short menus fit their contents. Long lists and grids scroll within three quarters of the monitor height.

## Icon colors

Right-click the arrow and open **Configure → Icon colors**. Keep **Original colors** (the default), use grayscale on the panel only or apply it to the panel and grid. The applet can display any tray icon in grayscale, even if the app provides only a color version. If you rely on color to spot alerts, keep the original colors.

## Identification and privacy

Cinnamon stores app identifiers, visibility and order in applet settings. Smart Tray uses local tray properties, the session bus and limited Linux process information to recognize relayed icons. It checks standard Steam prefix locations for Battle.net when a matching Steam tray icon appears. An unidentified icon can appear as **Unnamed icon** while the app starts. Temporary identifiers are never saved. Optional diagnostics in Looking Glass omit app names and identifiers.

## Credits

Smart Tray builds on Tray Overflow 2.1, copyright © 2026 electricar, and Linux Mint Cinnamon’s XApp Status Applet and System Tray. Smart Tray combines both tray protocols, adds drag ordering and uses a separate management view. It keeps visibility under your control even when an icon changes.

Distributed under the GNU General Public License, version 2 or later. See LICENSE in the applet directory.
