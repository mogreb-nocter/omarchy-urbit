# __NAME__

An Urbit app. Two disposable development ships, `~zod` and `~nec`, run it on this machine.

## Loop

Review or edit `desks/__NAME__/` locally. Keep the private manifest out of Git and prompts. Editing is not permission to write to a ship.

- `./lab status` inspects the pair. Leave adoption and power decisions to the owner.
- Only when authorized, `./lab check` writes to a disposable check desk on ~zod and compiles Hoon. It is not read-only.
- With separate push approval, `./lab push` updates the two ships sequentially. Report each result. Do not retry interrupted writes; `./lab recover` reads the original receipt.

## Where things go

| File | Holds |
| --- | --- |
| `sur/__NAME__.hoon` | Types: what the app stores and accepts |
| `app/__NAME__.hoon` | The agent: state, actions, permissions |
| `mar/__NAME__-action.hoon` | JSON from the page into an action |
| `app/__NAME__/index.html` | The page at `/apps/__NAME__` |

`lib/` and the other `mar/` files are unmodified copies from urbit/urbit 408k-2 (MIT).

## Rules

- State outlives code. To change saved state, add `state-1` next to `state-0` and convert in `+on-load`. Never edit an old version.
- Every poke and subscription checks who is asking (`src.bowl`). Open access deliberately, one path at a time.
- Work only on this project's ships, only through `./lab`. No Dojo, raw HTTP writes or other ships.
- If `lab` says permission is needed, stop and tell the owner. Do not work around it.
- If `lab` says a desk is stuck, stop and tell the owner. Do not retry.
- Do not publish. The owner decides what reaches a real ship.
