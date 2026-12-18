# Setup and recovery

Reference environment: Omarchy 4.6.1-1 on Hyprland with Quickshell, Omabit 0.6.0, Chromium 159.0.8154.58. Other versions may change shell APIs or window naming. Use a desktop user account, not root. Requires Python 3, Bash, a Nerd Font, `hyprctl`, `omarchy-shell` and Chromium. For optional sign-in see [security](../SECURITY.md).

1. Install [Omabit](https://github.com/thelifeandtimes/omabit) separately. Enroll your ships and check that they respond through the saved desktop connections. Start with a development ship. Check Super+U is unused in your own bindings.
2. Inspect the source and install script. Use a **fresh** plugin directory. If you have a connected build, do not overwrite it. See the upgrade procedure below.
3. From the checkout on a standard Omarchy desktop:

```bash
./dev-install.sh
launcher="$HOME/.config/omarchy/plugins/berman.urbit"
python3 "$launcher/urbit_layer.py" setup
python3 "$launcher/urbit_layer.py" doctor
```

The script copies and validates files. Setup creates missing config from Omabit enrollments, syncs the inventory, enables the overlay, writes a marked binding in `~/.config/hypr/bindings.lua` and installs `~/.config/omarchy/hooks/post-update.d/urbit-layer` for compatibility checks. Migration strips only the earlier generated menu block. Keep your own backups; launcher backups are under `~/.local/state/urbit-layer/backups/`.

4. Press Super+U. Check that your intended ship is selected. Try opening an app. Without an approved connection, use ordinary browser sign-in. Optional: **Setup → Connect via Omabit**. Check the identity and address before confirming.

![Setup actions](screenshots/04-setup.png)

## Customize

Edit `~/.config/urbit-layer/config.json` locally. Keep the generated ship names and enrollment settings. Order the `ships` array to set shortcuts and defaults. This example illustrates the format; replace the ship with one you control. `profile` is a unique local identifier; avoid `setup` and `lab`.

```json
{"version":1,"ships":[{"ship":"~sampel-palnet","profile":"daily","label":"Daily"}],"hide":["landscape"],"titles":{"hawk-s3":"Hawk S3"},"first":["groups"],"icons":{},"key":"SUPER + U"}
```

Use **Setup → Sync apps** after app or inventory changes. Run `setup` again for binding changes. Do not change a connected route in place.

## If something breaks

- **Missing apps:** check the enrollment in Omabit, sync, then run `doctor`. Only launchable docket entries appear. With multiple routes, set `enrollment` on that ship to the exact saved desktop enrollment name.
- **No overlay:** check `hyprctl configerrors`, key collisions and plugin enablement. `omarchy-shell shell rescanPlugins` can refresh discovery; loaded QML may remain cached until the next desktop session.
- **Sign-in mismatch or timeout:** stop and check Omabit Application Connections. Do not repeatedly approve or disable the fingerprint check.

## Visual-only upgrade

For a working 0.3.0 installation, use just the artwork and QML from the 0.4.0 checkout. This does not change Omabit’s pinned receiver or its manifest version. Close the launcher and run from the repository root:

```bash
(
  set -eu
  plugin="${XDG_CONFIG_HOME:-$HOME/.config}/omarchy/plugins/berman.urbit"
  test -f "$plugin/UrbitApps.qml"
  backup=$(mktemp -d "$HOME/urbit-ui-backup.XXXXXX")
  cp -p "$plugin/UrbitApps.qml" "$backup/"
  printf 'Backup: %s\n' "$backup"
  install -d "$plugin/art"
  install -m 644 art/*.png "$plugin/art/"
  install -m 644 UrbitApps.qml "$plugin/"
  omarchy plugin validate "$plugin"
)
```

If you still see the old menu, `omarchy restart shell` refreshes cached QML and briefly interrupts shell panels. Choose **Setup → Appearance**. To revert, restore the backed-up QML and refresh the shell. The old view ignores the new art and preference.

## Upgrade or remove

Close app windows, disconnect and reconcile the existing launcher sessions in Omabit **before replacing the receiver or changing origins**. Preserve a copy of the old plugin until revocation is confirmed. For an upgrade, review the new version, repeat installation and verify the new fingerprint before approving again.

To disable the overlay and remove its binding and hook, run `python3 ~/.config/omarchy/plugins/berman.urbit/urbit_layer.py remove`. This leaves the plugin files, config and backups. Optional `remove --purge` also deletes cached app lists and browser profile data. Neither command revokes a login.
