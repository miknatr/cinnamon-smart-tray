#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-or-later
set -euo pipefail
cd "$(dirname "$(realpath "${BASH_SOURCE[0]}")")/.."
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
mkdir -m 700 "$work/run" "$work/bin"
# Cinnamon normally calls pkill on a legacy indicator service during startup.
ln -s /usr/bin/true "$work/bin/pkill"
scale=${SCALE:-1}
[[ $scale == 1 || $scale == 2 ]]
screen="$((1280*scale))x$((800*scale))"
if [[ ${1:-} == --wayland-mixed ]]; then
    # Leave space for both Muffin outputs, including physical coordinates on 6.6.
    screen=3840x1200
fi
old="$work/.config/cinnamon/spices/tray-overflow@electricar"
# Cover the default data directory and a relocated Steam installation.
data="$work/.local/share"
if [[ $scale == 2 ]]; then data="$work/xdg-data"; fi
mkdir -p "$old" "$data/Steam/steamapps/compatdata/1234/pfx/drive_c/Program Files (x86)/Battle.net"
echo '{"hidden-list":{"value":["test-icon","inactive"]},"__md5__":"old"}' > "$old/tray-overflow@electricar.json"

# Discard every inherited desktop address before running even the first install.
env -i HOME="$work" PATH="$work/bin:$PATH" LANG=C.UTF-8 SCALE="$scale" \
    XDG_RUNTIME_DIR="$work/run" XDG_CONFIG_HOME="$work/.config" XDG_CACHE_HOME="$work/.cache" \
    XDG_DATA_HOME="$data" XDG_CURRENT_DESKTOP=X-Cinnamon XDG_SESSION_TYPE=x11 \
    GSETTINGS_BACKEND=keyfile GIO_USE_VFS=local GIO_USE_VOLUME_MONITOR=unix LIBGL_ALWAYS_SOFTWARE=1 NO_AT_BRIDGE=1 \
    __GLX_VENDOR_LIBRARY_NAME=mesa __EGL_VENDOR_LIBRARY_FILENAMES=/usr/share/glvnd/egl_vendor.d/50_mesa.json \
    xvfb-run -a -s "-screen 0 ${screen}x24 -nolisten tcp" \
    dbus-run-session -- /usr/bin/python3 -B tests/session.py "$@"
