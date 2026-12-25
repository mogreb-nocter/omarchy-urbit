# Lab field guide · from folder to running app

**Goal:** open a project as quickly as you open an app. Keep code in ordinary files, durable data on the ship and the workbench in the desktop. The first useful milestone is to change the page and see your old data survive. Multiplayer is a separate test.

## Read the two screens

![Projects](screenshots/03-lab.png)

The first choice is **what** you are working on. Search filters immediately. New app is for a fresh local repository; Omabit setup is a deliberate exit to owner controls. Neither is a project. Selecting a project asks for status, not permission to boot or deploy.

![Workbench](screenshots/03-workbench.png)

The second choice is **what to do**. Agent opens the selected Omarchy coding tool in the project. Edit opens the files directly. Review shows what changed since the last commit. Push changes local ships, not Git. Preview checks the served page, then opens an isolated window as the ship you pick. Power acts on the pair and changes with observed state; unknown is not stopped. Esc returns to the previous query and selection. See [operations and recovery](lab.md) before touching a ship.

### Visual contract

- Use the same menu font, ink, background, spacing and keyboard handler as the ship tabs. Do not hardcode the colors from these pictures. Test a light theme too.
- Field Manual reads like an index: double border, thin dividers, square corners, inverted selection. Two columns put related verbs beside one another. One line holds project and status. Never render raw runner messages or a scrolling event log here.
- `art/plate-lab.png` is FIG. 03: two terminals and a shared cube. It describes the pair without needing a diagram in each tile. Draw new icons as monochrome 32 px alpha masks with stepped strokes; check them selected and unselected. Avoid emoji, gradients and new accent colors.
- Keep Native and Illustrated working. Drop the plate before crowding the controls. Try typing, arrows, Enter and Esc before testing the mouse. Review button order separately from the art.

## What runs where

| Term | Practical meaning |
|---|---|
| Project | Folder of source plus a private `omabit.manifest` describing a disposable network. Not a ship, not a desk. |
| Runner | Omabit service managing the pair. A running container does not prove its ship answers. |
| Ship | One persistent Urbit computer. The two fake identities have independent data, even with identical code. |
| Clay / desk | Versioned files on a ship / one named tree. A Clay commit is distinct from a Git commit. |
| Gall agent | Stateful Hoon program. A poke requests a change, a scry reads, a subscription streams updates. Check the caller, not just the page. |
| Eyre | Ship web server. A successful login or HTTP 200 alone proves neither correct content nor correct behavior. |

**Gall or Grubbery?** This starter owns its Gall code, data types, action conversion and HTML. Grubbery is a separate hosting and development workflow; use the installed Omabit app-development skill’s `references/grubbery.md` and its version requirements, not this desk recipe. In the tested build managed Grubbery did not accept these manifest members. General runner support is not target support. Do not switch networking models or bypass the manager to make it work. For this path use `references/gall.md` and the [starter instructions](../template/AGENTS.md).

## One change, end to end

1. In a trusted generated project inspect `desks/NAME/app/NAME/index.html`. Change a label first. This is local work. For a new action trace the page → `mar/NAME-action.hoon` → types in `sur/NAME.hoon` → `app/NAME.hoon`. Add a rejection case as well as a success case. Version saved data and convert older versions on load.
2. Check `./lab status` against the intended local pair. Stop on an unexpected runner, project, generation or identity. Only the owner can authorize power, adoption and grants. Never paste the manifest or raw observations. New projects exclude the manifest from Git; check older history separately.
3. With authorization, `./lab check` writes an inactive check desk. Push repeats the check; a separate check is useful for compiler errors but not mandatory. A broken inactive desk can be repaired without replacing the running app. A successful compile is not proof that old state loads.
4. With push approval, Lab freezes the source, checks both targets and rehearses eligible upgrades against their individual state. It then updates and verifies each member in order. A rehearsal cannot prove external effects. An edit during deployment belongs to the next push. Inspect `lab.py` functions `push`, `deploy`, `rehearse` and `summary` when reviewing these claims.
5. Confirm each member separately. For this starter compare authenticated page bytes, then test one real interaction in a fresh browser. Record a disposable marker before an update, verify it survives, remove just that marker and verify cleanup. Do not confuse independent copies with sharing. For multiplayer also test a remote operation, denial and duplicates.

![Starter after an update, before removing the test entry](screenshots/hello.png)

## When to stop

| Observation | Next safe move |
|---|---|
| Permission needed | Owner checks the named member in Omabit setup. No self-grants or publishing. |
| Stale binding or reused port | Reobserve identity. Never edit the binding or carry browser cookies across ports. |
| Compiler failure | Fix the indicated file locally. Check authorization before writing again. |
| Interrupted, uncertain, or mixed versions | Read status and the original receipt via `./lab recover`. Preserve evidence. Never retry blindly or delete lock/receipt files. |
| Runner reachable, page wrong | Check the intended desk, agent, route and bytes. Never label it working from infrastructure status. |

## Reference run and limits

Local preview, 2026-12-23: Omabit `6ba0f31`, capability `project-workspace-desks-v1`, Urbit `408k-2` base files ([MIT notice](../template/URBIT-LICENSE.txt)). The hello trial compiled 11 Hoon files. Both desks advanced from revision 2 to 3 via an offscreen launcher Push. A fresh Chromium session displayed the earlier entry plus the new counter on ~zod. The marker was removed and both lists verified empty. This did not exercise a schema change, a remote share, a coding model or a live desktop installation.

For clean captures, render the actual launcher card in an isolated Quickshell window at 2×. Use demo labels, no private plates and a helper restricted to listing and one status read. Disable detached launches. Wait for distinct list, filtered and reachable states before grabbing each frame; check the images are different. The desktop background is for local presentation; repository images are card crops. Screenshots are not deployment evidence.

For review start at [AGENTS.md](../AGENTS.md). For safe installation and reversal see [Setup](setup.md#lab-only-update).
