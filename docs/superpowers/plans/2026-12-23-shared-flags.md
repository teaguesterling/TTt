# Shared flags, agents and tools (plan C) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Status:** draft for Teague's review. Nothing in it is built.

**Goal:** Every chat command takes the same shaping flags (`--model`, `--model-list`, `--smart`, `-T`, `-M`, `-A`), and every text command takes the same input flags.

**Architecture:** A small helper with no device access (`bin/tiiny-names.py`) finds templates, MCP files and agents by name, and reads an agent file. The tool loop leaves `bin/tiiny-ask.py` and becomes a module (`bin/tiinytools.py`) that `ask --code` and a new runner (`bin/tiiny-chat.py`) both use. `bin/ttt` reads the agent in its early phase, sets the model in the order of the spec, and sends a chat command to the runner only when tools are named.

**Tech Stack:** bash (`bin/ttt`), Python 3 standard library, `fastmcp` only for `-M` and `ask --code`, plain test scripts against `tests/fakedevice.py`.

**Spec:** `docs/superpowers/specs/2026-12-23-cli-vocabulary-design.md` (sections "The shared flag set", "Templates", "Tools", "Agents", "What leaves").

## Global Constraints

- The chat commands are `ask`, `prompt`, `dialog`, `options`, `judge`, `decide`, `code`, `review`.
- No flag is renamed. Every flag that exists today keeps its spelling and its meaning.
- ttt reads an MCP or agent file only when the person names its path, or when it is in the ttt config directory (`${XDG_CONFIG_HOME:-~/.config}/ttt/`). Nothing is picked up from the current folder by name: a value with no `/` is always a name, for `-T`, `-M` and `-A` alike. A file in the current folder needs `./` (Teague, 2026-12-23, on review finding F1). This breaks `--template card.md` for a file in the current folder, which works today: task 2 changes each such example in the README, the manual and the help to `./card.md`.
- The device key never reaches a tool server. A server gets the short list that the MCP client passes by default (measured on fastmcp 4.2.7: `HOME`, `LOGNAME`, `PATH`, `SHELL`, `TERM`, `USER`), the names on the person's pass list, and its own `env` map. A name on the deny list never goes: built in are `TIINY_*`, `WOOLLAMA*`, `TTT_*` and `TL_*`, and the person can add more. Both lists are the `tools.pass` and `tools.deny` settings of the ttt config file (Teague, 2026-12-23, on review finding F2; a setting and not a file of its own since 2026-12-24).
- The step limit is 12. It is set, first match wins, by `--max-steps N` on the command line, `TTT_MAX_STEPS`, `max_steps:` in the agent file, the `tools.max_steps` setting of the ttt config file, then 12 (Teague, 2026-12-23, on finding F7: the person's shell wins over a file). `--max-steps` is a flag of every command that can run tools: the eight chat commands, with `ask --code` among them. Without tools it is exit 2.
- A tool result is cut at 8000 characters (`TTT_TOOL_CHARS`, then the `tools.chars` setting). A tool call has 120 s (`TTT_TOOL_TIMEOUT`, then the `tools.timeout` setting); this limit also applies to `ask --code`, which has none today.
- With `TTT_VIA_WOOLLAMA=1`, the flags `-M`, `-A`, `--model` and `--max-steps` are exit 2 on `code`, `review`, `judge` and `decide`, and the message names the variable. Plan C does not join tools and woollama (Teague, 2026-12-23, on finding F8).
- Not found is exit 2 and the message names each place that was read. A missing program is exit 3 (`missing`).
- No new required dependency. No PyYAML: the agent frontmatter parser is our own.
- A command with no `-T`, `-M` or `-A` starts no extra Python. The startup time of `ttt ask "x"` does not grow.
- Tests first, seen failing, committed alone. A correction of a test expectation is its own commit.
- Public repository: no unit name, host name or address in code, tests, docs or PR text.

## Three pull requests

The plan is one document and three stages. Each stage is one branch from `main` and one pull request, in this order. A stage leaves working software.

| Stage | Tasks | What a person gets |
|---|---|---|
| C1 | 1 to 4 | `-T NAME` on the chat commands and on `say`, `music`, `image`, `embed`, `rerank`; `-A NAME`, `--agent-list`, `--model` and `--model-list` on all chat commands, the `ttt do` notice |
| C2 | 5 to 8 | `-M FILE`, tools from an agent's `mcp:`, the shipped `code` and `librarian` agents |
| C3 | 9 | `--text`, repeatable `--file`, `--batch` on the text commands |

## Rulings in this plan (for Teague to veto)

Each is a call of the planner where the spec is silent or leaves the choice to the builder.

1. **Inside an agent file, the current folder is never read.** For `mcp:` and `template:`, a value with a `/` is a path (a relative one starts at the agent file's folder; `~` is expanded). A value with no `/` is always a name in the config directory. Reason: the anti-goal. An agent in the config directory must not change with the folder you stand in.
2. **A name is `[A-Za-z0-9_-][A-Za-z0-9._-]*`.** Any other value with no `/` is exit 2. When a file of that name is in the current folder, the message gives the way: `./NAME`.
3. **An agent's body goes before a command's own system prompt.** `review`, `judge`, `decide` and `options` have a system prompt that makes the command work. The agent adds to it and does not replace it.
4. **With tools, no chat command streams.** All eight go through the tool loop, and the answer is printed when the loop ends. Without tools, each command streams or not as it does today. (Finding F6: the first text named three commands only.)
5. **The step limit is a failure.** When the loop ends with no answer, ttt prints one line on stderr and exits 1. Today `ask --code` exits 0 there. The text of the C2 pull request says so in its first lines, because a script may rely on exit 0 today.
6. **A tool call has a time limit of 120 s** (`TTT_TOOL_TIMEOUT`). A late or dead server gives the model the text `tool error: …`, and the loop goes on. On a timeout ttt also closes that server and every child process of it, not only the call; the test checks the whole process group.
7. **`--model-list` comes to the eight chat commands.** It prints the installed chat models and marks the one that the order (`--model`, agent, `--smart`, role) gives. The case in `tests/test_cli_polish.py` that pins "prompt refuses --model-list" is corrected in its own commit.
8. **`decide` keeps `--route`.** `--model ID` is added and means the same for a device model. Giving both is exit 2.
9. **Many inputs (stage C3).** One result for each input, in order: `ask`, `prompt`, `code`, `review`, `options` without `--pick`, and `image`, `say`, `music` (Teague, 2026-12-23: a scene or character template works over a list). Joined with a blank line into one input: `dialog`, `options --pick`, `do`. Not changed: `judge` and `decide` (their inputs are not one text), `classify` (has the rule), `embed` and `rerank` (ruling 12), `ocr`, `asr` and `duckeye`.
10. **Results of many inputs are parted by a line `---`, and `--json` or `--yaml` gives records** (Teague, 2026-12-23). The `---` text is for reading: a model's markdown answer can hold that line, so it is not a safe round trip. `--json` prints one JSON object on a line for each input: `n`, `label`, `text` (the input), and `result` or `error`. `--yaml` prints the same records as YAML documents parted by `---`, with `result` as an indented block, so a `---` inside an answer cannot part them. `--batch-format jsonl` and `--batch-format yaml` read these records back: the item is `result`. One input prints as today, with no `---`; with `--json` or `--yaml` it prints one record (but see ruling 13 for `options`). `image`, `say` and `music` print one path on a line for each input, with no `---`.
11. **A failed input goes on or stops as in `classify`** (Teague, 2026-12-23). A 400, 413 or 422 for one input puts `ERROR<TAB>label` in the place of its result (an `error` field in a record), warns on stderr with the input's number and label, and goes on; the exit code at the end is 1. Any other failure stops the run: the results before it are printed, the message names the input, and the exit code is that of the failure.
12. **`embed` and `rerank` keep `--file` as "one item for each line".** This conflicts with the spec's rule that `--file` is one input. The spec also says no flag changes its meaning. I chose the second, and `--batch FILE` is added to both as the shared spelling. **This one needs your word**: on 2026-12-22 you allowed `classify --file` to break. **Kept by Teague, 2026-12-23.** The spec sentence gets the exception, and a second `--file` on `embed` adds its lines after those of the first. The mechanism: `embed` and `rerank` do not use `each_input`; their arms give each `--file`, in order, to the line reader that they have today.
13. **Plan C adds one output shape: `--json` and `--yaml` for the records of ruling 10.** `--out`, `--as`, `--via`, `--open` stay where plans A and B put them (plan A is merged, so `--out` is there). Three limits. `options` has `--json` already: for one input it prints its bare list as today, and only for many inputs it prints records, with the list as `result`. On `image`, `say` and `music` a record's `result` is the path. `classify --json` keeps its own shape and is not a record; no round trip is promised for it.

## Review Focus

- A tool server that never answers, or dies in the middle of a call: ttt ends within the time limit, with a message, and leaves no child process.
- A tool result that is very large, or is not text: the model gets at most 8000 characters and the line `[image omitted]`; the cut line says how much was cut.
- A hostile agent file (a value with a newline, a 1 MB body, a `name:` that differs from the file name): ttt reads only what ruling 1 allows, and prints no traceback. Ruling 1 does allow `mcp: ../../x`: see "Known risk" below.
- A model that calls a tool that does not exist, sends arguments that are not JSON, or repeats one call: the loop answers with `tool error`, counts the step, and stops at the limit with exit 1.
- The fifth of ten inputs fails: four results are on stdout, the message names input 5, and the exit code is not 0.

---

## Known risk, accepted (review finding F3)

An agent file can name an MCP file by any path, also one above its own folder (`mcp: ../../x.json`, or an absolute path). ttt then starts each `command` in that file, and prints nothing about it. Who can cause this: a person who gets you to pass `-A PATH` or `-M PATH`, or who can write to the ttt config directory. After the F1 fix, a file in the current folder can no longer do it by its name alone.

Teague's decision, 2026-12-23: no piecemeal fence in plan C. A security model for tools as a whole comes later, and this risk is known and accepted until then. So ruling 1 stays as written, ttt does not announce a server before it starts, and no task tests a refusal of `../`. The manual says, in the `-A` and `-M` sections of stage C2, that an agent file or an MCP file can start programs and must come from a place that you trust.

For the same security model, one candidate option (Teague, 2026-12-23): a config setting that lets `-T card.md` find a file in the current folder by its bare name again. A template is text and starts nothing, so the option would cover `-T` only. Plan C does not build it.

---

## File structure

| File | Responsibility |
|---|---|
| `bin/tiiny-names.py` (new) | Lookup by name; read an agent file; `--agent-list`. No device, no key. |
| `bin/tiinytools.py` (new) | The tool loop, the MCP file reader, the environment for a server. Imported, never run. |
| `bin/tiiny-chat.py` (new) | One chat command with tools: prompt on stdin, answer on stdout. Runs under the Python that has fastmcp. |
| `bin/tiiny-ask.py` | Keeps the jail, the copy, the squackit tool list, the selector guide. Uses `tiinytools.loop`. |
| `bin/tiiny-items.py` (new, C3) | The input set: `gather` and `batch_items`, moved out of `bin/tiiny-routes.py`, which imports them. |
| `share/agents/code.md`, `share/agents/librarian.md` (new) | The shipped agents. |
| `bin/ttt`, `bin/tiiny-help.py`, `bin/tiinylib.py`, `bin/tiiny-options.py`, `bin/tiiny-decide.py` | Wiring, help, completion. |
| `tests/test_shared_flags.py` (new) | Stages C1 and C3. |
| `tests/test_tools.py`, `tests/mcp_echo.py` (new) | Stage C2. `mcp_echo.py` is a fastmcp stdio server. |
| `tests/fakedevice.py` | A scripted reply can be a message with `tool_calls`. |

Run a test file with `python3 tests/<file>.py [group …]`. Before a stage's pull request, run every file in `tests/`. `tests/test_music_port.py` fails on `main` too (it binds port 80); every other file must pass.

---

## Stage C1

### Task 1: Lookup by name

**Files:**
- Create: `bin/tiiny-names.py`
- Test: `tests/test_shared_flags.py` (group `find`)

**Interfaces:**
- Produces: `tiiny-names.py find KIND VALUE` where KIND is `templates`, `mcp` or `agents`. It prints the absolute path and exits 0. Exit 2 with a message when nothing is found.
- Produces (Python): `find(kind: str, value: str, base: str | None = None) -> str`, raising `NotFound(message)`. A value with a `/` is a path (a relative one starts at `base`, or at the current folder when `base` is None). Any other value is a name. `base` serves ruling 1.
- Constants: `EXT = {"templates": ".md", "mcp": ".json", "agents": ".md"}`.

- [ ] **Step 1: Write the failing tests** (group `find`). Each case sets `XDG_CONFIG_HOME` to a folder in the test's `Home`.

| Case | Call | Expected |
|---|---|---|
| a path | `find templates ./t/pantry.md` | that path, exit 0 |
| a file in this folder, with `./` | `find templates ./pantry.md` with `pantry.md` in cwd | that file |
| a file in this folder, bare | `find templates pantry.md` with `pantry.md` in cwd | exit 2; stderr says a name is given without `.md`, and gives `./pantry.md` |
| a name | `find templates pantry` with `$XDG/ttt/templates/pantry.md` | that file |
| the folder never wins | `find templates pantry` with a cwd file named `pantry` and a config `pantry.md` | the config file |
| the folder never wins, each kind | `find agents code` and `find mcp echo` with cwd files named `code` and `echo` | the shipped `code.md`; exit 2 for `echo` with the config path and `./echo` in the message |
| not found | `find mcp nope` | exit 2; stderr names `$XDG/ttt/mcp/nope.json` |
| a name with its extension | `find agents librarian.md`, no such file in cwd | exit 2; stderr says a name is given without `.md` |
| agents: the person's first | `find agents code` with both a config and a shipped `code.md` | the config file |
| agents: shipped | `find agents code` with no config file | `share/agents/code.md` beside `bin/` |
| not found, agents | `find agents nope` | exit 2; stderr names both places |
| a bad name | `find mcp 'a b'`, `find mcp .hidden` | exit 2, no traceback |
| a path that is a folder | `find templates ./t/` | exit 2 |

- [ ] **Step 2: Run and see them fail.** Run: `python3 tests/test_shared_flags.py find`. Expected: every case fails, because `bin/tiiny-names.py` does not exist.
- [ ] **Step 3: Commit the tests alone.**
- [ ] **Step 4: Write `bin/tiiny-names.py`** with `find` and the `find` sub-command. The shipped folder is `os.path.join(HERE, "..", "share", "agents")`. Create an empty `share/agents/` with the test's own `code.md` only in the test `Home` (`h.root` copy), not in the repo yet.
- [ ] **Step 5: Run the group. Expected: all pass.** Commit.

### Task 2: `-T` by name, on every command that takes a text

**Files:**
- Modify: `bin/ttt` (the `--template|-T` arm, a new `template_text` function, the arms of `ask`, `code`, `review`, `judge`, `options`, `prompt|dialog`, `say`, `music`, `image`, `embed`, `rerank`), `bin/tiiny-decide.py`, `bin/tiiny-help.py`, and the bare `--template FILE` examples: `README.md:84`, `docs/index.md:105`, `docs/utilities.md:202`, `docs/manual.md:188`, `198`, `1148`, `1163`, and the comments at `bin/ttt:1589` and `1629` (line numbers at `main` ff0df5b; find them again with `rg -n -e '--template [a-z]' -e '-T [a-z]+\.md'`)
- Test: `tests/test_shared_flags.py` (group `template`)

**Interfaces:**
- Consumes: `tiiny-names.py find templates VALUE`.
- Produces (bash): `template_path` sets `TEMPLATE_FILE`. When `TEMPLATE_ARG` holds a `/`, it starts no Python. Else it runs `tiiny-names.py find templates`, and exits 2 with that message on failure.
- Produces (bash): `fill_template TEXT` prints the text with the template applied (`{{input}}` replaced; with no placeholder, the template, a blank line, the text). It is the code that `prompt|dialog` has today, moved into a function.
- Outside the chat commands the template is plain text work, with no model in it (Teague, 2026-12-23): `say`, `music` and `image` fill it with their text, once for each input. `embed` fills it for each item. `rerank` fills it for each candidate and leaves the query as it is. A command that takes no text (`status`, `models`, `load` and the like) still refuses `-T` with exit 2. So do `classify`, `ocr`, `listen`, `duckeye` and `do` in plan C: `classify` leaves `bin/ttt` before the shared parser, and a template for it is later work.
- Five cases of group `lead` in `tests/test_options.py` (plan B) pin the refusal of `-T` on `embed`, `rerank`, `judge` and `say`. They change to a command with no text, in a commit of their own, before the code changes.

- [ ] **Step 1: Write the failing tests.** The fake device records the chat request; read the user message from it.

| Case | Expected |
|---|---|
| `ttt prompt -T pantry hello` with a config template `Use {{input}} now` | the device gets `Use hello now` |
| `ttt ask -T pantry hello`, `ttt code -T pantry hello`, `ttt options -T pantry hello` | the same fill reaches the device |
| `ttt review -T pantry FILE` | the template fills the user message; the file text is the input |
| `ttt judge -T pantry RUBRIC CAND` | the template text is added before the rubric block |
| `ttt decide "q" --option a --option b -T pantry` | the question is filled |
| `ttt prompt -T nope hello` | exit 2; stderr names the config path; the device got no request |
| `ttt prompt --template card.md hello` with `card.md` in cwd (worked before plan C) | exit 2; stderr gives `./card.md`; the device got no request |
| `ttt prompt -T ./no/such.md hello` | exit 1 and `no such template`, as today |
| `ttt say -T time "12:05"` with a config template `The time is {{input}}.` | the speech request has the text `The time is 12:05.` |
| `ttt music -T pantry hi`, `ttt image -T pantry hi` | the request has the filled text |
| `ttt embed -T passage a b` with the template `passage: {{input}}` | the embed request has `passage: a` and `passage: b` |
| `ttt rerank q -T passage a b` | the candidates are `passage: a` and `passage: b`; the query is `q` |
| `ttt load X -T pantry`, and the same on `logs`, `duckeye`, `ocr`, `fits` (not `models` or `status`: those hand `-T` to the vendor CLI as its own word, `bin/ttt:415`; a ruling of the build) | exit 2: `--template (-T) is for a command that takes a text`; no device request (finding F5: the message of plan B names three commands) |
| time | `ttt prompt -T ./pantry.md hi` starts no `tiiny-names.py` (a stub `PY` wrapper counts the calls) |

- [ ] **Step 2: Run, see them fail, commit the tests alone.**
- [ ] **Step 3: Implement.** A missing template path stays exit 1 (today's code, pinned by `tests/test_options.py`). Only a name that is not found is exit 2.
- [ ] **Step 4: Help.** One shared tuple `TEMPLATE = ("-T, --template NAME|FILE", …)` on the eight commands; `tiiny-help.py` completion offers the names in `$XDG/ttt/templates/` after `-T`. In the same step, change each bare example in the files above to `./NAME.md`; after it, the `rg` line above finds none.
- [ ] **Step 5: Run `test_shared_flags.py`, `test_options.py`, `test_cli_polish.py`, `test_decide.py`. Expected: all pass.** Commit.

### Task 3: Agents without tools; the model order; `--model-list`

**Files:**
- Modify: `bin/tiiny-names.py` (`agent`, `agent-list`), `bin/ttt` (global parser: `-A|--agent`, `--agent-list`; the role block near line 394; the `TTT_CHAT_MODEL` block), `bin/tiinylib.py` (`Device.ask(..., system=None)`, `stream_reply` callers, `model-list chat`), `bin/tiiny-options.py`, `bin/tiiny-decide.py`, `bin/tiiny-help.py`
- Test: `tests/test_shared_flags.py` (groups `agentfile`, `agent`, `model`)

**Interfaces:**
- Produces: `tiiny-names.py agent VALUE`. Stdout is exactly these lines, in this order, each value on one line:
  `path`, `model`, `template` (an absolute path or empty), `max_steps`, `builtin`, then one line for each MCP file (absolute paths). Warnings go to stderr. Exit 2 on a file that cannot be used.
- Produces: `tiiny-names.py agent-body PATH` prints the body (the system prompt).
- Produces: `tiiny-names.py agent-list` prints `NAME<TAB>DESCRIPTION`, the person's agents first, then the shipped ones that the person did not replace.
- Produces (bash, after the early phase): `AGENT_FILE`, `AGENT_MODEL`, `AGENT_TEMPLATE`, `AGENT_STEPS`, `AGENT_BUILTIN`, `AGENT_MCP=()`; and the environment variable `TTT_SYSTEM_FILE` (the agent file path) that the Python helpers read with `tiiny-names.agent_body`.
- Frontmatter rules: the file starts with a `---` line; keys are `name`, `description`, `model`, `mcp`, `template`, `max_steps`, `builtin`. A value is a scalar, or a list as `[a, b]` or as `- item` lines. `#` starts a comment after a space. Quotes around a scalar are removed. No frontmatter: the whole file is the body. Added after the review of PR 36 (F1, F2): the file is UTF-8, and a byte that is not is exit 2; a byte order mark is skipped; a file above 4 MiB is exit 2 before it is read; a key given twice is exit 2; a `#` inside quotes is part of the value. A symbolic link is followed, because a dotfiles setup makes every config file a link. Open for Teague: the reviewer suggests that a file with no frontmatter is refused as an agent; the plan keeps it as a body until he decides.

- [ ] **Step 1: Write the failing tests.**

Group `agentfile` (the helper alone):

| Case | Expected |
|---|---|
| the librarian example of the spec | the six fields as written; `mcp` resolved to `$XDG/ttt/mcp/librarian.json` |
| `mcp: [a, ./b.json]` and the `- item` form | two paths; `./b.json` starts at the agent file's folder |
| `mcp: pantry` with a cwd file `pantry` | the config file, never the cwd file (ruling 1) |
| unknown key `color: red`; `tools: Read, Grep` | exit 0; one warning for each on stderr |
| `max_steps: many`; `max_steps: 0` | exit 2 |
| a value with a carriage return or a NUL | exit 2, no traceback |
| no closing `---` | exit 2 |
| a 1 MB body | exit 0; `agent-body` prints it |
| `agent-list` with one config agent and two shipped | three lines, the config one first |

Group `agent` (through `ttt`):

| Case | Expected |
|---|---|
| `ttt ask -A terse hi`, body `Answer in one word.` | the device request has that system message, then the user message |
| the same on `prompt`, `code`, `options`, `review`, `judge`, `decide` | the body is in the system message, before the command's own text (ruling 3) |
| agent with `template: pantry` | the template is applied |
| `-A terse -T other` | `other` wins |
| `-A nope` | exit 2, both places named, no device request |
| `TTT_VIA_WOOLLAMA=1` with `-A terse`, with `--model X`, with `--model-list`, each on `code`, `review`, `judge`, `decide` | exit 2; the message names `TTT_VIA_WOOLLAMA`; no request to the device or to woollama (finding F8) |
| stage C1 only: an agent with `mcp:` or `builtin:` | exit 2: this agent needs tools, and this version of ttt has none; no device request. Stage C2 takes the refusal away, in the commit that makes the tools work (finding F4) |
| `ttt say -A terse hi` | exit 2: `-A is for the chat commands` |
| `ttt ask --agent-list` | the list; no device request |

Group `model`:

| Case | Expected |
|---|---|
| agent `model: smart`, no flag | the request uses the model that role `smart` gives |
| agent `model: <an installed id>` | that id |
| `--model X` and agent `model: Y` | X |
| agent `model: fast` and `--smart` | the agent's model (the order of the spec) |
| `ttt code --model X hi`, `ttt review --model X F`, `ttt judge --model X R C`, `ttt decide … --model X` | the request names X |
| `ttt decide … --model X --route Y` | exit 2 |
| `ttt ask --model-list`, with and without `-A` | the chat models; the marked one follows the order |
| `ttt prompt --model nope hi` | the message names `--model-list` |

- [ ] **Step 2: Run, see them fail, commit the tests alone.**
- [ ] **Step 3: Correct the pinned case** in `tests/test_cli_polish.py` ("a command with no --model refuses --model-list" used `prompt`): move it to a command that has no model (`ttt logs`). Own commit, with the reason (ruling 7).
- [ ] **Step 4: Implement the helper commands.** See them pass (group `agentfile`).
- [ ] **Step 5: Implement the wiring in `bin/ttt`.** The agent is read in the early phase, before the role is exported: `mapfile -t` over the `agent` output. `AGENT_MODEL` is a role (`fast`, `smart`, `coder`) or an id or an alias; a role sets `TTT_CHAT_ROLE`, the rest sets `TTT_CHAT_MODEL`. `TTT_CHAT_MODEL` now applies to the eight commands, and the `unset TTT_MODEL_FLAG` line goes.
- [ ] **Step 6: Run every test file. Expected: all pass but `test_music_port`.** Commit.

### Task 4: `ttt do` leaves the lists

**Files:**
- Modify: `bin/ttt` (`do` arm), `bin/tiiny-help.py`, `docs/manual.md`
- Test: `tests/test_shared_flags.py` (group `do`)

- [ ] **Step 1: Failing tests.** `ttt do "…"` (with the lackpy stub of `tests/test_do_config.py`) still prints its result, and stderr has one line that says `ttt do` will move to a plugin. `-q` hides the line. `ttt help` does not list `do`; `ttt do --help` still works. Completion does not offer `do`.
- [ ] **Step 2: See them fail; commit. Step 3: Implement (`note`). Step 4: Run `test_do_config.py` and `test_cli_polish.py` too. Commit.**
- [ ] **Step 5: Manual.** A section "Templates, agents" with a real transcript from the fake device for `-T` and `-A`. Run `mkdocs build --strict`. Expected: exit 0. Open the C1 pull request.

---

## Stage C2

### Task 5: The fake device answers with tool calls

**Files:**
- Modify: `tests/fakedevice.py`
- Test: `tests/test_tools.py` (group `fake`)

**Interfaces:**
- Produces: an entry of `FakeDevice(reply=[…])` can be a `dict`. It is sent as the `message` of the chat reply, so `{"role": "assistant", "content": None, "tool_calls": [{"id": "c1", "type": "function", "function": {"name": "echo", "arguments": "{\"text\": \"hi\"}"}}]}` scripts one tool call. A `str` entry works as today.
- Consumes: `dev.requests` (exists; `chats(dev)` in `tests/test_options.py` filters it) holds each request body, so a test reads the `tools` list and the `tool` messages that came back.

- [ ] **Steps:** failing case (a dict reply comes back as the message), commit, implement, run `tests/test_device.py` and `tests/test_options.py` (both use list replies), commit.

### Task 6: The tool loop becomes a module

**Files:**
- Create: `bin/tiinytools.py`
- Modify: `bin/tiiny-ask.py`
- Test: `tests/test_tools.py` (group `loop`); `tests/test_ask_code_jail.py` and `tests/test_ask_code_sandbox.py` must pass unchanged

**Interfaces:**
- `schema_of(tool) -> dict` (moved, with the `inputSchema` fix).
- `as_functions(tools, describe: dict | None = None) -> list[dict]`. With `describe`, only those names, with those descriptions (the squackit list). Without it, every tool with its own description.
- `result_text(result, limit: int) -> str`. Text parts joined; a part that is not text becomes the line `[image omitted]`; over `limit` it is cut, and the last line is `[cut: N more characters]`; empty is `(no results)`.
- `async loop(session, messages, chat, functions, *, max_steps, limit, on_call=None, refuse=None, rewrite=None, timeout=120) -> str | None`. `chat(messages, functions) -> {"message": …}`. `on_call(name, seconds)` is called after each call. `refuse(name, args) -> str | None` and `rewrite(text) -> text` are the hooks that keep the jail rules in `tiiny-ask.py`. Returns `None` at the step limit.
- `steps(flag=None, agent=None) -> int`, `chars() -> int` and `timeout() -> int`, each in the order of the Global Constraints. A value that is not a whole number above 0 is a `DeviceError` (exit 1 through `tiinylib.run`) that names its source: the flag, the variable, the agent file, or the `tools.` setting (the config reader gives the line number in `TTT_CONFIG_SOURCES`).
- `tool_config() -> dict` is the one reader of the `tools.` settings. Changed 2026-12-24 (plan `2026-12-24-config-system.md`, ruling R2): there is no `ttt/tools` file. Stage C2 adds five rows to `bin/config-keys.tsv`: `tools.pass` and `tools.deny` (a new TYPE `list`: every line of the key counts, and the reader joins the values with a space; the value is a variable name or a shell glob), and `tools.max_steps`, `tools.chars`, `tools.timeout` (TYPE `int`, above 0). Device keys are allowed. The bash reader of the config file exports them (`TTT_TOOLS_PASS`, `TTT_TOOLS_DENY`, and the three names of the Global Constraints), and `tool_config()` reads the environment. The rules of the config reader apply: an unknown key is a warning with the line number, and for a number key the later line wins, with a warning; for the two list keys every line counts. No setting gives empty lists and no numbers. Task 7 uses the same reader for the lists.

- [ ] **Step 1: Failing tests** (group `loop`), against a fake session object in the test (`list_tools`, `call_tool`), so this group needs no fastmcp:

| Case | Expected |
|---|---|
| reply 1 calls `echo`, reply 2 is text | the text; the second request holds a `tool` message with the echo |
| a 20000-character result, limit 8000 | the `tool` message is 8000 characters plus the cut line |
| a result with an image part | `[image omitted]` |
| arguments that are not JSON | the call is made with `{}` (today's rule) |
| a tool that is not in the list | `tool error: …`, the loop goes on |
| `call_tool` raises; `call_tool` sleeps past `timeout=0.2` | `tool error: …` in the `tool` message; the loop goes on |
| the model calls a tool at every step, `max_steps=3` | 3 chat requests, returns `None` |
| `refuse` returns a reason | the `tool` message is `refused: REASON`; `call_tool` was not called |
| `TTT_MAX_STEPS=x`, `TTT_TOOL_CHARS=0`, `TTT_TOOL_TIMEOUT=soon`, `tools.max_steps = x` in the ttt config file | `DeviceError`, and the message names the source |
| the order: flag 2, variable 3, agent 4, the `tools.max_steps` setting 5 | 2; without the flag 3; without the variable 4; without the agent 5; with none 12 |

- [ ] **Step 2: See them fail; commit.**
- [ ] **Step 3: Write `bin/tiinytools.py`.**
- [ ] **Step 4: Change `bin/tiiny-ask.py` to use it**, with `limit=2000` (its value today), `refuse=refusal`, `rewrite` that removes `/work/`. Its step-limit line stays on stderr. The exit code there becomes 1 (ruling 5): add that case to `tests/test_ask_code_sandbox.py` first, see it fail, in its own commit.
- [ ] **Step 5: Run `test_tools.py`, `test_ask_code_jail.py`, `test_ask_code_sandbox.py`. Expected: all pass.** Commit.

### Task 7: `-M` on the chat commands

**Files:**
- Create: `bin/tiiny-chat.py`, `tests/mcp_echo.py`
- Modify: `bin/tiinytools.py` (`read_mcp`, `server_env`), `bin/ttt` (`-M|--mcp` in the parser, repeatable; `--max-steps N`; a `chat_with_tools` function; the eight arms), `bin/tiiny-decide.py`, `bin/tiiny-help.py`
- Test: `tests/test_tools.py` (groups `mcpfile`, `mcp`)

**Interfaces:**
- `read_mcp(paths: list[str]) -> dict`: the joined `{"mcpServers": {…}}`. A file that is not JSON, has no `mcpServers` map, or repeats a server name is `ValueError` with a message that names the file and the server.
- `server_env(environ, own: dict) -> dict`: what ttt adds to the client's default list for one server. It is the pass-list names that `environ` holds, with `own` (the server's `env` map from the file) laid over them, less every name that a deny pattern matches. `read_mcp` puts the result under the server's `env`. ttt does not copy the whole environment.
- The pass and deny lists come from `tool_config()` (task 6). The deny list always starts with `TIINY_*`, `WOOLLAMA*`, `TTT_*`, `TL_*`; the file cannot take those away. Deny wins over pass and over `own`; a name that is dropped from `own` gets one `warn` line with the name, never the value.
- `tiiny-chat.py --who CMD [--mcp FILE]… [--max-steps N] [--max-tokens N] [--system TEXT]…`: the user message on stdin, the answer on stdout. The model is `d.require_chat_model()`, so `TTT_CHAT_MODEL` and `TTT_CHAT_ROLE` apply. Each `--system` text is one part of the system message, in order; the agent body (from `TTT_SYSTEM_FILE`) is the first.
- bash: `chat_with_tools USER_TEXT [SYSTEM_TEXT]` finds the Python with `code_py`, sets `FASTMCP_ENV_FILE=/dev/null`, and runs the runner. No fastmcp: `missing "fastmcp for -M" "install fastmcp, or name a python that has it in TTT_CODE_PY"` (exit 3). The check runs before the device is asked anything.
- `tests/mcp_echo.py`: tools `echo(text)`, `env()` (its environment as text), `big(n)` (n characters), `wait(seconds)`, `die()` (the server exits).

- [ ] **Step 1: Failing tests.** Group `mcpfile` needs no fastmcp. Group `mcp` is skipped, case by case and by name, when the test Python has no fastmcp; the last line of the run says how many were skipped.

| Group | Case | Expected |
|---|---|---|
| mcpfile | two files, different servers | one map with both |
| mcpfile | the same server name in two files; in one file and the agent's | exit 2; the message names the server |
| mcpfile | not JSON; no `mcpServers`; `-M nope` | exit 2; no device request |
| mcpfile | `server_env` with `TIINY_AUTH_KEY`, `TIINY_API_KEY`, `TIINY_KEY`, `TIINY_TOKEN`, `TIINY_TOKEN_FILE`, `TIINY_MAIN_PASSWORD`, `TIINY_HOST`, `WOOLLAMA_URL`, `TTT_X`, `TL_Y`, `OTHER_SECRET` in the environment, no `tools.` setting | an empty map |
| mcpfile | the same with `tools.pass = OTHER_SECRET` and `tools.pass = TIINY_*` | only `OTHER_SECRET` |
| mcpfile | `tools.deny = OTHER_*` and `tools.pass = OTHER_SECRET` | an empty map |
| mcpfile | a server `env` map with `MODE` and `TTT_X` | `MODE` stays; `TTT_X` goes, with one stderr line that names it and not its value |
| mcpfile | a ttt config file with all five `tools.` keys (`tools.pass` twice, one of them a glob) | no warning; each value is read |
| mcpfile | `tools.nope = 1` in the ttt config file | a warning with the line number; the line has no effect (the rule of the config reader) |
| mcpfile | `tools.max_steps = 3` then `tools.max_steps = 5` | 5, with a warning that names both lines |
| mcp | `ttt ask -M echo.json "say hi"`, scripted call to `echo` | the final text on stdout; the device saw the tool list and the `tool` message |
| mcp | the same on `prompt`, `code`, `review`, `judge`, `options`, `decide`, `dialog --via terminal` | each command's own output shape, built from the final text |
| mcp | scripted call to `env` | with each credential name above and `OTHER_SECRET` set in the test's environment, the `tool` message has none of them and no key value. This also pins the client's default: a fastmcp that starts to pass the whole environment turns it red |
| mcp | the same with `tools.pass = OTHER_SECRET` in the ttt config file | the `tool` message has `OTHER_SECRET` and no `TIINY_`, `WOOLLAMA`, `TTT_` or `TL_` name |
| mcp | `-v` | one stderr line for each call with the tool name and a time; no argument text, no result text |
| mcp | no `-v` | no tool line |
| mcp | call to `big(20000)` | 8000 characters and the cut line |
| mcp | call to `wait(5)` with `TTT_TOOL_TIMEOUT=1` | `tool error`, the run ends, exit 0 with the model's next text |
| mcp | call to `die()` | the run ends with a message, not a traceback; no `mcp_echo.py` process is left (checked by a pid file that the server writes) |
| mcp | a tool call at every step, `TTT_MAX_STEPS=2` | exit 1, one line on stderr |
| mcp | agent with `mcp: echo` and `-M other.json` | both servers' tools are in the request |
| mcp | agent with `max_steps: 1` | one tool step |
| mcp | agent with `max_steps: 1` and `TTT_MAX_STEPS=2`; then also `--max-steps 3` | two tool steps; then three |
| mcp | `--max-steps 2` on `ttt ask --code` | two tool steps |
| mcp | `ttt prompt hi --max-steps 2` with no `-M` and no agent with tools | exit 2: the flag is for a command that runs tools |
| mcp | `TTT_VIA_WOOLLAMA=1` with `-M echo` on `code`, `review`, `judge`, `decide`; the same with `--max-steps 2` | exit 2; the message names `TTT_VIA_WOOLLAMA`; no request to the device or to woollama (the rows for `-A` and `--model` are in task 3) |
| mcp | `PY` with no fastmcp and no `TTT_CODE_PY` | exit 3, the hint, no device request |
| mcp | `ttt say -M echo.json hi` | exit 2: `-M is for the chat commands` |

- [ ] **Step 2: See them fail; commit the tests alone.**
- [ ] **Step 3: Implement `read_mcp`, `server_env`; see group `mcpfile` pass.**
- [ ] **Step 4: Implement `bin/tiiny-chat.py` and `chat_with_tools`.** Measured on 2026-12-23 with fastmcp 4.2.7: a stdio server gets `HOME`, `LOGNAME`, `PATH`, `SHELL`, `TERM`, `USER` and nothing else from the parent. Measure it again on the installed version before you build (the `env()` tool shows it), and write the result in the commit message.
- [ ] **Step 5: Wire the eight arms.** With `AGENT_MCP` or `-M`, an arm sends its user text and its own system text to `chat_with_tools` in place of `device_chat` or `stream_reply` (ruling 4). `options` passes the answer to its JSON check as today, with one more try on a bad answer.
- [ ] **Step 6: Run every test file. Expected: all pass but `test_music_port`.** Commit.

### Task 8: The shipped agents

**Files:**
- Create: `share/agents/code.md`, `share/agents/librarian.md`
- Modify: `bin/ttt` (`ask` arm), `bin/tiiny-ask.py` and `bin/tiiny-librarian.py` (each reads its system prompt from the agent body), `bin/tiiny-help.py`, `docs/manual.md`
- Test: `tests/test_tools.py` (group `shipped`)

**Interfaces:**
- `share/agents/code.md`: `name: code`, a description, `builtin: code`; the body is the system prompt that `converse` has today, with `{path}` where the folder goes and without the selector guide (it stays in code).
- `share/agents/librarian.md`: `name: librarian`, a description, `builtin: librarian`; the body is the summarise prompt of `bin/tiiny-librarian.py`.
- bash: `AGENT_BUILTIN=code` on `ask` sets `CODE=1`; `librarian` sets `LIBRARIAN=1`. The two helpers get `TTT_SYSTEM_FILE`.

- [ ] **Step 1: Failing tests.**

| Case | Expected |
|---|---|
| `ttt ask -A code "q"` and `ttt ask --code "q"` | the same helper, the same arguments (recorded by a stub Python) |
| `ttt ask -A librarian --topk 3 "q"` and `ttt ask --librarian --topk 3 "q"` | the same |
| `ttt prompt -A code "q"` | exit 2: a built-in agent works on `ask` only |
| `ttt ask -A code -M echo.json "q"` | exit 2, with that reason |
| a config `agents/code.md` with no `builtin:` | it is used as a plain agent (the person's first) |
| `ttt ask --agent-list` | `code` and `librarian` with their descriptions |
| the system message of `ask --code` | equal to the text before this task (a copy of today's text is in the test) |

- [ ] **Step 2: See them fail; commit. Step 3: Implement. Step 4: Run `test_ask_code_jail.py`, `test_ask_code_sandbox.py`, `test_scripts_safe.py`, `test_cwd_safe.py` too. Commit.**
- [ ] **Step 5: Manual.** A section "Tools" with an MCP file example, the rule about the key, and a transcript. `mkdocs build --strict`: exit 0. One trial on a real unit, under the device's Slurm license, with `ttt state` before and after: `ttt ask -M <a small server> "…"`. Write the result in the pull request as measured. Open the C2 pull request.

---

## Stage C3

### Task 9: The input set

**Files:**
- Create: `bin/tiiny-items.py`
- Modify: `bin/tiiny-routes.py` (imports `gather`, `batch_items`), `bin/ttt` (`--text`, `--file` become arrays; `--batch`, `--batch-format`; a function `each_input`; the arms of ruling 9), `bin/tiiny-help.py`
- Test: `tests/test_shared_flags.py` (group `inputs`); `tests/test_new_routes.py` must pass unchanged

**Interfaces:**
- `tiiny-items.py [--text T]… [--file F]… [--batch F] [--batch-format lines|jsonl|yaml] [--join] [WORD]`: prints the items as a JSON list of `{"label": …, "text": …}`, in the order `--text`, `--file`, `--batch`, the argument, then stdin when nothing else is given. `--join` prints one item: the texts joined by a blank line. Errors are those of `classify` today (stdin named twice, a file that cannot be read, a bad jsonl line): exit 2.
- bash: `payload_text` keeps its fast path. With one `--text`, or one `--file`, or one argument, and no `--batch`, it starts no Python and behaves as today. Only a second input or `--batch` goes through `tiiny-items.py`.
- bash: `each_input FUNCTION` runs FUNCTION once for each item and prints the results as ruling 10 says. A failed input is handled as ruling 11 says; the message is `ttt CMD: input N (LABEL): …`. The label is cut at 40 characters and made one line.
- `tiiny-items.py record --format json|yaml N LABEL` reads the input text and the result (or `--error TEXT`) and prints one record. The YAML writer is our own (no PyYAML): `result: |2-` (the indent is always stated, so a first line that starts with spaces is safe) with two spaces of indent; an empty result, and a text that a block cannot hold (a control character, a line that ends in a space), is written as a JSON string, which YAML reads too. The yaml batch reader takes a document that starts with `n: ` and has a `result:` key as a record; any other document is plain text, as before. The jsonl batch reader takes an object with a `result` key as a record, and the item is `result`; an object without it gives its `text`, as today. A record with `error` and no `result` is left out, with one warning that gives its `n`.
- In a record, `text` is the input as the person gave it, before the template fill. `result` has no newline at its end.
- Output files with many inputs: `--out NAME.EXT` gives `NAME-1.EXT`, `NAME-2.EXT`, …; with no `--out`, the name of today with `-N` before the extension. `--out -` with more than one input is exit 2.

- [ ] **Step 1: Failing tests.**

| Case | Expected |
|---|---|
| `ttt ask --text a --text b` (replies `A`, `B`) | `A`, a line `---`, `B`; two device requests in that order |
| `ttt prompt --file x.txt --file y.txt`, `ttt code --batch q.txt`, `ttt options --batch q.txt` | one result for each, in order |
| `ttt review a.py b.py` and `ttt review --file a.py --file b.py` | two reviews, parted by `---` |
| `ttt ask --batch q.yaml --batch-format yaml` and the output of the first case given back as `--batch` | the items are parted at `---` |
| `ttt ask hello` | as today, no `---` |
| `ttt dialog --text a --text b`, `ttt options --pick --text a --text b` | one device request, with `a`, a blank line, `b` |
| `ttt image --text a --text b --out p.png`; the same on `say` and `music` with their own extension | two requests, `a` then `b`; files `p-1.png` and `p-2.png`; stdout has the two paths, one on a line, no `---` |
| `ttt image --text a --text b --out -` | exit 2 |
| `ttt image -T noir --batch subjects.txt` | one request for each line, each with the template filled |
| `ttt ask --text a --text b --json` (replies `A`, and a text with a `---` line in it) | two lines, each a JSON object with `n`, `label`, `text`, `result` |
| the same with `--yaml`, and its output given back as `--batch - --batch-format yaml` | two documents; read back, two items, and the second holds its `---` line whole |
| the `--json` output given back as `--batch - --batch-format jsonl` | two items: `A` and the second text (the results, not the inputs `a` and `b`) |
| `--yaml` with a result whose first line starts with four spaces; with an empty result; with a line that ends in a space | each reads back the same, byte for byte |
| a jsonl batch with a plain `{"text": "x"}` line, a record, and an `error` record | items `x` and the record's `result`; one warning for the third |
| `ttt ask -T pantry --text a --json` | the record's `text` is `a`, not the filled text |
| `ttt image --text a --text b --json` | two records; each `result` is a path |
| `ttt options "q" --json` (one input) | the bare list, as today |
| `ttt embed --file a.txt --file b.txt` | one embed request with the lines of `a.txt`, then those of `b.txt` |
| `ttt ask hello --json` | one record |
| `ttt options --batch q.txt --json` | each record's `result` is a list |
| `ttt embed --file l.txt`, `ttt rerank … --file l.txt` | as today: one item for each line (ruling 12) |
| `ttt embed --batch l.txt` | the same result as `--file l.txt` |
| five inputs, the device answers 500 on the third (`errors=`) | two results on stdout; stderr names `input 3`; exit not 0; no fourth request |
| five inputs, the device answers 413 on the third (a new option of the fake device, added here) | five results; the third is `ERROR<TAB>label`; stderr warns with `input 3`; exit 1; five requests |
| the same with `--json` | the third record has `error` and no `result` |
| `--batch-format yaml` with no `--batch`; `-` named twice | exit 2 |
| `ttt ask --text ""  --text b` | exit 2: an input is empty |
| `ttt ask -T pantry --text a --text b` | the template is applied to each |
| time | `ttt ask hello` starts no `tiiny-items.py` |

- [ ] **Step 2: See them fail; commit the tests alone.**
- [ ] **Step 3: Move `gather`, `batch_items`, `read` to `bin/tiiny-items.py`; `tiiny-routes.py` imports them. Run `tests/test_new_routes.py`. Expected: pass, unchanged.** Commit (a move, no behaviour change).
- [ ] **Step 4: Implement the bash side.** `-R` restores once, after the last input, not after each.
- [ ] **Step 5: Help and completion** (`STDIN` text, `--batch-format` picks exist already). Manual: the input table, with one transcript.
- [ ] **Step 6: Run every test file; `mkdocs build --strict`. Open the C3 pull request.**

---

## Not in this plan

- `skills:` in an agent file (spec, open point 1).
- An MCP server for the librarian corpus (spec: it is tiibrarian's work).
- A jail for `-M` servers (spec, open point 4).
- The key cache, the tutorial mode, zsh and fish completion.
- Removal of `ttt do` (it comes with the plugin design).
- Tools, agents or `--model` on the woollama path. Teague's idea for later (2026-12-23): woollama looks like one more configuration, as in `-C woollama`, and `TTT_VIA_WOOLLAMA` goes.
- A security model for tools as a whole (see "Known risk, accepted").
