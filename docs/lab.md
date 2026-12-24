# Lab — local development preview

Lab requires a local Omabit runner with `project-workspace-desks-v1` (Framework baseline: custom `6ba0f31`, not stock 0.6.1). The desktop receiver and saved sign-ins are separate. Use trusted disposable projects only. No publishing, production hosts or ship-route registry.

**Super+U → Lab** lists folders in `~/Work/Urbit` (or `URBIT_LAB`). Type to filter and select a project. Esc clears the query or returns to the previous selection. New app creates a private Git folder and asks before starting ships. CLI: `python3 -IB /path/to/lab.py new reading`, then `cd ~/Work/Urbit/reading`. The generated `./lab` uses the installed plugin unless `URBIT_LAB_TOOL` points at the candidate’s absolute `lab.py`.

- **Agent / Edit** are available while ship status loads. Edit opens the Omarchy editor. Agent reads `omarchy-default-agent` each time and opens that tool in the project. A one-time notification explains the choice. No Lab prompt, auto-approval flags or fallback to Hermes. Local uses Omarchy’s local Pi route; otherwise Lab selects the CLI, not Omarchy’s account overrides. Check the tool’s active account, model and privacy settings before opening private work. Neither button boots ships.
- **Start / Stop ships** runs `./lab up` or `./lab stop` for the pair. The menu warns below 8 GiB available memory or 40 GiB free disk. No automatic shutdown. Stops retain state.
- **Omabit setup** opens permissions. Only the owner grants Create new desks and Commit to Clay on both members. Leave Publish blocked.
- **Push** writes to disposable check desks, then commits and activates the app on ~zod followed by ~nec. It is not atomic. `./lab check` alone also writes: it creates/updates the ~zod check desk and compiles Hoon. For agents using dbug the check rehearses `+on-load`; this does not exercise emitted effects. Both members use the same frozen source on push. Edits during a push wait for the next push.
- **Open** verifies the current ~zod loopback identity and compares authenticated app bytes with `app/NAME/index.html`. It opens an isolated GPU-disabled Chromium window; browser sign-in is separate and may be required. No copied cookie or automatic sign-in. This starter contract is not proof of application behavior.

`./lab status` distinguishes container state, verified identity and page readiness. A previously created project must be explicitly linked: run `./lab adopt`, verify the displayed folder, runner, workspace, generation and members, then type the command it prints only if correct. Copies cannot inherit the binding. New projects ignore `omabit.manifest` in Git but this does not erase existing history.

## Interrupted operations

Do not resubmit. Run `./lab status`, then `./lab recover` to read the saved operation ID. A missing or uncertain result remains blocked; inspect the original operation in Omabit. A resolved receipt is not permission to repeat an update. Compare both members before deciding on a new push. Never change a runner database to clear an uncertain operation. Receipts, binding, per-ship push progress and browser profiles are under `$XDG_STATE_HOME/urbit-lab/NAME` (default `~/.local/state/urbit-lab/NAME`). No automatic cleanup of historical receipts or browser profiles.
