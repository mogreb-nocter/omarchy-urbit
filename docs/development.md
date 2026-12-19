# From a key press to an app window

`UrbitApps.qml` is an Omarchy shell overlay, not a replacement desktop. The first text menu made identity and navigation harder to see. Three layouts share one keyboard handler and app model. Local bitmap icons avoid loading ship-supplied artwork in the shell.

`urbit_layer.py sync` asks Omabit to read `%docket /charges`. It resolves app sites and glob bases and writes `apps.json` and a reduced `ui.json` under the local state directory. Search works from that snapshot. Opening an app is separate: match the Chromium window class exactly and focus by Hyprland address, or start a window. Chromium can omit ports from classes, so distinct profiles matter.

With `fleet` enabled, `fleet.py` joins `inventory` observations to saved `runners`, then requests `app-ship-review` pinned to each runner ID and instance. Never use snapshot endpoints as desktop URLs. `connection_id` mirrors Omabit 0.6’s `collection.FleetConnectionID` for standalone instances. Its canonical field order matters. The first sync stages the binding and eligible origins so the v1 receiver can accept an explicitly approved session without a parent desktop enrollment. Subsequent syncs match `app-connections`, check `app-fleet-health`, then fetch `/~/scry/docket/charges.json` directly without proxies or redirects. Launch repeats health and receipt checks. No fleet mutation CLI is called.

`connect.py` is the interactive desktop approval helper. `application-connection.json` declares the receiver files. `receiver.py` checks the handoff, stores the session and handles reconciliation. `ship_window.py` uses a private pipe, not a debugging port. No AI service is involved at runtime.

## Verify without a ship

```bash
python3 -B -m unittest discover -s tests -v
bash -n dev-install.sh
/usr/lib/qt6/bin/qmlformat UrbitApps.qml >/dev/null
TMPDIR="${TMPDIR:-$XDG_RUNTIME_DIR}" bash tests/private.sh
```

The unit suite includes a synthetic fleet handoff through the real receipt journal and a loopback HTTP peer, docket sync, intercepted browser launch and reconciliation. It mocks the collector and key storage; it does not test real grants, remote TLS or Chromium. Use Node.js to exercise the QML refresh handlers (skipped without Node). The pin test checks source bytes against the reviewed constant; never update it just to make a test pass.

The last test requires Linux, a writable private temporary directory, Chromium, `dbus-run-session`, `gnome-keyring-daemon` and `secret-tool`. It uses a disposable keyring, local synthetic server and headless browser. Do not run `tests/private.py` directly. No live owner grant is required.

## Development

Keep `main` usable. Work on a separate branch and use an isolated desktop profile for installations: a branch does not isolate the plugin directory. Review the diff and test before merging. Modifying a pinned file, including whitespace, changes the Omabit artifact digest. Review the complete receiver before comparing the isolated collector’s `app-plugins` output to `TARGET` in `connect.py`. Never auto-accept a new digest.

See [Appearance](appearance.md) for layout and identity settings. Later possibilities include better diagnostics and a disposable fake-ship workflow under Lab. These are ideas, not shipped features.
