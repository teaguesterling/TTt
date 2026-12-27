# A first session with ttt

This page takes you through `ttt` in about twenty minutes, one step at a time. Each step adds one idea. [The manual](manual.md) has every command and every flag.

**Where the output comes from.** The blocks below ran on the test device of the test suite on 2026-12-24, not on a real unit. The answers are text that the test device was told to give, so yours will differ. The lines of `ttt` itself are real. Addresses and home paths are replaced with `<unit-ip>`, `~` and `<config-dir>`, and lines that only show the test set-up are cut.

You need the vendor `tiiny` CLI, logged in to your unit, and this repository:

```bash
tiiny scan && tiiny connect && tiiny login
git clone https://github.com/teaguesterling/TTt.git ~/tiiny-tools
export PATH="$HOME/tiiny-tools/bin:$PATH"
```

## 1. Check the path to the unit

`doctor` checks each hop and names the one that failed. Run it first, and run it again when something breaks.

```text
$ ttt doctor
hardware                      Pocket 1.0, serial SN123
name <unit-ip>                resolves -> <unit-ip>
reachable :80                 yes (HTTP 200)
/data                         unlocked
management API                yes (http://<unit-ip>/api/v1)
NPU                           40% used, 60% free (models are budgeted as a % of it)
models loaded                 Qwen/Qwen3-8B, Qwen/Qwen3-Embedding-0.6B, Supertone/supertonic-3, Qwen/Qwen3-Reranker-0.6B
woollama 127.0.0.1:47600      down (optional — only needed if you route through it)

all checks passed.
```

If `/data` is locked, run `ttt unlock`. That is the usual cause when every request gives a 502.

## 2. Give the unit a name

A name lets you pick the unit with `-C`, and it stays when `tiiny` logs in to another unit.

```bash
ttt config add kitchen          # the unit that tiiny is logged in to now
ttt config default kitchen      # use it when there is no -C
ttt config                      # the names, with the default marked
```

`ttt -C kitchen doctor` checks that unit. With one unit you can skip this step.

## 3. Ask a question

```text
$ ttt ask "why is the sky blue?"
Rayleigh scattering: air scatters blue light more than red.
```

The answer goes to stdout. Progress lines and warnings go to stderr, so a pipe gets only the answer. `-v` shows what `ttt` did:

```text
$ ttt -v ask "why is the sky blue?"
Air scatters blue light most.
[stderr]
ttt: GET /v1/models 200 1 ms
ttt: model Qwen/Qwen3-8B (the loaded chat model)
ttt: POST /v1/chat/completions 200 1 ms
```

`-q` hides the progress lines. `--smart` asks a reasoning model, and `-m ID` asks the model that you name.

## 4. Put it in a pipe

`prompt` is the form for pipes: text in, text out. A bare argument is the text, `-` is stdin, and `--file` names a file.

```bash
(echo "summarise in two bullets:"; cat notes.md) | ttt prompt
ttt prompt --file notes.md
git log --oneline -20 | ttt prompt -T tldr      # -T is the next step
```

## 5. Keep an instruction in a template

A template is a text file with `{{input}}` where your text goes. Put it in the ttt config directory, in `templates/`, and use it by name with `-T`.

The file `templates/tldr.md`:

```text
Summarise in two bullets:

{{input}}
```

```text
$ ttt prompt -T tldr --file notes.md
- The watchdog restarts the embedder.
- It checks every 60 seconds.
```

- A name, such as `-T tldr`, is a file in the config directory.
- A value with a `/` is a file: `-T ./card.md`.
- `-T` works on every command that takes a text. On `say`, `music` and `image` it is plain text work: `ttt image -T noir "a fox"` gives each picture the same scene.

## 6. Give the model a role with an agent

An agent is a markdown file whose text is the system prompt. Its first lines can name a model and a template. It goes in `agents/` in the ttt config directory.

The file `agents/terse.md`:

```text
---
model: fast
---
Answer in one short sentence. No lists.
```

```text
$ ttt ask -A terse "why is the sky blue?"
Air scatters blue light most.
$ ttt ask --agent-list
terse	
code	Answer a question about the code in a folder, with squackit's tools (the same as ttt ask --code).
librarian	Answer from the passages that a search of a tiibrarian corpus finds (the same as ttt ask --librarian).
```

`-A` works on the nine chat commands: `ask`, `prompt`, `dialog`, `options`, `judge`, `decide`, `code`, `review` and `chat`. An agent can also give the model tools with a line `mcp:`; see [Tools](manual.md#tools-m-and-an-mcp-file) in the manual before you use one.

## 7. Work through many inputs

Give `--text` or `--file` again, or give `--batch FILE` with one input on each line. The command then gives one result for each input.

```text
$ ttt ask --batch questions.txt
Paris.
---
Rome.
$ ttt ask --batch questions.txt --json
{"n": 1, "label": "Capital of France?", "text": "Capital of France?", "result": "Paris."}
{"n": 2, "label": "Capital of Italy?", "text": "Capital of Italy?", "result": "Rome."}
```

`--json` gives one record on a line, and the next command can read the records back:

```bash
ttt ask --batch questions.txt --json | ttt prompt -T tldr --batch - --batch-format jsonl
```

`--yaml` gives the same records in a form that is easier to read. [Many inputs](manual.md#many-inputs-text-file-batch) in the manual has the rules.

## 8. Let the model lay out choices

`options` asks the model for 2 to 5 choices. `--pick` shows them and prints the one you take, so the next command can use it.

```text
$ ttt options "what should we make for dinner"
1	Sheet-pan chicken	40 min, uses the chicken
2	Lentil soup	30 min, nothing to buy
3	Fried rice	20 min, uses yesterday's rice
```

```bash
ttt options "what should we make for dinner" --pick | ttt prompt -T recipe
```

That line needs a template `recipe`, made as in step 5: a file `templates/recipe.md` with a text such as `Give a short recipe for: {{input}}`. With no such file, `-T recipe` is an error (exit 2).

`ttt dialog` is `prompt` for a person: it asks in a window, or on the terminal, and shows the answer there.

## 9. Speech and pictures

```text
$ ttt say "dinner is ready" --out dinner.wav
[stderr]
wrote dinner.wav
$ ttt image "a bowl of soup" --out soup.png
soup.png
[stderr]
loading abenzerps/Qwen-Image-2.1-Uncensored-Quantized on the device…
generating 512x512 with abenzerps/Qwen-Image-2.1-Uncensored-Quantized (about 30s)…
```

`ttt say "…" --play` plays the speech. The other direction is `ttt asr FILE` for a recording and `ttt listen` for the microphone. `ttt ocr IMAGE` reads the text in a picture.

A large image model does not fit beside a large chat model, so the unit unloads models to load it, and `ttt` names them. `-R` loads them again after the command.

## 10. Keep the set of loaded models

A model that a command loads stays loaded. `state` saves the set that you like, and goes back to it.

```text
$ ttt state
Qwen/Qwen3-8B
Qwen/Qwen3-Embedding-0.6B
Supertone/supertonic-3
Qwen/Qwen3-Reranker-0.6B
abenzerps/Qwen-Image-2.1-Uncensored-Quantized
$ ttt state save
[stderr]
saved 5 models to ~/.local/state/ttt/<unit-ip>.models
$ ttt state load
[stderr]
nothing to do: the device already has that set loaded
```

`ttt models` shows what is loaded, `ttt fits NAME` says if a model would fit, and `ttt load NAME` and `ttt unload NAME` change one model.

## 11. Make it yours

```text
$ ttt config set volume 40
[stderr]
volume = 40  (<config-dir>/ttt/config)
$ ttt config list
volume        40                       file (line 1)
```

- `ttt config keys` lists every setting. With `-C NAME`, `ttt config set` changes the setting for that unit only.
- `source <(ttt completion bash)` turns on Tab completion for the shell. Put it in your `.bashrc` to keep it.
- `ttt COMMAND --help` has the flags of one command, and `ttt --help` has the list of commands.

## Where to go next

| You want to | Read |
|---|---|
| See every command with output from a real unit | [The manual](manual.md) |
| Review code, or ask about a codebase | [Files and code](manual.md#files-and-code) |
| Rank, decide and classify | [Choosing and ranking](manual.md#choosing-and-ranking) |
| Give the model tools | [Tools](manual.md#tools-m-and-an-mcp-file) |
| Fix something that is broken | [Troubleshooting](troubleshooting.md) |
