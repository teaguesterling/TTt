# ttt: the manual

`ttt` runs tasks on a Tiiny unit: ask, review, rank, draw, read pictures. The vendor `tiiny` CLI manages the unit itself.

Every block below is a real run against a unit called `mytiiny` on 2026-12-10, with `ttt` at commit `61c0f48`. The loaded chat model was `Qwen/Qwen3.6-35B-A3B-Turbo`. The only edits: unit names are changed (this one to `mytiiny`), addresses, home paths and one instance id are replaced with `<…>` or `~`, and long output is cut where marked.

The sections that came later say so where their blocks are from another day, or from the test device of the test suite and not from a unit. The help pages in this manual are from 2026-12-24.

## ttt and tiiny

| You want to | Use | Why |
|---|---|---|
| Ask, write code, review, rank, draw, OCR, embed | `ttt` | These are tasks. The vendor CLI does not wrap most of them. |
| See health, NPU use, models | `ttt status`, `top`, `models` | Each one runs `tiiny` on the unit that `ttt` selected. |
| Load or unload a model | `ttt load`, `ttt unload` | `tiiny` does the work. `ttt` adds role names such as `embed`. |
| Scan, connect, log in, download a model | `tiiny`, or `ttt tiiny …` | Device management belongs to the vendor CLI. |

`ttt` talks to the unit's API itself for tasks, and hands device commands to `tiiny`. It gets the unit's key from `tiiny`, so `tiiny` must be on `PATH` (or set `TIINY_AUTH_KEY`).

## First run and picking a unit

Run `doctor` first. It checks each hop and names the one that failed. `ttt tutorial` shows the steps of [the first session](tutorial.md) one at a time, and keeps your place.

````text
$ ttt -C mytiiny doctor
name <unit-ip>            (direct address, device mytiiny)
reachable :80                 yes (HTTP 200)
/data                         unlocked
management API                yes (http://<unit-ip>/api/v1)
NPU                           49% used, 51% free (models are budgeted as a % of it)
models loaded                 Qwen/Qwen3.6-35B-A3B-Turbo
woollama 127.0.0.1:47600      down (optional — only needed if you route through it)

all checks passed.
````

*exit 0 · 2.8 s*

With two or more units, say which one. `-C NAME` means the vendor config `~/.local/tiiny/NAME.json`. This shows the same alias table through the `--device` spelling:

````text
$ ttt --device mytiiny models --aliases
fast    Qwen/Qwen3.6-35B-A3B-Turbo
smart   Qwen/Qwen3.6-35B-A3B
coder   Qwen/Qwen3.6-35B-A3B-Turbo
embed   Qwen/Qwen3-Embedding-0.6B
rerank  not installed
ocr     Qwen/Qwen3.6-35B-A3B-Turbo
image   abenzerps/Qwen-Image-2.1-Uncensored-Quantized
tts     not installed
asr     not installed
music   not installed
35b     Qwen/Qwen3.6-35B-A3B
small   Qwen/Qwen3-8B
````

*exit 0 · 2.6 s*

`TTT_DEVICE` does the same for a whole shell. `-C` wins over it.

````text
$ TTT_DEVICE=mytiiny ttt status
Device: <unit-ip>
Connected: True
Activated: True
Service version: 0.1.60
NPU-COMPUTE  [████████████████████                    ] 49.0%
SOC          [██                                      ] 5.2%
RAM          [████                                    ] 9.8% 3.0 / 31.1 GiB 
DISK         [████████████                            ] 30.0% 260.6 / 869.8 GiB 
NPU-RAM      [███████████████████                     ] 48.6% 23.3 / 47.9 GiB 
  Qwen/Qwen3.6-35B-A3B-Turbo 49%
````

*exit 0 · 2.3 s*

### Naming your units

A name is what `-C` takes. Log in to a unit with `tiiny`, name it, then do the same for the next one:

```bash
tiiny scan && tiiny connect && tiiny login
ttt config add mytiiny
ttt config default mytiiny
```

`ttt config add` saves a copy of the vendor config, key included, as `~/.local/tiiny/NAME.json`, readable only by you. `ttt config` lists the names with their addresses, and marks the default with `*`. `ttt config default NAME` writes `TTT_DEVICE=NAME` in the ttt config file, so `TTT_DEVICE` in your shell, `--device` and `-C` still win over it. `ttt config default --none` goes back to the unit `tiiny` is logged in to. `ttt config remove NAME` deletes that copy. `ttt config add NAME --from FILE` names the unit of another vendor config file, not the one `tiiny` is logged in to now, and `--force` replaces a name that an earlier `config add` made. A name that is in `devices.toml` is not replaced: change it in that file. None of these contacts a unit, so run `ttt -C NAME doctor` after `add`.

With a default set, `TIINY_IP` and `TIINY_HOST` are ignored, as they are with `-C`. If a unit's address changes, run `ttt -C NAME tiiny scan` and `connect` again.

`TIINY_AUTH_HOST` names the host for the unlock call. For a device that is not direct, the key goes to that host, so set it only to a host you trust.

These commands are tested on a fake device only; none is captured from a unit here.

The help index fits a phone screen (40 columns).

````text
$ (export COLUMNS=40; ttt --help)
ttt - task commands for a Tiiny device
tiiny manages devices; ttt adds tasks.

Text and code
  ask TEXT      ask a question
  prompt TEXT   text in, text out
  dialog        the same, in a window
  code TEXT     write code
  review FILE   review a file
  judge R C     grade C against R
  decide Q      pick one option
  options Q     lay out the choices
  classify Q T  yes/no, choice or score
  rerank Q C..  order by relevance
  duckeye TEXT  write a duckeye command
[… 73 more lines cut]
````

*exit 0 · 0.0 s*

Each command has its own page, which also wraps to the terminal width.

````text
$ COLUMNS=40 ttt image --help
ttt image TEXT
  Make a picture from a description. The
  model it loads stays loaded. If the
  device unloads other models to fit it,
  ttt names them. Needs the vendor tiiny
  CLI, which uses the key in its vendor
  config file: TIINY_AUTH_KEY does not
  reach it. With more than one input,
  there is one file for each, and stdout
  gets the paths: --out NAME.EXT gives
  NAME-1.EXT, NAME-2.EXT.

-T, --template NAME|FILE
  Put the text where the template says
  {{input}}, or after it when it has no
  {{input}}. NAME is templates/NAME.md
  in the ttt config directory
  ($XDG_CONFIG_HOME/ttt, or .config/ttt
  in your home). A value with a / is a
  file: ./card.md is card.md in this
  folder. A file here is never found by
  its bare name.

-R, --restore
  Afterwards, unload this model and load
  again what the device unloaded for it.
  TTT_RESTORE=1 does this every time.

[… 61 lines cut: one block like these for each flag]

Any command takes -C NAME|FILE (or
--device NAME) to pick the device, -q to
hide progress lines, and -v to show each
request. -m, -T and --think may stand
before the command or behind it. Exit
codes: 0 ok, 1 failed, 2 bad usage, 3
something is missing.
````

*exit 0 · 0.1 s*

## Asking and writing

`ask` is a plain question to the loaded chat model.

````text
$ ttt -C mytiiny ask "Give me a tar command that extracts only the docs/ folder from release.tar.gz."
```bash
tar -xzf release.tar.gz -C . docs/
```

**Explanation:**
- `-x`: Extract files
- `-z`: Decompress with gzip (since it's `.tar.gz`)
- `-f release.tar.gz`: Specify the archive file
- `-C .`: Change to the current directory before extracting (this is important so the extracted files appear in your current working directory)
- `docs/`: The only path to extract from the archive
````

*exit 0 · 7.0 s*

`-` reads the question from a pipe, so you can put your instruction and your data together.

````text
$ (echo "Group these commit subjects into themes, one line per theme:"; cat commits.txt) | ttt -C mytiiny ask -
Merge pull requests (#8, #9, #10) for various `do` command safety and configuration fixes (read-only modes, CWD isolation, model restoration)
Merge pull request (#7) fixing terminal dependency issues with the `load` command
````

*exit 0 · 6.2 s*

An answer stops at 1200 tokens, and stderr says so when that happens. While the device has not answered, stderr says that too, after 10 seconds and then every 30. `ttt` gives up after 300 seconds; `TTT_TIMEOUT=60 ttt ask …` makes that 60.

`prompt` is the pipe-friendly form. `--template` puts your input where the file says `{{input}}`; here `tldr.md` asks for two bullets.

`-T` (or `--template`) takes a name or a file, on every command that takes a text:

- A name, such as `-T pantry`, is `templates/pantry.md` in the ttt config directory (`$XDG_CONFIG_HOME/ttt/`, or `.config/ttt/` in your home). If that file is not there, ttt looks in the `share/templates` folder that ships with it. Your file wins.
- A value with a `/` is a file. `-T ./card.md` is `card.md` in the current folder.
- A file in the current folder is never found by its bare name. `-T card.md` is an error, and the message gives `./card.md`.

ttt ships these templates: `summarize`, `explain`, `translate`, `proofread`, `bullets`, `commit-message` and `options`. Tab completion for `-T` lists them with your own.

A template can start with a front matter block. The first line is exactly `---`. Then come `key: value` lines, then a line `---`. ttt reads two keys: `role` (the default role for this template) and `description` (help text for completion). Other keys are ignored; a template never names a model. The block is not sent to the model. If the block does not parse, it stays part of the text. A template is only data: ttt fills `{{input}}` and runs nothing.

On `say`, `music` and `image` the template is plain text work: no model reads it. A template `A rain-wet street at night. In the scene: {{input}}` gives each picture the same scene. `embed` fills the template for each item, and `rerank` for each candidate, not the query.

```
$ ttt say -T time "12:05"                 # the template time.md: The time is {{input}}.
$ ttt image -T noir "a fox with a suitcase"
$ ttt embed -T passage "first text" "second text"
```

````text
$ ttt -C mytiiny prompt --template ./tldr.md --file embedder-watchdog.md
*   This dependency-free watchdog automatically detects and resolves a specific "wedged" state in Tiiny NPU model servers by stopping all models to release the NPU before restarting the target, distinguishing true wedges from network path failures via API checks.
* It operates safely with dry-run capabilities and comprehensive safeguards (such as thrashing guards and cooldowns), demonstrating 100% recovery success on a multi-day workload while requiring zero human intervention.
````

*exit 0 · 8.8 s*

The same with a pipe. `explain.md` asks for a two-sentence explanation of its input.

````text
$ ttt -C mytiiny unlock --help | ttt -C mytiiny prompt --template ./explain.md
You need to run this command after rebooting because your device's storage remains locked and will reject any requests with an HTTP 502 error until it is unlocked. Additionally, you can use the `-C` flag to specify which device you are targeting, and be aware that a "0" exit code indicates success while other numbers indicate various errors or failures.
````

*exit 0 · 6.9 s*

**Trap:** an instruction as an argument *replaces* the pipe. Below, the piped help page never reaches the model, so it explains rebooting in general.

````text
$ ttt -C mytiiny unlock --help | ttt -C mytiiny prompt "Explain this to someone who just rebooted their unit, in two sentences."
Rebooting simply restarts your device’s computer system, which clears temporary glitches and refreshes its memory. This process helps resolve minor software issues without affecting your personal files or settings.
````

*exit 0 · 5.9 s*

`code` asks for code.

````text
$ ttt -C mytiiny code "A bash one-liner that lists the 5 largest files under the current directory, with human-readable sizes. Reply with the command and one line of explanation."
```bash
find . -type f -exec du -h {} + | sort -hr | head -n 5
```
This command finds all regular files (`-type f`) in the current directory, calculates their human-readable disk usage (`du -h`), sorts the output numerically in reverse order (`sort -hr`) to get largest first, and displays the top five lines.
````

*exit 0 · 7.0 s*

`--think` turns the model's reasoning on. This run took 48 s; the plain run above, a smaller task, took 7 s. `--think` can stand before the command or behind it.

````text
$ ttt -C mytiiny code --think "Write a Python function that merges overlapping integer intervals. Code only, under 15 lines."
```python
def merge(intervals):
    if not intervals: return []
    intervals.sort(key=lambda x: x[0])
    res = [intervals[0]]
    for s, e in intervals[1:]:
        if s <= res[-1][1]: res[-1][1] = max(res[-1][1], e)
        else: res.append([s, e])
    return res
```
````

*exit 0 · 47.5 s*

`ttt dialog` is `prompt` for a person: it asks in a window or on the terminal, and shows the answer there. `ttt options` asks the model for choices. The next two sections are about them; neither has a capture from a unit here.

### Text options: `--think`, `--max-tokens`, `--cutoff`, `--as`

Nine commands ask a chat model: `ask`, `prompt`, `dialog`, `options`, `judge`, `decide`, `code`, `review` and `chat`. Each takes the same options.

**`--think` and `--no-think`.** `--think` lets the model reason before it answers. `--no-think` turns reasoning off for one call. The setting `chat.think` (1, true, yes or on) makes `--think` the default; `--no-think` still wins for its call. `--smart` is the older name of `--think` and works as before. `--fast` is the opposite bundle: no reasoning, the normal limit and, when no chat model is loaded, the fast model (see the role `fast` under Model names). It wins over the settings `model` and `chat.think`; `--model` and an agent's model still win over it. On `code` and `review`, `--fast` replaces the coder role with the fast model. When another chat model is loaded, `--fast` does not swap it and says so in one line. Of `--think`, `--no-think` and `--fast`, the last one wins. On a command that asks no chat model, each of these flags is an error (exit 2).

```bash
ttt ask --think "which of these two plans has the smaller risk?" --file plans.md
ttt config set chat.think 1          # reasoning for every chat command
ttt prompt --no-think "one word: yes or no?"
```

**`--max-tokens N`.** The limit of one answer, in tokens: a number from 1 to 1000000. With no flag, the setting `chat.max_tokens` gives the limit, else each command has its own (for `ask`, `prompt` and `dialog`: 1200, and 16384 with `--think`). The value is for one call: a chat thread does not store it. ttt does not raise a limit that you give. It can lower one that does not fit in the context of the model. When the limit cuts an answer, stdout has the part that came, stderr has one line, and the exit code is 4:

```text
ttt ask: the answer stops at the limit of 300 tokens. Give more with --max-tokens.
```

**`-x LEVEL`, `--cutoff LEVEL`.** What a command does when the limit cut the answer. The setting `chat.cutoff` gives the default level; with no setting it is `error`.

| Level | Answer on stdout | Line on stderr | Exit code |
|---|---|---|---|
| `ok` | yes | no | 0 |
| `warn` | yes | yes | 0 |
| `error` | yes | yes | 4 |
| `fail` | no | yes | 4 |

```bash
ttt code -x fail "a parser for ini files" > parser.py || echo "not whole: nothing written"
ttt ask --cutoff warn --max-tokens 200 "the short version, please"
ttt config set chat.cutoff warn      # a cut answer is a warning for every chat command
```

- `-q` hides the line at every level. The exit code stays.
- Exit code 4 means that the limit cut the answer, and nothing else. A device error is still 1, and a usage error is 2.
- With `fail`, a command that prints the answer as it comes prints nothing until the answer is whole.
- With many inputs, a cut answer does not stop the run. Its result is kept; with `fail` its line is `ERROR`. The run ends with 4 when nothing else failed.
- `ttt chat` stores a cut answer in the thread at every level.
- `ttt decide` needs a whole record: a cut reply is a bad reply there (exit 2), at every level.

**`--as plain|rich|html|json`.** How the text on stdout looks. `ocr`, `asr`, `listen` and `duckeye` take it too.

| Form | What stdout gets |
|---|---|
| `plain` | The text as the model wrote it. This is the default. |
| `rich` | The layout for a terminal: headings, lists, tables, code. Into a pipe or a file it is `plain`, so no escape character goes into a file. |
| `html` | One whole HTML page. It runs no script. |
| `json` | The `--json` output of the command where it has one (`ask`, `prompt`, `code`, `review`, `options`, `decide`). For the others, one object on one line: `{"result": "TEXT"}`. |

```bash
ttt ask --as rich "explain rsync --link-dest, with a table"
ttt review --as html backup.sh > review.html
ttt ocr --as json scan.png | jq -r .result
```

- `rich` and `html` lay out one answer. With more than one input, use `--as json` or `--as plain`.
- For `rich` and `html`, ttt waits for the whole answer, then lays it out. A call that fails prints nothing on stdout and keeps its exit code.
- `--as` stands behind the command word.
- `ttt dialog` keeps its own two forms, `plain` and `rich`, because it shows the answer to a person. For a page or a record, use `ttt prompt --as html` or `ttt prompt --as json`.
- `ttt options --pick` shows the choices to a person, so it does not take `--as`.

### Dialog: how the answer is shown

`ttt dialog` is `ttt prompt` for a person. Two flags say how the answer looks and where it goes.

`--as plain` (the default) shows the answer as the model wrote it. `--as rich` lays it out: headings, lists, tables and code blocks. The layout comes from `duckeye` when it is installed, else from the Python `rich` module. With neither, you get the answer as written, and one notice says why.

`--via` says where the answer is shown:

| `--via` | The answer is shown | Needs |
|---|---|---|
| `zenity` | in zenity's text window; a rich answer is laid-out text in a monospace font | zenity and a display |
| `terminal` | on the terminal, in colour when it is rich | nothing |
| `browser` | as one HTML page | `xdg-open`, or the program that `TTT_OPENER` names |
| `tk` | in a tkinter window | the `python3-tk` package and a display |

With no `--via`, ttt takes the first that works: zenity, then tkinter, then the terminal. The two windows need a display. That default never fails. A `--via` that you name and that cannot work is an error (exit 3), and ttt says what is missing before it asks the device anything.

- The answer is written once. When a window shows it (`zenity`, `tk`, `browser`) and stdout is a terminal, the terminal gets no second copy. A pipe or a file on stdout still gets the answer as the model wrote it, so `ttt dialog "..." --as rich | tee notes.md` keeps the plain text.
- `--out FILE` also writes the answer to FILE. Stdout then gets it only with `--via terminal`.
- With `--as rich --via terminal` and stdout on a terminal, you see the layout once, not the raw text and then the layout.
- zenity 4 has no HTML widget, so a zenity window cannot show real rich text. For that, use `--via browser`.
- The HTML page is a file that only you can read, in `$XDG_RUNTIME_DIR/ttt/`. It runs no script.
- When you give no text and stdin is a terminal, ttt asks for it in the same place: a zenity entry, a tkinter entry, or a prompt on the terminal.

A run on a real unit, 2026-12-23 (the bold and colour do not show here):

```text
$ ttt dialog --as rich --via terminal "three tips for sharpening a knife, as a short list"
  • Maintain the Angle: Keep a consistent 15–20 degree angle between the blade
    and the sharpening stone throughout each stroke.
  • Use Light Pressure: Let the weight of the tool or your hand do the work;
    excessive force can damage the edge or scratch the stone unevenly.
  • Finish with Hones: After using stones, run the blade through a leather strop
    or honing rod to align the microscopic teeth and remove any remaining burrs.
```

More forms:

```text
$ ttt dialog --as rich "summarise this" < notes.md      # a zenity window, laid out
$ ttt dialog --via browser --as rich "explain rsync --link-dest, with a table"
```

### Options: let the model lay out the choices

`ttt options` turns a question into a short list of choices. Each has a label, and one line that says what it costs or gives.

A run on a real unit, 2026-12-23. The file `pantry.md` says "I have lentils, rice, and one chicken that expires tomorrow."

```text
$ ttt options "what should we make for dinner" -T ./pantry.md
1  Chicken & Rice Bowl   Uses chicken and rice for a classic comfort meal.
2  Hearty Lentil Stew    Combines lentils and chopped chicken in a savory broth.
3  Stuffed Bell Peppers  Fills peppers with rice, lentils, and diced chicken.
4  Chicken Fried Rice    Stirs diced chicken into leftover or instant rice.
```

- The model gives 2 to 5 choices. `-n N` asks for exactly N, from 2 to 9.
- `-T FILE` gives the model text to read with the question. The question goes where the file says `{{input}}`, or after it.
- On a terminal the list is in columns. A pipe gets one line for each choice: number, label and line, with tabs between them. `--json` prints a list of objects with `label` and `detail`.
- ttt asks the model for JSON and checks the answer. It asks once more after a bad answer. A second bad answer is an error that shows what came back.

`--pick` shows the choices and asks for one. The output is the label that you pick, and nothing else, so the pick works in the middle of a pipe:

```text
$ ttt options "what should we make for dinner" --pick | ttt prompt --template ./recipe.md
```

- With no `--via`, the pick takes the first that works: a zenity list, a tkinter list, a numbered prompt on the terminal. The prompt reads and writes the terminal itself, not stdin or stdout.
- `--other` also takes an answer that you type.
- `--pick --json` prints the picked object. A typed answer is `{"label": TEXT, "detail": "", "other": true}`.
- Cancel is exit 1. With no display and no terminal, `--pick` is exit 2, before the model is asked.
- `--via browser` does not work here: a page cannot return a choice.

`ttt dialog --choices` is the same pick with no model, for a script that has its own list:

```text
$ ttt dialog --choices Tea --choices Coffee "Which one?"
Coffee
```

### Chat: a conversation that continues

`ttt chat` keeps a conversation between calls. Each call sends the earlier turns of its thread, then the new text, and stores the answer. A turn is one text of yours and the answer to it. The transcript below is from the test device of the test suite, not from a real unit.

```text
$ ttt chat "what is a list?"
ttt chat: new thread work-1
fine
$ ttt chat "and a tuple?"
fine
$ ttt chat
thread: work-1
file: /run/user/1000/ttt/chat/threads/work-1.jsonl
length: 2 turns
```

- **A thread is one file.** It is a JSON Lines file: a header, the settings, and the messages. You can read it with `cat`.
- **Each terminal has a current thread.** The terminal is the tmux session when you are in tmux. Otherwise it is the session of the terminal itself. `TTT_CHAT_SCOPE=NAME` names it yourself. With no `-t`, a call continues the current thread.
- **Threads are temporary.** They are in ttt's run-time directory, which is in memory on most systems. Each `ttt chat` call removes the threads of every terminal that is gone. `ttt chat save` keeps one.
- **A call that fails stores nothing.** After a device error or a ctrl-c, the thread is as it was.
- All the words of the command line are the text. `--text`, `--file` and stdin work as on `ttt prompt`; more than one input makes one text.
- `ttt prompt` has no memory. It did not change.

**Which thread: `-t`**

| Value | Meaning |
|---|---|
| none | the current thread; thread 1 when the terminal has none |
| `3` | thread 3 of this terminal; ttt makes it if it is not there |
| `+` | a new thread with the next number; a number is not used twice |
| `+side` | a new thread with the name `side` |
| `-` | the thread before this one |
| `work-3` | a thread by its full name, from any terminal |
| `./notes.jsonl` | a transcript file; ttt never removes it |

When a call makes a thread, ttt prints its name on stderr. `-q` hides that line.

**Settings stay.** `-A`, `-m`, `--think`, `-M`, `--max-steps`, `-C` and `--device` stay with the thread until a call gives another value. A file value, such as `-A ./helper.md`, is stored with its full path. `-T` shapes one text only.

```text
$ ttt chat -A terse              # no text: store the setting, send nothing
$ ttt chat "what does this error mean?"
$ ttt chat -m smart "think about it again"
$ ttt chat unset agent           # agent, model, smart, mcp, max-steps, config, device, all
```

**The other commands**

| Command | What it does |
|---|---|
| `ttt chat new [--name=NAME]` | makes a thread and prints its name |
| `ttt chat list [--all]` | the threads of this terminal, the current one with `*`; `--all` for every terminal |
| `ttt chat save [THREAD] [FILE]` | copies the thread to FILE and prints the path. With no FILE: `chats/NAME.jsonl` in ttt's state directory (`$XDG_STATE_HOME/ttt`, or `.local/state/ttt` in your home). `--force` writes over a file |
| `ttt chat rename OLD NEW` | gives the thread a new name |
| `ttt chat delete [THREAD]` | removes the thread. It refuses a transcript file: use `rm` |
| `ttt chat clear [THREAD]` | removes the messages and keeps the settings |
| `ttt chat rewind [N]` | removes the last N turns (1 if not given) |
| `ttt chat edit [THREAD]` | opens the thread in `$VISUAL`, then `$EDITOR`, then `vi`. ttt takes the result only if each line is valid |

- THREAD is a value that `-t` takes. With none, the command works on the current thread.
- A command with too many words stops and changes nothing. To send such words as a text, put `--` first: `ttt chat -- clear the cache`.
- `ttt chat -t ./notes.jsonl "go on"` continues a saved file.

**A transcript file and trust**

A transcript file is data, and it can come from another place, such as a folder that you cloned. Four of its settings matter: `mcp` and `agent` can start programs, and `config` and `device` say where your text goes. ttt lets such a setting act by itself only in these cases:

- It is a bare name, such as `terse` or `kitchen`. A bare name can only come from your own config.
- ttt wrote it for you. ttt signs the settings that it writes to a transcript file, with a key that is made once in ttt's state directory (`chat-trust.key`, for the owner only). A file from another place cannot have that signature. A key file that other people can read or write signs nothing.
- The file is in ttt's own folder of saved chats, where `ttt chat save` puts a thread when you name no file.
- This call gives the setting again: `ttt chat -t ./notes.jsonl -A ./helper.md "go on"`.

In every other case ttt stops, names the settings, and sends nothing (exit code 2).

| Flag | What it does |
|---|---|
| `-Y`, `--trusted` | lets the settings act and signs them, so the next call needs no flag |
| `-U`, `--untrusted` | goes on without the settings of the file; the file keeps them |
| `--trust VALUE` | `known` (the default, as above), `ask` (a question on the terminal), `warn` (one line, then ttt goes on), `all`, `none`, or a list such as `agent,config` |

- `ttt config set chat.trust VALUE` gives the default policy.
- A device that a file picked, and that acts only by `warn` or by a list, gets no key: not `TIINY_AUTH_KEY`, and not a key from the vendor CLI. The call stops there. A key goes only to a device that you picked (`-C`) or accepted (`-Y`).
- With `-Y` or `-C`, your key goes to the address that the config file names. Read a config file from another place before you accept it.
- The signature covers the settings and the place of the transcript file. A signed line that somebody copies into another file is not trusted there. After you move a file by hand, `-Y` signs it again; `ttt chat save FILE NEW` makes a signed copy.
- The signature does not cover the turns, or the files that the settings name. It does not say that `./helper.md` is as it was. `-Y` trusts what is at those paths now and later, so do not sign a transcript in a folder that other people can write.
- `ttt chat clear` keeps the signature.
- When ttt cannot sign (its state directory is open to other people, or the key file is), it says so, and the next call stops again.

**Secret values stay out**

Before ttt sends or stores a text of a chat, it replaces each value of a secret variable of your environment with the name in brackets, and prints the names:

```text
$ ttt chat "why does this fail? $(env | grep API)"
ttt chat: secret values removed from the text: OPENAI_API_KEY
```

- A variable is secret when its name has one of these in it, in capital or small letters: `KEY`, `TOKEN`, `SECRET`, `PASSW`, `PWD`, `PASSPHRASE`, `CREDENTIAL`, `COOKIE`, `AUTHORIZATION`, `BEARER`, `WEBHOOK`, or `_DSN` at its end. ttt's own `TTT_` and `TL_` names are not on that list.
- A password inside a URL (`scheme://user:password@host`) is replaced too, also when no variable holds it.
- This list is a floor. ttt cannot know a secret that is in no variable, a secret in a variable with another name (such as `DATABASE_URL` or `SESSION_ID`), or a changed copy of a value (such as base64). An agent file is sent as it is written.
- `ttt config set secrets.scrub "NOTES_* MY_ID"` adds names or globs. The names of `tools.deny` count too.
- A value of less than 8 characters stays, because it could be an ordinary word.
- The answer is cleaned in the same way before ttt stores it. The terminal shows the answer as the device gave it.
- A tool server gets a secret variable only when you pass it by its whole name, in `tools.pass` or in the `env` map of the server. A glob such as `MY_*` in `tools.pass` does not pass `MY_API_KEY`, and ttt prints one line that names the variable it kept back.
- In a chat, the result of a tool is cleaned in the same way before the model gets it. In the other commands a tool result is not cleaned.

**Limits of this version**

- ttt does not shorten a thread. When a thread is too long for the model, the device refuses the request. Use `ttt chat rewind N` or `ttt chat clear`.
- Of a turn with tools, the thread keeps your text and the final answer. It does not keep the results of the tools.
- When you give the tmux session a new name, its threads keep the old full names.
- Two calls on one thread at the same time: the second stops at once. This is also so while `ttt chat edit` has the thread open.
- An empty answer from the device is an error. ttt does not store that turn.
- ttt does not read a thread file of more than 64 MiB.
- `ttt chat fg` and `ttt chat bg` are kept for a later version. They do nothing now.

### Attachments: `--attach` and `@path`

`ask`, `prompt` and `dialog` can send a file with the text. Give the file with `-a FILE` or `--attach FILE`, or write `@path` in the text.

- **A text file** goes after your text as a fenced block. The first line of the fence holds the file name. The fence is longer than each run of backticks in the file.
- **A picture** is a file that ends in `.png`, `.jpg`, `.jpeg`, `.webp`, `.gif` or `.bmp`. It goes to a model that reads pictures. When a text-only model is loaded, ttt loads a picture model in its place and says so on stderr; `-q` hides that line. The picture model stays loaded. If a picture model is already loaded, `ask -a` keeps it, even when it is not the one that `ttt ocr` would pick; `ttt ocr` swaps to its own model.
- **Any other file** is exit 2. For a document, use `ttt duckeye FILE | ttt ask …`.
- **The text of all attachments in one message** is at most 1 MiB. A larger total is exit 2, before the device is asked, with one line on stderr. A picture does not count.
- **`-a` can be given again.** The blocks follow in the order given.
- **`@path`** is a word of the typed text that starts with `@./`, `@../`, `@/` or `@~/`. ttt replaces the word with the file name and attaches the file. Only `@./` words are read: a file in the current folder or below it, with no part of the path that starts with a dot. So `@./notes.md` and `@./src/a.py` work. `@~/…`, `@/…`, `@../…`, `@./.env` and `@./.ssh/x` are exit 2; use `-a FILE` for such a file. A mark at the end of the word (one of `. , ; : ! ? ) ] } ' "`) is cut when no file has the name with the mark, so `@./a.md?` attaches `a.md`. When a file has the mark in its name, that file is used. A word such as `@name` or `me@example.com` stays text.
- **`@path` does not follow a link to a file.** A link as the last part of the path is exit 2, even when it points inside the folder. A link to a folder in the middle of the path is followed when its real path stays inside the current folder (and has no part that starts with a dot). The real path of the file must be inside the current folder. `@path` is exit 2 when the current folder is `/` or your home folder.
- **`-a` may reach outside the current folder**, and follows links. Both `-a` and `@path` refuse a file on the deny list, checked on the real path after links. A home entry that is itself a link counts too: a file under `~/.ssh`, `~/.config`, `~/.codex`, `~/.pi`, `~/.gnupg`, `~/.claude`, `~/.aws`, `~/.kube`, `~/.docker`, `~/.local/tiiny`, `~/.local/share/tiiny-pcsvr`, `/root`, `/etc/borgmatic.d`, `/proc` or `/sys`; the files `~/.netrc`, `~/.git-credentials`, `~/.npmrc`, `~/.pypirc`, `~/.claude.json` (and `~/.claude.json*` backups, also when the entry is a link to another file) and `/etc/shadow`; a file under the folder that `$XDG_CONFIG_HOME`, `$TIINY_AUTH_DIR` or `$PCSVR_DIR` names, or the file that `$TIINY_TOKEN_FILE` names, the file that `$TTT_CONFIG` names, or the file that `$TTT_SELECT_CONFIG` names when its value is a path, when each is set (a value is a path when it holds a `/` or ends in `.json`; any other value is a device name); every vendor config that `devices.toml` names in `config =` (each `[[device]]` entry counts, also one with no name or a repeated name), and the one that the selected device uses; a name that ends in `.env`, `.pem`, `.key`, `.p12`, `.pfx`, `.kdbx`, `.tfvars`, `.jks`, `.keystore` or `.ppk`; a name that starts with `.env`, `id_rsa`, `id_ed25519`, `id_ecdsa` or `id_dsa`; a name that holds `token`, `secret` or `service-account` (or `service_account`) anywhere, in any case; the folders `~/.azure` and `~/.password-store`; the files `~/.vault-token`, `~/.dockercfg`, `~/.s3cfg`, `~/.boto`, `~/.terraform.d/credentials.tfrc.json`, `/etc/shadow-`, `/etc/gshadow`, `/etc/ssh/ssh_host_*_key` and the file `config` or `config.worktree` when a folder of its path is `.git` or has a name that ends in `.git` (a checkout, a bare repository, a worktree, a submodule); and the names `auth.json`, `models.json`, `credentials`, `credentials.json`, `kubeconfig`, `.pgpass`, `.my.cnf`, `.htpasswd` and `oauth.json`. That is exit 2, and the message names the rule. The check fails closed: a `devices.toml` that exists but cannot be read or parsed, one whose `device` is not a list of `[[device]]` tables, one whose `config` is not a string, or a `TTT_DEVICE` or `TTT_SELECT_CONFIG` that names no known device, is exit 2 for `-a` and `@path`, and the message names the cause. A missing `devices.toml` is not an error. A config file that does not exist is skipped, since it holds no secret: a registry device with `ip` and no vendor config works for `-a` as it does for `ask`.
- **A file must be the same file at the second read.** ttt reads an attachment once to check it and again to send it. The identity is taken from the file that was checked, not from a new look at the name. The deny list is checked again on the open file, and once more when the message is built. The second read must find a regular file with the same size, device, inode and modification time. Else it is exit 2. So the second read finds a swapped file, or a change of size or time. It does not find an edit that keeps both. A hard link to a denied file is read by its own name, and the deny list does not see that it is the same file.
- **A picture is checked by its first bytes.** The bytes must fit the ending of the name (PNG, JPEG, GIF, WebP or BMP). A picture that cannot be read is exit 2, before the device is asked. A picture is at most 32 MiB; a larger one is exit 2, and the file is not read.
- **ttt reads `@path` only in the words you type as arguments.** Text that a command substitution gives (`ttt ask "$(cmd)"`) is typed text to ttt, and it is scanned like any typed word. So `@path` is limited to the current folder. Text from stdin, the value of `--text`, `--file`, `--batch` and a template is never searched; use `-a` there. `--` stops the scan: the words after it stay text, as with `--text`.
- **A missing file, a folder or a pipe** is exit 2, before the device is asked.
- **With many inputs** (`--batch`, or more than one `--text`), each input gets each attachment.
- **Not with `--code`, `--path`, `--librarian`, or `-A code` and `-A librarian`.** That is exit 2. These start a helper program, and the arguments of a program can be read by other users of the computer.
- **Other commands** (`say`, `image`, `options`, `decide`, `classify` and the rest) give exit 2 with `-a`. `ttt chat` takes `--attach` in a later version.

The transcripts below are from the mock device, so the answers are canned. The first line of each block is the command; `[exit N]` is the exit code. In a real run, ttt puts the file in the message.

Send one text file:

```text
$ ttt ask -a recipe.txt "how long does the recipe take?"
```

```text
Cook the lentils with an onion and a carrot for 30 minutes. Add salt.
```

*exit 0*

Name two files in the text with `@path`. The words `@./recipe.txt` and `@./menu.md` become `recipe.txt` and `menu.md`, and both files are attached:

```text
$ ttt ask "is @./recipe.txt good for @./menu.md ?"
```

```text
Cook the lentils with an onion and a carrot for 30 minutes. Add salt.
```

*exit 0*

Text from a pipe is never searched. The word `@./recipe.txt` stays text, and no file is read:

```text
$ echo "see @./recipe.txt" | ttt ask -
```

```text
Cook the lentils with an onion and a carrot for 30 minutes. Add salt.
```

*exit 0 (the canned answer comes from the word `recipe`; no file was attached)*

A file that cannot go is exit 2, and the device is not asked:

```text
$ ttt ask -a missing.txt hi
$ ttt ask -a /bin/true hi
$ ttt ask --code -a recipe.txt hi
$ ttt ask "read @~/recipe.txt"
```

```text
ttt ask: --attach: no such file: missing.txt
ttt ask: --attach: /bin/true is not text; for a document, try: ttt duckeye FILE | ttt ask …
ttt ask: --attach and @path do not go with --code, --path or --librarian, or an agent that is one of them
ttt ask: --attach: @~/recipe.txt is outside the current folder; use -a FILE for such a file
```

*each command: exit 2, the message on stderr*

## Files and code

`review` is a first-pass review of one file, with line numbers. Treat each finding as unverified.

````text
$ ttt -C mytiiny review resolve-device-ip.py
Here is the first-pass review of `resolve-device-ip.py`.

### Confirmed Defects

**1. Race Condition / TOCTOU in File Writing (`write_target`)**
*   **Line 117-120**: The code checks if `new != cfg` (read from file) before writing back to `CFG`. If another process modifies `CFG` between the `open(CFG)` read and the subsequent `open(CFG, "w")` write, the write will overwrite that external change with stale data.
*   **Line 110-113**: Similarly, `write_target` writes to `HOSTS` unconditionally. If this script is invoked concurrently (e.g., parallel discovery or concurrent configuration runs), one writer may truncate/overwrite the file while another is reading or has just finished writing a partial state.
*   **Confidence**: [confirmed] - This is a standard race condition in file-based coordination without locks.

**2. Silent Failure on Partial Network Discovery (`discover_all`)**
*   **Line 139-148**: The `while True` loop catches `socket.timeout`. If the network has high latency or packet loss, valid responses arriving after the first timeout are silently ignored. The function returns whatever it collected so far. If it collected *zero* devices (e.g., one device was slightly slower to reply than another), the caller receives an empty list but might have expected at least one result or failed differently.
*   **Line 153-156**: In `main()`, if `discover()` times out, it prints a specific error and exits 1. However, `discover_all()` (used for multi-device selection) returns an empty list on timeout. The caller of `discover_all` is not shown here, but returning `[]` on timeout makes it impossible to distinguish between "no devices found" and "network failure/noisy network".
*   **Confidence**: [verify] - Depends on the caller's handling of empty lists. If the caller treats `[]` as "found none," this is a correctness issue regarding reliability in noisy networks.

[… 23 more lines cut]
[stderr]
reviewing resolve-device-ip.py… (streaming live; --think can take a few min)
````

*exit 0 · 46.1 s*

`judge` grades one file against a numbered rubric. `rubric.txt` has three items; `unlock-help.txt` is the output of `ttt unlock --help`.

````text
$ ttt -C mytiiny judge rubric.txt unlock-help.txt
1. FOUND — "Unlock the device's storage after a reboot."
2. FOUND — "requests fail with HTTP 502."
3. FOUND — "ttt unlock"

SCORE: 3/3
````

*exit 0 · 5.3 s*

`duckeye` turns a sentence into a [duckeye](https://github.com/teaguesterling/duckeye) command. `--dry-run` shows the command and runs nothing.

````text
$ ttt -C mytiiny duckeye "show the outline of troubleshooting.md" --dry-run
'~/.local/bin/duckeye' '-T' '<work-dir>/troubleshooting.md'
[stderr]
[tiiny-duckeye] 10 files · model='Qwen/Qwen3.6-35B-A3B-Turbo'
[tiiny-duckeye] 'outline of headings'
````

*exit 0 · 6.1 s*

Without it, `ttt` runs the command.

````text
$ ttt -C mytiiny duckeye "show the outline of troubleshooting.md"
Troubleshooting
  "I can't reach the device"
    1. Is it actually unreachable, or just unreachable one way?
    2. Distinguish DNS from unreachable
    3. Device truly dark on every path?
  "The app can't connect but the device is fine"
  "Everything returns 502"
  "A model won't load"
  "An import or download is stuck"
  "MCP clients lost woollamad, but the daemon is healthy"
  Quick reference — what each symptom usually is
[stderr]
[tiiny-duckeye] 10 files · model='Qwen/Qwen3.6-35B-A3B-Turbo'
[tiiny-duckeye] 'outline of headings'
````

*exit 0 · 7.1 s*

`do` is a read-only file task in a sandbox. It can read under `--path` and cannot write.

````text
$ ttt -C mytiiny do "return all markdown files" --path .
✓ "embedder-watchdog.md\nexplain.md\nnetworking.md\ntldr.md\ntroubleshooting.md\nutilities.md"
````

*exit 0 · 15.6 s*

It can count too. `rg -c 502 troubleshooting.md` also says 4.

````text
$ ttt -C mytiiny do "return the number of lines in troubleshooting.md that mention 502" --path .
✓ "4"
````

*exit 0 · 7.1 s*

`ask --code` answers questions about a source tree. The device's chat model reads the code through `squackit`'s tools. It needs `squackit`, a Python with `fastmcp`, and `bwrap` (bubblewrap). `ttt` takes the first that has it: `TTT_CODE_PY` if you set it, then `squackit`'s own interpreter, then `python3`.

`squackit` runs in a jail, with no network and no view of your home, on a copy of the folder: your folder is only read. The copy holds what `git ls-files` lists (all files outside a git repo), without top-level dot files or `.env` files, up to 200 MB (counted as tar, so each file also costs a 512-byte header).

The copy is in RAM when `/dev/shm` is writable (tmpfs pages can swap to disk), else in a file under `$TMPDIR`. It has no name, so a killed run leaves nothing behind. If `/dev/shm` is full, `ask --code` uses `$TMPDIR`; if that is full too, it stops with one line. The jail unpacks the copy into a tmpfs that holds at most the copy plus 1024 MB for squackit's cache.

````text
$ ttt -C mytiiny ask --code bin "Where is the function resolve_model defined?"
[tiiny-ask] repo=…/TTt/bin model=default tools=['project_overview', 'explore', 'find', 'find_names', 'search', 'investigate', 'call_graph', 'read_source']
  · find({"source": "**/*.py", "selector": ".fn#resolve_model"})
`resolve_model` is defined in `…/TTt/bin/tiinylib.py` at lines 464–474.
````

*exit 0 · 23 s* (a deprecation warning from `fastmcp` is left out)

`ask --librarian` answers from a [tiibrarian](https://github.com/teaguesterling/tiibrarian) document corpus. The passages it retrieves are real. The model's claims about them are not checked.

````text
$ ttt -C mytiiny ask --librarian --topk 4 "how do you purify water with bleach"
[librarian] 4 passages, best score 0.715
[librarian] loose mode — retrieval is exact, claims are NOT checked against the passages
The provided passages do not answer the question. While Passage [3] mentions that "Chlorinated lime or bleach is used" for water purification, it does not provide instructions on how to use it. The other passages discuss sewage, UV filters, or general definitions without explaining the specific method of purifying water with bleach.

Sources
  [1] www.survivorlibrary.com__library__water_purification_and_sewage_disposal_1913.pdf#p.3
  [2] www.survivorlibrary.com__library__the_bacterial_purification_of_sewage_1901.pdf#p.2
  [3] www.survivorlibrary.com__library__sanitation_practically_applied_1917.pdf#p.287
  [4] UV_water_filter/es#p.0
````

*exit 0 · 19 s*

`--raw` prints the passages and asks no model. `--topk N` sets how many passages are retrieved (default 8), and `--chars N` the longest passage in characters (default 1200). To use it you need:

- a `tiibrarian` checkout, in `~/Projects/tiibrarian` or where `TIIBRARIAN_HOME` says, with what its README asks for (`cordexa` among them);
- a Python with `duckdb` (`TIIBRARIAN_PY` names one);
- a corpus: a vector index and its text database. Name them in tiibrarian's paths file, `paths.env` (its README says where it goes), or in a file you pass with `--corpus`:

````text
TIIBRARIAN_VORTEX_SHARDS=/path/to/vectors.vortex
TIIBRARIAN_SL_DB=/path/to/text.duckdb
````

`ttt` loads the embedding model beside the chat model, and it stays loaded if it fits. If it does not, `ttt` loads back what the device unloaded.

## Choosing and ranking

`decide` picks one option, scores all of them, and gives a reason.

````text
$ ttt -C mytiiny decide "Where should a home server keep its nightly database backup?" --option "same disk" --option "second disk" --option "off-site bucket" --criteria "survives a house fire" --criteria "costs little"
choice: off-site bucket

  off-site bucket   9/10
  second disk       3/10
  same disk         1/10

reason: A house fire destroys everything in the building. 'Same disk' and 'second disk' (assuming local/onsite) would both be lost to fire damage. An off-site bucket (cloud storage) is geographically separate, ensuring survival of the data during a physical disaster like fire, satisfying the primary safety criterion while typically incurring low cost.
[stderr]
deciding on Qwen/Qwen3.6-35B-A3B-Turbo…
````

*exit 0 · 8.0 s*

`--json` gives the whole record for a script.

````text
$ ttt -C mytiiny decide "Which should I run first when requests to the unit start failing?" --option "ttt doctor" --option "reboot the unit" --option "reinstall the vendor CLI" --json
{
  "question": "Which should I run first when requests to the unit start failing?",
  "options": [
    "ttt doctor",
    "reboot the unit",
    "reinstall the vendor CLI"
  ],
  "criteria": [],
  "choice": "ttt doctor",
  "scores": {
    "ttt doctor": 10,
    "reboot the unit": 4,
    "reinstall the vendor CLI": 1
  },
  "reason": "\"ttt doctor\" sounds like a diagnostic tool intended to identify root causes without disrupting service. In troubleshooting protocols, you always diagnose before acting. Rebooting (option 2) is a disruptive step that might mask the error or cause data loss, so it should only be tried after diagnosis fails. Reinstalling the CLI (option 3) is an extreme last resort with high risk and complexity, definitely not the first step.",
  "route": "Qwen/Qwen3.6-35B-A3B-Turbo",
  "model_raw": "{\n\"choice\": \"ttt doctor\",\n\"scores\": {\n\"ttt doctor\": 10,\n\"reboot the unit\": 4,\n\"reinstall the vendor CLI\": 1\n},\n\"reason\": \"\\\"ttt doctor\\\" sounds like a diagnostic tool intended to identify root causes without disrupting service. In troubleshooting protocols, you always diagnose before acting. Rebooting (option 2) is a disruptive step that might mask the error or cause data loss, so it should only be tried after diagnosis fails. Reinstalling the CLI (option 3) is an extreme last resort with high risk and complexity, definitely not the first step.\"\n}"
}
[stderr]
deciding on Qwen/Qwen3.6-35B-A3B-Turbo…
````

*exit 0 · 8.1 s*

`decide` checks the reply and does not repair it. One form is read as it was shown: the options go to the model as JSON strings, and a model can copy an option with its quotes. `ttt` takes such a choice as that option. A choice that is no option is refused with exit 2.

`rerank` orders lines by how well they answer a query. With a reranker installed it uses that model, and stderr names it. The first call also loads the model, which stays loaded.

````text
$ ttt -C mytiiny rerank "every request returns 502 after a reboot" "Distinguish DNS from unreachable" "Everything returns 502" "A model will not load" "An import or download is stuck" "MCP clients lost woollamad, but the daemon is healthy"
1. Everything returns 502
2. A model will not load
3. An import or download is stuck
4. MCP clients lost woollamad, but the daemon is healthy
5. Distinguish DNS from unreachable
[stderr]
loading Qwen/Qwen3-Reranker-0.6B on the device…
ttt rerank: using Qwen/Qwen3-Reranker-0.6B (the device's rerank endpoint)
````

*exit 0 · 6.4 s*

`--file` takes one candidate per line. `headings.txt` holds the section headings of the troubleshooting page.

````text
$ ttt -C mytiiny rerank "my download has not moved for an hour" --file headings.txt
1. "An import or download is stuck"
2. "The app can't connect but the device is fine"
3. "Everything returns 502"
4. "I can't reach the device"
5. "MCP clients lost woollamad, but the daemon is healthy"
6. "A model won't load"
7. Quick reference — what each symptom usually is
[stderr]
ttt rerank: using Qwen/Qwen3-Reranker-0.6B (the device's rerank endpoint)
````

*exit 0 · 3.2 s*

With no reranker installed, `rerank` asks the chat model instead, and says so. This run is from before the reranker was installed:

````text
$ ttt -C mytiiny rerank "every request returns 502 after a reboot" "Distinguish DNS from unreachable" "Everything returns 502" "A model will not load" "An import or download is stuck" "MCP clients lost woollamad, but the daemon is healthy"
1. Everything returns 502
2. Distinguish DNS from unreachable
3. MCP clients lost woollamad, but the daemon is healthy
4. A model will not load
5. An import or download is stuck
[stderr]
ttt rerank: no reranker installed; ranking with a prompt to Qwen/Qwen3.6-35B-A3B-Turbo
````

*exit 0 · 4.6 s*

`embed` turns text into a 1024-number vector. `cut` keeps the line readable here.

````text
$ ttt -C mytiiny embed "the unit is locked after a reboot" | cut -c1-72
[-0.72998046875, -8.2265625, -0.75341796875, -5.90625, 3.009765625, -3.1
[stderr]
dim=1024  tokens=8
````

*exit 0 · 2.7 s*

To compare texts, embed several at once (one vector per line):

````text
$ ttt -C mytiiny embed "the unit is locked after a reboot" "its storage stays encrypted since it restarted" "a recipe for banana bread" > vectors.jsonl
dim=1024  count=3  tokens=22
````

*exit 0 · 3.1 s*

Then take the cosine similarity. `compare.py` is a few lines of standard-library Python. The two sentences about a locked unit score well above the unrelated one.

````text
$ python3 compare.py
reboot vs locked storage: 0.634
reboot vs banana bread:   0.359
````

*exit 0 · 0.0 s*

### Quick answers from a decision model

`classify` asks one of the `d3` decision models. They do not write text: they
return a probability for each answer, so a reply takes no parsing and arrives
fast once the model is loaded. If no `d3` model is loaded, `ttt` loads
`d3-lite`, the smallest. It stays loaded until you run `ttt unload`, if it fits
beside the loaded models. If the NPU is full, the device unloads other models to
make room. `classify` then unloads `d3-lite` and loads them again, and a chat
session is offline until that is done.

With only a question, the answer is yes or no:

````text
$ ttt -C mytiiny classify 'Is the customer asking for a refund?' 'My card was charged twice and I want my money back.'
yes
 92%  yes
[stderr]
loading vllm-sr/d3-lite on the device…
````

*exit 0 · 5.9 s*

`--option` picks one. Write `label=meaning` to say what a label covers:

````text
$ ttt -C mytiiny classify 'Which team should handle this?' 'My card was charged twice and I want my money back.' --option 'billing=payments and refunds' --option 'tech=bugs and crashes' --option 'sales=buying or upgrading'
billing
100%  billing
  0%  tech
  0%  sales
````

*exit 0 · 2.6 s*

`--level` scores on a scale, lowest level first. The number is the average
level, weighted by probability, so read the lines below it too:

````text
$ ttt -C mytiiny classify 'How urgent is this?' 'My card was charged twice and I want my money back.' --level 'can wait' --level 'this week' --level 'right now'
0.73  (0 to 2)
 60%  0 can wait
  6%  1 this week
 34%  2 right now
````

*exit 0 · 2.1 s*

`--json` gives the device's reply. Here `noul` is the probability of yes:

````text
$ ttt -C mytiiny classify 'Is this a refund request?' 'My card was charged twice and I want my money back.' --json
{"model": "vllm-sr/d3-lite", "answers": {"q": {"type": "noul", "noul": 0.8504686206687655}}, "usage": {"input_tokens": 102, "output_tokens": 0}}
````

*exit 0 · 2.7 s*

The text can also come from a pipe or `--file`. `ttt` sends text only, although
the models can read images and video.

#### Many texts in one run

Give more than one text and `classify` answers each. The model loads once. Each
line is the answer, a tab, and the item:

````text
$ ttt -C mytiiny classify 'Is this urgent?' 'the server is down' 'the lunch menu changed' 'the disk is at 99%'
yes	the server is down
no	the lunch menu changed
no	the disk is at 99%
[stderr]
loading vllm-sr/d3-lite on the device…
````

*exit 0 · 9 s*

| Input | What it is |
|---|---|
| `TEXT TEXT …` | one item each |
| `--text TEXT`, given again for more | one item each |
| `--file FILE`, given again for more | the whole file is one item; its line shows the path |
| `--batch FILE` | each line of the file that is not empty is an item |
| a pipe, or `-` | one item, as before |

They add up in this order: `--text`, `--file`, `--batch`, then the arguments.

`--batch-format` says how to read the batch:

- `lines` (the default): one item per line.
- `jsonl`: each line is a JSON string, or a JSON object with a `text` field. A line that is neither stops the run before any request, with its number.
- `yaml`: a line that is `---` parts the items, so one item can be many lines. `ttt` does not parse the text of an item.

````text
$ printf 'ticket one\n---\nticket two\nwith a second line\n' | ttt -C mytiiny -q classify 'Is this a complaint?' --batch - --batch-format yaml
no	ticket one
no	ticket two with a second line
````

- One item with no `--batch` prints as before: the answer, then the probabilities.
- A `--batch` always prints the list form, also for one line. A script then reads one format.
- With `--option` the first column is the label. With `--level` it is the score.
- `--json` prints one object per line, with the text under `input` and, for a `--file` item, the path under `file`.
- If the device refuses one item, its line is `ERROR`, a tab, and the item. The cause goes to stderr, the other items still run, and the exit status is 1.
- If the device itself fails, the run stops at once with the usual error.

## Pictures

`image` makes a 512×512 picture. The image model does not fit beside the chat model, so the device unloads the chat model, and `ttt` says so. This run was captured with the behaviour that `-R` (`--restore`) now selects: after the picture, `ttt` swaps the models back. Without `-R` the image model stays loaded (see [Which models stay loaded](#which-models-stay-loaded)).

````text
$ ttt -C mytiiny image "a hand-painted wooden sign that reads TINY BUT MIGHTY, on a workbench" --out sign.png
sign.png
[stderr]
no room beside the loaded models: abenzerps/Qwen-Image-2.1-Uncensored-Quantized needs 62% of the NPU, so the device will unload Qwen/Qwen3.6-35B-A3B-Turbo (49%)
loading abenzerps/Qwen-Image-2.1-Uncensored-Quantized on the device…
generating 512x512 with abenzerps/Qwen-Image-2.1-Uncensored-Quantized (about 30s)…
the device unloaded Qwen/Qwen3.6-35B-A3B-Turbo
unloaded abenzerps/Qwen-Image-2.1-Uncensored-Quantized; loading Qwen/Qwen3.6-35B-A3B-Turbo again…
loaded Qwen/Qwen3.6-35B-A3B-Turbo again
````

*exit 0 · 49.9 s*

![The picture that command made: a painted sign that should read TINY BUT MIGHTY](images/ttt-sign.jpg)

With `-R`, the chat model is loaded again afterwards, as above. Without it, the image model stays in place, and the next chat command loads a chat model.

````text
$ ttt -C mytiiny models
+---------------------+--------------------------+------------------+---------+------+-------------------+-------------------+-------+
|Name                 |Model ID                  |Type              |NPU Usage|Source|Started            |Last Used          |Aliases|
+---------------------+--------------------------+------------------+---------+------+-------------------+-------------------+-------+
|Qwen3.6-35B-A3B-Turbo|Qwen/Qwen3.6-35B-A3B-Turbo|Image-Text-to-Text|49%      |Store |2026-12-10 08:12:48|2026-12-10 08:13:03|default|
+---------------------+--------------------------+------------------+---------+------+-------------------+-------------------+-------+
````

*exit 0 · 2.6 s*

`ocr` reads the text in a picture. The image model misspelled the sign and dropped a word, and `ocr` reports what is really there.

````text
$ ttt -C mytiiny ocr sign.png
TONY
MIGHTY
[stderr]
ttt ocr: reading on device (Qwen/Qwen3.6-35B-A3B-Turbo)…
ttt ocr: engine=tiiny model=Qwen/Qwen3.6-35B-A3B-Turbo (11 chars)
````

*exit 0 · 5.5 s*

`--size N` or `--size WxH` sets the size of the picture that the unit renders, in pixels. With none, it is 512 by 512. `--steps N` sets the sampling steps. The settings `image.size` and `image.steps` give defaults. A larger size and more steps take longer; no time is measured yet for them.

`--out` also takes a folder, and ttt names the file in it: `--out ~/Pictures`. `--tmp` writes a temporary file only, which is useful with `--open`. `--open` alone does not draw the picture in the terminal too; add `--via chafa` for both.

`--sprite N` is a different thing: after the render, this computer makes a sprite whose longest side is N pixels, with 16 colours. Its older name `--px` still works.

Other flags: `--transparent` for a clear background (it and `--sprite` need Pillow), and `ocr --engine rapidocr` to read on this computer's CPU instead.

### Image: see the picture

`ttt image` writes a PNG and prints its path. Three flags let you see it.

- `--via chafa`, `--via jp2a`, `--via sixel` draw the picture in the terminal, on stderr. `sixel` uses `chafa -f sixels`, or `img2sixel` when there is no chafa; your terminal must support sixel.
- `--open` (or `--via open`) opens the picture with the desktop's program for PNG files: `xdg-open`, or the program that `TTT_OPENER` names. It goes with another `--via`.
- `--via file` shows nothing.
- With no `--via`: on a terminal, ttt draws the picture with `chafa` when it is installed. In a pipe it shows nothing, so `ttt image "..." | xargs ...` still gets the path alone.
- `--out -` writes the PNG to stdout. Nothing is shown and no path is printed: `ttt image "a red apple" --out - | chafa -`. ttt refuses to write it to a terminal.

A run on a real unit, 2026-12-23:

```text
$ ttt image "a red apple on a wooden table" --via chafa --out apple.png
loading Tongyi-MAI/Z-Image-Turbo on the device…
generating 512x512 with Tongyi-MAI/Z-Image-Turbo (about 30s)…
apple.png
[the picture is drawn here, in block characters]
```

A viewer that you name and that is not installed is an error (exit 3) before the device is asked, because a picture takes about 30 s and can unload your chat model. A viewer that fails after the picture is written is a warning; the path is still printed.

## Speech and music

These need their own models. The runs in this section, and the reranker runs above, were made later on 2026-12-10, with `ttt` at commit `c761321`, after four models were installed. Captures elsewhere in this manual are older and show them as not installed.

| Command | Model | Download size | NPU | Download took |
|---|---|---|---|---|
| `say` | `Supertone/supertonic-3` | 215.5 MiB | 0% | about 15 s |
| `asr`, `listen` | `Qwen/Qwen3-ASR-1.7B` | 5.8 GiB | 24% | 3 min |
| `music` | `tencent/SongGeneration-v2-large` | 6.4 GiB | 20% | 3 min |
| `rerank` | `Qwen/Qwen3-Reranker-0.6B` | 685.3 MiB | 2% | under 1 min |

When a model is missing, the command says which one it wants and how to get it:

````text
$ ttt -C mytiiny say "The nightly backup finished."
ttt say: no tts model on mytiiny: Supertone/supertonic-3 is not installed, nor any other; get it with:  ttt -C mytiiny tiiny download Supertone/supertonic-3
````

*exit 1 · 2.8 s*

Run that download in a real terminal. In a script with no terminal, one `tiiny download` installed its model and then never exited. Under `script -qc "…" /dev/null`, three others exited normally.

After the downloads, each role has a model:

````text
$ ttt -C mytiiny models --aliases
fast    Qwen/Qwen3.6-35B-A3B-Turbo
smart   Qwen/Qwen3.6-35B-A3B
coder   Qwen/Qwen3.6-35B-A3B-Turbo
embed   Qwen/Qwen3-Embedding-0.6B
rerank  Qwen/Qwen3-Reranker-0.6B
ocr     Qwen/Qwen3.6-35B-A3B-Turbo
image   abenzerps/Qwen-Image-2.1-Uncensored-Quantized
tts     Supertone/supertonic-3
asr     Qwen/Qwen3-ASR-1.7B
music   tencent/SongGeneration-v2-large
35b     Qwen/Qwen3.6-35B-A3B
small   Qwen/Qwen3-8B
````

*exit 0 · 2.6 s*

`say` turns text into a WAV file. It loads the model if needed.

````text
$ ttt -C mytiiny say "The nightly backup finished. All forty two files were copied to the second disk." --out backup.wav
loading Supertone/supertonic-3 on the device…
wrote backup.wav
````

*exit 0 · 7.9 s*

````text
$ ffprobe -v error -show_entries format=duration:stream=codec_name,sample_rate,channels -of default=noprint_wrappers=1 backup.wav
codec_name=pcm_s16le
sample_rate=44100
channels=1
duration=5.907664
````

*exit 0 · 1.3 s*

With the model already loaded it is quicker. `--voice` takes `F1`–`F5` or `M1`–`M5`.

````text
$ ttt -C mytiiny say "The nightly backup finished." --voice M1 --out short.wav
wrote short.wav
````

*exit 0 · 2.8 s*

`asr` turns speech into text, and needs `ffmpeg` on this computer. Here it reads the file `say` just made. It wrote "forty-two" with a hyphen; the words match.

````text
$ ttt -C mytiiny asr backup.wav
The nightly backup finished. All forty-two files were copied to the second disk.
[stderr]
loading Qwen/Qwen3-ASR-1.7B on the device…
````

*exit 0 · 13.3 s*

````text
$ ttt -C mytiiny asr short.wav
The nightly backup finished.
````

*exit 0 · 3.1 s*

`asr --timestamps` puts a time before each part of the text, as `[00:01:30] …`, with one part on a line. `ttt` sends a long file in parts, and the time is the start of the part, not of each word.

`listen` records from the microphone, then calls `asr`. It also needs a recorder (`parecord`, `pw-record` or `arecord`). It records *before* it checks for the model. It needs a person at a microphone, so only its help is shown.

````text
$ COLUMNS=40 ttt listen --help
ttt listen
  Record from the microphone, then turn
  it to text. Needs a recorder
  (parecord, pw-record or arecord) and
  ffmpeg.

--seconds N
  How long to record (default 8).

--out FILE
  Where to write the result.

Any command takes -C NAME|FILE (or
--device NAME) to pick the device, -q to
hide progress lines, and -v to show each
request. Exit codes: 0 ok, 1 failed, 2
bad usage, 3 something is missing.
````

*exit 0 · 0.1 s*

`music` is shown below, under [Making music](#making-music).

The speech, rerank and music models stay loaded after use, if they fit. All of them fit beside the chat model, at 95% of the NPU:

````text
$ ttt -C mytiiny models
+-----------------------+-------------------------------+------------------+---------+------+-------------------+-------------------+-------+
|Name                   |Model ID                       |Type              |NPU Usage|Source|Started            |Last Used          |Aliases|
+-----------------------+-------------------------------+------------------+---------+------+-------------------+-------------------+-------+
|supertonic-3           |Supertone/supertonic-3         |Text-to-Speech    |0%       |Store |2026-12-10 14:55:12|2026-12-10 14:55:31|       |
|Qwen3-ASR-1.7B         |Qwen/Qwen3-ASR-1.7B            |ASR               |24%      |Store |2026-12-10 14:55:47|2026-12-10 14:56:12|       |
|Qwen3-Reranker-0.6B    |Qwen/Qwen3-Reranker-0.6B       |Text Reranking    |2%       |Store |2026-12-10 14:56:28|2026-12-10 14:56:45|       |
|SongGeneration-v2-large|tencent/SongGeneration-v2-large|Music Generation  |20%      |Store |2026-12-10 14:57:23|2026-12-10 14:57:27|       |
|Qwen3.6-35B-A3B-Turbo  |Qwen/Qwen3.6-35B-A3B-Turbo     |Image-Text-to-Text|49%      |Store |2026-12-10 08:12:48|2026-12-10 14:45:45|default|
+-----------------------+-------------------------------+------------------+---------+------+-------------------+-------------------+-------+
````

*exit 0 · 2.7 s*

`ttt unload` frees one again:

````text
$ ttt -C mytiiny unload tencent/SongGeneration-v2-large
Model(s) unloaded successfully.
````

*exit 0 · 3.5 s*

`load` and `unload` also take the part of an ID after the `/`, if only one model on the unit has it. If several do, `ttt` lists them and exits 2.

````text
$ ttt -C mytiiny unload Qwen3-Embedding-0.6B
Model(s) unloaded successfully.
````

*exit 0 · 5 s*

`say --play` and `music --play` also need an audio player: `paplay`, `pw-play`, `aplay` or `ffplay`. `--volume N` sets how loud they play, from 0 to 100, on the same scale as your desktop's volume slider. `TTT_VOLUME` in the environment or the ttt config file sets it for every command. It changes only what you hear: a file saved with `--out` keeps its full level. If the audio can't be played, `ttt` keeps the file, prints its path, and fails.

### Making music

Captured later, after the music model was installed. `music` loads the model if needed and talks to the unit's main port.

````text
$ ttt -C mytiiny music "slow piano, rainy evening" --seconds 5 --out piano.wav
loading tencent/SongGeneration-v2-large on the device…
generating 5s (about 40s of work)…
5.0s, 48000 Hz, 2 channels, 960044 bytes
wrote piano.wav
````

*exit 0 · 52.4 s*

````text
$ ffprobe -v error -show_entries format=duration:stream=codec_name,sample_rate,channels -of default=noprint_wrappers=1 piano.wav
codec_name=pcm_s16le
sample_rate=48000
channels=2
duration=5.000000
````

*exit 0 · 0.1 s*

Without `--seconds` the clip is 10 seconds long:

````text
$ ttt -C mytiiny music "slow piano, rainy evening" --out default.wav
loading tencent/SongGeneration-v2-large on the device…
generating 10s (about 80s of work)…
10.0s, 48000 Hz, 2 channels, 1920044 bytes
wrote default.wav
````

*exit 0 · 63 s*

The model fitted beside the chat model, so it stayed loaded; `ttt unload` frees it. When it does not fit, the device unloads other models, and `ttt` names them. The music model stays loaded; pass `-R` to unload it and load the others again after the render (not captured here: tested on a fake device only).

When the NPU is too full for the model that `embed`, `asr`, `say` or `rerank` needs, the device unloads others to make room. `ttt` prints the result and names what the device unloaded. The new model stays loaded, so a second call loads nothing. Pass `-R` to unload it and load the others again (tested on a fake device only).

## Flags that many commands share

The flags in this part have the same meaning on every command that takes them. Each section says which commands those are.

### Agents: a system prompt in a file

An agent is one markdown file. Its text is the system prompt. Its first lines, between two `---` lines, can name a model and a template:

```
---
description: One-word answers.
model: fast
---
Answer in one word.
```

`-A` (or `--agent`) uses it on the nine chat commands: `ask`, `prompt`, `dialog`, `options`, `judge`, `decide`, `code`, `review` and `chat`. The transcript below is from the test device of the test suite, not from a real unit.

```
$ ttt ask --agent-list
terse	One-word answers.
$ ttt ask -A terse "what colour is the sky"
Blue.
```

- A name, such as `-A terse`, is `agents/terse.md` in the ttt config directory. A value with a `/` is a file, as for `-T`.
- The agent's text goes first in the system message. A command with a prompt of its own (`review`, `judge`, `decide`, `options`) keeps that prompt after it.
- The model order is `--model`, then the agent's `model:`, then `--think`, then the command's usual model. `--model-list` prints the installed chat models, first the one that the command would use.
- `-T` on the command line wins over the agent's `template:`.
- A key that ttt does not read (such as `tools:` in a Claude Code agent file) gives a warning, and the file still works.
- `mcp:` gives the model tools, as `-M` does: see "Tools" below. `max_steps:` sets the step limit for them.
- Two agents ship with ttt, `code` and `librarian`. They work on `ttt ask` only: `ttt ask -A code` is `ttt ask --code`, and `ttt ask -A librarian` is `ttt ask --librarian`. Their line `builtin:` names ttt's own tools, so they take no `-M`. To change the prompt, put your own `agents/code.md` in the ttt config directory and keep the line `builtin: code`. In it, `{path}` is the folder. An agent of your own also goes with them: with `ttt ask -A terse --code`, the model gets the text of `terse` first, then the code prompt.
- With `TTT_VIA_WOOLLAMA=1`, the router picks the model. So `-A`, `--model` and `--model-list` are refused on `code`, `review`, `judge` and `decide`.

`ttt do` still works, and it will move to a plugin. `ttt help` no longer lists it.

### Tools: `-M` and an MCP file

`-M` (or `--mcp`) gives the model tools on the nine chat commands. The tools come from an MCP file: a JSON file with an `mcpServers` map, in the form that other MCP clients read. Each server is a program that ttt starts.

```
{"mcpServers": {"notes": {"command": "python3", "args": ["/home/me/tools/notes_server.py"]}}}
```

The transcript below is from the test device of the test suite, not from a real unit.

```
$ ttt ask -M ./notes.json "what did I write about the garden?"
You wrote that the beans go in after the last frost.
$ ttt -v ask -M ./notes.json "what did I write about the garden?"
ttt: tools: search read
ttt: tool search 0.2 s
You wrote that the beans go in after the last frost.
```

- A name, such as `-M notes`, is `mcp/notes.json` in the ttt config directory. A value with a `/` is a file. You can give `-M` more than once, and an agent's `mcp:` files count too. Each server needs a name of its own.
- **An MCP file starts programs, and an agent file can name an MCP file.** Use them only from a place that you trust. ttt does not ask before it starts a server.
- **A server does not get the device key.** It gets `HOME`, `LOGNAME`, `PATH`, `SHELL`, `TERM` and `USER`, the names of the `tools.pass` setting, and the `env` map of its own entry. A name that matches `TIINY_*`, `WOOLLAMA*`, `TTT_*` or `TL_*` never goes, nor a name of the `tools.deny` setting. `tools.pass` and `tools.deny` take a name or a glob, and every line counts: `ttt config set tools.pass "NOTES_DIR MY_*"`. A glob in `tools.pass` does not pass a secret name (one with `KEY`, `TOKEN`, `SECRET` or `PASSW`, or one of the `secrets.scrub` setting): give that name whole.
- With tools, the answer is printed when it is complete, not as it arrives. `-v` prints one line for each tool call, with the name and the time, and never the arguments or the result.
- The model is asked at most 12 times. `--max-steps N` changes that, then `TTT_MAX_STEPS`, then the agent's `max_steps:`, then the `tools.max_steps` setting. With no answer at the limit, ttt prints one line and the exit code is 1. `ttt ask --code` has the same limit and the same exit code; before this version it was exit 0.
- The model gets at most 8000 characters of one tool result (`TTT_TOOL_CHARS`, then `tools.chars`), and a last line says how much was cut. A picture in a result becomes the line `[image omitted]`.
- A tool call has 120 seconds (`TTT_TOOL_TIMEOUT`, then `tools.timeout`). A call that is late, or a server that stops, gives the model the text `tool error: …`, and the run goes on. The start of the servers has the same limit, and 10 seconds at least: with a server that does not come up, ttt prints one line and the exit code is 1. When the run ends, ttt also ends the programs that a server started and left (on Linux only). That also holds after ctrl-c on a terminal, after a second ctrl-c, and after a SIGINT, SIGTERM or SIGHUP to ttt or to the ttt process alone; a closed terminal sends SIGHUP. The clean-up can take 8 seconds at most, and ttt prints one line while it waits (`-q` hides the line). Under `nohup`, a SIGHUP does not end the run. A SIGKILL gives ttt no time to clean up.
- `ttt config set` refuses 0 for `tools.max_steps`, `tools.chars` and `tools.timeout`. For `tools.pass` and `tools.deny` it refuses a comma: put a blank between the names, or give one on each line.
- `-M` needs the `fastmcp` package. ttt looks for a Python that has it: the one that `TTT_CODE_PY` names, the one behind `squackit`, then its own. With none, the exit code is 3.
- With `TTT_VIA_WOOLLAMA=1`, `-M` and `--max-steps` are refused on `code`, `review`, `judge` and `decide`.
- `--max-steps` with no tools is exit 2. `ttt ask --code` and `ttt ask --librarian` have their own tools and take no `-M`.

#### An example server: `duckdb_mcp`

`duckdb_mcp` is a DuckDB community extension that serves SQL tools over MCP. It is the example server of this repository, and nothing of it is copied here. `examples/mcp-duckdb.json` starts it:

```
{"mcpServers": {"duckdb": {"command": "duckdb", "args": ["-no-agent", "-c", "INSTALL duckdb_mcp FROM community; LOAD duckdb_mcp; SET enable_external_access=false; SET lock_configuration=true; SELECT mcp_server_start('stdio');"]}}}
```

Run `ttt ask -M examples/mcp-duckdb.json "..."` from a git checkout, with `fastmcp` in a Python that `ttt` finds, and `duckdb` on `PATH`. The package does not ship `examples/`. On the mock device, `ttt ask -M duckdb "Run this: SELECT 6 * 7 AS answer"` runs it, and `tests/test_mcp_example.py` checks that.

- Measured (M), on DuckDB 2.0.1 and `fastmcp` 4.2.12, with a new `HOME`: the entry above installs the extension and starts the server. A `fastmcp` client sees five tools: `database_info`, `list_tables`, `export`, `describe` and `query`. `query` with `SELECT 6*7 AS answer` gave `[{"answer":42}]`.
- Measured (M): `ttt -v ask -M duckdb` on the mock device lists the same five tools, calls `query` one time, and prints the result. The mock chooses the call. A real model was not tried.
- `INSTALL` needs a network the first time (M). Inferred (I): the extension is kept in `~/.duckdb` of the `HOME` that the server gets, and a later start finds it there.
- The entry sets `enable_external_access=false` and `lock_configuration=true` after the extension loads, so the model's SQL cannot read or write local files, attach a database, or change those settings. Measured (M), with and without the two settings: through `query`, `read_text`, `read_csv`, `read_blob`, `glob`, `COPY`, `ATTACH`, `INSTALL`, `LOAD` and `SET` are refused. The extension refuses them by itself, and the settings are a second guard. A tool list of five does not include a tool that runs DDL. The `export` tool gave its result back and wrote no file on disk (M, one try). Inferred (I): the extension's own checks are not a complete guard, so keep the two settings.
- The entry opens no database file, so the data is in memory and goes with the run. Read only data that you make in the query.
- `-no-agent` is for DuckDB 2.0. It keeps the output the same when `AI_AGENT` or `CLAUDECODE` is set.

### Many inputs: `--text`, `--file`, `--batch`

The commands that take a text take more than one. `--text` and `--file` can be given again, and `--batch FILE` gives one input for each line of a file.

| Input | What it is |
|---|---|
| `--text TEXT`, given again for more | one input each |
| `--file FILE`, given again for more | the whole file is one input |
| `--batch FILE` | each line of the file that is not empty is an input |
| `TEXT`, or `-` for a pipe | one input, as before |

They add up in this order: `--text`, `--file`, `--batch`, then the argument. The pipe can be read one time: `--file -` together with `--batch -` is an error (exit 2). Only the first argument is an input, so a second `-` as an argument is not read.

What you get depends on the command:

| Commands | With more than one input |
|---|---|
| `ask`, `prompt`, `code`, `review`, `options` | one result for each input, with a line `---` between them |
| `image`, `say`, `music` | one file for each input, and stdout gets the paths |
| `dialog`, `options --pick`, `prompt --dialog` | the inputs are one text, with a blank line between them |
| `embed`, `rerank` | `--file` is one item for each line, as before; `--batch FILE` is the same as `--file` |
| `classify` | see [Quick answers from a decision model](#quick-answers-from-a-decision-model) |

The transcripts below are from the test device of the test suite, not from a real unit.

```
$ ttt ask --text "Capital of France?" --text "Capital of Italy?"
Paris.
---
Rome.
$ ttt ask --batch questions.txt --json
{"n": 1, "label": "Capital of France?", "text": "Capital of France?", "result": "Paris."}
{"n": 2, "label": "Capital of Italy?", "text": "Capital of Italy?", "result": "Rome."}
$ ttt ask --batch questions.txt --yaml
n: 1
label: "Capital of France?"
text: |2-
  Capital of France?
result: |2-
  Paris.
---
n: 2
label: "Capital of Italy?"
text: |2-
  Capital of Italy?
result: |2-
  It is Rome.
  It was the capital before, too.
$ ttt image --text "a fox" --text "a hen" --out farm.png
farm-1.png
farm-2.png
```

- **An answer can hold a line `---` of its own.** Then the plain output cannot be parted again. `--json` and `--yaml` give records that can: one JSON object on a line, or one YAML document for each input. A record has `n`, `label` (the first 40 characters of the input), `text` and `result`.
- `--batch-format` says how to read the batch: `lines` (the default), `jsonl` or `yaml`. `jsonl` and `yaml` also read the records of `--json` and `--yaml`, and the input is then the `result` of each record. So one run can feed the next: `ttt ask --batch q.txt --json | ttt prompt -T shorten --batch - --batch-format jsonl`.
- A record that has an `error` and no `result` is left out of a batch, with a warning.
- `-T` is applied to each input. The `text` of a record is the input, not the filled template.
- If the device refuses one input (it is too long, for example), its result is `ERROR`, a tab and its label, or a record with `error`. The cause goes to stderr with the number of the input, the other inputs still run, and the exit code is 1.
- If the device itself fails, the run stops there. The results before it are printed, and stderr names the input.
- `image`, `say` and `music`: `--out NAME.EXT` gives `NAME-1.EXT`, `NAME-2.EXT`, and so on. `--out -` takes one input only.
- With `-R`, the models go back one time, after the last input.
- The results are printed when each input is complete, not as the answer arrives. One input with no `--batch` is as before.
- `review` is the one command where each argument is an input: `ttt review a.py b.py` gives two reviews.
- `options --json` with one input prints its list, as before. With more than one, each record's `result` is the list.

### What can I choose?

A flag that takes one of a set has a list flag beside it. A list flag prints the choices, one per line, and stops. It runs nothing and loads nothing.

| Flag | List flag | Commands | Needs the device |
|---|---|---|---|
| `--voice` | `--voice-list` | `say` | no |
| `--engine` | `--engine-list` | `ocr` | no |
| `--model` | `--model-list` | `say`, `image`, `embed`, `ocr`, `asr`, `music`, `rerank`, `classify`, and the nine chat commands | yes |
| `--agent` | `--agent-list` | the nine chat commands | no |

```text
$ ttt ocr --engine-list
tiiny
rapidocr
```

- `--model-list` prints the models for that command that are installed on the unit, best first. In a terminal, each line also says "loaded" or "installed". Any other installed model id is accepted too.
- `--voice-list` prints the voices of `Supertone/supertonic-3`, the default speech model. Another speech model has its own voices; the device refuses a voice that the loaded model does not have.
- On a command without that choice, a list flag is an error (exit 2).
- `--model` also works on the nine chat commands: `ask`, `prompt`, `dialog`, `options`, `judge`, `decide`, `code`, `review` and `chat`. There it names the chat model that answers. If that model is installed and not loaded, ttt loads it and says so; the device unloads other models when there is no room. `-R` does not load them again after one of these commands: ttt prints the `ttt load` line for each model that went. Their `--model-list` prints the chat models that are installed, first the one that the command would use.

### Flags before the command

`-m` is the short form of `--model`. `-m`, `--model`, `--model-list`, `-T`, `--template` and `--think` may stand before the command or behind it: `ttt -m fast prompt "hi"` is `ttt prompt -m fast "hi"`.

- A flag before `config`, `state` or `changes` is an error (exit 2), and so are `-T` and `--think` before `classify`. Before `tiiny` each is an error too: the words behind `tiiny` go to the vendor CLI.
- Behind `status`, `top` and `models`, the words go to the vendor CLI as you typed them.
- A flag that takes a value takes the next word, whatever it is. `ttt -m prompt prompt hi` asks for a model named `prompt`.

### Quiet and verbose

`ttt` writes three kinds of line to stderr.

- A **notice** is progress or a confirmation for a command that still succeeds: "loading … on the device…", "… stays loaded", "wrote FILE". `-q` (`--quiet`) hides notices.
- A **warning** says that the result can differ from the request, for example `--think` with no reasoning model loaded. `-q` does not hide it.
- An **error** always prints. `-q` never changes an exit status.

`-v` (`--verbose`) adds lines that begin with `ttt:`. They name the unit and where its key came from, the model, and each request with its status and time. They never show the key.

```text
$ ttt -v prompt "hi"
ttt: device pocket at pocket.tiiny, key from TIINY_AUTH_KEY
ttt: GET /v1/models 200 12 ms
ttt: model Qwen/Qwen3-8B (the loaded chat model)
ttt: POST /v1/chat/completions 200 48 ms
```

This example shows the shape of the lines; it is not a capture from a device.

- Both flags go before or after the command. `TTT_QUIET=1` and `TTT_VERBOSE=1` do the same from the environment or the ttt config file. `TTT_QUIET=0 ttt …` turns a config line off for one run.
- `--` ends all flags: `ttt say -- -v` speaks the text "-v", and `ttt say -- --play` speaks "--play".
- After `status`, `top` and `models`, and after `tiiny`, the two flags go to the vendor CLI, which has its own `--verbose`. Put them before the command name to give them to `ttt`.

### Settings: the config file

`ttt` reads one file of settings at each start: `config` in the ttt config directory (`$XDG_CONFIG_HOME/ttt`, or `.config/ttt` in your home). `TTT_CONFIG` names another file. A line is `KEY = VALUE`. No part of a line is ever run as a command.

```text
$ ttt config set volume 40
volume = 40  (…/ttt/config)
$ ttt config set model fast
model = fast  (…/ttt/config)
$ ttt -C kitchen config set volume 20
device.kitchen.volume = 20  (…/ttt/config)
$ ttt config list
model         fast                     file (line 2)
volume        40                       file (line 1)
$ ttt -C kitchen config list
model         fast                     file (line 2)
volume        20                       device kitchen (line 3)
$ ttt config get volume
40
```

This transcript is from a test home with one named device and no real device behind it.

- `ttt config keys` prints every setting. `ttt config list` prints the settings that are set, each with its source: `environment`, `file (line N)` or `device NAME (line N)`.
- `ttt config get KEY` prints one value. With no value it prints nothing, and the exit code is 1.
- `ttt config set KEY VALUE` and `ttt config unset KEY` change the file. Every other line keeps its bytes. With `-C NAME` or `--device NAME` on the command line, they change the setting of that device only.
- You can also edit the file by hand. `#` starts a comment line. Quotes around a value are removed.

**The order of values.** A flag wins over the environment. The environment wins over a key for the device in use (`device.NAME.KEY`). That key wins over the general key. The general key wins over the built-in default. The device in use is the one that `-C NAME`, `--device NAME`, `TTT_DEVICE` or the `device` setting names. With `-C FILE`, no device key applies.

**The model setting.** `model` names the chat model for `ask`, `prompt`, `dialog`, `options`, `code`, `review`, `judge` and `decide`. `--model`, the `model:` line of an agent and `--think` each win over it. It has no effect on other commands, and none with `TTT_VIA_WOOLLAMA=1`.

| Key | Environment name | What it sets |
|---|---|---|
| `device` | `TTT_DEVICE` | The device to use when no -C or --device is given. Not for one device. |
| `model` | `TTT_DEFAULT_MODEL` | The chat model for the chat commands: an id, an alias or a role. Default: the loaded model, else the command's role. |
| `quiet` | `TTT_QUIET` | 1 hides progress lines, as -q does. Default 0. |
| `verbose` | `TTT_VERBOSE` | 1 shows each request, as -v does. Default 0. |
| `restore` | `TTT_RESTORE` | 1 puts back the models that the device unloaded, as -R does. Default 0. |
| `volume` | `TTT_VOLUME` | The volume for --play, 0 to 100. Default 100. |
| `voice` | `TTT_VOICE` | The voice for ttt say. Default: the model's own. |
| `say.lang` | `TTT_SAY_LANG` | The language for ttt say. |
| `opener` | `TTT_OPENER` | The program that opens a picture or a page. |
| `timeout` | `TTT_TIMEOUT` | Seconds to wait for an answer. |
| `load.timeout` | `TTT_LOAD_TIMEOUT` | Seconds to wait for a model to load. |
| `ocr.engine` | `TTT_OCR_ENGINE` | tiiny (a vision model on the device) or rapidocr (this computer). Default tiiny. |
| `ocr.model` | `TTT_OCR_MODEL` | The vision model for ttt ocr. |
| `image.model` | `TTT_IMAGE_MODEL` | The model for ttt image. |
| `image.size` | `TTT_IMAGE_SIZE` | The size of a picture of ttt image: N or WxH in pixels. Default: 512. |
| `image.steps` | `TTT_IMAGE_STEPS` | The sampling steps of ttt image. Default: the vendor CLI default. |
| `embed.model` | `TTT_EMBED_MODEL` | The model for ttt embed. |
| `tts.model` | `TTT_TTS_MODEL` | The model for ttt say. |
| `asr.model` | `TTT_ASR_MODEL` | The model for ttt asr and ttt listen. |
| `rerank.model` | `TTT_RERANK_MODEL` | The model for ttt rerank. |
| `music.model` | `TTT_MUSIC_MODEL` | The model for ttt music. |
| `changes.dir` | `TTT_CHANGES_DIR` | The folder for the log of model changes. Default: no log. |
| `tools.pass` | `TTT_TOOLS_PASS` | Variables that a tool server gets: a name or a glob. Every line counts. |
| `tools.deny` | `TTT_TOOLS_DENY` | Variables that a tool server never gets. `TIINY_*`, `WOOLLAMA*`, `TTT_*` and `TL_*` are always among them. |
| `secrets.scrub` | `TTT_SECRETS_SCRUB` | Variables whose values never go in a text that ttt chat sends or stores: a name or a glob. Every line counts. Not for one device. |
| `chat.think` | `TTT_CHAT_THINK` | 1 lets the model reason on the chat commands, as --think does. --no-think turns it off for one call. Default 0. |
| `chat.max_tokens` | `TTT_CHAT_MAX_TOKENS` | The limit of an answer of the chat commands, in tokens, as --max-tokens gives it. Default: each command has its own. |
| `chat.cutoff` | `TTT_CHAT_CUTOFF` | What an answer that the limit cut does, as --cutoff gives it: ok, warn, error or fail. Default error. |
| `chat.trust` | `TTT_CHAT_TRUST` | What the settings of a transcript file may do: known (default), ask, warn, all, none, or a list such as agent,config. Not for one device. |
| `tools.max_steps` | `TTT_MAX_STEPS` | How many times the model is asked in a run with tools. Default: 12. |
| `tools.chars` | `TTT_TOOL_CHARS` | How many characters of a tool result the model gets. Default: 8000. |
| `tools.timeout` | `TTT_TOOL_TIMEOUT` | The seconds that one tool call can take. Default: 120. |

**Older lines.** A line with an environment name in upper case, such as `TTT_VOLUME=40`, is exported as it stands, as before. `TTT_VOLUME` and `volume` are one key.

**What the file can do.** The file is trusted like a shell start file: a person who can write it can change what `ttt` and its child programs do. A line with an upper-case environment name is exported to them. `ttt` does not read these names from the file, and gives a warning: `PATH`, `BASH_ENV`, `ENV`, `IFS`, `PYTHONPATH`, `PYTHONSTARTUP` and each name that starts with `LD_`. That list is not complete. Keep the file writable only by you. `ttt config set` makes a new file readable only by you (mode 0600), and keeps the mode of a file that exists. `ttt config add --force` always writes the unit file with mode 0600, because it holds a key. Two `ttt config set` at one time do not lose a line: each waits for the other. The one exception is a config folder that you can write but not read (mode 0300); there `ttt` takes no lock. With two writes at one time, lines can be lost, and `ttt` does not say so. Around a key and a value, `ttt` removes these characters only: space, tab, vertical tab, form feed and carriage return. Another kind of space stays a part of the name or the value. Before this version, in a UTF-8 locale, `ttt` also removed some Unicode spaces, such as U+2028 and U+3000. A line that starts with one of those now gives the warning `NAME is not a setting` or `the name before = is not a setting name`, with its line number, and a value keeps the character. `ttt config list` shows the values in use.

Three kinds of line have no effect, and each gives a warning with the line number:

- a name from the list above;
- a name that is no setting and is not all in upper case, such as `volme = 40` or `http_proxy=x` (to set a lower-case name such as `http_proxy`, use your shell: `export http_proxy=http://proxy:3128`);
- a line with no `=`, or with a name that has other characters, such as `x[0]=1`.

A key on two lines: the later line wins, with a warning that names both lines. Before this version, the first line won.

A device name with a dot whose last part starts a setting, such as `kitchen.image`, cannot have device keys. `ttt` says so.

### Updating ttt

```text
$ ttt update            # bring the git checkout up to origin/main
$ ttt update --check    # only report; change nothing
$ ttt install           # link ~/.local/bin/ttt to this checkout
$ ttt --version         # 0.1.0 (8bb899e)
```

`ttt update` fetches `origin` and fast-forwards to `origin/main`. It prints the old and the new short commit, then the subject of each new commit (the first 20, then a count). It changes tracked files only. It never runs `reset`, `stash`, `clean` or a forced checkout, and it never touches an untracked file. It has no timer, and no other command calls it.

It refuses, prints one line that says why, and exits 1 when:

- tracked files have changes;
- the branch has commits that `main` lacks (it is not a fast-forward);
- the checkout has no `origin`, or `HEAD` is not on a branch;
- the fetch fails (the line does not show the remote URL; `-v` shows git's own text);
- the checkout is not yours.

A change that you pull cannot run code during the update: every `git` call turns off hooks (also those of a global `core.hooksPath`), `fsmonitor`, submodule steps and `ext::` remotes. The new `bin/ttt` runs the next time you start it.

When `ttt` runs from the Debian package, `ttt update` does not fetch. It prints the line that updates the package, and exits 0.

`ttt install` makes `~/.local/bin/ttt` a link to this checkout's `bin/ttt`. If the link is already right, it says `already installed`. If another link or a file is there, it says what, and stops; `--force` replaces a file or link, not a folder. `--dir DIR` uses another folder, which must exist. It tells you if the folder is not in your `PATH`. It does not use `sudo`, the network or your shell profile.

`ttt --version` prints the `VERSION` file and the short commit, with `-dirty` after the commit if tracked files have changes. For the package it prints the package version.

Exit codes of `update`: 0 done or current, 1 refused or failed, 2 wrong usage, **5** (`--check` only) behind `origin/main`. Codes 3 and 4 are not used by these commands.

### Tab completion

```text
$ source <(ttt completion bash)
```

Put that line in your `.bashrc` to have it in every shell. Tab then completes:

- the commands, and the flags of the command on the line;
- unit names after `-C` and `--device` (and files after `-C`);
- roles and your own aliases after `--model`, voices after `--voice`, engines after `--engine`;
- files where a command or a flag takes a file.

Completion reads local files only. It does not ask the device or the vendor CLI, so a Tab press does not wait. For that reason `--model` completes role names and aliases, not the model ids on the unit; `--model-list` prints those.

There is a script for bash only.

## The device

`status` is the vendor's health view.

````text
$ ttt -C mytiiny status
Device: <unit-ip>
Connected: True
Activated: True
Service version: 0.1.60
NPU-COMPUTE  [████████████████████                    ] 49.0%
SOC          [█                                       ] 2.6%
RAM          [████                                    ] 9.8% 3.0 / 31.1 GiB 
DISK         [████████████                            ] 30.0% 260.6 / 869.8 GiB 
NPU-RAM      [███████████████████                     ] 48.6% 23.3 / 47.9 GiB 
  Qwen/Qwen3.6-35B-A3B-Turbo 49%
````

*exit 0 · 2.8 s*

`top` is the NPU budget and what is using it.

````text
$ ttt -C mytiiny top
NPU Used: 49.00%
+---------------------+--------------------------+------------------+---------+
|Model Name           |Model ID                  |Model Type        |NPU Usage|
+---------------------+--------------------------+------------------+---------+
|Qwen3.6-35B-A3B-Turbo|Qwen/Qwen3.6-35B-A3B-Turbo|Image-Text-to-Text|49%      |
+---------------------+--------------------------+------------------+---------+
````

*exit 0 · 2.6 s*

`models` lists what is loaded.

````text
$ ttt -C mytiiny models
+---------------------+--------------------------+------------------+---------+------+-------------------+-------------------+-------+
|Name                 |Model ID                  |Type              |NPU Usage|Source|Started            |Last Used          |Aliases|
+---------------------+--------------------------+------------------+---------+------+-------------------+-------------------+-------+
|Qwen3.6-35B-A3B-Turbo|Qwen/Qwen3.6-35B-A3B-Turbo|Image-Text-to-Text|49%      |Store |2026-12-09 22:17:04|2026-12-10 07:55:27|default|
+---------------------+--------------------------+------------------+---------+------+-------------------+-------------------+-------+
````

*exit 0 · 2.6 s*

`models --all` lists what is installed.

````text
$ ttt -C mytiiny models --all
+----------------------------------+---------------------------------------------+-------------------+---------+------+
|Name                              |Model ID                                     |Type               |NPU Usage|Source|
+----------------------------------+---------------------------------------------+-------------------+---------+------+
|d3                                |vllm-sr/d3                                   |Text Classification|81%      |Store |
|d3-flash                          |vllm-sr/d3-flash                             |Text Classification|34%      |Store |
|d3-edge                           |vllm-sr/d3-edge                              |Text Classification|21%      |Store |
|d3-lite                           |vllm-sr/d3-lite                              |Text Classification|7%       |Store |
|Qwen3.6-35B-A3B-Turbo             |Qwen/Qwen3.6-35B-A3B-Turbo                   |Image-Text-to-Text |49%      |Store |
|Qwen3-Embedding-0.6B              |Qwen/Qwen3-Embedding-0.6B                    |Text Embedding     |2%       |Store |
|Qwen3-Coder-30B-A3B-Instruct-Turbo|Qwen/Qwen3-Coder-30B-A3B-Instruct-Turbo      |Text Generation    |55%      |Store |
|Qwen3-30B-A3B-Instruct            |Qwen/Qwen3-30B-A3B-Instruct                  |Text Generation    |55%      |Store |
|Ornith-1.5-35B-A3B-Turbo          |ornith-ai/Ornith-1.5-35B-A3B-Turbo           |Image-Text-to-Text |49%      |Store |
[… 11 more lines cut]
````

*exit 0 · 2.6 s*

`models --aliases` shows what each role name means on this unit.

````text
$ ttt -C mytiiny models --aliases
fast    Qwen/Qwen3.6-35B-A3B-Turbo
smart   Qwen/Qwen3.6-35B-A3B
coder   Qwen/Qwen3.6-35B-A3B-Turbo
embed   Qwen/Qwen3-Embedding-0.6B
rerank  not installed
ocr     Qwen/Qwen3.6-35B-A3B-Turbo
image   abenzerps/Qwen-Image-2.1-Uncensored-Quantized
tts     not installed
asr     not installed
music   not installed
35b     Qwen/Qwen3.6-35B-A3B
small   Qwen/Qwen3-8B
````

*exit 0 · 2.6 s*

`load` takes a role name or a model ID. The embedding model uses 2% of the NPU, so it sits beside the chat model.

````text
$ ttt -C mytiiny load embed
loaded: Qwen/Qwen3-Embedding-0.6B
[stderr]
loading Qwen/Qwen3-Embedding-0.6B…
````

*exit 0 · 13.0 s*

````text
$ ttt -C mytiiny models
+---------------------+--------------------------+------------------+---------+------+-------------------+-------------------+-------+
|Name                 |Model ID                  |Type              |NPU Usage|Source|Started            |Last Used          |Aliases|
+---------------------+--------------------------+------------------+---------+------+-------------------+-------------------+-------+
|Qwen3.6-35B-A3B-Turbo|Qwen/Qwen3.6-35B-A3B-Turbo|Image-Text-to-Text|49%      |Store |2026-12-09 22:17:04|2026-12-10 08:11:38|default|
|Qwen3-Embedding-0.6B |Qwen/Qwen3-Embedding-0.6B |Text Embedding    |2%       |Store |2026-12-10 08:11:53|2026-12-10 08:11:56|       |
+---------------------+--------------------------+------------------+---------+------+-------------------+-------------------+-------+
````

*exit 0 · 2.6 s*

`unload` frees it again.

````text
$ ttt -C mytiiny unload embed
Model(s) unloaded successfully.
````

*exit 0 · 5.5 s*

````text
$ ttt -C mytiiny models
+---------------------+--------------------------+------------------+---------+------+-------------------+-------------------+-------+
|Name                 |Model ID                  |Type              |NPU Usage|Source|Started            |Last Used          |Aliases|
+---------------------+--------------------------+------------------+---------+------+-------------------+-------------------+-------+
|Qwen3.6-35B-A3B-Turbo|Qwen/Qwen3.6-35B-A3B-Turbo|Image-Text-to-Text|49%      |Store |2026-12-09 22:17:04|2026-12-10 08:11:38|default|
+---------------------+--------------------------+------------------+---------+------+-------------------+-------------------+-------+
````

*exit 0 · 2.6 s*

Unloading the chat model is not captured, because it stops every text command until the model is loaded again. There is no dry run. This is its help:

````text
$ COLUMNS=40 ttt unload --help
ttt unload NAME
  Unload a model. NAME is a model ID, an
  alias, or the part of an ID after the
  / if only one model has it. Runs the
  vendor CLI on the selected device and
  exits with its code.

--all
  Unload every model.

--json
  Machine-readable output.

Any command takes -C NAME|FILE (or
--device NAME) to pick the device, -q to
hide progress lines, and -v to show each
request. Exit codes: 0 ok, 1 failed, 2
bad usage, 3 something is missing.
````

*exit 0 · 0.1 s*

`unlock` is for after a reboot. On an unlocked unit it does nothing.

````text
$ ttt -C mytiiny unlock
already unlocked.
````

*exit 0 · 2.7 s*

`api` calls the management API with your key. This path is read-only.

````text
$ ttt -C mytiiny api /models/npu/status
{
  "npu_total": 100,
  "npu_used": 49,
  "npu_available": 51,
  "models": [
    {
      "model_id": "Qwen/Qwen3.6-35B-A3B-Turbo",
      "npu_usage": 49,
      "status": "running",
      "instance_id": "runtime_<id>"
    }
  ]
}
````

*exit 0 · 2.7 s*

`tiiny` passes everything to the vendor CLI, aimed at the unit you selected.

````text
$ ttt -C mytiiny tiiny status
Device: <unit-ip>
Connected: True
Activated: True
Service version: 0.1.60
NPU-COMPUTE  [████████████████████                    ] 49.0%
SOC          [█                                       ] 2.5%
RAM          [████                                    ] 9.3% 2.9 / 31.1 GiB 
DISK         [████████████                            ] 30.0% 260.6 / 869.8 GiB 
NPU-RAM      [███████████████████                     ] 48.6% 23.3 / 47.9 GiB 
  Qwen/Qwen3.6-35B-A3B-Turbo 49%
````

*exit 0 · 2.9 s*

`logs` reads the unit's own service log (times are UTC). It reads the log session that runs now, or the first session in the unit's list when none runs; `--session ID` reads another one.

````text
$ ttt -C mytiiny logs -n 8
16:13:28 info    app.services.model_storage_s Model config directory size: model=vllm-sr/d3 path=/config/models/vllm-sr__d3 size=0
16:13:28 info    app.services.model_storage_s Model output directory size: model=vllm-sr/d3 path=/config/download_model/vllm-sr__d3/20261110 size=35683771219
16:13:28 info    app.services.model_storage_s Original HF artifact size: model=vllm-sr/d3 path= size=0
16:13:28 info    app.services.model_storage_s Total storage for model vllm-sr/d3: 33.73 GB
16:13:42 info    httpx                        HTTP Request: GET {'classification': 'unsupported', 'class': 'URL'} "HTTP/1.1 200 OK"
16:13:43 info    app.services.model_service   Online model index unchanged (304), using cache.
16:13:48 info    app.services.model_target_se Resolved default chat model to primary model: Qwen/Qwen3.6-35B-A3B-Turbo
16:13:58 info    app.services.model_target_se Resolved default chat model to primary model: Qwen/Qwen3.6-35B-A3B-Turbo
````

*exit 0 · 2.7 s*

### Which models stay loaded

A model that a command loads stays loaded. The second run of the same command loads nothing. This is the rule for `image`, `music`, `embed`, `asr`, `say`, `rerank`, `classify` and `ask --librarian`.

- If the device unloaded other models to fit the new one, `ttt` names them on stderr, with the `ttt load` commands that bring them back.
- `-R` (`--restore`) on one command puts them back when that command ends. It unloads the new model, then loads the others again. This is slower: two loads on every run.
- `TTT_RESTORE=1`, in the environment or in the ttt config file, does that on every command.
- A chat command with no chat model loaded loads one. `ask`, `prompt`, `dialog`, `judge`, `decide` and `duckeye` load `fast` (the first small model that is installed). `code` and `review` load `coder`. With `--think`, each loads `smart`.
- `--keep` on one command keeps the new model for that one run, even with `TTT_RESTORE=1`. Without that setting it changes nothing, because keeping is the default.
- `TTT_RESTORE` takes `1`, `true`, `yes` or `on`, and `0`, `false`, `no` or `off`. Any other value is an error before a model loads.
- `ocr` is the exception: with the device engine it makes a model that reads images the loaded chat model, and `-R` does not change it back.

`ttt state` saves the set of loaded models and returns to it later:

````text
ttt state save
ttt classify "Is it spam?" "win a prize"
ttt classify "Is it spam?" "meeting at 3"
ttt state load
````

`ttt state` alone prints the loaded model IDs. `ttt state save --out FILE` and `ttt state load FILE` use a file of your choice: one model ID on each line. `state load` stops every model that is not in the file and loads every model that is. If a listed model is not installed, it stops nothing and exits 3. These commands are tested on a fake device only; none is captured from a unit here.

### Will it fit?

`fits` asks the device what loading a model would unload. It changes nothing.
The exit code is 0 when it fits, so `ttt fits NAME && ttt load NAME` never
pushes another model out.

````text
$ ttt -C mytiiny fits classify
vllm-sr/d3-lite
needs 7% of the NPU, 51% free
fits
````

*exit 0 · 4.8 s*

````text
$ ttt -C mytiiny fits Qwen/Qwen3-30B-A3B-Instruct
Qwen/Qwen3-30B-A3B-Instruct
needs 55% of the NPU, 51% free
does not fit: loading it unloads
  Qwen/Qwen3.6-35B-A3B-Turbo
````

*exit 1 · 2.9 s*

### Disk, usage and apps

`disk` lists what each model takes on the device:

````text
$ ttt -C mytiiny disk
disk    323.5 GiB used of 868.9 GiB
        501.2 GiB free
models  276.4 GiB in 23

  33.7 GiB  vllm-sr/d3
  21.8 GiB  trohrbaugh/Qwen3.8-27B-heretic-ara-Turbo
  21.0 GiB  ornith-ai/Ornith-1.5-35B-A3B-Turbo
  20.8 GiB  Qwen/Qwen3.6-35B-A3B-Turbo
  19.7 GiB  Qwen/Qwen3.6-35B-A3B
  19.2 GiB  Qwen/Qwen3-30B-A3B-Instruct
  18.4 GiB  zai-org/GLM-4.7-Flash
  18.3 GiB  Qwen/Qwen3.8-27B
  17.3 GiB  Qwen/Qwen3-Coder-30B-A3B-Instruct-Turbo
  16.6 GiB  abenzerps/Qwen-Image-2.1-Uncensored-Quantized
  16.4 GiB  google/gemma-4-26B-A4B-it
  12.4 GiB  vllm-sr/d3-flash
  11.9 GiB  openai/gpt-oss-20b
   7.9 GiB  tencent/SongGeneration-v2-large
   7.0 GiB  Qwen/Qwen3-ASR-1.7B
   5.2 GiB  Qwen/Qwen3-8B
   4.5 GiB  Qwen/Qwen3-Embedding-4b
   3.1 GiB  Qwen/Qwen3-4B-Instruct-2507
   2.0 GiB  vllm-sr/d3-edge
   1.9 GiB  vllm-sr/d3-lite
   1.2 GiB  Qwen/Qwen3-Embedding-0.6B
   0.9 GiB  Qwen/Qwen3-Reranker-0.6B
   0.4 GiB  Supertone/supertonic-3
````

*exit 0 · 3.0 s*

`usage` adds up the requests and tokens the device counted over the last 7 days:

````text
$ ttt -C mytiiny usage
last 7 days, tokens per model
Qwen/Qwen3.6-35B-A3B-Turbo
  338 requests, 19.7M in, 83.1k out
abenzerps/Qwen-Image-2.1-Uncensored-Quantized
  6 requests, 330 in, 55.3k out
tencent/SongGeneration-v2-large
  3 requests, 63 in, 31.5k out
vllm-sr/d3-lite
  21 requests, 2.2k in, 0 out
Qwen/Qwen3-Reranker-0.6B
  2 requests, 1.0k in, 0 out
google/gemma-4-26B-A4B-it
  1 request, 323 in, 260 out
Supertone/supertonic-3
  2 requests, 108 in, 116 out
Qwen/Qwen3-ASR-1.7B
  2 requests, 135 in, 29 out
````

*exit 0 · 2.6 s*

`apps` lists the apps installed on the device. Start and stop them in TiinyOS.

````text
$ ttt -C mytiiny apps
stopped  odysseus  :7000
stopped  openwebui  :9891
stopped  tiinymusic  :18880
````

*exit 0 · 2.5 s*

### Who changed a model, and why

Several people, scripts and services can share one device, and each can load or delete a model. `ttt` can keep a note of who asked. This is off until you set `TTT_CHANGES_DIR` to a folder that exists (in the environment, or in the ttt config file).

With it set, `ttt` writes one line to `claims/<host>.jsonl` in that folder before it loads or unloads a model. It does the same for `load`, `unload`, `download`, `update` and `rm` when you run them through `ttt tiiny`. `ttt tiiny import`, `ttt api`, `tiiny-import-model.sh` and `tiiny-embedder-watchdog.sh` write nothing. If the line cannot be written, for example because the folder is missing, `ttt` warns and does the command anyway. One exception: on a network share that hangs, the command waits for the share.

Use one account on each computer. The first one to write owns the file, so a second account gets the warning.

Give the reason with `--why`, before the word `tiiny`:

````text
ttt --why "making room for the image model" unload Qwen/Qwen3-8B
ttt --why "not used since the summer" tiiny rm Qwen/Qwen3-8B
````

| Key | What it holds |
|---|---|
| `v`, `id`, `t` | format version, a unique ID, seconds since 1970 |
| `unit`, `addr` | the device's name, if you picked one, and its address |
| `action`, `model` | `load`, `unload`, `download`, `update` or `delete`; the model ID, or `*` for `unload --all` |
| `who` | `TTT_CALLER` if set; else `claude@` and the start of the session ID in a Claude Code session; else your user name |
| `why` | the text of `--why`, at most 200 characters |
| `session`, `job`, `host`, `tool` | the Claude Code session ID, the Slurm job ID, the computer, and `ttt` |

A line says that someone asked for a change, not that the change happened. Do not put a secret in the reason: your group can read the file.

`ttt changes` shows what happened. It reads `changes.jsonl` in the same folder. `ttt` does not write that file: a watcher that you run does, by comparing the device's model list over time with the claims. `ttt` does not include such a watcher. Each line of the file is one JSON object with `unit`, `model`, `event`, `at`, `who`, `why` and `match`. (Made-up records:)

````text
$ ttt changes
time              unit     event    model               who              why
2026-01-02 03:04  mytiiny  loaded   Qwen/Qwen3-8B       claude@01234567  a test
2026-01-02 03:06  mytiiny  loaded   openai/gpt-oss-20b  my-script?
2026-01-02 03:07  mytiiny  deleted  Qwen/Qwen3-8B       unexplained
````

A `?` after a name means that the time fits, but nobody claimed the change (`match` is `consistent` or `weak`). `made-room` in the record means that the model was dropped to load another one; the name is that of whoever loaded it. `unexplained` means that nothing fits (`none`). `log not available` means that the watcher could not read one of its sources (`no-log`). `-n 5` shows the last 5, `-C mytiiny` shows one device, and `--json` prints the records as they are. If `TTT_DEVICE` is set, only that device is shown.

## When something breaks

Start with `ttt doctor`, then `ttt logs --errors`.

````text
$ ttt -C mytiiny logs --errors -n 5
04:39:16 error   app.api.openai_router        "Tongyi-MAI/Z-Image-Turbo" is not loaded.
04:41:17 error   app.api.openai_router        "Tongyi-MAI/Z-Image-Turbo" is not loaded.
04:43:18 error   app.api.openai_router        "Tongyi-MAI/Z-Image-Turbo" is not loaded.
04:45:19 error   app.api.openai_router        "Tongyi-MAI/Z-Image-Turbo" is not loaded.
04:47:20 error   app.api.openai_router        "Tongyi-MAI/Z-Image-Turbo" is not loaded.
````

*exit 0 · 2.0 s*

`doctor` begins with four lines that say who and what, before the checks:

```text
user                          <account name>
device                        mytiiny (picked by -C)
hardware                      <model> <version>, serial <serial number>
key                           from `tiiny --config … auth key`
```

- `user` is the account user name of the unit. `ttt` asks the vendor CLI for it (`tiiny auth info`), which takes about 2 seconds. The e-mail address of the account is not shown.
- `device` is the unit, and how it was picked: `-C`, `--device`, `TTT_DEVICE`, the only one known, `TIINY_HOST`, or the vendor's default config.
- `hardware` comes from the unit. An older firmware without that route shows "unreadable".
- `key` is where the key came from. The key is never shown.
- A line that says "unreadable" does not make `doctor` fail.

The transcript below is older than these four lines.

A rejected key: `doctor` says the key was rejected and where the key came from.

````text
$ TIINY_AUTH_KEY=not-the-key ttt -C mytiiny doctor
name <unit-ip>            (direct address, device mytiiny)
reachable :80                 reachable, but the key was REJECTED (HTTP 401) — key from TIINY_AUTH_KEY
/data                         unlocked
management API                HTTP 401 at http://<unit-ip>/api/v1
models loaded                 unknown
woollama 127.0.0.1:47600      down (optional — only needed if you route through it)
[stderr]
see above: at least one check failed.
````

*exit 1 · 0.4 s*

A unit name that does not exist lists the ones that do.

````text
$ ttt -C nosuchunit status
ttt: no vendor config ~/.local/tiiny/nosuchunit.json for device 'nosuchunit'. Known devices: mytiiny, othertiiny
````

*exit 1 · 0.2 s*

A role with no installed model fails at once, with the download command.

````text
$ ttt -C mytiiny load rerank
ttt load: no rerank model on mytiiny: Qwen/Qwen3-Reranker-0.6B is not installed, nor any other; get it with:  ttt -C mytiiny tiiny download Qwen/Qwen3-Reranker-0.6B
````

*exit 1 · 2.6 s*

A missing argument prints usage and exits 2.

````text
$ ttt -C mytiiny load
usage: ttt load <alias|MODEL_ID>
or a role: fast smart coder embed rerank ocr image tts asr music (see: ttt models --aliases)
````

*exit 2 · 0.0 s*

A missing file:

````text
$ ttt -C mytiiny review nothing.py
ttt review: not a file: nothing.py
````

*exit 1 · 2.5 s*

| Exit code | Meaning |
|---|---|
| 0 | it worked |
| 1 | it failed |
| 2 | bad usage (for `decide`, also a bad reply) |
| 3 | something is missing, such as a Python package |

| Symptom | Try |
|---|---|
| Everything answers HTTP 502 | `ttt unlock` (the unit rebooted and its storage is locked) |
| A model is "not installed" | Run the `tiiny download` command in the message |
| A piped input seems ignored | Drop the instruction argument; use `prompt --template` or `ask -` |
| `ask` prints "no answer from … yet" | Wait, or stop it with ctrl-c; then `ttt doctor` |
| `doctor` says there is no chat model | `ttt load fast` (the device does not load one by itself) |
| The unit does not answer | `ttt doctor`, then [Troubleshooting](troubleshooting.md) |
