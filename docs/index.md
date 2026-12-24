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

The overrides (`TIINY_AUTH_KEY`, `TIINY_IP`, `TIINY_HOST`) and the order `ttt`
prefers them in are in
[Utilities](utilities.md#conventions-shared-by-every-tool).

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
ttt do     "<intent>" [--path DIR]      read-only file task (lackpy, local)
ttt code   "<prompt>"                   write code
ttt review <file>                       first-pass code review
ttt judge  <rubric> <candidate>         grade a candidate against a rubric
ttt decide "<q>" --option A --option B  pick one option, with scores
ttt image  "<prompt>" [--out F]         image generation
ttt embed  "<text>" | --file F          local embeddings
ttt ocr    <image>                      image → text
ttt asr    <audio>                      speech → text (~6x real time)
ttt say    "<text>" [--voice F1] [--play]   text → speech
ttt listen [--seconds N]                microphone → text
ttt music  "<description>" [--full]     text → music (a WAV, on the device)
ttt rerank "<query>" <candidate> …      order candidates by relevance
ttt prompt ["<text>"] [--template F]    ask the device; reads stdin, writes stdout
ttt dialog ["<text>"]                   the same, in a zenity entry + answer window
ttt duckeye "<request>" [--dry-run]     device writes a duckeye command, run as argv
ttt config [add NAME | default NAME]    name your devices, pick the default
ttt config [list | set KEY VALUE]       settings, also for one device (-C NAME)
ttt load   <alias|ID>  /  ttt unload    aliases from ~/.config/ttt/models
ttt models                              what's loaded right now
ttt top                                 NPU budget + what's resident
ttt status                              device health, including the lock state
ttt doctor                              check the whole path in one go
ttt logs   ["<text>"] [--errors]        the device's own service log
ttt api    <PATH> [--post JSON]         anything the wrappers don't cover
ttt unlock                              unlock /data after a reboot
```

`code`, `review` and `judge` talk to the device like everything else. With
`TTT_VIA_WOOLLAMA=1` they go through a local woollama router instead
([woollama.md](woollama.md)).

Every command follows one payload rule: a bare argument is the payload (text
for text commands, a path for file ones), `-` is stdin, and `--text` / `--file`
are the explicit spellings. Results go to stdout, progress to stderr — so the
commands compose:

```bash
ttt listen | ttt prompt --template ./card.md | duckeye -Q -    # speech → selector → code
(echo "summarise this:"; cat notes.md) | ttt prompt | ttt say --play
```

[Utilities](utilities.md) documents every tool in `bin/`.

## Contributing

Issues and pull requests welcome, particularly corrections: much of this was
measured on one unit, and a second data point is worth more than a tidy-up.
