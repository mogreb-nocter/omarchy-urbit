# Lab — local development preview

Lab requires a local Omabit runner with `project-workspace-desks-v1` (Framework baseline: custom `6ba0f31`, not stock 0.6.1). The desktop receiver and saved sign-ins are separate. Use trusted disposable projects only. No publishing, production hosts or ship-route registry.

**Super+U → Lab** lists folders in `~/Work/Urbit` (or `URBIT_LAB`). Type to filter and select a project. Esc clears the query or returns to the previous selection. New app creates a private Git folder and asks before starting ships. CLI: `python3 -IB /path/to/lab.py new reading`, then `cd ~/Work/Urbit/reading`. The generated `./lab` uses the installed plugin unless `URBIT_LAB_TOOL` points at the candidate’s absolute `lab.py`.

- **Agent / Edit / Review** are available while ship status loads. Edit opens the Omarchy editor. Agent reads `omarchy-default-agent` each time and opens that tool in the project. A one-time notification explains the choice. No Lab prompt, auto-approval flags or fallback to Hermes. Local uses Omarchy’s local Pi route; otherwise Lab selects the CLI, not Omarchy’s account overrides. Check the tool’s active account, model and privacy settings before opening private work. None of these buttons boots ships.
- **Review** opens [Hunk](https://hunk.dev) in a terminal on everything since the last commit: staged, unstaged and new files. It follows further edits while open. If nothing has changed since, it shows the last commit instead. `omabit.manifest` is always left out, because older projects may have login codes in Git. Review needs `hunk` installed and changes nothing itself.
- **Start / Stop ships** runs `./lab up` or `./lab stop` for the pair. Stop asks first; Enter alone keeps the ships running. The menu warns below 8 GiB available memory or 40 GiB free disk. No automatic shutdown. Stops retain state. Shutting the computer down stops the ships too; Start works as usual afterwards, and first asks Omabit to settle the old containers. If only one ship is running, or the last start or stop did not finish, the menu says so and offers Stop, then Start. Pressing Start then acknowledges the failure to Omabit, which checks both ships and deletes no ship data. On the command line that is `./lab up --acknowledge`.
- **Omabit setup** opens permissions. Only the owner grants Create new desks and Commit to Clay on both members. Leave Publish blocked.
- **Push** writes to disposable check desks, then commits and activates the app on ~zod followed by ~nec. It is not atomic. `./lab check` alone also writes: it creates/updates the ~zod check desk and compiles Hoon. For agents using dbug the check rehearses `+on-load`; this does not exercise emitted effects. Both members use the same frozen source on push. Edits during a push wait for the next push.
- **Preview** asks which ship to look through, ~zod or ~nec, so you can see both sides of a shared feature. It verifies that ship's loopback identity and compares authenticated app bytes with `app/NAME/index.html`. If they differ it opens nothing and says to push first. The GPU-disabled Chromium window opens already signed in as the ship you chose: Lab gives it a session over a private pipe, never the login code, and nothing about the sign-in is written to disk. Each window has its own temporary profile, so both ships can be open side by side without sharing a sign-in, and anything the page keeps in the browser itself is gone when it closes; what the ship stores stays. This starter contract is not proof of application behavior.

`./lab status` distinguishes container state, verified identity and page readiness. A previously created project must be explicitly linked: run `./lab adopt`, verify the displayed folder, runner, workspace, generation and members, then type the command it prints only if correct. Copies cannot inherit the binding. New projects ignore `omabit.manifest` in Git but this does not erase existing history.

Start, Stop, Push and Preview keep going if the menu closes. Reopen the project to see the stage or the result. While ships are being checked or work is running, dimmed actions are unavailable and a press on them is forgotten, not saved for later.

If Omabit is missing or too old, the Lab tab says so and New app stays unavailable. Agent, Edit and Review still open existing projects.

## Smoke test

`./lab smoke` is a runtime check on both ships, not a compile check. It is
**Hello-only** for now: other projects are refused at preflight. It is never
automatic after `./lab push` and needs its own approval each time.

What it does (Hello pilot): snapshots `/entries`, `/inbox` and `/sends`; proves a
local add/delete on `~zod`; sends from `~nec` and requires a `pending` → `ok`
send record plus the entry in `~zod`'s Inbox; attempts a remotely targeted add
and requires the marker not to be applied; then Accept, a second delivery,
Decline, and a follow round-trip: `~zod` allows `~nec`, `~nec` follows and
receives the initial fact plus a live add, then `~zod` unallows and no further
updates arrive. Cleanup restores baseline. Eyre channels are single-ship, so
the cross-ship poke is refused before the agent sees it: the guard itself is
recorded as unverified.
Markers are `smoke-<run>-L/R/A/B/F/G`. On success, entries and Inbox return to
baseline and `~nec` keeps two `ok` send records — that residue is expected. The
page is not tested; preview separately.

Preflight refuses when push evidence is missing or stale for the current
source, a ship is down, or a previous smoke journal is unfinished. Runs write a
private atomic journal at `$XDG_STATE_HOME/urbit-lab/NAME/smoke-<run-id>.json`
with an intent recorded before each dispatch. Results: `pass` (exit 0), `failed`
(first failing step), `inconclusive` (missing evidence — do not retry blindly),
`uncertain` (transport), `refused` (preflight). `--json` prints one result
object.

- `./lab smoke --inspect` — read-only list of unfinished runs.
- `./lab smoke --cleanup <run-id>` — explicit, owner-approved cleanup of one
  interrupted run: re-observes live state and touches only that run's exact
  markers.

To add a scenario for another app: review the app's contracts first, reuse the
channel client and journal, and never copy Lab's authentication code. A
scenario for an unsupported project must refuse, not improvise.

## Interrupted operations

Do not resubmit. Choose **Recover** in the menu, or run `./lab recover`. It reads Omabit's record of the original request and never sends it again. **Working** means a Lab command still holds the project; wait for it. A resolved receipt is not permission to repeat an update. Compare both members before deciding on a new push. Never change a runner database to clear an uncertain operation. Receipts, binding, per-ship push progress and browser profiles are under `$XDG_STATE_HOME/urbit-lab/NAME` (default `~/.local/state/urbit-lab/NAME`). No automatic cleanup of historical receipts or browser profiles.

### If Recover stays blocked

Omabit has no record of the request, but Lab cannot rule out that it will still arrive. Lab clears the request by itself only when it was never sent, Omabit refused it, the project has since moved to a newer revision, or the computer has restarted since. Otherwise wait a minute and choose Recover again. If it stays blocked, restart the computer when convenient and choose Recover once more. Stopped ships are not proof that a Stop finished. Do not delete `pending.json`. A request saved by an older Lab lacks this evidence and may stay blocked; ask before going further.

## When a desk is stuck

Omabit sent a change to a ship and cannot tell whether it landed. The usual cause is an update that compiled but crashed while loading. Omabit then refuses every later change to that desk, and Lab stays blocked.

1. Do not push again, restart the ships to clear it, or edit Omabit's database.
2. Run `./lab status` and note what each ship reports. The other ship may already have the new version, or still have the old one.
3. Choose Recover once more. Omabit may have settled the operation since. If it is still unknown, Lab changes nothing.
4. Inspect the original operation in Omabit. Its number is in `pending.json`, under the folder named above. That file has no login codes; `omabit.manifest` does, so never share that one.
5. Your source files are safe. If these ships hold nothing you need, starting a new Lab project and copying `desks/` into it is the way forward. Lab has no command to force a stuck desk.
