# TTt — Teague's Tiiny Tools

Tools and field notes for the **Tiiny Pocket**: a command-line client, helpers
for the device's APIs, diagnostics for when it goes quiet, and the recipe for
running the desktop app natively on Linux.

Unofficial and not affiliated with the vendor. Written against a single unit, so
some of what is documented here is undocumented upstream and may change.

![TiinyOS running natively on Linux](docs/images/tiinyos-linux-native.jpg)

## Start here

```bash
git clone https://github.com/teaguesterling/TTt.git ~/tiiny-tools
~/tiiny-tools/bin/ttt doctor     # checks every hop and names the one that failed
```

Later, `ttt update` brings the checkout up to date (fast-forward only), and `ttt install` links `ttt` into `~/.local/bin`.

**Nothing else to configure if you have used the vendor `tiiny` CLI.** It runs
natively on Linux, and `tiiny scan && tiiny connect && tiiny login` writes the
vendor config, `~/.local/tiiny/config.json`. `ttt` takes the device's address
from it and gets the auth key by running `tiiny auth key`. No Wine, no `pcsvr`,
no bridge host.

`doctor` before `status`: it walks name → port 80 → `/data` → management API →
NPU and tells you which hop broke, where `status` only reports the end state.

**Which unit.** `ttt config add <name>` gives the unit you are logged in to a
name, and `ttt config default <name>` makes it the one to use. `-C <name>`,
`--device` or `TTT_DEVICE` name a unit for one command or one shell. With none
of them, `ttt` uses the vendor default config. `TIINY_AUTH_KEY` overrides the key, and `TIINY_IP` or `TIINY_HOST`
override the default unit's address. The details are in
[Utilities](docs/utilities.md#conventions-shared-by-every-tool).

`ttt` is the companion CLI: ask questions about a codebase, run one-shot
prompts with your own templates, agents and tools, generate images, embed text,
OCR a screenshot, swap the loaded model, and check what the device is doing.

```
ttt ask    "<question>"                 ask the device anything (the default)
ttt ask    --code [DIR] "<question>"    agentic code intelligence over DIR
ttt ask    --librarian "<question>"     answer from a tiibrarian corpus (loose)
ttt prompt ["<text>"] [-T NAME|FILE]    text in, text out: reads stdin, writes stdout
ttt dialog ["<text>"] [--as rich]       the same for a person: a window, or the terminal
ttt chat   ["<text>"] [-t THREAD]       a conversation that continues between calls
ttt options "<question>" [--pick]       the model lays out 2 to 5 choices; pick one
ttt code   "<prompt>"                   write code
ttt review <file> …                     first-pass code review
ttt judge  <rubric> <candidate>         grade a candidate against a rubric
ttt decide "<q>" --option A --option B  pick one option, with scores
ttt classify "<q>" "<text>" …           yes/no, choice or score (d3 models)
ttt rerank "<query>" <candidate> …      order candidates by relevance
ttt duckeye "<request>" [--dry-run]     device writes a duckeye command, run as argv
ttt image  "<prompt>" [--out F]         image generation
ttt ocr    <image>                      image → text
ttt embed  "<text>" … | --file F        local embeddings
ttt say    "<text>" [--voice F1] [--play]   text → speech
ttt asr    <audio>                      speech → text (~6x real time)
ttt listen [--seconds N]                microphone → text
ttt music  "<description>" [--full]     text → music (a WAV, on the device)
ttt config [add NAME | default NAME]    name your devices, pick the default
ttt config [list | set KEY VALUE]       settings in one file, also for one device
ttt load   <role|ID>  /  ttt unload     load or unload a model, by id or role
ttt state  [save | load]                print, save or go back to the set of loaded models
ttt models | top | status               what is loaded, the NPU budget, device health
ttt fits   <model>                      would it load without unloading another?
ttt disk | usage | apps                 space, tokens this week, device apps
ttt changes                             who changed a model, and why (off by default)
ttt doctor                              check the whole path in one go
ttt logs   ["<text>"] [--errors]        the device's own service log
ttt api    <PATH> [--post JSON]         anything the wrappers don't cover
ttt tiiny  <args>                       the vendor CLI, on the device that ttt selected
ttt unlock                              unlock /data after a reboot
ttt completion bash                     Tab completion
ttt tutorial [next|prev|N]              a guided first session, one step at a time
ttt do     "<intent>" [--path DIR]      read-only file task (lackpy); see below
```

`ttt --help` prints this list in 40 columns, and `ttt <command> --help` has the
details. `ttt do` will move to a plugin, so the help no longer lists it.

**Flags that many commands share.** They are the same word everywhere, and
`-m`, `-T` and `--think` can stand before the command or behind it.

| Flag | What it does | Where |
|---|---|---|
| `-C NAME` | Use the device with this name. | every command |
| `-m ID` | Use this model, by id or role (`fast`, `smart`, `coder`, …). `--model-list` prints the choices. | commands that use a model |
| `--think` | Let the model reason before it answers (`--no-think` turns it off). | the nine chat commands |
| `--max-tokens N` | The limit of an answer, in tokens. | the nine chat commands |
| `-x LEVEL`, `--cutoff LEVEL` | What a cut answer does: `ok`, `warn`, `error` (the default, exit code 4) or `fail`. | the nine chat commands |
| `--as plain\|rich\|html\|json` | How the text looks. | the nine chat commands, `ocr`, `asr`, `listen`, `duckeye` |
| `-T NAME\|FILE` | Put the text in a template, at `{{input}}`. | text commands |
| `-A NAME\|FILE` | Use an agent: a markdown file whose text is the system prompt. | the nine chat commands |
| `-M NAME\|FILE` | Give the model tools from an MCP file. | the nine chat commands |
| `-a FILE`, `--attach FILE` | Send a text file or a picture with the text. `@./path` in the text does the same. | `ask`, `prompt`, `dialog` |
| `--text`, `--file`, `--batch FILE` | Give more than one input. | text commands |
| `--json`, `--yaml` | One record for each input. | where there is one result for each input |
| `-R` | Afterwards, load again the models that the device unloaded. | commands that load a model |
| `-q`, `-v` | Hide the progress lines, or show each request. | every command |

A name (`-T recipe`, `-A terse`, `-M notes`) is a file in the ttt config
directory: `templates/recipe.md`, `agents/terse.md`, `mcp/notes.json`. A value
with a `/` is a file. The manual has a section for each:
[templates](docs/manual.md#asking-and-writing),
[agents](docs/manual.md#agents-a-system-prompt-in-a-file),
[tools](docs/manual.md#tools--m-and-an-mcp-file),
[many inputs](docs/manual.md#many-inputs---text---file---batch) and
[settings](docs/manual.md#settings-the-config-file).

`code`, `review` and `judge` talk to the device like everything else. With
`TTT_VIA_WOOLLAMA=1` they go through a local woollama router instead
([docs/woollama.md](docs/woollama.md)).

`load` and `unload` run the vendor `tiiny` CLI, so it must be installed. Roles (`fast`, `smart`, `coder`, `tts`, …)
are yours to redefine — see [`deploy/ttt.models.example`](deploy/ttt.models.example).
Settings such as the default voice or OCR engine go in one file, also for one
device: `ttt config keys` lists them, and
[`deploy/ttt.config.example`](deploy/ttt.config.example) is a start.
`ttt config dir` prints the folder that holds the file.

**These are plumbing.** One payload rule everywhere: a bare argument is the
payload (text for text commands, a path for file ones), `-` is stdin, and
`--text` / `--file` are the explicit spellings. With no argument, a piped stdin
is read anyway. Results go to stdout, progress to stderr:

```bash
ttt listen | ttt prompt -T ./card.md | duckeye -Q -    # speech → selector → code
(echo "summarise this:"; cat notes.md) | ttt prompt | ttt say --play
ttt options "what should we make for dinner" --pick | ttt prompt -T recipe
```

Give `--text` or `--file` again, or `--batch FILE` with one input on each line,
and a command works through them all. `--json` gives records that the next
command can read:

```bash
ttt ask --batch questions.txt --json | ttt prompt -T shorten --batch - --batch-format jsonl
ttt image --batch subjects.txt -T scene --out farm.png          # farm-1.png, farm-2.png, …
```

[`examples/voice-code-query.sh`](examples/voice-code-query.sh) is the whole
chain: ask a codebase a question out loud, hear the answer. Microphone → a
selector → local AST retrieval with `duckeye -Q` → a summary → speech, as five
pipes.

## Documentation

| | |
|---|---|
| [**A first session**](docs/tutorial.md) | Fifteen short steps, from `doctor` to your own templates and agents. **Start here.** |
| [**The manual**](docs/manual.md) | Every command by task, with real output. |
| [**Running the desktop app on Linux**](docs/linux-desktop.md) | TiinyOS ships Windows-only. Native Electron for the app, patched Wine for the PC Service. |
| [**Fronting the device with woollama**](docs/woollama.md) | A queue, on-demand model loading and one stable endpoint in front of a single-session device. |
| [From scratch](docs/from-scratch.md) | Bare machine → working stack, in order. |
| [Architecture](docs/architecture.md) | What runs where, what depends on what, in what order. |
| [Troubleshooting](docs/troubleshooting.md) | **Start here when something is broken** — ordered by what actually goes wrong. |
| [Networking](docs/networking.md) | The three ways to reach the device, and why the stable one is the USB link. |
| [APIs](docs/apis.md) | Every service the device exposes: ports, auth, LAN exposure. |
| [Model service API](docs/device-api.md) | The 132-path model API: lifecycle, the three inference dialects, and the traps. |
| [Model import API](docs/model-import-api.md) | Importing from Hugging Face, including which fields lie. |
| [Where Tiiny fits](docs/where-tiiny-fits.md) | Measured wins and losses: which work belongs on the device at all. |
| [Utilities](docs/utilities.md) | Every tool in `bin/`, env conventions, host requirements. |

## What's in here

```
bin/       ttt and friends: the CLI, one-shot prompts, HuggingFace import,
           unlock after reboot, device discovery and switching, a reachability watcher
launcher/  running the desktop app on Linux: build the native Electron tree,
           start pcsvr under Wine, unhide Linux agents in the store
wine/      the two Wine patches the PC Service cannot run without
deploy/    systemd user units for the watcher and the woollama router
examples/  the mock device, cards for `duckeye`, a voice-to-code script
share/     the agents that ship with ttt (`code`, `librarian`)
packaging/ the script that builds the .deb
tests/     the test suite and its fake device
docs/      everything above
```

## Two things that will save you an hour

- **Everything 502s** → the device booted with `/data` locked, and the device
  says nothing about it. Run `ttt unlock`. (Any `ttt` command that hits a 502
  tells you this instead of printing the number.)
- **A bare `fetch failed`** → name resolution, nearly always. The same string
  covers "cannot resolve", "device off" and "connection refused".

## Contributing

Issues and pull requests welcome, particularly corrections: much of this was
measured on one unit, and a second data point is worth more than a tidy-up.
