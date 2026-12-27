#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-or-later
set -euo pipefail
cd "$(dirname "$(realpath "${BASH_SOURCE[0]}")")/.."
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT

# Use the same scanner and rule files as Spices, without its GitHub API mode.
revision=afae8d45735b1de9f93936ec668d4336e022a64e
checksum=a688321e83bb0611e1e595102cf9c9c19d269094878f67d6da3ab2ab7d371efb
curl -fsSL --retry 3 "https://codeload.github.com/linuxmint/github-actions/tar.gz/$revision" -o "$work/actions.tar.gz"
echo "$checksum  $work/actions.tar.gz" | sha256sum -c -
tar -xzf "$work/actions.tar.gz" -C "$work" --strip-components=1 "github-actions-$revision/pattern-checker"

# Force the scanner's local mode even in CI. A new Spices PR adds the whole folder.
test -s smart-tray@miknatr/files/smart-tray@miknatr/applet.js
env -u GITHUB_ACTIONS /usr/bin/python3 -I "$work/pattern-checker/pr_scanner.py" --path smart-tray@miknatr
