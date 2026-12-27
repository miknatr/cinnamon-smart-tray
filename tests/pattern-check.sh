#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-or-later
set -euo pipefail
cd "$(dirname "$(realpath "${BASH_SOURCE[0]}")")/.."
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT

# Use the same scanner and rule files as Spices, without its GitHub API mode.
revision=f54e78132dda274254ab8cc5097386e79fa0c474
checksum=17f5e8a9396c34b8c1075807f603026a44abd49ae441f49ff81aa3ac26c7671e
curl -fsSL --retry 3 "https://codeload.github.com/linuxmint/github-actions/tar.gz/$revision" -o "$work/actions.tar.gz"
echo "$checksum  $work/actions.tar.gz" | sha256sum -c -
tar -xzf "$work/actions.tar.gz" -C "$work" --strip-components=1 "github-actions-$revision/pattern-checker"

# A new Spices PR adds the entire package, even when our latest commit is tiny.
mkdir "$work/empty"
git diff --no-index --no-color --no-ext-diff -- "$work/empty" smart-tray@miknatr > "$work/package.diff" || [[ $? == 1 ]]
/usr/bin/python3 -I - "$work" <<'PY'
import sys
from pathlib import Path

work = Path(sys.argv[1])
sys.path.insert(0, str(work / "pattern-checker"))
from pr_scanner import PatternChecker, parse_git_diff

checker = PatternChecker()
checker.load_config()
patches = parse_git_diff((work / "package.diff").read_text())
if not checker.config["patterns"] or not any(name.endswith("/applet.js") for name in patches):
    sys.exit("Missing rules or applet sources")
checker.check_files(patches)
if checker.findings:
    sys.exit(checker.format_terminal())
print("PASS: no Cinnamon Spices pattern matches")
PY
