# Trust and sign-in


Review the receiver and Setup helper before granting access. Setup → Connect via Omabit → choose planet → check the local address and confirm Connect (requires Zenity). No action is needed if already connected. `python3 -IB connect.py --check` compares enrollment and receiver receipts without requesting sessions. Receipts are not proof of current authentication; verify by opening an app.

Omabit 0.6.0: use the saved desktop enrollment (`app-connect`), not automatic fleet address selection. Before approval match the configured ship, synced origin and enrollment ID, public `/~/host`, authenticated ship-status and reviewed app-plugins digest. Pin revision and digest on submission. After a timeout inspect `app-connection REQUEST_ID` and local receipt; never blindly retry. Use Omabit Application Connections for disconnection and reconciliation. After a receiver upgrade review the new files and digest before changing `TARGET` in connect.py. This UI helper is separate from the pinned receiver. The v1 receiver refuses other routes, identity mismatches and replacements. Disconnect via Omabit before changing origin, removing the launcher, or replacing a session. Close open app windows first. A v1 connection is not auto-renewing.


Omabit issues an independent **full owner** session per approved ship. The receiver stores it in Secret Service and keeps a nonsecret attempt journal in the state directory. Requires secret-tool, busctl, a private XDG runtime directory and /usr/lib/chromium/chromium. For approved launches a fresh temporary Chromium profile per app receives a session cookie via anonymous pipes after identity checks. This intentionally does not share browsing history, site preferences or local caches between apps or launches. Chromium cookies are host-, not port-scoped: use these windows only for trusted ship apps. Temporary directories normally disappear on close; an abrupt process kill can leave data in the runtime directory until logout. Unapproved launches retain the standalone per-ship profile. Disconnect before removal; purge does not revoke a session.

Only an exact saved HTTP IPv4 loopback origin with an explicit non-default port is accepted by Setup. Keep the tunnel and its endpoint under your control. A loopback address is not a guarantee of identity. Trust the local account, keyring, browser, plugins and every ship app you open. Do not use these windows for general browsing.

Do not attach unredacted diagnostics, receipts, addresses, cookies or config to public issues. Report sensitive findings privately to the maintainer.
