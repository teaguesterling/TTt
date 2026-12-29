# Teague's Tiiny Tools

Tools and field notes for the **Tiiny Pocket**: a command-line client, helpers
for the device's APIs, diagnostics for when it goes quiet, and the recipe for
running the desktop app natively on Linux.

Unofficial and not affiliated with the vendor. Written against a single unit, so
some of what is documented here is undocumented upstream and may change.

![TiinyOS running natively on Linux](images/tiinyos-linux-native.jpg)

## Start here

```bash
git clone https://github.com/teaguesterling/TTt.git ~/tiiny-tools
~/tiiny-tools/bin/ttt doctor     # checks every hop and names the one that failed
```

**Nothing else to configure if you have used the vendor `tiiny` CLI.** It runs
natively on Linux, and `tiiny scan && tiiny connect && tiiny login` writes the
vendor config, `~/.local/tiiny/config.json`. `ttt` takes the device's address
from it and gets the auth key by running `tiiny auth key`. No Wine, no `pcsvr`,
no bridge host.

`doctor` before `status`: it walks name → port 80 → `/data` → management API →
NPU and tells you which hop broke, where `status` only reports the end state.

If every check passes, everything else on this site will work. If `doctor`
reports a 502, the device booted with `/data` locked — run `ttt unlock`.

With more than one unit, give each a name: `ttt config add NAME`, then
`-C NAME` on a command, or `ttt config default NAME`. The overrides
(`TIINY_AUTH_KEY`, `TIINY_IP`, `TIINY_HOST`) and the order `ttt` prefers them
in are in [Utilities](utilities.md#conventions-shared-by-every-tool).

## The two things that will save you an hour

!!! warning "Everything 502s"
    The device booted with `/data` locked, and it says nothing about it. Run
    `ttt unlock`. Any `ttt` command that hits a 502 tells you this instead of
    printing the number.

!!! warning "A bare `fetch failed`"
    Name resolution, nearly always. The same string covers "cannot resolve",
    "device off" and "connection refused". See [Networking](networking.md).

## Where to go next

| If you want to… | Read |
|---|---|
| Take a first session, step by step | [A first session with ttt](tutorial.md) |
| Learn the commands, with real output | [The manual](manual.md) |
| Set a machine up from nothing | [From scratch](from-scratch.md) |
| Run the desktop app on Linux | [Running the desktop app on Linux](linux-desktop.md) |
| Put a queue and one stable endpoint in front of the device | [Fronting the device with woollama](woollama.md) |
| Fix something that is broken | [Troubleshooting](troubleshooting.md) |
| Call the device's APIs yourself | [Model service API](device-api.md) |
| Know whether a job belongs on the device at all | [Where Tiiny fits](where-tiiny-fits.md) |

## The CLI

`ttt` is the companion CLI: ask questions about a codebase, run one-shot
prompts, generate images, embed text, OCR a screenshot, swap the loaded model,
and check what the device is doing.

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
[templates](manual.md#asking-and-writing),
[agents](manual.md#agents-a-system-prompt-in-a-file),
[tools](manual.md#tools-m-and-an-mcp-file),
[many inputs](manual.md#many-inputs-text-file-batch) and
[settings](manual.md#settings-the-config-file).

`code`, `review` and `judge` talk to the device like everything else. With
`TTT_VIA_WOOLLAMA=1` they go through a local woollama router instead
([woollama.md](woollama.md)).

Every command follows one payload rule: a bare argument is the payload (text
for text commands, a path for file ones), `-` is stdin, and `--text` / `--file`
are the explicit spellings. Results go to stdout, progress to stderr — so the
commands compose:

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

[Utilities](utilities.md) documents every tool in `bin/`.

## Contributing

Issues and pull requests welcome, particularly corrections: much of this was
measured on one unit, and a second data point is worth more than a tidy-up.
