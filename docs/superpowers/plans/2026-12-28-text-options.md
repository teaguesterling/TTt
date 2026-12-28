# Text Options Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `--think`, `--max-tokens` and `--as` mean the same thing on every command that asks a chat model or prints text, and `ttt dialog` shows its answer in one place.

**Architecture:** The flags are parsed once in the flag parser of `bin/ttt` and reach the helpers as environment values, as `--smart` does today. `--as` is one filter: when the form is not `plain`, the output of the command goes through `bin/tiiny-show.py as FORM`. No command gets a formatter of its own.

**Tech Stack:** bash (`bin/ttt`), Python 3 standard library (`bin/tiinylib.py`, `bin/tiiny-show.py`, `bin/tiiny-help.py`), the test harness in `tests/test_device.py` and `tests/fakedevice.py`.

**Spec:** the proposal page "One Grammar For Every Text Command", section 1, with the owner's answers of 2026-12-28: `--smart` is a silent alias; `dialog` writes to the window only. No spec file is in the repository; this plan records the decisions.

## Global Constraints

- The nine chat commands: `ask`, `prompt`, `dialog`, `options`, `judge`, `decide`, `code`, `review`, `chat`.
- A flag on a command that cannot take it: one line on stderr, exit 2, before the device is asked.
- Tests first, seen failing, committed alone. A test change and a code change never share a commit.
- Each test file prints `N cases: N passed, N failed, N skipped` as its last line.
- No unit name, host name or address in a file. The example device is `kitchen`.
- Messages and docs: sentences of 25 words or less, one term for one thing.
- New test file: `tests/test_text_options.py`, groups `think`, `tokens`, `as_`, `dialog`. It uses `Home`, `check` and `FakeDevice` as `tests/test_cli_polish.py` does.

## Decisions that the proposal left open (my calls)

| # | Decision | Cost if wrong |
|---|---|---|
| D1 | `--think` and `--smart` are one flag. Both now turn reasoning on in the request of `ask`, `prompt`, `dialog` too. Today these three send reasoning off, also with `--smart`. | An `ask --smart` call becomes slower, because the model now reasons. |
| D2 | `--think`, `--no-think` and `--max-tokens` on a command outside the nine: exit 2. So `--smart` on such a command also stops. Today it is taken and does nothing. | A script that gives `--smart` to `say` or `image` stops with exit 2. |
| D3 | The default limit with `--think` on `ask`, `prompt`, `dialog` is 16384 (as `chat` and `code`). Without it: 1200, as today. | Long reasoning answers take longer before the limit stops them. |
| D4 | `--max-tokens` is for one call. `ttt chat` does not store it in the thread. The setting `chat.max_tokens` is the lasting form. | A person must repeat the flag in a thread, or set the setting. |
| D5 | A given `--max-tokens` is never raised by a command's floor. The fit to the 32K context still lowers it. | A very small value gives a cut answer; the warning says so. |
| D6 | `--as json` on one input prints `{"result": "TEXT"}` on one line. Where a command has `--json`, `--as json` is `--json`. | A second JSON shape if a command later wants more fields. |
| D7 | `--as rich` to a pipe gives the plain text: no colour codes go into a pipe. | A person who wants codes in a file has no flag for it. |
| D8 | `--as html` or `--as rich` with many inputs: exit 2. `--as json` with many inputs is `--json`. | A person must loop in the shell for many pages. |
| D9 | On `dialog` and `prompt --dialog`, `--as` keeps `plain` and `rich` only: it lays out the window. `html` and `json` there: exit 2, and the message names `ttt prompt --as`. | None found. |
| D10 | "Window only": when a window shows the answer and stdout is a terminal, stdout gets nothing. A pipe, a file or `--out FILE` still gets the answer. The proposal table says this; the question text said a script breaks. I follow the table. | A script that reads the stdout of `dialog` through a pipe keeps working; nothing breaks. |
| D11 | The cut-answer warning is one line on stderr for all nine: `ttt CMD: the answer stops at the limit of N tokens. Give more with --max-tokens.` The marker that `judge` prints on stdout goes away. | A script that looks for `[ttt: truncated` on stdout of `judge` no longer finds it. |

## Review Focus

1. `--think` before the command word and behind it give the same request. A value of `--max-tokens` that is missing, `0`, negative or not a number gives exit 2.
2. `--no-think` beats the setting `chat.think=1`, and beats `smart` stored in a chat thread for that call only.
3. `--as html` of an answer with `<script>` in it: the page shows the text and runs nothing.
4. `--as` on a command that fails: the exit code is the command's, and no half page is printed.
5. `dialog` with stdout a terminal and no display: the terminal form still prints the answer one time.

Each line has its test in the task that owns the code (tasks 1, 1, 3, 3, 4).

---

### Task 1: `--think` and `--no-think`

**Files:**
- Test: `tests/test_text_options.py` (new), group `think`
- Modify: `bin/ttt` (early parser near line 70, flag parser near line 796, `device_chat` near line 400, the note near line 1063), `bin/tiiny-thread.py` (the `UNSET` map), `bin/tiiny-help.py` (the `SMART` entry), `bin/config-keys.tsv`

**Interfaces:**
- Produces: shell variable `SMART` (1 or 0) as today; `THINK_SET` (1 when a flag set it); setting `chat.think`, variable `TTT_CHAT_THINK`, type bool. Order: flag, then the thread (chat), then the setting, then off.
- Produces: `device_chat TEXT WHO MAXTOK` reads `SMART` and sends reasoning on when it is 1.

- [ ] **Step 1: Write the failing tests.** Cases, each on a `FakeDevice` whose requests are read from `dev.requests`:
  - `ask --think "q"`: the chat request has `chat_template_kwargs.enable_thinking` true.
  - `ask "q"`: it is false. `ask --smart "q"`: true (the alias).
  - `--think ask "q"` (before the command): the same body as behind it.
  - `config set chat.think 1`, then `ask "q"`: true; then `ask --no-think "q"`: false.
  - `prompt --think`, `options --think`, `decide --think`: true in each request.
  - `chat --think "q"` then `chat "q"`: the second call is still true; `chat --no-think "q"`: false for that call; `chat unset think` clears it.
  - `say --think "x"`, `image --no-think "x"`, `say --smart "x"`: exit 2, stderr has `is for a command that asks a chat model`, and the device got no POST.
  - `ask --help` names `--think` and `--no-think`.
- [ ] **Step 2: Run** `python3 tests/test_text_options.py think`. Expected: the new cases fail; the `ask "q"` case passes. Commit the test file alone.
- [ ] **Step 3: Implement.** `--think` joins `--smart` in both parsers; `--no-think` sets `SMART=0`; the last one wins. `TTT_CHAT_THINK=1` sets `SMART=1` when no flag did. `device_chat` passes `think=True` to `d.ask` and to `t.tools_answer` when `SMART=1`. Add the exit 2 for commands outside the nine. Add the settings row and the help text; the help says that `--smart` is the older name.
- [ ] **Step 4: Run** the group, then `tests/test_chat.py`, `tests/test_cli_polish.py`, `tests/test_shared_flags.py`, `tests/test_config_system.py`. Expected: 0 failed in each. A case of an old file that pins the old `--smart` behaviour gets its own commit, with the reason.
- [ ] **Step 5: Commit.**

### Task 2: `--max-tokens N`

**Files:**
- Test: `tests/test_text_options.py`, group `tokens`
- Modify: `bin/ttt` (both parsers; each `MAXTOK=` line: `device_chat`, `code`, `review`, `judge`, `chat`), `bin/tiiny-options.py` (the fixed 600), `bin/tiiny-decide.py` (2048 and 16384), `bin/tiiny-ask.py` (the fixed 900), `bin/tiinylib.py` (`ask`, `stream_reply`: the warning), `bin/config-keys.tsv`, `bin/tiiny-help.py`

**Interfaces:**
- Consumes: `SMART` from task 1 (the default limit of D3).
- Produces: `MAXTOK_ARG` in the shell, exported as `TTT_MAX_TOKENS` for the helpers; setting `chat.max_tokens`, variable `TTT_CHAT_MAX_TOKENS`, type count. Order: flag, setting, the command's default.
- Produces: `tiinylib.cut_warning(cmd, limit)` prints the one line of D11 to stderr.

- [ ] **Step 1: Write the failing tests.**
  - For each of the nine: `CMD --max-tokens 321 …` sends `max_tokens` 321 (for `code`, `review`, `judge`, `decide`: not more than 321).
  - `--max-tokens 321 ask "q"` before the command: 321.
  - `config set chat.max_tokens 222`, then `ask "q"`: 222; with `--max-tokens 321`: 321.
  - `ask --think "q"` with no limit given: 16384. `ask "q"`: 1200.
  - `--max-tokens` with no value, `0`, `-5`, `many`: exit 2, stderr names `--max-tokens`, no POST.
  - `say --max-tokens 9 "x"`: exit 2.
  - A device that answers with `finish_reason` `length`: for `ask`, `prompt`, `judge`, `review`, `chat`, stderr has the line of D11 one time, and stdout has only the answer text.
- [ ] **Step 2: Run** the group. Expected: fail, except the `ask "q"` 1200 case. Commit the tests alone.
- [ ] **Step 3: Implement.** One shell function `max_tokens DEFAULT` gives the flag, else the setting, else the default. Each command uses it. The helpers read `TTT_MAX_TOKENS` when it is set. Replace each cut-answer message with `cut_warning`.
- [ ] **Step 4: Run** the group and the files of task 1 step 4, plus `tests/test_decide.py`, `tests/test_options.py`, `tests/test_tools.py`. Expected: 0 failed.
- [ ] **Step 5: Commit.**

### Task 3: `--as FORM` on every text command

**Files:**
- Test: `tests/test_text_options.py`, group `as_`
- Modify: `bin/ttt` (the check near line 876 that refuses `--as`; the place at the end of the file that calls `run_cmd`), `bin/tiiny-show.py` (new sub-command `as`), `bin/tiiny-help.py`

**Interfaces:**
- Produces: `tiiny-show.py as FORM [--colour]`: reads text on stdin; `plain` copies it; `rich` is `layout()`; `html` is `to_html()` as a whole page; `json` is `{"result": TEXT}` and a newline. Exit 0, or 1 with a message when the form cannot be made.
- Produces: in `bin/ttt`, `as_filter` runs `run_cmd` with stdout in a pipe to that sub-command, and exits with the code of `run_cmd`.
- Commands: the nine (D9 for `dialog`), plus `ocr`, `asr`, `listen`, `duckeye`. `image` keeps its message that a picture takes `--via`.

- [ ] **Step 1: Write the failing tests.**
  - `ask --as json "q"`: stdout is one line; `json.loads` gives `{"result": ANSWER}`.
  - `ask --as html "q"`: stdout starts with `<!doctype html` (any case) and has the answer text.
  - An answer `<script>alert(1)</script>`: the page has `&lt;script&gt;` and no `<script>alert`.
  - `ask --as rich "q"` into a pipe: stdout equals the plain answer and has no escape character.
  - `ask --as rich "q"` on a terminal (`on_tty`): stdout has an escape character.
  - `ask --as plain "q"`: the same bytes as with no flag.
  - `ask --as pdf "q"`: exit 2, stderr has `--as takes plain, rich, html or json`, no POST.
  - `options --as json "q"` equals `options --json "q"`. `options --pick --as html "q"`: exit 2.
  - `ask --as html --text a --text b`: exit 2. `ask --as json --text a --text b`: the same output as `--json`.
  - `asr FILE --as json`, `ocr FILE --as json`: one JSON line with the text.
  - `dialog --as html "q" --via terminal`: exit 2, stderr names `ttt prompt --as`.
  - A device that fails (HTTP 500) with `ask --as html "q"`: the exit code of `ask` with no flag, and empty stdout.
  - `image --as html "x"`: exit 2, the old message.
- [ ] **Step 2: Run** the group. Expected: fail, except the `image` case and the `--as plain` case. Commit the tests alone.
- [ ] **Step 3: Implement.** The sub-command first, then the filter. The filter holds the output until the command ends, so a failed command prints nothing. For `rich`, the filter passes `--colour` only when stdout of `ttt` is a terminal.
- [ ] **Step 4: Run** the group and `tests/test_output_modes.py`, `tests/test_cli_polish.py`, `tests/test_options.py`, `tests/test_shared_flags.py`. Expected: 0 failed. An old case that pins `--as … are for ttt dialog` gets its own commit.
- [ ] **Step 5: Commit.**

### Task 4: `dialog` writes once

**Files:**
- Test: `tests/test_text_options.py`, group `dialog`
- Modify: `bin/ttt` (the `prompt|dialog` arm near line 2120), `bin/tiiny-help.py`

**Interfaces:**
- Consumes: `VIA`, `SHOW_AS`, `OUT_ARG` of the arm.
- Produces: rule D10. `--out FILE` on `dialog` and `prompt --dialog` writes the answer and a newline to FILE.

- [ ] **Step 1: Write the failing tests.** A stub `zenity` on `PATH` records its stdin; `DISPLAY` is set.
  - `dialog "q"` on a terminal: the stub got the answer; stdout of `ttt` is empty.
  - `dialog "q"` with stdout a pipe: the stub got the answer, and stdout has the answer one time.
  - `dialog "q" --out a.txt` on a terminal: `a.txt` has the answer; stdout is empty.
  - `dialog "q" --via terminal` on a terminal: stdout has the answer one time, stderr has no second copy.
  - `dialog "q"` with no display, on a terminal: stdout has the answer one time.
  - `prompt --dialog "q"` on a terminal with the stub: stdout is empty.
  - `prompt "q"`: unchanged, stdout has the answer.
- [ ] **Step 2: Run** the group. Expected: cases 1, 3 and 6 fail. Commit the tests alone.
- [ ] **Step 3: Implement** in the arm: print to stdout only when `VIA` is `terminal`, or stdout is not a terminal; write `--out` when given.
- [ ] **Step 4: Run** the group, `tests/test_output_modes.py` and `tests/test_cli_polish.py`. Expected: 0 failed.
- [ ] **Step 5: Commit.**

### Task 5: Docs

**Files:**
- Modify: `docs/manual.md` (the sections of the chat commands, `dialog`, settings), `docs/tutorial.md` (step 11: `--think` in place of `--smart`), `README.md` if it names `--smart`
- Check: `python3 -m mkdocs build --strict` gives exit code 0; `rg -n -- '--smart' docs README.md` shows only the lines that call it the older name.

- [ ] **Step 1:** Change the text. Every example output in the docs comes from a run on the test device, and the page says so.
- [ ] **Step 2:** Run the two checks, then the whole suite through Slurm. Expected: every file 0 failed, except `tests/test_music_port.py`, which needs port 80 and fails on `main` too.
- [ ] **Step 3:** Commit. The pull request text lists D1, D2, D10 and D11 as the changes that a script can see.
