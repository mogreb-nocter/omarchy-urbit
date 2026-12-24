# Setup and recovery

Reference environment: Omarchy 4.6.1-1 on Hyprland with Quickshell, Omabit 0.6.0, Chromium 159.0.8154.58. Other versions may change shell APIs or window naming. Use a desktop user account, not root. Requires Python 3, Bash, a Nerd Font, `hyprctl`, `omarchy-shell` and Chromium. For optional sign-in see [security](../SECURITY.md).

1. Install [Omabit](https://github.com/thelifeandtimes/omabit) separately. For runner-managed ships see [Fleet discovery](#fleet-discovery) below. For desktop connections, enroll your ships and check that they respond through the saved desktop connections. Start with a development ship. Check Super+U is unused in your own bindings.
2. Inspect the source and install script. Use a **fresh** plugin directory. If you have a connected build, do not overwrite it. See [Lab-only update](#lab-only-update) for a matching 0.5.0 install; otherwise use [Upgrade or remove](#upgrade-or-remove).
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

## Fleet discovery

After reviewing and copying this build with `./dev-install.sh`, run:

```bash
python3 ~/.config/omarchy/plugins/berman.urbit/urbit_layer.py setup --fleet
```

If no instances are available on first setup, no shortcut is installed. Check runner access, start an eligible instance in Omabit and repeat the command above. If an active tab disappears during sync, selection moves to Setup; select a ship again. Same-name fleet tabs show a short profile suffix before the label so it stays visible during search. Check the full runner/instance label before typing.

This saves `"fleet": true`. On a fresh install the manual `ships` list starts empty; an existing list stays first. Setting `fleet` to `false` returns to desktop-only discovery (keep at least one desktop entry). Changing the list does **not** revoke access. This is a new receiver generation: disconnect and reconcile old sessions before upgrading, not after.

1. Open **Super+U**. Tab cycles through ship entries, Lab and Setup; the strip scrolls with selection. A tab includes the runner and instance to distinguish duplicate names. Stopped and identity-pending instances are excluded. Fleet does not query the separate project inventory. A runner may also report a project member in its snapshot; do not assume an app login works for it. Unavailable runners cannot supply current tabs. A partial sync reports problems but still publishes the other results.
2. If prompted, check **Ship URLs** in Omabit. SSH management does not forward a web service. Use a trusted registered public or Tailnet HTTPS DNS origin reachable from the desktop. Explicit non-default IPv4 HTTP loopback ports are supported only for a runner enrolled over a local Unix socket. No inferred LAN profiles, SSH forwards or changes to URLs. If the ship cannot be verified, check the running identity and runner capabilities (`ship-routes-v1` and `ship-route-code-v1`). **Sync apps** after any route changes, before connecting.
3. **Setup → Fleet connections** opens Omabit’s Application Connections. Choose the exact fleet instance and Urbit Launcher. Review the helper and URL choices before choosing **Allowed** and **Connect**. This is standing permission for full web-owner access, not a read-only docket grant. Use only trusted ships and routes. The separate **Connect via Omabit** action is for saved desktop connections.
4. Choose **Setup → Sync apps**. Fleet apps require an active, healthy grant and its matching receiver receipt. No browser-login fallback is used for fleet entries. On failure check Omabit’s recovery actions rather than repeatedly pressing Connect. **Diagnostics** reports discovery separately from successful app sync.

Desktop and fleet entries can appear together, but Omabit 0.6 does not allow concurrent desktop and fleet sessions for the same ship and plugin profile, even on different origins. Resolve any outstanding attempt in Application Connections before switching. Independent fleet bindings with the same ship name are distinct.

To retire access, close app windows, turn off Allowed, disconnect and reconcile in Omabit. This v1 helper does not automatically renew sessions.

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

## Lab-only update

Preview only. Do **not** run the fresh installer over a connected plugin. Validate a complete candidate under an isolated XDG configuration. Compare installed manifest, receiver, connection declaration, launcher helpers and receiver fingerprint with the reviewed baseline. A mismatch requires separate review; never rewrite pins or disconnect automatically.

Before an approved overlay-only update, back up the entire installed plugin outside the watched directory, including the GPU helper. Preserve receiver files, private identity art, launcher state, saved sessions and appearance. Review `lab.py`, `template/`, `launch.py`, art and translations together with QML. Roll back by restoring the matching previous overlay and assets from that backup, not by touching piers or credentials. Restoring UI files cannot reverse ship writes. See [recovery](lab.md#interrupted-operations).

## Visual-only upgrade (0.3.0 to 0.4.0 only)

Historical instructions only. Do not use this shortcut for fleet support or Lab.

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

Close app windows, disconnect and reconcile the existing launcher sessions in Omabit **before replacing the receiver or changing origins**. Confirm there are no unresolved attempts in Omabit Application Connections. The installer refuses any existing destination. Move the previous plugin intact outside the plugins directory only after reconciliation. Keep it as a backup. If installation fails, move the incomplete directory aside before retrying or restoring the backup. Restoring files does not restore revoked sessions. For an upgrade, review the new version, repeat installation and verify the new fingerprint before approving again.

To disable the overlay and remove its binding and hook, run `python3 ~/.config/omarchy/plugins/berman.urbit/urbit_layer.py remove`. This leaves the plugin files, config and backups. Optional `remove --purge` also deletes cached app lists and browser profile data. Neither command revokes a login, changes a fake project or clears the Lab journal.
