# CLI Polish Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make `ttt` quieter, clearer and easier to drive from a terminal: no Ctrl-C trace, `-q`/`-v`, more `doctor` lines, list flags, many inputs for `classify`, bash completion, and a lighter Python start.

**Architecture:** `bin/ttt` (bash) keeps its two flag parsers; the first one gains the global flags. `bin/tiinylib.py` gains the shared pieces (`note`, `warn`, the exception hook, `VOICES`, request tracing). Completion is a new mode of `bin/tiiny-help.py`, which already holds every command's flags.

**Tech Stack:** bash, Python 3 standard library only. Tests are plain scripts against `tests/fakedevice.py`.

**Spec:** `docs/superpowers/specs/2026-12-23-cli-polish-design.md`

**Not in this plan:** the key cache (spec section "The key cache"). The owner approved the design "minus the key cache details". It gets its own plan after the owner's changes. `ttt key forget` and the cache age in `doctor` go with it.

## Global Constraints

- No new dependency. Python standard library and bash only.
- Golden rule: a commit changes tests or implementation, never both. Each task is: failing tests commit, then implementation commit.
- An existing test that pins text this plan changes moves in its own commit, before the implementation, and is seen failing.
- New cases go in one new file, `tests/test_cli_polish.py`, one group per task. It borrows the harness as `tests/test_model_state.py` does (`Home`, `check`, `FakeDevice`).
- Run one group: `python3 tests/test_cli_polish.py <group>`. Run the suite: each `tests/test_*.py` with `python3`, output to a file, read the tail. `tests/test_music_port.py` stops at a port-80 bind on this machine, with and without this branch.
- Every new flag is in `bin/tiiny-help.py`, in `usage()` of `bin/ttt` where it is global (40 columns), and in `docs/manual.md`. That documentation is part of the task that adds the flag.
- `-q` never hides an error, a warning or usage text, and never changes an exit status.
- No key, header value or request body in any `-v` line.
- Exit codes stay: 0 ok, 1 failed, 2 bad usage, 3 something is missing; 130 for Ctrl-C.
- The repository has a hygiene commit hook that refuses private names (host names, home config paths). Reword; never bypass it.
- Git through the jetsam tools (plan, read the echo, confirm).

## Review Focus

1. A payload that begins with `-q` or `-v` (`ttt say -- -v`): it must reach the command as text. Test in Task 2.
2. `-q` with a failing command: the cause must still print and the status must not change. Test in Task 2.
3. Ctrl-C during `-R`: the give-back must still run, and no trace prints. Test in Task 1.
4. `classify` with one item, also one `--file` or a bare pipe: output byte for byte as before this branch, with and without `--json`. Test in Task 5.
5. A Tab press with no device reachable and no vendor CLI: completion still answers, fast, and starts neither. Test in Task 6.

---

### Task 1: Ctrl-C and a closed pipe end quietly

**Files:**
- Modify: `bin/tiinylib.py` (hook, set at import), `bin/ttt` (trap), every `bin/tiiny-*.py` that `ttt` starts and that does not import `tiinylib` before its first slow call
- Test: `tests/test_cli_polish.py` group `interrupt`

**Interfaces:**
- Produces: `tiinylib.quiet_exit_hook(exc_type, exc, tb)`, installed as `sys.excepthook` at import. `KeyboardInterrupt` → no output, exit 130. `BrokenPipeError` → no output, exit 141. Any other type → the default hook.

- [ ] **Step 1: Write the failing tests.** Helper `interrupt(h, argv, env, dev)`: start `ttt` with `subprocess.Popen(..., start_new_session=True)`, wait until `dev.requests` is not empty, send `SIGINT` to the process group, return `(rc, out, err)`. Cases, each on `FakeDevice(running=[CHAT], delay=5)`:
  - `ttt prompt hi`, `ttt classify "Is it?" x` (device with `D3` running), `ttt decide q --option a --option b`, `ttt embed x`: `rc == 130`, `"Traceback" not in err`, `"KeyboardInterrupt" not in err`.
  - `ttt -R classify "Is it?" x` on `full(D3)` (chat model displaced): after the interrupt, `dev.running == [CHAT]`.
  - Closed pipe: run `ttt models --aliases | head -1` through `sh -c` with `set -o pipefail` off; `"BrokenPipeError" not in err` and `"Traceback" not in err`.
- [ ] **Step 2: Run** `python3 tests/test_cli_polish.py interrupt`. Expected: the commands that do not go through `tiinylib.run` fail on `"Traceback"`.
- [ ] **Step 3: Commit the tests.**
- [ ] **Step 4: Implement** the hook in `tiinylib`; `trap 'exit 130' INT` in `bin/ttt` after the existing `set -euo pipefail` (keep the existing EXIT traps working: check each `trap` in the file). Remove the two `except KeyboardInterrupt: sys.exit(130)` arms only if the tests stay green without them.
- [ ] **Step 5: Run** the group, then the suite. Expected: group all pass; suite as before.
- [ ] **Step 6: Commit.**

### Task 2: `-q` and `-v`

**Files:**
- Modify: `bin/ttt` (first parser, `note`/`warn` functions, each notice line), `bin/tiinylib.py` (`note`, `warn`, tracing in `Device.fetch`, each notice line), other `bin/tiiny-*.py` with notice lines, `bin/tiiny-help.py` (`COMMON`), `deploy/ttt.config.example`, `docs/manual.md`
- Test: `tests/test_cli_polish.py` groups `quiet`, `verbose`

**Interfaces:**
- Produces, Python: `tiinylib.flag_env(name) -> bool` (the `TTT_RESTORE` rule: `1 true yes on` / `0 false no off` / empty; else `DeviceError("<NAME> must be 1 or 0, not '…'", "config")`; `restore_wanted()` calls it). `tiinylib.note(text)`: stderr unless `flag_env("TTT_QUIET")`. `tiinylib.warn(text)`: stderr always. `tiinylib.trace(text)`: stderr as `ttt: <text>` only if `flag_env("TTT_VERBOSE")`.
- Produces, bash: `note "text"`, `warn "text"`; after the config file loads, `TTT_QUIET` and `TTT_VERBOSE` are normalised to `1` or `0` by the same rule, with exit 2 and the same message for a bad value.
- First parser: `-q|--quiet` → `export TTT_QUIET=1`; `-v|--verbose` → `export TTT_VERBOSE=1`; `--` → drop it, append the rest unchanged, stop.
- Sorting rule (spec): notice = progress or confirmation for a command that still succeeds; warning = the result can differ from the request; all else is an error. Warnings named by the spec: "prompt is N chars", `--smart` with no reasoning model.
- `-v` lines, exact shapes: `ttt: device <name or -> at <addr>, key from <source>`; `ttt: model <id> (<role or "as given">)`; `ttt: <METHOD> <path> <status> <N> ms` (path without query string; status `-` when no answer).

- [ ] **Step 1: Write the failing tests.**
  - `quiet`: on `full(D3)`, `ttt classify "Is it?" x` has `"stays loaded"` in stderr; with `-q` first, with `-q` last, with `--quiet`, with `TTT_QUIET=1`, and with `TTT_QUIET=1` in a config file, stderr is empty and stdout is the same bytes as without. `TTT_QUIET=0 ttt …` against that config file shows the notice again. `TTT_QUIET=maybe` → exit 2 (bash) with `TTT_QUIET must be 1 or 0, not 'maybe'`.
  - `quiet`, errors stay: `ttt -q prompt hi` on `FakeDevice(installed=[TTS])` → same exit status and same stderr as without `-q`. `ttt -q image "<long prompt>"` still prints the "prompt is" warning (reuse the setup of the existing image tests).
  - `quiet`, payload: `ttt say -- -v --out o.wav` sends the text `-v` (read `dev.requests`); `ttt say -v x --out o.wav` treats `-v` as the flag.
  - `quiet`, vendor arm untouched: `ttt tiiny -q` passes `-q` to the vendor stub (`h.vendor_argv()`).
  - `verbose`: `ttt -v prompt hi` → stderr has a `ttt: device ` line, a line matching `^ttt: POST /v1/chat/completions 200 \d+ ms$`, and a `ttt: model ` line; `dev.key not in stderr`; stdout unchanged. `ttt -q -v prompt hi` → those lines present, no notice lines.
- [ ] **Step 2: Run** both groups. Expected: fail, `-q` and `-v` reach the commands as unknown arguments.
- [ ] **Step 3: Commit the tests.**
- [ ] **Step 4: Implement.** Sort every stderr line in `bin/ttt` and `bin/*.py` by the rule and route it through `note` or `warn`; leave errors as they are. Put the sorted list (file:line, text, class) in the commit message body, so a reviewer can check the judgment.
- [ ] **Step 5: Run** the groups, then the suite. Expected: all pass; existing cases that read notices from stderr still pass, since the default is unchanged.
- [ ] **Step 6: Document** (`COMMON` in `tiiny-help.py`, `usage()`, `deploy/ttt.config.example`, `docs/manual.md`), and **commit**.

### Task 3: `doctor` names the user, the unit and the hardware

**Files:**
- Modify: `bin/ttt` (the `doctor` arm; record how the unit was picked before `need_device`), `tests/fakedevice.py` (route), `bin/tiiny-help.py`, `docs/manual.md`
- Test: `tests/test_cli_polish.py` group `doctor`

**Interfaces:**
- Fake device: `GET /api/v1/sys/device_info` → `{"sn": "SN123", "device_model_name": "Pocket", "device_model_version": "1.0", …}`; `FakeDevice(info=False)` answers 404.
- Bash exports `TTT_PICKED_BY` before `need_device`: one of `-C`, `--device`, `TTT_DEVICE`, `the only one known`, `TIINY_HOST`.
- Test vendor stub (`Home` in `tests/test_device.py`): `auth info` prints `Username: tester` and `Email: t@example.invalid`.
- New lines, first in the output, made with the existing `line(label, text)`: `user` → the `Username:` value of `tiiny --config <vendor config> auth info` (30 s limit, output never echoed whole), or `unreadable` when there is no vendor config, no vendor CLI, a non-zero exit or no such line; `device` → `<unit name or address> (picked by <TTT_PICKED_BY>)`; `hardware` → `<device_model_name> <device_model_version>, serial <sn>` or `unreadable`; `key` → `from <key_source>`.

- [ ] **Step 1: Write the failing tests.** `ttt doctor` on a healthy fake unit: the four labels are present, in that order, before `name`; `user` holds `tester`; `example.invalid` is not in the output; `hardware` holds `Pocket 1.0, serial SN123`; `dev.key not in out`. With the legacy environment (no vendor config) or a vendor stub that exits 1: `user` says `unreadable` and the exit status does not change. With `-C <unit>`: `picked by -C`. With `--device`: `picked by --device`. With `FakeDevice(info=False)`: `hardware` says `unreadable` and the exit status equals the status without the new lines (0 on a healthy unit).
- [ ] **Step 2: Run** `python3 tests/test_cli_polish.py doctor`. Expected: fail, no such lines. (The fake route is test code and goes in this commit.)
- [ ] **Step 3: Commit the tests.**
- [ ] **Step 4: Implement** in the `doctor` heredoc, with a small `tiinylib` function beside `_vendor_key` for the account name.
- [ ] **Step 5: Run** the group and the suite; move any existing `doctor` case that pins the first line, as the constraints say.
- [ ] **Step 6: Document and commit.**

### Task 4: `--voice-list`, `--model-list`, `--engine-list`

**Files:**
- Modify: `bin/tiinylib.py` (`VOICES`, `model-list` CLI arm), `bin/ttt` (second parser, each command arm with `--model`, the voice and engine errors), `bin/tiiny-routes.py` (`classify --model-list`), `bin/tiiny-help.py`, `docs/manual.md`
- Test: `tests/test_cli_polish.py` group `lists`

**Interfaces:**
- `tiinylib.VOICES = ("F1", …, "F5", "M1", …, "M5")`; usage strings, help and the voice error take the names from it.
- `python tiinylib.py model-list <role>`: stdout, one line per model of `ROLES[role]` that is installed, in list order, then the user's aliases for that role. Not a terminal: the id only. A terminal: id, two spaces, `loaded` or `installed`. One notice at the end through `note`: `any installed model id is also accepted (see: ttt models --all)`.
- Role per command: `image`→`image`, `embed`→`embed`, `ocr`→`ocr`, `asr`→`asr`, `say`→`tts`, `music`→`music`, `rerank`→`rerank`, `classify`→`classify`.
- A list flag prints, exits 0, and runs nothing: no payload is needed and no model is loaded. `--voice-list` and `--engine-list` need no device.
- On a command without that choice (`ttt embed --voice-list`): exit 2, `ttt embed: no --voice here`.
- Errors that name the list: a refused voice ends with `(see --voice-list)`; a model that does not resolve ends with `(see --model-list)`; an unknown engine ends with `(see --engine-list)`.

- [ ] **Step 1: Write the failing tests.** `ttt say --voice-list` with no device reachable → exit 0, stdout is the ten voices, one per line. `ttt ocr --engine-list` → `tiiny\nrapidocr\n`. `ttt say --model-list`, `ttt embed --model-list`, `ttt classify --model-list` on a fake unit → the installed models of that role, no `/start` request (`dev.paths("/start") == []`), exit 0. `ttt embed --voice-list` → exit 2. `ttt say x --voice Z9 --out o.wav` on a unit that refuses the voice → stderr has `--voice-list`. `ttt embed x --model nosuch` → stderr has `--model-list`.
- [ ] **Step 2: Run** `python3 tests/test_cli_polish.py lists`. Expected: fail.
- [ ] **Step 3: Commit the tests.**
- [ ] **Step 4: Implement.**
- [ ] **Step 5: Run** the group and the suite.
- [ ] **Step 6: Document** (each command's entry names its list flag beside the flag it lists) **and commit.**

### Task 5: `classify` takes many inputs

**Files:**
- Modify: `bin/tiiny-routes.py` (`classify_args`, `classify`), `tests/fakedevice.py` (a way to refuse one item), `bin/tiiny-help.py`, `docs/manual.md`
- Test: `tests/test_cli_polish.py` group `many`

**Interfaces:**
- Arguments: `question`; `input` becomes `nargs="*"`; `--text` and `--file` become `action="append"`; new `--batch F`; new `--batch-format` with `choices=("lines", "jsonl", "yaml")`, default `lines`.
- Items, in order: each `--text`; each `--file` (the whole file, `-` is stdin); each item of `--batch` (`-` is stdin); each positional (`-` is stdin as one text). With no item at all and stdin not a terminal: stdin is one text, as today.
- `lines`: each non-empty line. `jsonl`: each non-empty line is a JSON string, or an object with a string `text`; anything else → `p.error("--batch line N: …")` (exit 2) before any request. `yaml`: split the batch at each line that is exactly `---` (after `rstrip`); each part, with the blank lines at its ends removed and inner line breaks kept, is one item; empty parts are skipped. No YAML parsing and no new dependency.
- More than one `-` → `p.error`. `--batch-format` without `--batch` → `p.error`.
- Each item is `(label, text)`: the label is the path for a `--file` item, else the text.
- Single form: exactly one item and no `--batch` → today's code path, unchanged.
- List form: one line per item, `<answer>\t<label>`, flushed per item. `<answer>` is the first line of today's output: `yes`/`no`; the choice label; the score as `%.2f`. A tab or newline inside a label prints as a space. With `--json`: one object per line, the device's answer object plus `"input": <text>` and, for a file item, `"file": <path>`.
- One `with d.lock(), d.borrowed(model):` around all items; one request per item.
- One item refused (an HTTP status from the device for that request, kind not in `auth`, `locked`, `unreachable`, `timeout`): stdout `ERROR\t<label>`, the cause on stderr through `warn`, go on, exit 1 at the end. A device failure of those kinds stops the run at once, exit 1.
- Fake device: `FakeDevice(bad_states=("poison",))` answers 400 to a `/v1/systemone` request whose `state` holds that word.

- [ ] **Step 1: Write the failing tests.** First pin today's bytes: one case runs `classify "Is it?" x`, `… --json`, `--file f` (a file of three lines), `--text x`, `-` and a bare pipe, and asserts stdout equals a constant copied from a run on `model-state` before any change; for the file and the pipe, the request's `state` is the whole text. Then: three positionals → three lines `yes\t…`/`no\t…` in input order, and exactly one `/start` on `full(D3)`; `--text a --text b` → two lines; `--file f --file g` → two lines labelled with the paths, each `state` a whole file; `--batch b` with three lines and a blank one → three lines; `--batch b` with one line → list form; `--batch -` reads stdin; `--batch b --batch-format jsonl` with a string line and a `{"text": …}` line → two items; `--batch b --batch-format yaml` with `one\nstill one\n---\n\n---\ntwo\n` → two items, the first `state` is `one\nstill one`, and its list label shows the line break as a space; a leading `---` line makes no empty item; a jsonl line `[1]` → exit 2, names line 1, and no `/v1/systemone` request; `--batch-format jsonl` alone → exit 2; `--file - --batch -` → exit 2; `--text a --file f --batch b z` → the order text, file, batch, positional; `--option` with two items → the label then tab; `--json` with a text and a file → two lines that parse, both with `"input"`, the second with `"file"`; `bad_states` on the middle of three → `ERROR\t…` in the middle, the third still answered, exit 1, the cause on stderr also under `-q`; a unit that stops answering → exit 1 and no `ERROR` lines.
- [ ] **Step 2: Run** `python3 tests/test_cli_polish.py many`. Expected: the pinning case passes, the rest fail in argparse.
- [ ] **Step 3: Commit the tests.**
- [ ] **Step 4: Implement.**
- [ ] **Step 5: Run** the group and the suite. Expected: no existing `classify` case changes.
- [ ] **Step 6: Document** (usage `ttt classify QUESTION [TEXT...]`, `--file` repeatable, `--batch`, `--batch-format` with its three formats and the note that `yaml` only splits at `---`, three examples) **and commit.**

### Task 6: bash completion

**Files:**
- Modify: `bin/tiiny-help.py` (`complete(words) -> list[str]`, `--complete` mode, `completion` and its script text), `bin/ttt` (`completion` and `__complete`, handled before the device is resolved), `deploy/` (install note), `docs/manual.md`
- Test: `tests/test_cli_polish.py` group `completion`

**Interfaces:**
- `ttt completion bash` prints the script; any other shell name → exit 2. The script defines `_ttt` and ends with `complete -F _ttt ttt`. `_ttt` calls `ttt __complete "${COMP_WORDS[@]:1:COMP_CWORD}"` and filters with `compgen -W`; when the only line is `__files__` it uses `compgen -f`, and `__dirs__` → `compgen -d`.
- `ttt __complete WORD…` (the last word is the one being typed, possibly empty) prints candidates, one per line, exit 0 always:
  - no command yet → the command names (the keys of `HELP`), and for a word that begins with `-`, the global flags `-C --config --device -R --restore --keep -q --quiet -v --verbose`;
  - the word before is `--device` → `known_devices()`; `-C` or `--config` → those names, then `__files__`;
  - the word before is a flag of this command whose value word in `HELP` is `FILE` → `__files__`; `DIR` → `__dirs__`; `--voice` → `VOICES`; `--engine` → `tiiny rapidocr`; `--model` → the role names and the user's aliases;
  - a word that begins with `-` → the flags of this command from `HELP` (both spellings of `-R, --restore`), plus its list flags, plus the global flags;
  - else, for a command whose usage names `FILE`, `IMAGE` or `AUDIO` → `__files__`; otherwise nothing.
- It reads local files only. `tiinylib` is imported only for device names, aliases and roles, and never resolves a key.

- [ ] **Step 1: Write the failing tests.** Run with an environment where the bridge is `no-bridge.invalid` and the vendor stub records every call (`h.vendor_argv()`). `__complete ""` → holds `ask`, `classify`, `state`; `__complete cl` → holds `classify`; `__complete say --v` → holds `--voice` and `--voice-list`; `__complete say --voice ""` → the ten voices; `__complete -C ""` with two registered units → both names and `__files__`; `__complete embed --model ""` → holds `embed`; `__complete ocr ""` → `__files__`; `__complete say --out ""` → `__files__`. After all of them: the vendor stub was never called. Each call returns in under 1 s. `ttt completion bash` → exit 0, and `bash -n` accepts the script; then in `bash -c`, source it, set `COMP_WORDS=(ttt say --voice "")`, `COMP_CWORD=3`, call `_ttt`, and `COMPREPLY` holds `F1`. `ttt completion zsh` → exit 2. Every flag that `render(cmd)` shows for `say` and `classify` is in `__complete <cmd> -`.
- [ ] **Step 2: Run** `python3 tests/test_cli_polish.py completion`. Expected: fail, unknown command.
- [ ] **Step 3: Commit the tests.**
- [ ] **Step 4: Implement.** In `bin/ttt` the two commands leave right after the interpreter is chosen, before the config file and `need_device`.
- [ ] **Step 5: Run** the group and the suite.
- [ ] **Step 6: Document** (`source <(ttt completion bash)`, help entry, `usage()`) **and commit.**

### Task 7: a lighter Python start

**Files:**
- Modify: `bin/tiinylib.py` (imports), `bin/ttt` only where a helper start repeats work
- Test: `tests/test_cli_polish.py` group `trim`

**Interfaces:**
- `import tiinylib` does not import `http.client`. The functions that send a request import it.

- [ ] **Step 1: Measure before.** Record, in the scratchpad, `python3 -X importtime -c 'import tiinylib'` (total and the five largest) and the count of Python starts for `ttt prompt hi`, `ttt say x --out o.wav` and `ttt classify q x` against the fake device (count with a `PY` wrapper stub or `strace -f -e execve`; say which).
- [ ] **Step 2: Write the failing test.** `python3 -c "import sys; sys.path.insert(0, 'bin'); import tiinylib; print('http.client' in sys.modules)"` prints `False`. `ttt __complete ""` and `tiinylib.py shell-env` (key in the environment) do not import it either: run each with `-X importtime` and assert `http.client` is absent from stderr.
- [ ] **Step 3: Run** `python3 tests/test_cli_polish.py trim`. Expected: fail, prints `True`. **Commit the test.**
- [ ] **Step 4: Implement.** Move `http.client`. Move another import only if the measurement shows 5 ms or more. Remove a repeated helper start only where the second start asks for what the first already returned.
- [ ] **Step 5: Run** the group and the suite. **Measure after**, same commands as Step 1.
- [ ] **Step 6: Commit**, with both tables in the message body. They also go in the PR description.

## After the last task

- One fresh review of the whole branch against this plan, the spec and the Review Focus list.
- The PR is stacked on `model-state` (PR #28). Opening it, and its base, is the owner's call at that point.
