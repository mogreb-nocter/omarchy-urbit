#!/bin/bash
# Copy this checkout into the Omarchy plugin folder and validate it.
# A real copy, not a symlink: Omarchy refuses symlinks in plugin folders, and Omabit
# pins the exact files of a plugin it hands a sign-in to.
set -euo pipefail

src="$(cd "$(dirname "$0")" && pwd)"
dest="${XDG_CONFIG_HOME:-$HOME/.config}/omarchy/plugins/berman.urbit"

mkdir -p "$(dirname "$dest")"
if ! mkdir -- "$dest"; then
  printf '%s\n' 'Fresh plugin directory required. Close windows, disconnect and reconcile old sessions in Omabit, then move the previous plugin outside the plugins directory. See docs/setup.md.' >&2
  exit 1
fi
mkdir "$dest/i18n" "$dest/art"
install -m 644 "$src"/art/*.png "$dest/art/"
install -m 644 "$src/connect.py" "$src/launch.py" "$src/fleet.py" "$src/lab.py" "$dest/"
install -m 644 "$src/UrbitApps.qml" "$dest/UrbitApps.qml"
install -m 644 "$src/README.md" "$dest/"
install -m 755 "$src/urbit_layer.py" "$dest/"
install -m 644 "$src/i18n/en.json" "$dest/i18n/"

install -m 644 "$src/receiver.py" "$src/ship_window.py" "$dest/"
install -m 644 "$src/application-connection.json" "$dest/"
install -m 644 "$src/manifest.json" "$dest/"
cp -r "$src/template" "$dest/template"  # what Lab copies into a new app
omarchy plugin validate "$dest"
echo "installed: $dest"
echo "first time: python3 \"$dest/urbit_layer.py\" setup"