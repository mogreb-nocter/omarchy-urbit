# Appearance

Super+U → Setup → Appearance. Choose with arrows and Enter or click. Esc returns to Setup. Choosing a style returns to the first ship, or Setup if there are no ships. Lab has the same controls in all three layouts; its workstation illustration hides on narrow displays. One keyboard handler and one app model serve all layouts.

- Native: compact balanced bitmap grid, no side panel (default on fresh installs).
- Illustrated: three columns and a monochrome plate.
- Field Manual: two-column index with inverted selection and a double rule.

The preference lives in `$XDG_STATE_HOME/urbit-layer/appearance.txt` (normally `~/.local/state/urbit-layer/`), separate from connection data. One line: `native`, `illustrated` or `manual`. Colors use Omarchy menu roles. Missing preferences select Native. Unknown desks get the four-square icon.

Optional personal assets live in `identity/` alongside that file. `plates.json` maps a ship name including the tilde to `crescent` or `wire`. Supply a transparent alpha mask named after that exact ship with a `.png` extension for its sigil. Without a mapping, the generic crescent appears without a sigil. No generation or downloads. Keep these assets out of Git; a sigil identifies its owner.

For an existing connected build do not run the install script over it. The appearance change only needs `UrbitApps.qml` and the `art/` directory. Keep all receiver files unchanged. Save the old QML before replacing it; restoring that file restores the old interface.
