# Model state: keep by default, restore on request

Date: 2026-12-22. Status: awaiting approval. First of four groups from the
2026-12-22 change list (this is item 10).

## Intent

`ttt classify` is slow because each run loads the classifier, then unloads it
and loads the evicted models again. Two full loads per call. Teague wants the
models a command loads to stay loaded, in every command, and a way to return
to an earlier state on request.

## Goals

- A command that loads a model leaves it loaded. A second run loads nothing.
- One flag gives the old give-back behaviour for one run.
- A saved state can be loaded again later.
- Every command works from any device state.

## Non-goals

- No change to the entry point. `bin/ttt` stays bash (decided 2026-12-22).
- No change to which model a role picks.
- No automatic save. `state save` runs only when asked.

## Anti-goals

- A command that quietly leaves the device unable to serve the next command.
- A restore that fails without the commands to finish it by hand.

## Approaches

| Approach | Trade-off |
|---|---|
| **A. Keep is the default; `-R` restores; `state save/load`** | Fast repeat runs. Chat commands must learn to load a model. **Picked.** |
| B. Restore stays the default; `--keep` on every command | Smallest change. `classify` stays slow until the user opts in each time. |
| C. Keep is the default; chat commands still fail with no chat model | Nothing is evicted by surprise. A `classify` run breaks the next `ask`. |

Teague picked A, with chat commands that auto-load their role.

## Design

### 1. Keep is the default (decided)

`Device.borrowed(model, restore=False)` replaces `keep=False`. When the device
unloaded models to fit `model`:

- default: `model` stays. One stderr line names what was unloaded and the
  `ttt load …` commands that bring it back.
- `restore=True`: today's path. Unload `model`, load the others again. A
  failed restore still prints the commands to finish it.

All nine `borrowed()` call sites take the same setting: `image`, `music`,
`embed`, `asr`, `say`, `rerank`, `classify`, `ocr`, `ask --librarian`.

### 2. `-R` / `--restore` and `TTT_RESTORE` (decided)

- `-R` and `--restore` are accepted by every command, before or after the
  command name. `classify` and `decide` parse their own flags, so they get the
  flag in their own parsers.
- `TTT_RESTORE=1` in the environment or in the ttt config file makes
  restore the default. Precedence follows the existing rule: flag, then
  environment, then file.
- `--keep` stays accepted and does nothing. Old scripts still run. (My call.)

### 3. Chat commands load their role when no chat model is loaded (decided)

Today `require_chat_model()` exits when no chat model is loaded. New rule:

| Command | Role loaded |
|---|---|
| `ask`, `prompt`, `dialog`, `judge`, `duckeye`, `decide` | `fast` |
| `code`, `review` | `coder` |
| any of the above with `--smart` | `smart` |

- It loads through `ensure_chat_model()`, under the device lock, with the
  existing "loading … on the device…" line on stderr.
- It loads only when **no** chat model is loaded. A loaded Instruct model with
  `--smart` keeps today's note and proceeds. (My call: smallest change.)
- If the role has no installed model, the command fails with today's message.

### 4. `ttt state save` and `ttt state load` (decided in outline)

```
ttt state save [--out FILE]     write the loaded model ids, one per line
ttt state load [FILE]           stop what is not listed, start what is
ttt state                       print the loaded model ids (same as save --out -)
```

- Default file: `${XDG_STATE_HOME:-~/.local/state}/ttt/<device name>.models`.
  (My call.) `-` means stdout for `save` and stdin for `load`.
- `load` holds the device lock. It stops first, then starts in file order.
  `#` lines and blank lines are ignored.
- A listed model that is not installed is an error named before anything is
  stopped. Exit 3.
- A model already loaded is left alone. A `load` that matches the device
  prints "nothing to do" and exits 0.

### 5. Docs

`docs/manual.md`, `docs/utilities.md`, `ttt --help`, `tiiny-help.py` and
`deploy/ttt.config.example` get the new default, `-R`, `TTT_RESTORE` and
`state`. The `--keep` text is removed from help.

## Tests

On the fake device (`tests/fakedevice.py`), written first and seen to fail:

- `classify` twice: the second run sends no load request.
- `classify -R`: the classifier is unloaded and the chat model is loaded again.
- `TTT_RESTORE=1` equals `-R`; `-R` on each of the nine commands is accepted.
- `ask` with no chat model loaded loads `fast`; with `--smart`, `smart`.
- `state save` then `classify` then `state load` returns the saved set.
- `state load` with a model that is not installed stops nothing, exits 3.
- Existing tests that pin the give-back default move to `-R`. That is a
  coordinated test change: each one is listed in the plan with its reason.

## Left to the builder

- Where the role table for step 3 lives (bash or `tiinylib.py`).
- The exact wording of the stderr lines.
- Whether `state` is its own helper file or a `tiinylib.py` subcommand.

## Risks

- A chat command can now evict a model. The "no room" notice already names
  the victim before the load; that stays.
- Scripts that relied on give-back see a different device state afterwards.
  `TTT_RESTORE=1` is the one-line way back.
