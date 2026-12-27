#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-or-later
set -euo pipefail
cd "$(dirname "$(realpath "${BASH_SOURCE[0]}")")/.."
uuid=smart-tray@miknatr
src="$uuid/files/$uuid"
cmp LICENSE "$src/LICENSE"
for script in install.sh tests/*.sh; do bash -n "$script"; done
for script in "$src"/*.js; do node --check "$script"; done
/usr/bin/python3 - <<'PY'
import ast
import json
from pathlib import Path
from PIL import Image, ImageSequence

uuid = "smart-tray@miknatr"
package = Path(uuid)
src = package / "files" / uuid
assert list(src.parent.iterdir()) == [src]
assert not any(p.is_symlink() for p in package.rglob("*"))
assert json.loads((package / "info.json").read_text())["author"] == "miknatr"
metadata = json.loads((src / "metadata.json").read_text())
assert metadata["uuid"] == uuid and metadata["name"] == "Smart Tray"
assert metadata["cinnamon-version"] == ["6.6"]
assert metadata["max-instances"] == 1
schema = json.loads((src / "settings-schema.json").read_text())
colors = schema["icon-color-mode"]
assert colors["type"] == "combobox" and colors["default"] == "color"
assert set(colors["options"].values()) == {"color", "panel", "all"}
for key in ["hidden-list", "shown-list", "icon-order"]:
    assert schema[key] == {"type": "generic", "default": []}
for path in Path("tests").glob("*.py"):
    ast.parse(path.read_text(), filename=str(path))
for path in [src / "icon.png", package / "screenshot.png",
             Path("artwork/manage-icons.png"), Path("artwork/grayscale.png")]:
    with Image.open(path) as image:
        assert image.format == "PNG" and not image.info
        image.verify()
with Image.open("artwork/smart-tray.gif") as demo:
    assert demo.format == "GIF" and demo.is_animated and demo.info["loop"] == 0
    assert "comment" not in demo.info
    assert 15000 <= sum(frame.info["duration"] for frame in ImageSequence.Iterator(demo)) <= 20000
PY
xgettext "$src/po/$uuid.pot" -o /dev/null
for po in "$src"/po/*.po; do
    msgcmp "$po" "$src/po/$uuid.pot"
done

# No desktop required. Check both Smart Tray profile locations in a private home.
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
export HOME="$work" XDG_CONFIG_HOME="$work/config" XDG_DATA_HOME="$work/data"
export DBUS_SESSION_BUS_ADDRESS="unix:path=$work/no-bus" GSETTINGS_BACKEND=keyfile
profiles="$XDG_CONFIG_HOME/cinnamon/spices"
legacy="$HOME/.cinnamon/configs/$uuid/$uuid.json"
old="$profiles/tray-overflow@electricar/tray-overflow@electricar.json"
new="$profiles/$uuid/$uuid.json"
mkdir -p "$(dirname "$old")" "$(dirname "$legacy")"
echo '{"hidden-list":{"value":["sample"]}}' > "$old"
cp "$old" "$work/original"

# Without msgfmt the applet and translation sources should still install.
mkdir "$work/bin"
ln -s /usr/bin/{bash,dirname,install,realpath} "$work/bin/"
PATH="$work/bin" XDG_DATA_HOME='' ./install.sh 2>"$work/error"
grep -q msgfmt "$work/error"
diff -r "$src" "$HOME/.local/share/cinnamon/applets/$uuid"
[[ ! -e $HOME/.local/share/locale ]]

./install.sh
diff -r "$src" "$XDG_DATA_HOME/cinnamon/applets/$uuid"
/usr/bin/python3 - "$uuid" "$src/po" <<'PY'
import gettext
import os
import sys
from pathlib import Path

uuid = sys.argv[1]
locale = Path.home() / ".local/share/locale"
xdg_locale = Path(os.environ["XDG_DATA_HOME"]) / "locale"
for source in Path(sys.argv[2]).glob("*.po"):
    lang = source.stem
    path = Path(lang) / "LC_MESSAGES" / f"{uuid}.mo"
    assert (locale / path).read_bytes() == (xdg_locale / path).read_bytes(), lang
    with (locale / path).open("rb") as stream:
        catalog = gettext.GNUTranslations(stream)
    assert catalog.info()["language"] == lang, lang
    for n in (0, 1, 2, 4, 5, 11, 12, 21, 22, 101):
        count = catalog.ngettext("%d hidden icon", "%d hidden icons", n)
        assert str(n) in count % n, (lang, n, count)

ru = gettext.translation(uuid, locale, languages=["ru"])
assert ru.gettext("Manage icons") == "Управление значками"
assert ru.gettext("Icon size") == "Размер значка"
for counts, form in [
    ((1, 21), "скрытый значок"),
    ((2, 3, 4, 22), "скрытых значка"),
    ((0, 5, 11, 12, 14, 25), "скрытых значков"),
]:
    for n in counts:
        assert ru.ngettext("%d hidden icon", "%d hidden icons", n) % n == f"{n} {form}", n
PY

[[ ! -e $new ]]
echo '{}' > "$legacy"
./install.sh --migrate
[[ ! -e $new ]]
mv "$legacy" "$work/legacy"
./install.sh --migrate
cmp "$old" "$new"
[[ $(stat -c '%a' "$new") == 600 ]]
echo '{"icon-order":{"value":["first","second"]}}' > "$new"
cp "$new" "$work/current"
./install.sh --migrate
cmp "$new" "$work/current"
cmp "$old" "$work/original"

# An explicit UUID migration keeps all three lists and never guesses between profiles.
previous="$profiles/smart-tray@previous/smart-tray@previous.json"
other="$HOME/.cinnamon/configs/smart-tray@other/smart-tray@other.json"
mkdir -p "$(dirname "$previous")" "$(dirname "$other")"
cat > "$previous" <<'JSON'
{
    "hidden-list": {"value": ["chat"]},
    "shown-list": {"value": ["mail"]},
    "icon-order": {"value": ["mail", "chat"]}
}
JSON
cp "$previous" "$work/source"
./install.sh --migrate-smart-tray
cmp "$new" "$work/current"
mv "$new" "$work/existing"
cp "$previous" "$other"
if ./install.sh --migrate-smart-tray 2>"$work/error"; then exit 1; fi
grep -q 'Multiple previous Smart Tray profiles' "$work/error"
[[ ! -e $new ]]
mv "$other" "$work/other"
./install.sh --migrate-smart-tray
cmp "$new" "$work/source"
cmp "$previous" "$work/source"
[[ $(stat -c '%a' "$new") == 600 ]]
./install.sh --migrate
cmp "$new" "$work/source"
echo 'PASS: syntax, metadata, assets, local installation, translations, migration and preferences'
