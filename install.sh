#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-or-later
set -euo pipefail

migrate=false
reload=false
for arg in "$@"; do
    case "$arg" in
        --migrate) migrate=true ;;
        --reload) reload=true ;;
        *) echo "Usage: ./install.sh [--migrate] [--reload]" >&2; exit 2 ;;
    esac
done

uuid=smart-tray@pl
src="$(dirname "$(realpath "${BASH_SOURCE[0]}")")/$uuid/files/$uuid"
dest="${XDG_DATA_HOME:-$HOME/.local/share}/cinnamon/applets/$uuid"
profiles="${XDG_CONFIG_HOME:-$HOME/.config}/cinnamon/spices"
profile="$profiles/$uuid/$uuid.json"
old=tray-overflow@electricar
source_profile="$profiles/$old/$old.json"

if [[ -L $dest ]]; then
    echo "The installation directory is a symbolic link. Move it aside first." >&2
    exit 1
fi
install -d "$dest/po"
install -m 644 "$src/"{*.js,*.json,stylesheet.css,icon.png,LICENSE} "$dest/"
install -m 644 "$src/po/$uuid.pot" "$dest/po/"
echo 'Installed Smart Tray.'

if $migrate && [[ -s $source_profile ]]; then
    legacy="$HOME/.cinnamon/configs/$uuid/$uuid.json"
    if [[ -e $profile || -L $profile || -e $legacy || -L $legacy ]]; then
        echo 'Keeping existing Smart Tray preferences.'
    else
        # Publish a complete copy only if Cinnamon has not created a profile meanwhile.
        install -d "$profiles/$uuid"
        temp=$(mktemp "$profiles/$uuid/.import.XXXXXXXX")
        trap 'rm -f -- "$temp"' EXIT
        cat "$source_profile" > "$temp"
        ln -T "$temp" "$profile"
        echo 'Copied Tray Overflow preferences. The original is unchanged.'
    fi
fi

if $reload && gsettings get org.cinnamon enabled-applets | grep -Eq ":!?$uuid:"; then
    if gdbus call --session --dest org.Cinnamon --object-path /org/Cinnamon \
            --method org.Cinnamon.ReloadXlet "$uuid" APPLET >/dev/null; then
        echo 'Requested a Smart Tray reload.'
    else
        echo 'Log out and back in to load the new version of Smart Tray.' >&2
    fi
else
    echo 'In Applets, replace System Tray, XApp Status Applet and Tray Overflow with Smart Tray.'
    echo 'If already active, log out and back in or run ./install.sh --reload.'
fi
