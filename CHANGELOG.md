# Changes

## 0.5.0 — Fleet discovery (unreleased)

- Optional Omabit runner inventory and independently approved fleet sessions. Thanks @wundrellama (#1).
- **New receiver for all installs**, even desktop only. Follow [upgrade instructions](docs/setup.md#upgrade-or-remove) before replacing files.
- Preserve identity across refreshes, tighten cache permissions and refuse in-place installation.

## 0.4.0 — Appearances

- Choose Native, Illustrated or Field Manual in Setup. Selection persists locally.
- Adds theme-tinted bitmap icons, static planet plates and optional private sigil masks. Check is now Diagnostics.
- The pinned receiver files (including the 0.3.0 plugin manifest) are unchanged. This is a UI-only release. For a connected build, follow the [visual-only upgrade](docs/setup.md#visual-only-upgrade) instead of running the installer.

## 0.3.0 — first public preview

- Replaces the initial text-menu prototype with a keyboard-driven overlay, peer ship tabs, search and Setup.
- Reads installed apps via Omabit and opens or focuses separate Chromium app windows.
- Adds optional independent owner sessions, origin checks and isolated browser tests.
- Publishes sanitized fixtures and screenshots with a distinct receiver fingerprint. Not an in-place upgrade for connected development builds.
