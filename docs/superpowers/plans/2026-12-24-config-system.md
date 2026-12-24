# Config System And Global Flags Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `-m`, `-T` and `--smart` work at any place on the line, and one settings file with general keys and device keys has commands to read and write it.

**Architecture:** `bin/ttt` moves a global flag that stands before the command to the place behind it, so each command's own parser reads it as today. The bash loop that reads `ttt/config` learns plain keys and `device.NAME.KEY` lines from one key table that the Python helper `bin/tiiny-config.py` reads too. The helper gets `list`, `get`, `set`, `unset`, `keys`.

**Tech Stack:** bash 5.2, Python 3 stdlib, the test style of `tests/` (plain scripts, `fakedevice.py`, `test_device.Home`).

**Spec:** `docs/superpowers/specs/2026-12-24-config-and-global-flags-design.md` (approved by Teague 2026-12-24, dialog answer "Approved, write the plan").

## Global Constraints

- No new dependency. No Python start is added to a run that is not `ttt config`.
- The order of values: flag, environment variable, device key, general key, built-in default.
- Every line that has an effect today keeps it: a line whose key is an environment name (`TTT_VOLUME=60`, `TIINY_HOST=…`) is exported as today, with no warning.
- No command of this plan contacts a device or prints a device key. ttt writes no secret to the file.
- Tests first, seen failing for the right reason, committed alone. A changed older expectation goes in its own commit with the reason.
- No private device name in the repo (the hygiene hook checks). Examples use `kitchen`.
- Public help text names the config directory as `$XDG_CONFIG_HOME/ttt`.

## Rulings of this plan against the design text

- **R1.** `ttt config list` shows the sources `environment`, `device NAME (line N)`, `file (line N)`. It shows no `flag` and no `default` row: a flag belongs to one run, and several defaults are picked at run time. `ttt config keys` gives the default in words. Cost if wrong: a person looks in `keys` for a default.
- **R2.** The `tools.` keys are not added here. Stage C2 of plan C adds them to the key table when it builds the code that reads them. A key with no effect would be a silent setting. This plan adds one line to plan C that says so.
- **R3.** `ttt config set` with `-C NAME` needs a NAME that `ttt config` lists; another name is exit 2. `-C FILE` with `set`, `unset` is exit 2.
- **R4.** Under `TTT_VIA_WOOLLAMA=1` on `code`, `review`, `judge`, `decide`, the `model` setting has no effect (the router picks). It is a setting, not a flag, so it is not an error. The manual says so.
- **R5.** `ttt -m X tiiny …` (a global flag before `tiiny`) is exit 2. After `ttt tiiny`, every word is the vendor's, as today.

## Review Focus

1. A value that looks like a flag or a command: `ttt -m prompt prompt hi`, `ttt -T -- ask hi`. The flag takes the next word; `--` ends flag reading.
2. A config line with shell characters (`volume = $(id)`, backticks, `;`). Expected: the text is a value, never run.
3. `device.NAME.KEY` where NAME holds dots (`device.my.unit.model`). Expected: the KEY is matched from the right against the key table.
4. `ttt config set` on a file that is a symbolic link, has no end-of-line at the end, or has CRLF lines. Expected: the link stays, other lines are byte-equal.
5. Two runs of `ttt config set` at one time. Expected: one of the two values, and a whole file (the write is one rename).

---

### Task 1: Global flags

**Files:**
- Modify: `bin/ttt` (global parser near line 33; the command flag parser near line 471; the guards), `bin/tiiny-decide.py` (`-m`), `bin/tiiny-help.py`
- Test: `tests/test_config_system.py` (new; group `flags`)

**Interfaces:**
- Produces: in the global parser, a flag of the set `-m ID`, `--model ID`, `--model=ID`, `--model-list`, `-T V`, `--template V`, `--template=V`, `--smart` that stands before the command word is moved to the end of the command's words (before a `--` mark, if one is there). `-m` is accepted wherever `--model` is.

- [ ] **Step 1: Failing tests** (fake device, `test_shared_flags.Unit` as the base):

| Case | Expected |
|---|---|
| `ttt -m CHAT2 prompt hi`, `ttt prompt -m CHAT2 hi`, `ttt prompt hi -m CHAT2`, `ttt --model=CHAT2 prompt hi` | exit 0; the request names CHAT2 |
| the same four forms on `ask`, `code`, `decide` | the request names CHAT2 |
| `ttt -T pantry ask rice`, `ttt --smart ask hi` | the template is filled; the smart role's model |
| `ttt --model-list prompt` | the chat models; no chat request |
| `ttt -m CHAT2 logs`, `ttt -T pantry load X`, `ttt --smart say hi` | exit 2, the same message as the flag behind the command gives today |
| `ttt -m` (no value), `ttt -m CHAT2` (no command) | exit 2, a `ttt:` message |
| `ttt -m X tiiny status` | exit 2 (R5) |
| `ttt tiiny run -m X`, `ttt status -m X`, `ttt models -T x` | the vendor stub gets the words unchanged (`h.tiiny_log`) |
| `ttt ask -- -m hi` | `-m hi` is text of the question |
| `ttt -m prompt prompt hi` | the model named `prompt` is asked for (exit 1, "not installed"); no traceback |
| `ttt image -m QIMG cat` | the image model, as `--model` does |

- [ ] **Step 2:** Run `python3 tests/test_config_system.py flags`. Expected: the first rows fail with "unknown" or usage messages; the vendor rows pass already. Commit the tests alone.
- [ ] **Step 3:** Implement. Global parser: collect the flags into `_late`, append behind the command. Command parser: `-m|--model`. `tiiny-decide.py`: `-m`. Help: `-m, --model ID` in `MODEL` and `CHATMODEL`; the closing help line names the global flags.
- [ ] **Step 4:** Run `tests/test_config_system.py`, `test_shared_flags.py`, `test_options.py`, `test_cli_polish.py`, `test_decide.py`. Expected: all pass. Commit.

### Task 2: The key table and the reader

**Files:**
- Create: `bin/config-keys.tsv`
- Modify: `bin/ttt` (the config loop near line 82)
- Test: `tests/test_config_system.py` (group `reader`)

**Interfaces:**
- Produces: `bin/config-keys.tsv`, one line for each key: `KEY<TAB>ENV<TAB>SCOPE<TAB>TYPE<TAB>HELP`. SCOPE is `any` or `general`. TYPE is `text`, `int` or `bool`. Rows: `device` (`TTT_DEVICE`, general); `model` (`TTT_DEFAULT_MODEL`); `quiet`, `verbose`, `restore` (bool); `volume`, `timeout`, `load.timeout` (int); `voice`, `say.lang`, `opener`, `ocr.engine`, `ocr.model`, `image.model`, `embed.model`, `tts.model`, `asr.model`, `rerank.model`, `music.model`, `changes.dir`. ENV for each is the name that the code reads today (`rg` it; do not guess).
- Produces (environment, for Task 4): `TTT_CONFIG_SOURCES`, lines `ENV<TAB>LINE<TAB>general|device NAME` for each value that the reader exported from the file.
- The device name for device keys: `TTT_DEVICE` (flag or environment), else `TTT_SELECT_CONFIG` when it has no `/` and no `.json` ending, else the `device` key of the file.

- [ ] **Step 1: Failing tests:**

| Case | Expected |
|---|---|
| `volume = 40` and `ttt say --play hi` (the speaker stub of `test_config_volume`) | the volume is 40 |
| `TTT_VOLUME=40` (old line) | the same; no warning |
| `volume = 40` with `TTT_VOLUME=70` in the environment; with `--volume 90` | 70; 90 |
| `volume = 40`, `device.kitchen.volume = 20`; run with `-C kitchen`, with `--device kitchen`, with `device = kitchen` in the file, with no device | 20, 20, 20, 40 |
| `device.kitchen.volume = 20` and `-C ./file.json` | the general value |
| `device.my.unit.volume = 20` with `--device my.unit` | 20 |
| `device.kitchen.device = x` | a warning that names the line; no effect |
| `volme = 40` | one warning on stderr with the line number; exit code of the command unchanged; `-q` does not hide it |
| `volume = $(touch MARK)`, a value with backticks | no file MARK; the command's own "not a number" message |
| `quiet = yes`, `quiet = maybe` | quiet; exit 2 with the message of today |
| `TIINY_HOST=…` line | exported as today (the fake device is reached through it) |
| a file with CRLF line ends; `volume=40` with no spaces; `volume = "40"` | 40 each |
| the same key twice in the file | the later line wins |

- [ ] **Step 2:** See them fail; commit the tests alone.
- [ ] **Step 3:** Implement: one pass over the file into two associative arrays (general, device), then for each row of the key table export ENV unless the environment has it. An upper-case key is exported as today. No `eval`, no word splitting of a value.
- [ ] **Step 4:** Run the group, `test_config_volume.py`, `test_device.py`, `test_cli_polish.py`. Measure the start time before and after: `for i in 1..20: ttt --help` with a 30-line config; record both numbers in the commit message. Expected: no Python start added. Commit.

### Task 3: The `model` setting

**Files:**
- Modify: `bin/ttt` (the model block near line 440), `bin/tiiny-decide.py` only if needed
- Test: `tests/test_config_system.py` (group `model`)

- [ ] **Step 1: Failing tests:** on each of the eight chat commands, `model = CHAT2` in the file gives a request for CHAT2. Order cases: `-m THINK` wins; an agent's `model:` wins; `--smart` wins; `TTT_DEFAULT_MODEL` in the environment wins over the file; `device.kitchen.model` wins over `model` with `-C kitchen`. `--model-list` puts the setting's model first. `ttt say hi`, `ttt embed hi`: the setting has no effect. With `TTT_VIA_WOOLLAMA=1` on `code`: no effect, exit code as without the setting (R4). `model = nope/nope`: exit 1, the message names the config file and the key.
- [ ] **Step 2:** See them fail; commit. **Step 3:** Implement: after the agent block, a chat command with no `-m`, no agent model and no `--smart` takes `TTT_DEFAULT_MODEL` as `TTT_CHAT_MODEL`. **Step 4:** Run the group, `test_shared_flags.py`, `test_options.py`, `test_decide.py`. Commit.

### Task 4: `ttt config list|get|set|unset|keys`

**Files:**
- Modify: `bin/tiiny-config.py`, `bin/tiiny-help.py`
- Test: `tests/test_config_system.py` (group `commands`)

**Interfaces:**
- Consumes: `bin/config-keys.tsv`, `TTT_CONFIG_SOURCES`, `TTT_CONFIG`, `TTT_SELECT_CONFIG`/`TTT_DEVICE`; `write()` of `tiiny-config.py` (atomic, keeps a symbolic link).

- [ ] **Step 1: Failing tests:**

| Case | Expected |
|---|---|
| `ttt config keys` | one line for each row of the key table, with the help text |
| `ttt config set volume 40` on no file; on a file with comments and other lines | the file has `volume = 40`; every other line byte-equal |
| `set` when `TTT_VOLUME=30` is in the file | that line is replaced by `volume = 40`; one line for the key remains |
| `ttt -C kitchen config set model X` (kitchen is known) | `device.kitchen.model = X` |
| `ttt -C nope config set model X`; `ttt -C ./f.json config set model X` | exit 2 (R3); file unchanged |
| `set volme 40`; `set volume loud`; `set quiet maybe`; `set device.kitchen.model X`; a value with a newline | exit 2; file unchanged |
| `set -C kitchen device x` | exit 2 (general key only) |
| `get volume` with a file value; with an environment value; with none; `get volme` | the value; the environment value; exit 1 and no output; exit 2 |
| `ttt -C kitchen config get volume` | the device value, else the general value |
| `unset volume`; `unset` of a key that is not set | the line is gone, others byte-equal; exit 0 with a note |
| `list` | each set key, value, source with the line number; an environment value is marked `environment`; a `device.NAME` line for an unknown NAME gives a warning |
| `set` while the environment has the key | exit 0 and a note that the environment wins |
| the file is a symbolic link; has no final newline; has CRLF | the link stays; the result is a valid file; other lines keep their ends |
| `ttt config`, `add`, `default`, `remove` | as today (`test_config_volume.py` passes unchanged) |
| the fake device after every case above | no request |
| Tab after `ttt config`; after `ttt config set`; `ttt config --help` | the five new words; the key names; the new usage lines |

- [ ] **Step 2:** See them fail; commit. **Step 3:** Implement. **Step 4:** Run the group, `test_config_volume.py`, `test_cli_polish.py`, `test_device.py`. Commit.

### Task 5: Documents

**Files:** `docs/manual.md` (a section "Settings"), `README.md`, `docs/index.md`, `deploy/ttt.config.example` (plain keys; old names in a note), `docs/superpowers/plans/2026-12-23-shared-flags.md` (one line: the `ttt/tools` file becomes `tools.` keys of the key table, R2).

- [ ] **Step 1:** Write them, with a transcript of `ttt config set`, `list`, `get` from the test home. **Step 2:** `mkdocs build --strict`: exit 0. **Step 3:** Run every test file; record the count of each. **Step 4:** Commit, push, open the pull request, ask cos-oncall for a reviewer at the head.
