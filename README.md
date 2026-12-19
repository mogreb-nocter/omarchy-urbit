# Urbit for Omarchy

**Super+U → choose a ship → open an app.** No detour through Landscape, no extra entries in Super+Space. This is an experimental desktop plugin, not a new Urbit client or a ship installer.

![Field Manual in Flexoki Light — a two-column index with Tlon selected](docs/screenshots/01-daily.png)

Built on **[Omabit by thelifeandtimes](https://github.com/thelifeandtimes/omabit)**. Its collector provides the saved ship connections, authenticated queries and optional application sign-in. [Omarchy](https://github.com/omacom/omarchy) provides the shell, styling and keyboard integration. This project connects those pieces; the apps themselves still run on [Urbit](https://urbit.org/).

## Why a separate key?

I wanted to check Tlon from the desktop I already use. A shortcut would work for one app, but which identity would it open? The grid puts the ship first, keeps each ship’s inventory separate and lets me switch without adding every app twice to my regular launcher.

## Omabit fleet (opt in)

Use [`setup --fleet`](docs/setup.md#fleet-discovery) to add running ships from your Omabit runners, even without a saved desktop login. **Setup → Fleet connections** opens Omabit’s own approval screen. Discovery never requests access. A remote runner’s localhost is not your desktop’s localhost.

## Three appearances, one shortcut

Choose **Setup → Appearance**. The launcher remembers your choice. **Field Manual** (above) is a two-column index with inverted selection. **Illustrated** pairs the grid with a monochrome planet. **Native** is the compact default for new installs.

| Illustrated | Native |
| --- | --- |
| ![Wireframe planet and six apps](docs/screenshots/02-dev.png) | ![Compact grid without a side panel](docs/screenshots/native.png) |

Offscreen QML renders with demo labels and no personal sigils. [How to choose artwork and add a local sigil](docs/appearance.md).

## Using it

| Key | Action |
| --- | --- |
| Super+U | Toggle the launcher |
| 1 / 2 | Select the first or second ship when search is empty |
| Tab / Shift+Tab | Cycle ships and Setup |
| Arrows | Move between apps. Up from the top row selects the tabs; Left/Right switches; Down returns. |
| Type | Filter the current tab |
| Enter | Open the selection or focus its existing window |
| Esc | Clear search, go back from Appearance, or dismiss |

**Experimental.** The original two-ship setup opened Tlon signed in on both ships. This sanitized distribution has its own receiver fingerprint; its login path was tested with synthetic credentials, not a fresh live grant. Lab is a disabled placeholder. No automatic background sync or renewal.

> **Before installing:** Omabit sign-in grants a separate **full web-owner session**, not permission for just one app. Review [security and sign-in](SECURITY.md). Do not install over an existing connection.

- [Installation, configuration, troubleshooting and removal](docs/setup.md)
- [How it works, tests and planned experiments](docs/development.md)
- [Release notes](CHANGELOG.md)

## Credits

An independent, AI-assisted personal project. Agents helped inspect upstream interfaces, prototype menus, implement and test the launcher. Human feedback shaped the two equal ship tabs, narrower grid and visible keyboard controls. Thanks to Omabit and Omarchy above, and to [Quickshell](https://quickshell.org/), [Hyprland](https://hypr.land/), [Nerd Fonts](https://www.nerdfonts.com/) and [Chromium](https://www.chromium.org/) for the underlying desktop tools. No affiliation or endorsement implied. [MIT](LICENSE) applies to this project, not to its dependencies.
