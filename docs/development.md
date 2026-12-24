# From a key press to an app window

`UrbitApps.qml` is an Omarchy shell overlay, not a replacement desktop. The first text menu made identity and navigation harder to see. Three layouts share one keyboard handler and app model. Local bitmap icons avoid loading ship-supplied artwork in the shell.

`urbit_layer.py sync` asks Omabit to read `%docket /charges`. It resolves app sites and glob bases and writes `apps.json` and a reduced `ui.json` under the local state directory. Search works from that snapshot. Opening an app is separate: match the Chromium window class exactly and focus by Hyprland address, or start a window. Chromium can omit ports from classes, so distinct profiles matter.

With `fleet` enabled, `fleet.py` joins `inventory` observations to saved `runners`, then requests `app-ship-review` pinned to each runner ID and instance. Never use snapshot endpoints as desktop URLs. `connection_id` mirrors Omabit 0.6’s `collection.FleetConnectionID` for standalone instances. Its canonical field order matters. The first sync stages the binding and eligible origins so the v1 receiver can accept an explicitly approved session without a parent desktop enrollment. Subsequent syncs match `app-connections`, check `app-fleet-health`, then fetch `/~/scry/docket/charges.json` directly without proxies or redirects. Launch repeats health and receipt checks. Discovery and app launch call no fleet mutation CLI. Lab uses separate project operations.

`connect.py` is the interactive desktop approval helper. `application-connection.json` declares the receiver files. `receiver.py` checks the handoff, stores the session and handles reconciliation. `ship_window.py` uses a private pipe, not a debugging port. No AI service is involved at runtime.

## Lab boundary

Opening the launcher or switching tabs is local. Only the Lab tab can dispatch a fixed Lab tool; a ship app named `pair` stays an app. `omarchy-launch-terminal` passes an argv array, not an interpolated command. Omabit setup uses the installed monitor’s `setup` IPC entry. No new background process or cache of runners is needed. `lab.py` uses only the Python standard library and the installed Omabit CLIs. It is not imported by the receiver.

- Lab uses `omabit.manifest` and a single active CLI release per invocation. It pins local runner, canonical directory, workspace, generation and member identities. It never resolves a project through Fleet routes.
- Push freezes a private copy, compiles it separately, compares stage/commit digests, then updates the two members sequentially. See [recovery](lab.md#interrupted-operations).

## Verify without a ship

```bash
python3 -B -m unittest discover -s tests -v
bash -n dev-install.sh
/usr/lib/qt6/bin/qmlformat UrbitApps.qml >/dev/null
TMPDIR="${TMPDIR:-$XDG_RUNTIME_DIR}" bash tests/private.sh
```

The unit suite includes a synthetic fleet handoff through the real receipt journal and a loopback HTTP peer, docket sync, intercepted browser launch and reconciliation. It mocks the collector and key storage; it does not test real grants, remote TLS or Chromium. Use Node.js to exercise the QML refresh handlers (skipped without Node). The pin test checks source bytes against the reviewed constant; never update it just to make a test pass.

`tests/test_lab.py` intercepts Omabit and tests copied folders, changed sources, partial operations and recovery. `tests/test_grid.py` uses Node to exercise QML selection and dispatch with requests intercepted. Neither asserts live ship health.

The last test requires Linux, a writable private temporary directory, Chromium, `dbus-run-session`, `gnome-keyring-daemon` and `secret-tool`. It uses a disposable keyring, local synthetic server and headless browser. Do not run `tests/private.py` directly. No live owner grant is required.

## Development

Keep `main` usable. Work on a separate branch and use an isolated desktop profile for installations: a branch does not isolate the plugin directory. Review the diff and test before merging. Modifying a pinned file, including whitespace, changes the Omabit artifact digest. Review the complete receiver before comparing the isolated collector’s `app-plugins` output to `TARGET` in `connect.py`. Never auto-accept a new digest.

See [Appearance](appearance.md) for layout and identity settings. Future work: verify a real two-fake exchange, then test create → edit → commit → upgrade on a throwaway unpublished desk. Do not add a generic command box or an implicit permission grant.
