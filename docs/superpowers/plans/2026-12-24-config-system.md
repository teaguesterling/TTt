# Config System And Global Flags Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `-m`, `-T` and `--smart` work at any place on the line, and one settings file with general keys and device keys has commands to read and write it.

**Architecture:** `bin/ttt` moves a global flag that stands before the command to the place behind it, so each command's own parser reads it as today. The bash loop that reads `ttt/config` learns plain keys and `device.NAME.KEY` lines from one key table that the Python helper `bin/tiiny-config.py` reads too. The helper gets `list`, `get`, `set`, `unset`, `keys`.

**Tech Stack:** bash 5.2, Python 3 stdlib, the test style of `tests/` (plain scripts, `fakedevice.py`, `test_device.Home`).

**Spec:** `docs/superpowers/specs/2026-12-24-config-and-global-flags-design.md` (approved by Teague 2026-12-24, dialog answer "Approved, write the plan").

## Global Constraints

- No new dependency. No Python start is added to a run that is not `ttt config`.
- The order of values: flag, environment variable, device key, general key, built-in default.
- A line whose key is an upper-case environment name (`TTT_VOLUME=60`, `TIINY_HOST=…`) is exported as today, with no warning. Three kinds of line lose an effect that they have on main, each with a warning (the manual lists them): a risky name that the environment does not hold already (a name that the environment holds, such as `PATH` and `IFS`, had no effect on main either, because the environment wins; here such a line only gets the warning); the first of two lines of one key; and a name that is not all upper-case and is no row of the key table (`http_proxy=x`, `Http_Proxy=x`, `TTT_volume=x` are exported on main; here each is an unknown key, ruling R10).
- **The config file is trusted like a shell start file (review F2, CISO ruling 2026-12-24).** A line with an environment name is exported, as today. Teague, 2026-12-24, dialog answer "Open, but warn on risky names": the names `PATH`, `BASH_ENV`, `ENV`, `IFS`, `PYTHONPATH`, `PYTHONSTARTUP` and every `LD_*` name are not read, and each gives a warning with the line number. The list is short and not complete; the manual says both things in plain words.
- **A key is checked as a name before bash uses it (review F1).** The reader matches the whole key against the key grammar of Task 2 (three forms) before any `${!k}`, `${A[$k]}` or `[[ -v k ]]`. Another key gives a warning with the line number, and the line is not read. Pull request 37 (merged, `35596be`) added this check to the loop of today; the new reader keeps it.
- **A key on two lines: the later line wins, with a warning** that names both line numbers (Teague, 2026-12-24, dialog answer "Later wins, and warn"). On main the first line wins, so a file with two lines of one name changes its meaning once; the manual says so. A key of TYPE `list` (stage C2) is the exception: every line counts, and there is no warning.
- No command of this plan contacts a device or prints a device key. ttt writes no secret to the file.
- Tests first, seen failing for the right reason, committed alone. A changed older expectation goes in its own commit with the reason.
- No private device name in the repo (the hygiene hook checks). Examples use `kitchen`.
- Public help text names the config directory as `$XDG_CONFIG_HOME/ttt`.

## Rulings of this plan against the design text

- **R1.** `ttt config list` shows the sources `environment`, `device NAME (line N)`, `file (line N)`. It shows no `flag` and no `default` row: a flag belongs to one run, and several defaults are picked at run time. `ttt config keys` gives the default in words. Cost if wrong: a person looks in `keys` for a default.
- **R2.** The `tools.` keys are not added here. Stage C2 of plan C adds them to the key table when it builds the code that reads them. A key with no effect would be a silent setting. Plan C is changed in this branch: every `ttt/tools` line now names the settings (review F5).
- **R3.** `ttt config set` with `-C NAME` needs a NAME that `ttt config` lists; another name is exit 2. `-C FILE` with `set`, `unset` is exit 2.
- **R4.** Under `TTT_VIA_WOOLLAMA=1` on `code`, `review`, `judge`, `decide`, the `model` setting has no effect (the router picks). It is a setting, not a flag, so it is not an error. The manual says so.
- **R6.** One reader, one set of rules, also for the `tools.` keys that stage C2 adds: an unknown key is a warning; a number key on two lines follows the duplicate rule (later wins, warning); `tools.pass` and `tools.deny` are TYPE `list`, where every line counts. Plan C said exit 2 in a file of its own; plan C and the design are changed in this branch (review F5, N2). For a list key, `TTT_CONFIG_SOURCES` holds the number of the last line.
- **R7 (review F9, N6).** The global parser writes `-m V` as `--model V` wherever it stands before a `--` mark, so no command parser and no helper learns `-m` (`classify` and `decide` take `--model` as today). `status`, `top`, `models` are the exception: their words stay as typed, and a flag before them is moved behind them unchanged. A flag behind a command behaves as today. A flag moved from before a command behaves as the same flag behind it, with one addition for the commands that leave before ttt's flag parser and have no such flag (`config`, `changes`, `state`, and for `-T` and `--smart` also `classify`): one guard in `bin/ttt`, before the early exits, gives exit 2 and starts no helper. Its messages, exact: `ttt CMD: --model (-m) is for a command that uses a model`; `ttt CMD: --template (-T) is for a command that takes a text`; `ttt CMD: --smart is for a command that asks a chat model`. The commands that take `--model` today, and so are not in the guard: `ask`, `prompt`, `dialog`, `options`, `code`, `review`, `judge`, `decide`, `classify`, `rerank`, `image`, `ocr`, `embed`, `say`, `asr`, `music`. `--smart` behind a command of ttt's flag parser is accepted as today, whatever the command.
- **R8 (review F10).** A flag with a value takes the next word, also when that word is `--`. `ttt -T -- ask hi` asks for a template named `--`: exit 2 from the lookup. `--` ends flag reading only where a flag could start.
- **R9 (review F11).** `ttt config set|unset` writes a device line only when `-C NAME` or `--device NAME` is on the command line (`TTT_PICKED_BY` is `-C` or `--device`). A device from `TTT_DEVICE` in the environment or from the file's default writes the general line. With both flags, the name of `-C` is used, as in the code. `get` and `list` show what a run gets, whatever picked the device; so after a `set` of the general line, when the device in use has its own value, `set` prints a note that names that value and the command `ttt -C NAME config set` (review N7).
- **R10.** Only a name that is all upper-case (form 1 of the key grammar) is an environment name. Any other key is a plain key, a device line or an unknown key. So `http_proxy=x`, `Http_Proxy=x` and `TTT_volume=x` stop being exported, each with a warning; `HTTP_PROXY=x` still works. The reason: the setting keys are lower-case words, and a wrong key (`volme = 40`) must be reported, not exported as a variable that nothing reads. Cost if wrong: a person with such a variable in the file writes it in upper case or exports it in the shell.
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
- Modify: `bin/ttt` (the `while` loop under the comment `# Global flags, accepted before or after the subcommand`; one new guard above the comment `# These take their own flags, so they leave before ttt's flag parser`), `bin/tiiny-help.py`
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
| `ttt -m CHAT2 logs`, `ttt -T pantry load X`, `ttt --smart say hi` | the same exit code and stderr as `ttt logs --model CHAT2`, `ttt load X -T pantry`, `ttt say hi --smart` give (the test runs both forms and compares) |
| `ttt -m` (no value), `ttt -m CHAT2` (no command) | exit 2, a `ttt:` message |
| `ttt -m X tiiny status` | exit 2 (R5) |
| `ttt -m X config list`, `ttt -m X state`, `ttt -m X changes` | exit 2; stderr is `ttt config: --model (-m) is for a command that uses a model` (and the same with `state`, `changes`); the helper is not started |
| `ttt -T x changes`, `ttt -T x classify q`; `ttt --smart config`, `ttt --smart classify q` | exit 2 with the `--template (-T)` message of R7; with the `--smart` message of R7 |
| `ttt -m X status`, `ttt -m X top` | the vendor stub gets `status -m X`, `top -m X` |
| `ttt classify q --choice a --choice b -m CHAT2`, and with `-m` before the command | the classify helper gets `--model CHAT2`; the request names CHAT2 |
| `ttt -m X code hi` with `TTT_VIA_WOOLLAMA=1` | exit 2, the message names the variable, as `--model` gives |
| `ttt -T -- ask hi` | exit 2 from the template lookup (R8) |
| `ttt tiiny run -m X`, `ttt status -m X`, `ttt models -T x` | the vendor stub gets the words unchanged (`h.tiiny_log`) |
| `ttt ask -- -m hi` | `-m hi` is text of the question |
| `ttt -m prompt prompt hi` | the model named `prompt` is asked for (exit 1, "not installed"); no traceback |
| `ttt image -m QIMG cat` | the image model, as `--model` does |

- [ ] **Step 2:** Run `python3 tests/test_config_system.py flags`. Expected: the first rows fail with "unknown" or usage messages; the vendor rows pass already. Commit the tests alone.
- [ ] **Step 3:** Implement, in this order. (a) Global parser: write `-m V` as `--model V`; collect a flag that stands before the command into `_late` and append it behind the command; leave the words of `status`, `top`, `models` as typed. (b) The guard of R7, before the early exits, with the three exact messages. (c) R5 for `tiiny`. (d) Help: `-m, --model ID` in `MODEL` and `CHATMODEL`; the closing help line names the global flags. No command parser and no helper changes.
- [ ] **Step 4:** Run `tests/test_config_system.py`, `test_shared_flags.py`, `test_options.py`, `test_cli_polish.py`, `test_decide.py`. Expected: all pass. Commit.

### Task 2: The key table and the reader

**Files:**
- Create: `bin/config-keys.tsv`
- Modify: `bin/ttt` (the loop under the comment `# Optional config:`, lines 87-104 at main `35596be`, and that comment)
- Test: `tests/test_config_system.py` (group `reader`)

**Interfaces:**
- Produces: `bin/config-keys.tsv`, one line for each key: `KEY<TAB>ENV<TAB>SCOPE<TAB>TYPE<TAB>HELP`. SCOPE is `any` or `general`. TYPE is `text`, `int` or `bool`. Rows: `device` (`TTT_DEVICE`, general); `model` (`TTT_DEFAULT_MODEL`); `quiet`, `verbose`, `restore` (bool); `volume`, `timeout`, `load.timeout` (int); `voice`, `say.lang`, `opener`, `ocr.engine`, `ocr.model`, `image.model`, `embed.model`, `tts.model`, `asr.model`, `rerank.model`, `music.model`, `changes.dir`. ENV for each is the name that the code reads today (`rg` it; do not guess).
- Produces (environment, for Task 4): `TTT_CONFIG_SOURCES`, lines `ENV<TAB>LINE<TAB>general|device NAME` for each value that the reader exported from the file.
- The device name for device keys, in the order of the code (`tiinylib.py:1084-1091`, review F4): `TTT_SELECT_CONFIG` when it is set; when it has a `/` or a `.json` ending it is a file, and then no device key applies, whatever `TTT_DEVICE` says. Else `TTT_DEVICE` from the flag or the environment. Else the `device` value of the file.
- The `device` value of the file (review F7): `device = NAME` and `TTT_DEVICE=NAME` are two forms of one key, and the later line wins, as for every key. Task 4 makes `tiiny-config.py` read it the same way.
- Key grammar (review F8, N1, N5). A key has one of three forms, checked in this order on the whole key. (1) An environment name, `^[A-Z_][A-Z0-9_]*$`: exported as today, unless it is a risky name of the Global Constraints. (2) A plain key: a row of the key table. (3) A device line `device.NAME.KEY`: KEY is the longest row of the key table that the key ends with after a dot, and NAME is what stands between; NAME must be a device name as `tiiny-config.py` checks it. Any other key: a warning with the line number, and the line is not read. A lower-case name with no dot that is no row (`volme`) is such a key.
- An ambiguous device name: a NAME whose last part after a dot is the first part of a dotted row of the key table (derived from the table at run time, so `tools` joins when stage C2 adds its rows). When the device in use has such a name, the reader gives one warning and applies no device key; Task 4 refuses such a name in `set`.
- The reader reads a last line that has no end-of-line, and a line with spaces before the key (both are dropped in silence on main: review of PR 37, findings 1 and 3).
- The comment above the loop in `bin/ttt` and line 1 of `deploy/ttt.config.example` say what is true after this task: no part of a line is run; a name is exported or set; the risky names are not read (CISO ruling, item 2).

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
| the device in use is named `kitchen.image`; the file has `device.kitchen.image.model = X` | one warning that device keys cannot be used with this name; the line has no effect on this run |
| `-C kitchen --device other` with keys for both | the keys of `kitchen` (the order of the code) |
| `-C ./file.json` with `TTT_DEVICE=kitchen` in the environment | no device key applies |
| `device = a` then `TTT_DEVICE=b` in the file; the reverse order | `b`; `a` (the later line); each with one warning that names both line numbers |
| `volume = 40` then `volume = 50`; `TTT_VOLUME=40` then `TTT_VOLUME=50` | 50 each, with one warning that names both lines (on main the second case gives 40) |
| `LD_PRELOAD=x`, `LD_LIBRARY_PATH=x`, `BASH_ENV=x`, `ENV=x`, `PYTHONPATH=x`, `PYTHONSTARTUP=x`, each with the name not in the environment of the run | a warning `ttt: FILE line N: NAME is not read from the config file` ; a child of ttt does not see the value (a stub prints its environment). On main the child sees it, so both halves fail first |
| `PATH=/x`, `IFS=x` | the same warning; the child sees the value of the environment, as on main (only the warning half fails first) |
| `http_proxy=x`, `Http_Proxy=x`, `TTT_volume=x` (R10) | a warning `ttt: FILE line N: NAME is not a setting`; a child of ttt does not see the name (on main it does) |
| `HTTP_PROXY=x`, `TIINY_HOST=h` | exported, no warning |
| `TTT_X[$(touch MARK)]=1`, `X[0]=1` | no file MARK; a warning with the line number (passes on main since pull request 37: a guard of the rewrite, not a failing-first row) |
| a last line `volume = 40` with no end-of-line; a line `  volume = 40` | 40 each |
| `x[$(touch MARK)]=1`, `a[0]=1`, `volume[$(touch MARK)] = 1` | no file MARK; a warning with the line number; the next line is read. These rows and the upper-case pair above pass on main since pull request 37: they do not fail first. They guard the rewrite of the loop, and the test commit says so |
| `device.kitchen.device = x` | a warning that names the line; no effect |
| `volme = 40` | one warning on stderr with the line number; exit code of the command unchanged; `-q` does not hide it |
| `volume = $(touch MARK)`, a value with backticks | no file MARK; the command's own "not a number" message |
| `quiet = yes`, `quiet = maybe` | quiet; exit 2 with the message of today |
| `TIINY_HOST=…` line | exported as today (the fake device is reached through it) |
| a file with CRLF line ends; `volume=40` with no spaces; `volume = "40"` | 40 each |

- [ ] **Step 2:** See them fail; commit the tests alone.
- [ ] **Step 3:** Implement: one pass over the file. For each line, first match the whole key against the three forms of the key grammar; only a key that passed is used as a variable name or an array index. Then two associative arrays (general, device), and for each row of the key table export ENV unless the environment has it. No `eval`, no word splitting of a value. Update the comment and the example file as the Interfaces say.
- [ ] **Step 4:** Run the group, `test_config_volume.py`, `test_device.py`, `test_cli_polish.py`. Measure the start time before and after: `for i in 1..20: ttt --help` with a 30-line config; record both numbers in the commit message. Expected: no Python start added. Commit.

### Task 3: The `model` setting

**Files:**
- Modify: `bin/ttt` (the block "--model on a command that asks the chat model", `bin/ttt:652` at main `35596be`, which runs after the command's flag parser; and the `decide` early exit, `bin/ttt:461`), `bin/tiiny-decide.py`, `bin/tiinylib.py` (`require_installed`, main line 694: the message)
- Test: `tests/test_config_system.py` (group `model`)

**Interfaces:**
- Consumes: `TTT_DEFAULT_MODEL` from the reader of Task 2.
- Produces: `TTT_MODEL_SOURCE`, set to `the model setting of FILE` when the setting gave the model; `require_installed` names it in place of the `--model-list` hint.
- The place (review F3): the setting is applied where `-m` and `--smart` are known. For seven chat commands that is the block at `bin/ttt:652`: a chat command with no `MODEL_ARG`, no agent model and `SMART` not 1 takes `TTT_DEFAULT_MODEL` as `TTT_CHAT_MODEL`. That block stands before the list flags, so `--model-list` shows the setting's model first with no more code. `decide` leaves before the flag parser: `tiiny-decide.py` applies the same rule from its own `--model` and `--smart`, and the `--model-list` line of the early exit applies it by a scan of the words for `--model`, `--model=…`, `--smart` (Task 1 has written every `-m` as `--model`).

- [ ] **Step 1: Failing tests:** on each of the eight chat commands, `model = CHAT2` in the file gives a request for CHAT2. Order cases, each on `ask` and on `decide`: `-m THINK` wins; an agent's `model:` wins; `--smart` wins; `TTT_DEFAULT_MODEL` in the environment wins over the file; `device.kitchen.model` wins over `model` with `-C kitchen`. `--model-list` on `prompt` and on `decide` puts the setting's model first; with `-m X` it puts X first. `ttt say hi`, `ttt embed hi`: the setting has no effect. With `TTT_VIA_WOOLLAMA=1` on `code`: no effect, exit code as without the setting (R4). `model = nope/nope`: exit 1, the message names the config file and the word `model`, and does not name `--model-list`.
- [ ] **Step 2:** See them fail; commit. **Step 3:** Implement. **Step 4:** Run the group, `test_shared_flags.py`, `test_options.py`, `test_decide.py`. Commit.

### Task 4: `ttt config list|get|set|unset|keys`

**Files:**
- Modify: `bin/tiiny-config.py`, `bin/tiiny-help.py`
- Test: `tests/test_config_system.py` (group `commands`)

**Interfaces:**
- Consumes: `bin/config-keys.tsv`, `TTT_CONFIG_SOURCES`, `TTT_CONFIG`, `TTT_SELECT_CONFIG`/`TTT_DEVICE`, `TTT_PICKED_BY`; `write()` of `tiiny-config.py` (atomic, keeps a symbolic link).
- Produces: one function for every change of the file (`set`, `unset`, `default`): it reads with `newline=""`, splits on `\n` only, and writes the lines back with their own ends. `file_default()` reads both forms of the device key, later line wins. `set` removes every other line of the same key and scope, in either form.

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
| `ttt config` with `device = k` in the file and `TTT_DEVICE=other` in the shell | the "TTT_DEVICE=other in your shell wins" line, as today |
| `ttt config` with `device = k` in the file and `TTT_DEVICE=k` in the shell; with no `TTT_DEVICE` in the shell | no such line in both cases, as today (equal values make no difference to a run). Whether the shell set the name comes from `TTT_CONFIG_SOURCES`; the output of today does not change |
| `get volume` with a file value; with an environment value; with none; `get volme` | the value; the environment value; exit 1 and no output; exit 2 |
| `ttt -C kitchen config get volume` | the device value, else the general value |
| `unset volume`; `unset` of a key that is not set | the line is gone, others byte-equal; exit 0 with a note |
| `list` | each set key, value, source with the line number; an environment value is marked `environment`; a `device.NAME` line for an unknown NAME gives a warning |
| `set` while the environment has the key | exit 0 and a note that the environment wins |
| the file is a symbolic link; has no final newline; has CRLF | the link stays; an old last line with no end-of-line gets one (the line end of the file) and keeps its text, and the new line follows it with an end-of-line; every other line is byte-equal, and a replaced or added line gets the line end of the file (CRLF in a CRLF file) |
| `ttt config default kitchen` on a CRLF file | every other line keeps its `\r` (today `set_default` drops them: review F6) |
| a file line whose value holds a form feed or U+2028; `set volume` on that file | that line stays one line, byte-equal (no `splitlines()`: split on `\n` only) |
| `TTT_DEVICE=kitchen ttt config set volume 40` when `device.kitchen.volume = 20` is in the file | the general line is written; stderr has the note of R9 with the value 20 and the command `ttt -C kitchen config set`; exit 0 |
| `ttt -C a --device b config set model X` (both known) | `device.a.model = X` |
| `ttt config`, `add`, `default`, `remove` | as today (`test_config_volume.py` passes unchanged) |
| the fake device after every case above | no request |
| Tab after `ttt config`; after `ttt config set`; `ttt config --help` | the five new words; the key names; the new usage lines |

- [ ] **Step 2:** See them fail; commit. **Step 3:** Implement. **Step 4:** Run the group, `test_config_volume.py`, `test_cli_polish.py`, `test_device.py`. Commit.

### Task 5: Documents

**Files:** `docs/manual.md` (a section "Settings"), `README.md`, `docs/index.md`, `deploy/ttt.config.example` (plain keys; old names in a note), plan C needs no more change (done with this plan's revision, R2, R6).

- [ ] **Step 1:** Write them, with a transcript of `ttt config set`, `list`, `get` from the test home. The manual section and the example file each say: the file is trusted like a shell start file; a line with an environment name is exported; the risky names are not read, and that list is not complete; a key on two lines: the later line wins (before this version the first did). The manual lists the three kinds of line that lose an effect, the not-all-upper-case kind of R10 among them. Checks: `rg -c 'trusted like a shell start file' docs/manual.md deploy/ttt.config.example` gives 1 or more for each file; `rg -c 'no shell exec' bin/ttt` and `rg -c 'NOT shell' deploy/ttt.config.example` find nothing. **Step 2:** `mkdocs build --strict`: exit 0. **Step 3:** Run every test file; record the count of each. **Step 4:** Commit, push, open the pull request, ask cos-oncall for a reviewer at the head.
