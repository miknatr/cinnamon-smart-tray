#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-or-later
set -euo pipefail

migrate=
reload=false
for arg in "$@"; do
    case "$arg" in
        --migrate|--migrate-smart-tray)
            if [[ -n $migrate ]]; then
                echo 'Choose only one migration source.' >&2
                exit 2
            fi
            migrate=$arg ;;
        --reload) reload=true ;;
        *) echo "Usage: ./install.sh [--migrate | --migrate-smart-tray] [--reload]" >&2; exit 2 ;;
    esac
done

uuid=smart-tray@miknatr
src="$(dirname "$(realpath "${BASH_SOURCE[0]}")")/$uuid/files/$uuid"
data="${XDG_DATA_HOME:-$HOME/.local/share}"
dest="$data/cinnamon/applets/$uuid"
profiles="${XDG_CONFIG_HOME:-$HOME/.config}/cinnamon/spices"
profile="$profiles/$uuid/$uuid.json"
legacy_profiles="$HOME/.cinnamon/configs"

previous_smart_tray() {
    local directory id candidate found=
    for directory in "$profiles"/smart-tray@* "$legacy_profiles"/smart-tray@*; do
        id=${directory##*/}
        candidate="$directory/$id.json"
        [[ $id != "$uuid" && -f $candidate && -s $candidate ]] || continue
        if [[ -n $found ]]; then
            echo 'Multiple previous Smart Tray profiles found. Move the extra profiles aside before importing.' >&2
            return 1
        fi
        found=$candidate
    done
    if [[ -z $found ]]; then
        echo 'No previous Smart Tray profile found.' >&2
        return 1
    fi
    printf '%s\n' "$found"
}

install_translations() (
    shopt -s nullglob
    install -m 644 "$src/po/$uuid.pot" "$src"/po/*.po "$dest/po/"
    if ! command -v msgfmt >/dev/null; then
        echo 'msgfmt not found. Install gettext and rerun ./install.sh to enable translations.' >&2
        return
    fi

    compiled=$(mktemp)
    trap 'rm -f -- "$compiled"' EXIT
    for po in "$src"/po/*.po; do
        file=${po##*/}
        catalog="locale/${file%.po}/LC_MESSAGES/$uuid.mo"
        msgfmt --check -o "$compiled" "$po"
        install -Dm 644 "$compiled" "$data/$catalog"
        # Cinnamon's applet manager and settings always look in ~/.local/share/locale.
        if [[ ! "$data" -ef "$HOME/.local/share" ]]; then
            install -Dm 644 "$compiled" "$HOME/.local/share/$catalog"
        fi
    done
)

if [[ -L $dest ]]; then
    echo "The installation directory is a symbolic link. Move it aside first." >&2
    exit 1
fi
install -d "$dest/po"
install -m 644 "$src/"{*.js,*.json,stylesheet.css,icon.png,LICENSE} "$dest/"
install_translations
echo 'Installed Smart Tray.'

if [[ -n $migrate ]]; then
    legacy="$legacy_profiles/$uuid/$uuid.json"
    if [[ -e $profile || -L $profile || -e $legacy || -L $legacy ]]; then
        echo 'Keeping existing Smart Tray preferences.'
    else
        if [[ $migrate == --migrate-smart-tray ]]; then
            source_profile=$(previous_smart_tray)
        else
            source_profile="$profiles/tray-overflow@electricar/tray-overflow@electricar.json"
        fi
        if [[ -f $source_profile && -s $source_profile ]]; then
            # Publish the copy only if Cinnamon hasn't created a profile meanwhile.
            install -d "$profiles/$uuid"
            temp=$(mktemp "$profiles/$uuid/.import.XXXXXXXX")
            trap 'rm -f -- "$temp"' EXIT
            cat "$source_profile" > "$temp"
            ln -T "$temp" "$profile"
            echo 'Copied preferences. The original is unchanged.'
        else
            echo 'No Tray Overflow profile found.'
        fi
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
    echo 'In Applets, remove any previous tray applets before adding Smart Tray.'
    echo 'If already active, log out and back in or run ./install.sh --reload.'
fi
