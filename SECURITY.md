# Trust and sign-in


## Saved desktop enrollments

Review the receiver and Setup helper before granting access. Setup → Connect via Omabit → choose planet → check the local address and confirm Connect (requires Zenity). No action is needed if already connected. `python3 -IB connect.py --check` compares enrollment and receiver receipts without requesting sessions. Receipts are not proof of current authentication; verify by opening an app.

Omabit 0.6.0: use the saved desktop enrollment (`app-connect`), not automatic fleet address selection. Before approval match the configured ship, synced origin and enrollment ID, public `/~/host`, authenticated ship-status and reviewed app-plugins digest. Pin revision and digest on submission. After a timeout inspect `app-connection REQUEST_ID` and local receipt; never blindly retry. Use Omabit Application Connections for disconnection and reconciliation. After a receiver upgrade review the new files and digest before changing `TARGET` in connect.py. This UI helper is separate from the pinned receiver. The v1 receiver refuses other routes, identity mismatches and replacements. Disconnect via Omabit before changing origin, removing the launcher, or replacing a session. Close open app windows first. A v1 connection is not auto-renewing.


Omabit issues an independent **full owner** session per approved ship. The receiver stores it in Secret Service and keeps a nonsecret attempt journal in the state directory. Requires secret-tool, busctl, a private XDG runtime directory and /usr/lib/chromium/chromium. For approved launches a fresh temporary Chromium profile per app receives a session cookie via anonymous pipes after identity checks. This intentionally does not share browsing history, site preferences or local caches between apps or launches. Chromium cookies are host-, not port-scoped: use these windows only for trusted ship apps. Temporary directories normally disappear on close; an abrupt process kill can leave data in the runtime directory until logout. Unapproved desktop launches retain the standalone per-ship profile. Disconnect before removal; purge does not revoke a session.

The original desktop Setup helper accepts only an exact saved HTTP IPv4 loopback origin with an explicit non-default port. Keep the tunnel and its endpoint under your control. A loopback address is not a guarantee of identity. Trust the local account, keyring, browser, plugins and every ship app you open. Do not use these windows for general browsing.

## Fleet connections

Fleet mode is opt-in and uses Omabit’s Application Connections pane, not the desktop approval helper. **Allowed** is standing permission for this ship incarnation and helper generation. **Connect** issues an independent full owner session. Turning off Allowed is not a logout; close windows and disconnect separately. Only enable routes you trust: Omabit can select among registered routes, and authenticated windows must not be used for unrelated browsing.

A fleet offer must match a synced connection ID (runner, instance, ship and pier continuity) and an enabled supported origin. This adds HTTPS DNS origins for public/Tailnet routes with normal certificate verification and Secure browser cookies. Local HTTP requires a matching Unix runner, not SSH. Sync and launch ask Omabit to verify the exact attempt revision, grant, installed artifact, current binding and network eligibility before using the local receipt. Health is checked at use, not continuously inside an already open window. The launcher does not request login codes, issue grants, start tunnels, change route settings or renew sessions. Discovery saves nonsecret ship and route metadata locally; do not publish it.

## Lab is separate from sign-in

Lab is trusted local code, not a sandbox. Only use trusted workspaces and synthetic data. Agent opens the configured coding CLI in the selected folder. Check its provider before sharing code. Editing does not require a runner. Check and Push write to disposable Gall desks. Start and Stop change local resources; neither revokes access or deletes data.

Lab uses the local Omabit operator CLI and bounded rootless container logs. Direct HTTP uses the observed loopback port, verifies the ship before and after login, disables proxies and redirects, and holds cookies in memory. Preview hands one disposable development ship's owner session to a private Chromium window over a pipe; the login code and session are not put in arguments, files or logs. It uses the same `ship_window.py` as saved ships but not their connections or keyring entries. Closing the window deletes its temporary profile; it does not end the session on the ship. Never publish a manifest or private receipts. Existing projects may already have login fields in Git history. See [Lab](docs/lab.md).
