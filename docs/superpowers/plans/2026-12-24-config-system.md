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
- **The config file is trusted like a shell start file (review F2, CISO ruling 2026-12-24).** A line with any environment name is exported, `PATH` and `LD_PRELOAD` too. This is the behaviour of today, kept; the manual says it in plain words. Whether to restrict the names is Teague's call; until he decides, they stay open.
- **A key is checked as a name before bash uses it (review F1).** The reader matches the whole key against the key grammar below before any `${!k}`, `${A[$k]}` or `[[ -v k ]]`. Another key gives a warning with the line number, and the line is not read. On main, pull request 37 adds this check to the loop of today; the new reader keeps it.
- No command of this plan contacts a device or prints a device key. ttt writes no secret to the file.
- Tests first, seen failing for the right reason, committed alone. A changed older expectation goes in its own commit with the reason.
- No private device name in the repo (the hygiene hook checks). Examples use `kitchen`.
- Public help text names the config directory as `$XDG_CONFIG_HOME/ttt`.

## Rulings of this plan against the design text

- **R1.** `ttt config list` shows the sources `environment`, `device NAME (line N)`, `file (line N)`. It shows no `flag` and no `default` row: a flag belongs to one run, and several defaults are picked at run time. `ttt config keys` gives the default in words. Cost if wrong: a person looks in `keys` for a default.
- **R2.** The `tools.` keys are not added here. Stage C2 of plan C adds them to the key table when it builds the code that reads them. A key with no effect would be a silent setting. Plan C is changed in this branch: every `ttt/tools` line now names the settings (review F5).
- **R3.** `ttt config set` with `-C NAME` needs a NAME that `ttt config` lists; another name is exit 2. `-C FILE` with `set`, `unset` is exit 2.
- **R4.** Under `TTT_VIA_WOOLLAMA=1` on `code`, `review`, `judge`, `decide`, the `model` setting has no effect (the router picks). It is a setting, not a flag, so it is not an error. The manual says so.
- **R6.** One reader, one set of rules, also for the `tools.` keys that stage C2 adds: an unknown key is a warning, and for a key given twice the later line wins. Plan C said exit 2 for both in its own file; plan C is changed in this branch (every `ttt/tools` line, review F5).
- **R7 (review F9).** A global flag before a command is refused by one guard in `bin/ttt`, before the early exits, when the command is not in that flag's list. So `ttt -m X config list`, `ttt -m X state`, `ttt -T x changes` are exit 2 with the message that the flag gives behind such a command. `classify` takes `--model` today and keeps it. `status`, `top`, `models` get the words as the vendor's. The `TTT_VIA_WOOLLAMA=1` guard knows `-m` as it knows `--model`.
- **R8 (review F10).** A flag with a value takes the next word, also when that word is `--`. `ttt -T -- ask hi` asks for a template named `--`: exit 2 from the lookup. `--` ends flag reading only where a flag could start.
- **R9 (review F11).** `ttt config set|unset` writes a device line only when `-C NAME` or `--device NAME` is on the command line (`TTT_PICKED_BY` is `-C` or `--device`). A device from `TTT_DEVICE` in the environment or from the file's default writes the general line. `get` and `list` show what a run gets, whatever picked the device.
- **R5.** `ttt -m X tiiny …` (a global flag before `tiiny`) is exit 2. After `ttt tiiny`, every word is the vendor's, as today.

## Review Focus

1. A value that looks like a flag or a command: `ttt -m prompt prompt hi` asks for a model named `prompt`; `ttt -T -- ask hi` is exit 2 (R8).
2. A config line with shell characters (`volume = $(id)`, backticks, `;`). Expected: the text is a value, never run.
3. `device.NAME.KEY` where NAME holds dots. Expected: the key grammar of Task 2 gives one reading, and `set` refuses a NAME that would make two.
4. `ttt config set` on a file that is a symbolic link, has no end-of-line at the end, or has CRLF lines. Expected: the link stays, other lines are byte-equal. `read()` of `tiiny-config.py` drops `\r` today (review F6): `set` and `unset` read and write with `newline=""`.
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
| `ttt -m X config list`, `ttt -m X state`, `ttt -T x changes`, `ttt --smart config` | exit 2, the flag's own message (R7); the helper is not started |
| `ttt -m X classify …` | as `ttt classify … --model X` today |
| `ttt -m X code hi` with `TTT_VIA_WOOLLAMA=1` | exit 2, the message names the variable, as `--model` gives |
| `ttt -T -- ask hi` | exit 2 from the template lookup (R8) |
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
- The device name for device keys, in the order of the code (`tiinylib.py:1084-1091`, review F4): `TTT_SELECT_CONFIG` when it is set; when it has a `/` or a `.json` ending it is a file, and then no device key applies, whatever `TTT_DEVICE` says. Else `TTT_DEVICE` from the flag or the environment. Else the `device` value of the file.
- The `device` value of the file (review F7): `device = NAME` and `TTT_DEVICE=NAME` are two forms of one key, and the later line wins, as for every key. Task 4 makes `tiiny-config.py` read it the same way.
- Key grammar (review F8). A plain key is a row of the key table. A device line is `device.NAME.KEY`, where KEY is the longest row of the key table that the line ends with, after a dot, and NAME is what stands between; NAME must be a device name as `tiiny-config.py` checks it. A device NAME is ambiguous when its last part after a dot is the first part of a dotted row (`image`, `ocr`, `load`, `say`, `embed`, `tts`, `asr`, `rerank`, `music`, `changes`): the reader warns and does not read such a line, and Task 4 refuses it in `set`.

- [ ] **Step 1: Failing tests:**

| Case | Expected |
|---|---|
| `volume = 40` and `ttt say --play hi` (the speaker stub of `test_config_volume`) | the volume is 40 |
| `TTT_VOLUME=40` (old line) | the same; no warning |
| `volume = 40` with `TTT_VOLUME=70` in the environment; with `--volume 90` | 70; 90 |
| `volume = 40`, `device.kitchen.volume = 20`; run with `-C kitchen`, with `--device kitchen`, with `device = kitchen` in the file, with no device | 20, 20, 20, 40 |
| `device.kitchen.volume = 20` and `-C ./file.json` | the general value |
| `device.my.unit.volume = 20` with `--device my.unit` | 20 |
| `device.kitchen.image.model = X` with `-C kitchen` | the image model setting is X (longest KEY) |
| `device.kitchen.image.model = X` with a device named `kitchen.image` | a warning with the line number; no effect (ambiguous NAME) |
| `-C kitchen --device other` with keys for both | the keys of `kitchen` (the order of the code) |
| `-C ./file.json` with `TTT_DEVICE=kitchen` in the environment | no device key applies |
| `device = a` then `TTT_DEVICE=b` in the file; the reverse order | `b`; `a` (the later line) |
| `x[$(touch MARK)]=1`, `a[0]=1`, `volume[$(touch MARK)] = 1` | no file MARK; a warning with the line number; the next line is read |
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
- Modify: `bin/ttt` (the block "--model on a command that asks the chat model", main line 644, which runs after the command's flag parser; and the `decide` early exit, main line 453), `bin/tiiny-decide.py`, `bin/tiinylib.py` (`require_installed`, main line 694: the message)
- Test: `tests/test_config_system.py` (group `model`)

**Interfaces:**
- Consumes: `TTT_DEFAULT_MODEL` from the reader of Task 2.
- Produces: `TTT_MODEL_SOURCE`, set to `the model setting of FILE` when the setting gave the model; `require_installed` names it in place of the `--model-list` hint.
- The place (review F3): the setting is applied where `-m` and `--smart` are known. For seven chat commands that is the block at main line 644: a chat command with no `MODEL_ARG`, no agent model and `SMART` not 1 takes `TTT_DEFAULT_MODEL` as `TTT_CHAT_MODEL`. That block stands before the list flags, so `--model-list` shows the setting's model first with no more code. `decide` leaves before the flag parser: `tiiny-decide.py` applies the same rule from its own `--model` and `--smart`, and the `--model-list` line of the early exit applies it by a scan of the words for `-m`, `--model`, `--model=…`, `--smart`.

- [ ] **Step 1: Failing tests:** on each of the eight chat commands, `model = CHAT2` in the file gives a request for CHAT2. Order cases, each on `ask` and on `decide`: `-m THINK` wins; an agent's `model:` wins; `--smart` wins; `TTT_DEFAULT_MODEL` in the environment wins over the file; `device.kitchen.model` wins over `model` with `-C kitchen`. `--model-list` on `prompt` and on `decide` puts the setting's model first; with `-m X` it puts X first. `ttt say hi`, `ttt embed hi`: the setting has no effect. With `TTT_VIA_WOOLLAMA=1` on `code`: no effect, exit code as without the setting (R4). `model = nope/nope`: exit 1, the message names the config file and the word `model`, and does not name `--model-list`.
- [ ] **Step 2:** See them fail; commit. **Step 3:** Implement. **Step 4:** Run the group, `test_shared_flags.py`, `test_options.py`, `test_decide.py`. Commit.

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
| `--device kitchen config set model X`; `TTT_DEVICE=kitchen` in the environment with `config set model X`; `device = kitchen` in the file with `config set model X` | the device line; the general line; the general line (R9) |
| `-C kitchen.image config set model X` | exit 2: the name is ambiguous for device keys (Task 2 grammar) |
| `ttt config default kitchen` on a file with `TTT_DEVICE=a` and `device = b` | one line `device = kitchen`; both old lines gone; `ttt config` marks kitchen |
| `ttt config` with `device = k` in the file and `TTT_DEVICE=k` in the shell; with `TTT_DEVICE=other` in the shell | no "shell wins" line; the line (from `TTT_CONFIG_SOURCES`, not from a compare of values) |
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

**Files:** `docs/manual.md` (a section "Settings"), `README.md`, `docs/index.md`, `deploy/ttt.config.example` (plain keys; old names in a note), plan C needs no more change (done with this plan's revision, R2, R6).

- [ ] **Step 1:** Write them, with a transcript of `ttt config set`, `list`, `get` from the test home. **Step 2:** `mkdocs build --strict`: exit 0. **Step 3:** Run every test file; record the count of each. **Step 4:** Commit, push, open the pull request, ask cos-oncall for a reviewer at the head.
