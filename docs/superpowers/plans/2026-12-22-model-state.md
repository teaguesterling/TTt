# Model State Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A model that a `ttt` command loads stays loaded; `-R` restores the earlier set for one run; `ttt state save/load` returns to a saved set; chat commands load their role when no chat model is loaded.

**Architecture:** The restore choice is one environment variable, `TTT_RESTORE`, read inside `Device.borrowed()`. The global flag pre-parser at the top of `bin/ttt` turns `-R`/`--restore` into that variable, so every command gets the flag with no per-command parsing. Auto-load and `state` are new `Device` methods in `bin/tiinylib.py`, reached through its existing `_cli`.

**Tech Stack:** bash (`bin/ttt`), Python 3 standard library (`bin/tiinylib.py`), the script-style tests under `tests/` on `tests/fakedevice.py`.

**Spec:** `docs/superpowers/specs/2026-12-22-model-state-design.md`

## Global Constraints

- `bin/ttt` stays bash. No new dependency. Standard library only.
- Precedence: flag, then environment, then the ttt config file, then built-in default.
- `--keep` stays accepted and does nothing.
- Exit codes: 0 ok, 1 failed, 2 bad usage, 3 something missing.
- Chatter goes to stderr. stdout carries only the command's result.
- Golden rule: each task commits its failing tests first, then the implementation, as two commits (`test: …`, then `feat: …`). The existing history does the same.
- Tests are plain scripts: `python3 tests/<file>.py [group …]`. They borrow `Home`, `check` from `tests/test_device.py` and `FakeDevice` and the model constants from `tests/fakedevice.py`. Follow `tests/test_quiet_failures.py` for the shape.
- Commits go through jetsam `save` on a branch named `model-state`, not raw `git`.
- Text passed to `print` for the user goes through `printable()`.

## Review Focus

1. `ttt tiiny … -R`: everything after `tiiny` belongs to the vendor CLI. `-R` there must reach the vendor unchanged and must not set `TTT_RESTORE`. (Task 1)
2. A device name with `/` or `..` must not move the default state file outside the state directory. (Task 3)
3. A state file with CRLF line ends, trailing spaces, or the same id twice loads the same set as the clean file. (Task 3)
4. `ask` with no chat model loaded and no `fast` model installed fails with the existing "no fast model on …" message, exit 1, and starts nothing. (Task 2)
5. A job that fails after its model loaded, with no `-R`: the model stays loaded, the "device unloaded …" line still prints, and the job's own exit code is kept. (Task 1)

---

### Task 1: Keep by default, `-R` / `--restore`, `TTT_RESTORE`

**Files:**
- Create: `tests/test_model_state.py`
- Modify: `bin/tiinylib.py` (`Device.borrowed`, `Device._give_back`, about lines 545-580)
- Modify: `bin/ttt` (pre-parser, lines 14-26; the `--keep)` line in the flag parser; the two `borrowed(model, keep=…)` call sites in `image` and `music`)
- Modify (tests that pin give-back as the default; each moves to `-R`, nothing else changes):
  - `tests/test_music_port.py:71` (restore after music) and `:74-76` (`--keep` case: now asserts the default keeps and prints no `--keep` text)
  - `tests/test_new_routes.py:137-142` (classify gives the room back)
  - `tests/test_quiet_failures.py` group `gives_back` (embed, asr, say, rerank)
  - `tests/test_2b_fix.py:132`, `:136-137`, `:146`, `:166` (image restore, `--keep`, failed job, help text)

**Interfaces:**
- Produces: `Device.borrowed(model, restore=None)`. `restore=None` means `os.environ.get("TTT_RESTORE") == "1"`. The `keep` parameter is removed.
- Produces: `TTT_RESTORE=1` exported by `bin/ttt` when `-R` or `--restore` appears before or after the command name.

- [ ] **Step 1: Write the failing tests** in `tests/test_model_state.py`, group `keeps`. Use `FakeDevice(running=[CHAT], npu={…})` sized so the service model does not fit beside `CHAT` (copy the `TIGHT` sizing from `tests/test_2b_fix.py`).

  - `classify` twice, default: after run 1 `dev.running` holds the classify model and not `CHAT`; run 2 adds no `/start` request (`dev.paths("/start")` has the same length); stderr of run 1 has `the device unloaded` and `ttt load`.
  - `classify -R`, `-R classify`, `classify --restore`, and `TTT_RESTORE=1 classify`: afterwards `dev.running == [CHAT]`.
  - `TTT_RESTORE=1` in the config file (`TTT_CONFIG` pointing at a file with that line) equals the flag.
  - For each of `embed`, `asr`, `say`, `rerank`, `image`, `music`, `ocr`: with `-R` the run exits 0 and `CHAT` is loaded afterwards; without it the service model is loaded afterwards.
  - `image --keep` and `music --keep`: exit 0, same result as no flag.
  - Review Focus 1: `ttt tiiny models -R` writes `-R` to `h.tiiny_log`.
  - Review Focus 5: a `FakeDevice` whose job route fails (use `refuse`/`cut` as `tests/test_2b_fix.py:146` does): exit code is the job's, the service model stays loaded, stderr has `the device unloaded`.

- [ ] **Step 2: Run** `python3 tests/test_model_state.py keeps`. Expected: the default-keeps, `-R` and Focus checks fail; the `--keep` checks pass. Commit as `test: failing cases for keep-by-default and -R`.

- [ ] **Step 3: Implement.**
  - `borrowed(self, model, restore=None)` and `_give_back(self, borrowed, gone, chat, restore)`. With `restore` false, print `the device unloaded <models>` and then `<model> stays loaded. To get the rest back: <ttt load …; …>  (or run with -R)`. The restore branch is today's code, unchanged.
  - `bin/ttt` pre-parser: add `-R|--restore) export TTT_RESTORE=1; shift;;` above the `tiiny)` arm, so the existing `tiiny` break still protects vendor arguments.
  - `bin/ttt` flag parser: `--keep) shift;;`. Remove `KEEP` and the `keep=os.environ["KEEP"]…` arguments and the `KEEP=` environment hand-off at both call sites.

- [ ] **Step 4: Run** `python3 tests/test_model_state.py keeps`. Expected: every check passes.

- [ ] **Step 5: Move the pinned tests.** In each file listed above, add `-R` to the invocation whose assertion expects a reload, and change the `--keep` assertions to the new text. Do not change any assertion that still holds. Then run `python3 -m pytest tests -q`. Expected: all files pass. Commit as `feat: loaded models stay loaded; -R restores`, with one line per moved test in the body.

### Task 2: Chat commands load their role when no chat model is loaded

**Files:**
- Modify: `tests/test_model_state.py` (group `autoload`)
- Modify: `bin/tiinylib.py` (`Device.require_chat_model`, the `require-model` arm of `_cli`, a new `CHAT_ROLE` table beside `ROLES`)
- Modify: `bin/ttt` (`require_model()` at line 101 and its callers that know `$SMART`)
- Modify: `tests/test_quiet_failures.py` and `tests/test_device.py` only where a case asserts that a chat command fails with `NO_CHAT_MODEL`; list each in the commit body.

**Interfaces:**
- Produces: `CHAT_ROLE = {"code": "coder", "review": "coder"}`; any other command maps to `"fast"`.
- Produces: `Device.require_chat_model(role=None) -> str`. With `role=None` it behaves as today. With a role and no chat model loaded, it calls `self.ensure_chat_model(self.resolve_model(role))` and returns that id.
- Produces: `tiinylib.py require-model <cmd> [smart]`. The optional second word selects role `smart`.

- [ ] **Step 1: Write the failing tests**, group `autoload`, on `FakeDevice(running=[])` and on `FakeDevice(running=[TTS])`:
  - `ask hi`: exit 0, stdout is the fake reply, stderr has `loading`, and `dev.running` now holds the model `resolve_model("fast")` picks from `dev.installed`.
  - `code "x"` loads the `coder` pick; `ask --smart hi` loads the `smart` pick; `prompt hi` and `judge a b` load the `fast` pick.
  - `ask --smart hi` on `FakeDevice(running=[CHAT])`: no `/start` request; today's `note: --smart wants reasoning` line still prints.
  - Review Focus 4: `FakeDevice(running=[], installed=[TTS])`, `ask hi`: exit 1, stderr has `no fast model on`, no `/start` request.
  - `doctor` on `FakeDevice(running=[])` still exits 1 and still says `ttt load fast` (doctor loads nothing).

- [ ] **Step 2: Run** `python3 tests/test_model_state.py autoload`. Expected: the load checks fail with `no chat model loaded`. Commit as `test: failing cases for chat auto-load`.

- [ ] **Step 3: Implement** the three interfaces. In `bin/ttt`, `require_model` passes `smart` when `$SMART` is 1. Find every other caller with `rg -n 'require_chat_model|require-model|require_model' bin` and give each the command's role; `doctor` and `status` keep `role=None`. The `TTT_VIA_WOOLLAMA=1` path is not touched.

- [ ] **Step 4: Run** `python3 tests/test_model_state.py` and `python3 -m pytest tests -q`. Expected: all pass, after moving only the cases named in Files. Commit as `feat: chat commands load their role when none is loaded`.

### Task 3: `ttt state`, `ttt state save`, `ttt state load`

**Files:**
- Modify: `tests/test_model_state.py` (group `state`)
- Modify: `bin/tiinylib.py` (new `Device.state_file`, `Device.load_state`, a `state` arm in `_cli`)
- Modify: `bin/ttt` (an early exit beside the `classify` one at line 340: `if [ "$cmd" = state ]; then tlx "$HERE/tiinylib.py" state "$@"; fi`; one usage line under "Device")

**Interfaces:**
- Produces: `Device.state_file() -> str`: `${XDG_STATE_HOME:-~/.local/state}/ttt/<name>.models`, where `<name>` is `self.name or "default"` with every character outside `[A-Za-z0-9._-]` replaced by `_`, and a leading `.` replaced by `_`.
- Produces: `Device.load_state(ids: list[str]) -> tuple[list[str], list[str]]`, returning `(stopped, started)`. Under `self.lock()`: call `require_installed` for every id first; stop each running model not in `ids`; start each id not running, in list order, waiting with `chat_models` for a chat model and `running` otherwise (as `_give_back` does).
- CLI: `state` and `state save --out -` print the running ids, one per line, to stdout. `state save [--out FILE]` writes the file (creating the directory) and prints `saved N models to FILE` on stderr. `state load [FILE]` reads FILE, the default file, or stdin for `-`; prints `nothing to do` on stderr when both lists are empty. A missing file is exit 3 with the path named. An unknown subcommand is exit 2.
- File format: one id per line. Blank lines and `#` lines are ignored. Each line is stripped; a repeated id counts once.

- [ ] **Step 1: Write the failing tests**, group `state`:
  - `state` on `FakeDevice(running=[CHAT, TTS])` prints exactly those two lines.
  - `state save`, then `classify` (tight NPU, evicts `CHAT`), then `state load`: `sorted(dev.running)` equals the saved set; the classify model is stopped.
  - `state save --out F` writes F; `state load F` on a matching device prints `nothing to do`, exit 0, no `/start` or `/stop` request.
  - `state load F` where F names a model not in `dev.installed`: exit 3, the id is in stderr, no `/stop` request.
  - `state load` with no default file: exit 3, the path is in stderr.
  - Review Focus 2: with a unit named `../x` (set up as `tests/test_device.py` group `selection` names units), `state save` writes inside `$XDG_STATE_HOME/ttt/` and nowhere else.
  - Review Focus 3: a file with `\r\n` ends, trailing spaces and a repeated id loads the same set, with one `/start` per missing id.
  - `-C NAME state save` for two units writes two different files.

- [ ] **Step 2: Run** `python3 tests/test_model_state.py state`. Expected: every check fails (`state` is taken as an unknown command). Commit as `test: failing cases for ttt state`.

- [ ] **Step 3: Implement** the interfaces above.

- [ ] **Step 4: Run** `python3 tests/test_model_state.py` and `python3 -m pytest tests -q`. Expected: all pass. Commit as `feat: ttt state save and load`.

### Task 4: Help and docs

**Files:**
- Modify: `bin/ttt` (`usage()`: add `-R, --restore` under Options and `TTT_RESTORE` under Environment; keep every line within 40 columns)
- Modify: `bin/tiiny-help.py` (add `state`; remove `--keep` from `image` and `music`; add the `-R` line to each command that borrows a model; say in `ask`, `prompt`, `dialog`, `code`, `review`, `judge` which role loads when none is loaded)
- Modify: `docs/manual.md`, `docs/utilities.md`, `deploy/ttt.config.example` (add a commented `#TTT_RESTORE=1` with two lines of explanation)
- Modify: `tests/test_model_state.py` (group `help`)

- [ ] **Step 1: Write the failing tests**, group `help`: `ttt --help` contains `--restore` and `TTT_RESTORE` and no line longer than 40 columns; `ttt state --help` exits 0 and names `save` and `load`; `ttt image --help` and `ttt music --help` do not contain `--keep`; `ttt classify --help` contains `--restore`.

- [ ] **Step 2: Run** `python3 tests/test_model_state.py help`. Expected: fail. Commit as `test: failing cases for model-state help`.

- [ ] **Step 3: Write the help and docs.** In `docs/manual.md` add one section, "Which models stay loaded", with this example and the three rules (keep by default, `-R` for one run, `TTT_RESTORE=1` for always):

  ```
  ttt state save
  ttt classify "spam?" "win a prize"
  ttt classify "spam?" "meeting at 3"
  ttt state load
  ```

  Replace each existing mention of give-back or `--keep` in `docs/manual.md` and `docs/utilities.md` (find them with `rg -n -- '--keep|loaded again|gives? .*back' docs`).

- [ ] **Step 4: Run** `python3 -m pytest tests -q`. Expected: all pass. Commit as `docs: keep by default, -R, ttt state`.
