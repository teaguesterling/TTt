# One vocabulary: shared flags, agents, tools, options, output modes

Status: approved by Teague, 2026-12-23, with the four open points as written.
Plan A: `docs/superpowers/plans/2026-12-23-output-modes.md`.

This design covers items 3, 4 and 13 of the 2026-12-22 change list, and the
direction given on 2026-12-23: a canonical set of flags, a way to call tools
from any chat command, `ttt options`, and one idea (`--agent`) in place of
`--librarian`, `--template` and `--mcp` as separate things.

It is one design and three plans, built in this order:

- Plan A: output modes for `dialog` and `image`.
- Plan B: `ttt options`, and a pick window.
- Plan C: the shared flag set, `--mcp`, `--agent`, and the shipped agents.

## Why

`ttt` has 41 flags, and 26 of them exist on one command only (counted on
2026-12-23 from the flag lists in `HELP` of `bin/tiiny-help.py`, one count for
each long spelling). A flag learned on one command does not carry to the
next. `--file` works on three commands, `--text` on one, `--template` on two.
Tools exist in two hard-wired forms (`ask --code`, `ask --librarian`) and one
separate program (`do`). A person cannot say "this command, with these tools
and this system prompt" in one way.

## Goals

- A flag means the same thing on every command that takes it.
- Any chat command can use tools that the person names.
- A named agent bundles a system prompt, tools and a model choice in one file.
- `ttt options` turns a question into a short list of choices.
- `dialog` can show a rendered answer, and works with no zenity.
- `image` can show or open the picture.

## Non-goals

- A plugin system. `ttt do` waits for it (see "What leaves").
- The key cache. It has its own design section, still open.
- zsh or fish completion.
- A rewrite in another language.

## Anti-goals

- A tool or agent file that is picked up from the current folder. A file found
  there can start commands and can name the URL that the device key goes to.
  ttt reads an MCP or agent file only when the person names its path, or when
  it is in the ttt config directory.
- An old flag that stops working without a notice.
- A browser that opens when the person did not ask for one.

## The shared flag set

Four groups. A command takes a flag only where the flag has a meaning for it.
Help and completion come from the same table, as today.

| Group | Flags | Applies to |
|---|---|---|
| Run | `-C`, `--device`, `-R`, `--keep`, `-q`, `-v` | every command (done) |
| Input | `TEXT...`, `-`, `--text`, `--file` (repeatable), `--batch`, `--batch-format` | every command that takes text or a file |
| Shaping | `--model`, `--model-list`, `--smart`, `-T/--template`, `-M/--mcp`, `-A/--agent`, `--agent-list` | `--model`: every command with a model. The others: the chat commands |
| Output | `--out FILE` (`-` is stdout), `--json`, `--as plain\|rich`, `--via NAME`, `--open`, `--play` | where the output kind fits |

The chat commands are `ask`, `prompt`, `dialog`, `options`, `judge`, `decide`,
`code`, `review`.

Rules:

- `--text` and `--file` come to every text command, with the meaning they have
  in `classify` today: `--file` is one input, and it is repeatable.
  Except `embed` and `rerank`, whose `--file` stays a list of one item for
  each line; their `--batch FILE` is the same file (Teague, 2026-12-23).
- A command that takes one input and gets several runs once for each, and
  prints one result for each, in order. This is the `classify` rule. Plan C
  lists the commands that get it; a command with one natural input (`image`,
  `say`) joins its inputs with a blank line.
  (Changed 2026-12-23: `image`, `say` and `music` give one result for each
  input; only `dialog`, `options --pick` and `do` join. `--json` and `--yaml`
  give one record for each input.)
- `--out -` writes the bytes to stdout for the commands that make a file.
- No flag is renamed in these plans. Every flag that exists today keeps its
  spelling and its meaning; the plans only add flags, and add existing flags
  to more commands.
- (Corrected 2026-12-23, finding F5: `-T` is taken since plan B, as the short
  form of `--template` on prompt, dialog and options. Only `-M` and `-A` are free.)
- The short forms `-T`, `-M`, `-A` are free today (measured: the flag parser in
  `bin/ttt` has only `-C`, `-R`, `-q`, `-v`, `-n`, `-s`, `-h`). `options -n N`
  reuses `-n`, which `logs` has as "lines"; both mean a count.
- `--play` is not new: `say` and `music` have it, and it stays there only.
- `--via` is one flag with a value list for each command: `dialog` and
  `options --pick` take `zenity|terminal|browser|tk`; `image` takes
  `chafa|jp2a|sixel|open|file`. Help and completion show the list of the
  command on the line.

## Templates (`-T`, `--template`)

As today: a file. `{{input}}` in it is replaced by the input; with no
placeholder the input is added after a blank line. New: the short form `-T`,
and all chat commands take it. (Added 2026-12-23: `say`, `music`, `image`,
`embed` and `rerank` take it too, as plain text work: `embed` fills it for
each item, `rerank` for each candidate.)

One lookup rule serves `-T`, `-M` and `-A`. The value is a path when it holds
a `/` (`-T ./pantry.md` is that file in the current folder). A file in the
current folder is never found by its bare name (changed 2026-12-23, review
finding F1: an agent or MCP file can start a program). Else it is a name: ttt reads `KIND/NAME.EXT` in
the ttt config directory (`${XDG_CONFIG_HOME:-~/.config}/ttt/`), where KIND
and EXT are `templates` and `.md`, `mcp` and `.json`, `agents` and `.md`. A
name is never given with its extension. For an agent only, the shipped ones
(`share/agents/NAME.md` beside `bin/`, found as `$HERE/../share/agents`) are
read after the person's. Nothing else is searched. Not found is exit 2, and
the message names each place that was read.

## Tools (`-M`, `--mcp`)

`-M FILE` names an MCP configuration: JSON with an `mcpServers` map, the shape
most MCP clients read. A bare name is `mcp/NAME.json` in the ttt config
directory. The flag is repeatable; the maps are joined, and a server name that
appears twice is an error.

With `-M`, the chat command runs a tool loop: the device model sees the tools,
calls them, and ttt returns the results, until the model answers or a step
limit is reached (12, as `ask --code` today; `TTT_MAX_STEPS` changes it). The
loop is the one in `bin/tiiny-ask.py`, taken out into a module that both use.

- The Python needs `fastmcp`. ttt finds one as `ask --code` does today, and
  says how to get it when there is none (exit 3).
- With `-v`, each tool call prints one line: the tool name and the time. The
  arguments and the result are not printed.
- What stays in `code` only: the squackit tool list, the selector guide, the
  path rewriting and the jail. The shared loop has: list the tools, pass their
  schemas (with the `inputSchema` fix that `bin/tiiny-ask.py` has), call, give
  back the result, count steps.
- A tool result is passed to the model as text. A part that is not text (a
  picture) becomes the line `[image omitted]`. A result over 8000 characters
  is cut there, with a line that says how much was cut; `TTT_TOOL_CHARS`
  changes the limit. Call of the designer: the device models have a small
  context.
- ttt does not put these servers in a jail. They are the person's own
  configuration, named by the person. The `code` agent keeps its jail.
- The device key is never passed to a server. A server gets the short default list of
  the MCP client (`HOME`, `PATH` and a few more; measured), the names on the
  person's pass list, and its own `env` map. No `TIINY_*`, `WOOLLAMA*`,
  `TTT_*` or `TL_*` name ever goes, and the person can add deny patterns.
  The lists are the `tools.pass` and `tools.deny` settings of the ttt config file
  (2026-12-24: one settings file, no `ttt/tools` file; first changed
  2026-12-23, review finding F2: the first list of names was incomplete). A test starts a server that prints
  its environment and checks that the key is not in it.

## Agents (`-A`, `--agent`)

An agent is one markdown file, in the shape of a Claude Code subagent file:

```markdown
---
name: librarian
description: Answers from the tiibrarian corpus, with citations.
model: fast            # a role, an alias or a model id; optional
mcp: librarian         # a name or a path, or a list of them; optional
template: cite         # a name or a path; optional
max_steps: 6           # optional
---
You answer only from the passages that the tools return. Cite each claim as [n].
```

- The body is the system prompt.
- A bare name is looked up in the ttt config directory (`agents/NAME.md`), then
  in the agents that ship with ttt (`share/agents/`). A path is used as given.
- A flag on the command line wins over the same field in the file: `--model`
  over `model:`, `-T` over `template:`. `-M` is the exception: its servers are
  added to those of `mcp:`. A server name that appears twice, in any of them,
  is an error (exit 2).
- The model. Each chat command has a role today, set in `bin/ttt` before the
  command runs (`fast` for `ask`, `prompt`, `dialog`; `coder` for `code` and
  `review`). `options` uses `fast`. The order is: `--model`, then the agent's
  `model:`, then `--smart`, then the command's role. So the agent file is read
  in the shell's early phase, before the role is set; `--model-list` shows the
  role that this order gives.
- `--agent-list` prints the names and descriptions, the person's first.
- `skills:` is not in this design. Call of the designer: a skill is a file of
  instructions loaded on demand, and the device models have a small context.
  A system prompt and tools cover the cases we have. It can be added later
  without a change to the file shape.
- Unknown frontmatter keys are a warning, not an error, so a Claude Code agent
  file can be tried as it is. `tools:` (a Claude Code tool list) is ignored
  with that warning.

Shipped agents:

- `code`: what `ask --code` does today, jail included. `ask --code [DIR]` stays
  as the short form. Its tool server is built in, not an `mcp:` line, because
  of the jail.
- `librarian`: what `ask --librarian` does today. `ask --librarian` stays as
  the short form, with `--topk`, `--chars`, `--corpus`, `--raw`. Call of the
  designer: in plan C it stays a built-in pipeline (embed, search, summarise)
  behind the agent name. Making it a true tool-calling agent needs an MCP
  server for the corpus, which is tiibrarian's work, not ttt's.

`code` and `librarian` are built-in: their files in `share/agents/` carry the
name, the description and `builtin: code` (or `librarian`), and the body is
the system prompt that the code uses today, moved into the file. A built-in
agent works on `ask` only, and takes no `-M` (exit 2 with that reason). The
librarian's own flags work with `-A librarian` as with `--librarian`.

## `ttt options`

```text
$ ttt options "what should we make for dinner" -T pantry.md
1  Sheet-pan chicken     40 min, uses the chicken that expires first
2  Lentil soup           30 min, nothing to buy
3  Fried rice            20 min, uses yesterday's rice
```

- The model returns 2 to 5 options, each with a short label and one line that
  says what it costs or gives. `-n N` asks for exactly N.
- Output: one line for each option, tab-separated (number, label, line), in
  columns on a terminal. `--json` prints the list.
- `--pick` shows the options and asks for one. With a display and zenity it is
  a list window; in a terminal it is a numbered prompt; with neither it is an
  error (exit 2). It prints the picked label, and exits 1 when the person
  cancels. `--pick --json` prints the picked option.
- `--other` adds a free-text row to the pick.
- It is a chat command: `-T`, `-M`, `-A`, `--model`, `--smart` apply.
- `--json` prints a list of objects with `label` and `detail`. With `--pick`
  it prints one such object; a typed `--other` answer is
  `{"label": TEXT, "detail": "", "other": true}`, and without `--json` it is
  the text.
- The pick UI never uses stdout: the window is zenity, and the terminal prompt
  reads and writes `/dev/tty`. So `options --pick | next` works.
- Columns are used when stdout is a terminal; a pipe gets the tab-separated
  lines.
- The model's answer is asked for as JSON and checked. One bad answer is asked
  for again, once; then it is an error that shows what came back.

`ttt dialog --choices A --choices B "Question"` is the pick window with no
model: it shows the choices and prints the picked label. Cancel is exit 1. It
is what `options --pick` uses, and scripts can use it alone.

## Output modes: `dialog`

`--as plain` (default): the answer as the model wrote it, as today.
`--as rich`: the answer laid out (headings, lists, tables, code blocks).

`--via` says where it is shown:

| `--via` | Rich answer is | Used by default when |
|---|---|---|
| `zenity` | laid-out text in zenity's text window, monospace | there is a display and zenity |
| `terminal` | colour output on the terminal | there is no display, or no zenity and no tkinter |
| `browser` | one HTML file, opened with `xdg-open` | never by default |
| `tk` | a tkinter window | there is a display and tkinter, and no zenity (Teague, 2026-12-23: use whichever is here) |

- The layout comes from `duckeye` when it is on PATH (`-t ansi`; the colour
  codes are removed for zenity). Measured: 0.19 s for a short answer. Without
  duckeye it comes from the Python `rich` module; with neither, the text is
  shown as written and one notice says why.
- HTML comes from `duckeye -t html`, else the Python `markdown` module, else
  the text in a `<pre>` block. The file goes in `$XDG_RUNTIME_DIR/ttt/`, mode
  0600, and the answer is escaped.
- `--via tk` with no tkinter is an error that names the package (exit 3).
- zenity 4 has no HTML widget (its help lists only `--font`), so zenity cannot
  show real rich text. That is why the default is laid-out text.
- The answer still goes to stdout as written whenever stdout is not a
  terminal, so a dialog stays a pipeline stage. With `--as rich --via terminal`
  and stdout a terminal, stdout gets the layout in place of the raw answer.
- The question entry uses the same `--via`: zenity, tk, or a terminal prompt.
  `browser` shows answers only; its entry is the terminal prompt.
- Today `dialog` with no zenity prints a notice and uses text. That stays, and
  is now named `--via terminal`. An explicit `--via` that cannot work is an
  error (exit 3); the default never is.

## Output modes: `image`

- `--open`: after the file is written, open it with `xdg-open`.
- `--via chafa|jp2a|sixel|open|file`: how the picture is shown. `file` shows
  nothing and prints the path, as today. With no `--via`: on a terminal,
  `chafa` when it is on PATH, else `file`; not on a terminal, `file`.
- `--out -`: the PNG bytes go to stdout and nothing is shown.
- A viewer that is named and not installed is an error that names it (exit 3).
- No Python image library is added.

## What leaves

- `ttt do` leaves the help and the manual's main list, and prints one notice
  on each run that says it will move to a plugin. It keeps working. Removal
  comes with the plugin design.
- `--dialog` on `prompt` stays as a spelling of `ttt dialog`.

## Approaches considered

1. **One design, three plans (chosen, by Teague, 2026-12-23).** The flag names
   are fixed once; the visible features come first.
2. Agents and tools first. Rejected: the visible features would come last.
3. Small pieces as they come. Rejected: a flag chosen early may need a rename.

For rich text in `dialog`: browser page, tkinter, zenity with Pango markup.
Teague's answer: all of them behind an option, zenity by default, and duckeye
for the layout. Pango markup is not built: duckeye's layout does more.

## Tests

As today: plain scripts against `tests/fakedevice.py`, a failing case first.

- The fake device gets tool calls: a queue of scripted replies, where a reply
  can be a `tool_calls` message.
- The MCP test server is a small stdio server in `tests/`, written with
  `fastmcp`. Cases that need it are skipped, by name, when the Python has no
  `fastmcp`; the run says how many were skipped.
- zenity, tk, `xdg-open`, `chafa`, `jp2a` and `duckeye` are stub programs on
  PATH that record their arguments, as the vendor stub does today.

## Left to the builder

- The exact module split of the tool loop taken out of `bin/tiiny-ask.py`.
- The wording of notices and errors, in the style of the existing ones.
- The prompt that asks the model for options, and its JSON check.
- Which commands get "many inputs, one result each" in plan C, after a read of
  each command; the list goes in that plan.

## Open points for Teague

1. `skills:` is left out of the agent file (see Agents).
2. `--as markdown` is left out: the model's answer already is markdown, so it
   equals `plain`.
3. `librarian` stays a built-in pipeline behind the agent name.
4. `-M` servers run with no jail, and never get the device key.
