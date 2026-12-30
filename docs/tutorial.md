# A first session with ttt

This page takes you through `ttt` in about thirty minutes, one step at a time. Each step adds one idea. [The manual](manual.md) has every command and every flag.

You can do every step with your unit, or with no unit: the mock device.

**With your unit.** You need the vendor `tiiny` CLI, logged in to your unit, and this repository:

```bash
tiiny scan && tiiny connect && tiiny login
git clone <repo-url> ~/tiiny-tools
export PATH="$HOME/tiiny-tools/bin:$PATH"
cfg=<config-dir>/ttt       # $XDG_CONFIG_HOME/ttt, or .config/ttt in your home
```

**With no unit: the mock device.** You need only this repository. One command starts a shell that talks to a mock device on your own computer:

```bash
git clone <repo-url> ~/tiiny-tools
python3 ~/tiiny-tools/examples/mock-device.py
cfg="$XDG_CONFIG_HOME/ttt"       # in the shell that the mock device started
```

- The mock device is the test device of the test suite. Its answers are canned: a question of this page gets the answer of this page. Every other text gets one fixed sentence.
- The shell has a home, a config directory and a `tiiny` stand-in of its own, all in a temp folder. Your real home and your real ttt config are not read or written.
- `exit` stops the mock device and removes the temp folder.

`<repo-url>` is the clone address of the TTt repository. `ttt tutorial` shows the steps of this page in the terminal, one at a time, and keeps your place. `ttt tutorial --mock` does the same inside the shell of the mock device.

**How to read the blocks.** A block with commands has only commands, so you can copy it whole. The block after it has what the commands printed: `[stderr]` starts the lines that went to stderr, and `[exit 2]` is the exit code.

**Where the output comes from.** The commands below ran on the mock device on 2026-12-28, not on a real unit. The answers are the canned text, so yours will differ on a real unit. The lines of `ttt` itself are real. The address of the mock device is replaced with `<unit-ip>`. Paths in the temp folder are replaced with `~`, `<config-dir>`, `<state-dir>` and `<runtime-dir>`. Lines that only show the test set-up are cut.

**A terminal can show more.** The output below is what a pipe or a file gets. On a terminal, some commands lay the same result out for a person: `--model-list` marks the loaded models, `ttt options` prints a table, and `ttt image` can draw the picture or say that it cannot.

## 1. Check the path to the unit

`doctor` checks each hop and names the one that failed. Run it first, and run it again when something breaks.

```bash
ttt doctor
```

```text
user                          tester
device                        <unit-ip> (picked by TIINY_HOST)
hardware                      Pocket 1.0, serial SN123
key                           from TIINY_AUTH_KEY
name <unit-ip>                resolves -> <unit-ip>
reachable :80                 yes (HTTP 200)
/data                         unlocked
management API                yes (http://<unit-ip>/api/v1)
NPU                           40% used, 60% free (models are budgeted as a % of it)
models loaded                 Qwen/Qwen3-8B, Qwen/Qwen3-Embedding-0.6B, Supertone/supertonic-3, Qwen/Qwen3-Reranker-0.6B
woollama 127.0.0.1:47600      down (optional — only needed if you route through it)

all checks passed.
```

The first four lines say who you are, which unit `ttt` uses, and where the key came from. The key is never shown. With your unit, these lines name your account and your unit. The `hardware`, `NPU` and `models loaded` lines are your unit's own: its models and its NPU figures will differ from these.

If `/data` is locked, run `ttt unlock`. That is the usual cause when every request gives a 502.

## 2. Give the unit a name

A name lets you pick the unit with `-C`, and it stays when `tiiny` logs in to another unit.

```bash
ttt config add kitchen
```

```text
kitchen is <unit-ip>. Check it:
    ttt -C kitchen doctor
```

```bash
ttt config default kitchen
```

```text
kitchen is the default.
```

```bash
ttt config
```

```text
* kitchen
    <unit-ip>

* is the default. -C NAME picks another.
```

`ttt config add` names the unit that `tiiny` is logged in to now. `ttt config default` sets the unit to use when there is no `-C`. With one unit you can skip this step.

## 3. Ask a question

```bash
ttt ask "why is the sky blue?"
```

```text
Rayleigh scattering: air scatters blue light more than red light.
```

The answer goes to stdout. Progress lines and warnings go to stderr, so a pipe gets only the answer. `-v` shows what `ttt` did:

```bash
ttt -v ask "why is the sky blue?"
```

```text
Rayleigh scattering: air scatters blue light more than red light.
[stderr]
ttt: device kitchen at <unit-ip>, key from TIINY_AUTH_KEY
ttt: GET /v1/models 200 3 ms
ttt: model Qwen/Qwen3-8B (the loaded chat model)
ttt: POST /v1/chat/completions 200 1 ms
```

`-q` hides the progress lines. The times and the model id are your unit's own, and a real unit takes longer to answer than the mock device. `ttt ask` has no memory: each call is a new question. Step 14 has the command that continues.

`prompt` does the same job in a pipe. Step 4 says how the two differ.

### Send a file with the question

`ttt ask` can send a text file with the question. Make a small file, then give it with `-a`:

```bash
printf 'Lentil soup\n- 1 onion\n- 1 carrot\n- 200 g lentils\nCook for 30 minutes.\n' > recipe.txt
ttt ask -a recipe.txt "how long does the recipe take?"
```

```text
Cook the lentils with an onion and a carrot for 30 minutes. Add salt.
```

ttt puts the file after your question, as a block with its name. You can also write the file in the question, as `@./recipe.txt`:

```bash
ttt ask "is @./recipe.txt good for a Monday?"
```

```text
Cook the lentils with an onion and a carrot for 30 minutes. Add salt.
```

A file that is not text, or is not there, is exit 2. The manual has [the rules and the pictures](manual.md#attachments-attach-and-path).

## 4. Put it in a pipe

`prompt` is the form for pipes: text in, text out. A bare argument is the text, `-` or a pipe is stdin, and `--file` names a file.

```bash
printf '%s\n' "The watchdog restarts the embedder." "It checks every 60 seconds." > notes.md
(echo "summarise in two bullets:"; cat notes.md) | ttt prompt
```

```text
- The watchdog restarts the embedder.
- It checks every 60 seconds.
```

**`ask` or `prompt`?** For a plain text, the two send the same request. The text is one user message, and neither keeps a history. Both print only the answer. This `ask` call does the same task as the pipe above:

```bash
ttt ask "Summarise in two bullets: $(cat notes.md)"
```

```text
- The watchdog restarts the embedder.
- It checks every 60 seconds.
```

The difference is in what each command adds:

- `ask` is for a question that you type. It can also read more than the text you give: `--code` lets the model read a folder, and `--librarian` lets it read a document corpus. Use `ask` for a question, or when you want one of these.
- `prompt` is for a step in a pipe. It can show the answer in a window (`--dialog`). Use `prompt` when the text comes from another command, or when a template and a pipe do the work.
- Both read stdin when you give no text. When you give a text, they ignore stdin.
- Both take `-T`, `-A`, `-m`, `-a`, `--file` and `--batch`. A template is the text before your input, and an agent is the system message.

## 5. Keep an instruction in a template

A template is a text file with `{{input}}` where your text goes. Put it in the ttt config directory, in `templates/`, and use it by name with `-T`.

```bash
mkdir -p "$cfg/templates"
cat > "$cfg/templates/tldr.md" <<'EOF'
Summarise in two bullets:

{{input}}
EOF
```

```bash
ttt prompt -T tldr --file notes.md
```

```text
- The watchdog restarts the embedder.
- It checks every 60 seconds.
```

```bash
cat notes.md | ttt prompt -T tldr
```

```text
- The watchdog restarts the embedder.
- It checks every 60 seconds.
```

- A name, such as `-T tldr`, is a file in the config directory.
- A value with a `/` is a file: `-T ./card.md`. A file in the current folder is never found by its bare name.
- `-T` works on every command that takes a text. On `say`, `music` and `image` it is plain text work: `ttt image -T noir "a fox"` gives each picture the same scene.

## 6. Give the model a role with an agent

An agent is a markdown file whose text is the system prompt. Its first lines can give a description, a model and a template. It goes in `agents/` in the ttt config directory.

```bash
mkdir -p "$cfg/agents"
cat > "$cfg/agents/terse.md" <<'EOF'
---
description: One short sentence.
model: fast
---
Answer in one short sentence. No lists.
EOF
```

```bash
ttt ask -A terse "why is the sky blue?"
```

```text
Air scatters blue light most.
```

```bash
ttt ask --agent-list
```

```text
terse	One short sentence.
code	Answer a question about the code in a folder, with squackit's tools (the same as ttt ask --code).
librarian	Answer from the passages that a search of a tiibrarian corpus finds (the same as ttt ask --librarian).
```

`-A` works on the nine chat commands: `ask`, `prompt`, `dialog`, `options`, `judge`, `decide`, `code`, `review` and `chat`. The agents `code` and `librarian` ship with ttt.

## 7. Work through many inputs

Give `--text` or `--file` again, or give `--batch FILE` with one input on each line. The command then gives one result for each input.

```bash
ttt ask --text "Capital of France?" --text "Capital of Italy?"
```

```text
Paris.
---
Rome.
```

```bash
printf '%s\n' "Capital of France?" "Capital of Italy?" > questions.txt
ttt ask --batch questions.txt --json
```

```text
{"n": 1, "label": "Capital of France?", "text": "Capital of France?", "result": "Paris."}
{"n": 2, "label": "Capital of Italy?", "text": "Capital of Italy?", "result": "Rome."}
```

`--json` gives one record on a line, and the next command can read the records back:

```bash
ttt ask --batch questions.txt --json | ttt prompt -T tldr --batch - --batch-format jsonl
```

On the mock device, that line prints the fixed sentence two times. `--yaml` gives the same records in a form that is easier to read. [Many inputs](manual.md#many-inputs-text-file-batch) in the manual has the rules.

## 8. Give the model tools

`-M FILE` gives the model tools on the chat commands. The tools come from an MCP file, and each server in it is a program that `ttt` starts. An agent can name such a file with a line `mcp:`.

`-M` needs the `fastmcp` package, which is an extra install: `pip install fastmcp`. The example server is `duckdb_mcp`, a DuckDB extension that gives the model SQL tools. You need the `duckdb` program, and a network the first time, because the extension is installed then. In the mock shell, the file `duckdb` names the server, so one command runs the step:

```bash
ttt -v ask -M duckdb "Run this: SELECT 6 * 7 AS answer"
```

```text
The tool said: [{"answer":42}]
[stderr]
ttt: device - at <unit-ip>, key from TIINY_AUTH_KEY
ttt: GET /v1/models 200 2 ms
ttt: GET /v1/models 200 1 ms
ttt: tools: database_info list_tables export describe query
ttt: model Qwen/Qwen3-8B (the loaded chat model)
ttt: POST /v1/chat/completions 200 1 ms
ttt: tool query 0.0 s
ttt: POST /v1/chat/completions 200 1 ms
```

On the mock device, the canned model calls `query` for a text with a SELECT, and the answer holds what the tool gave back. A real model writes the SQL itself. The mock shell makes `duckdb` for you. On your own unit, copy `examples/mcp-duckdb.json` to `$cfg/mcp/duckdb.json`: the example file is in a git checkout, not in the package. Then read [Tools](manual.md#tools-m-and-an-mcp-file) in the manual.

## 9. Let the model lay out choices

`options` asks the model for 2 to 5 choices. On the mock device, each question gets these three.

```bash
ttt options "what should we make for dinner"
```

```text
1	Sheet-pan chicken	40 min, uses the chicken
2	Lentil soup	30 min, nothing to buy
3	Fried rice	20 min, uses yesterday's rice
```

`--pick` shows the choices and prints the one you take, so the next command can use it. The next command here needs a template `recipe`:

```bash
echo "Give a short recipe for: {{input}}" > "$cfg/templates/recipe.md"
```

```bash
ttt options "what should we make for dinner" --pick | ttt prompt -T recipe
```

```text
what should we make for dinner
  1  Sheet-pan chicken  —  40 min, uses the chicken
  2  Lentil soup  —  30 min, nothing to buy
  3  Fried rice  —  20 min, uses yesterday's rice
Number (Enter to cancel): 2
Cook the lentils with an onion and a carrot for 30 minutes. Add salt.
```

With no file `recipe.md`, `-T recipe` is an error (exit 2).

A script that has its own list gets the same pick with `ttt dialog --choices`, and no model is asked:

```bash
ttt dialog --choices Tea --choices Coffee "Which one?"
```

```text
Which one?
  1  Tea
  2  Coffee
Number (Enter to cancel): 2
Coffee
```

Both picks are from a terminal with no display. On a desktop, the pick is a window. `ttt dialog "TEXT"` is `prompt` for a person: it asks in a window, or on the terminal, and shows the answer there.

## 10. Let the model decide

`decide` picks one option, scores all of them, and gives a reason.

```bash
ttt decide "Where should the nightly backup go?" --option "the same disk" --option "a second disk" --option "an off-site bucket"
```

```text
choice: an off-site bucket

  an off-site bucket   9/10
  the same disk        3/10
  a second disk        3/10

reason: The mock device always takes the last option.
[stderr]
deciding on Qwen/Qwen3-8B…
```

A real unit gives its own scores and its own reason. `--criteria TEXT` names what matters, and `--json` gives the whole record for a script. [Choosing and ranking](manual.md#choosing-and-ranking) in the manual also has `judge`, `rerank` and `classify`.

## 11. Pick the model, and keep the set of loaded models

`-m` names the chat model: an id, or a role such as `fast` or `smart`. `--model-list` prints the installed chat models. If the named model is not loaded, `ttt` loads it and says so. The role `fast` is the exception: it uses a small or default chat model that is already loaded, and loads a small model only when none is loaded. `-m default` names the loaded default model, and loads nothing.

```bash
ttt ask --model-list
```

```text
Qwen/Qwen3-8B
Qwen/Qwen3-30B-A3B-Instruct
Qwen/Qwen3-30B-A3B-Thinking
Qwen/Qwen3-Coder-30B-A3B-Instruct
[stderr]
any installed model id is also accepted (see: ttt models --all)
```

A real unit lists its own models, so your list will differ.

```bash
ttt -m smart ask "why is the sky blue?"
```

```text
Rayleigh scattering: air scatters blue light more than red light.
[stderr]
loading Qwen/Qwen3-30B-A3B-Thinking (--model) on the device…
```

On a real unit, this line waits while the unit loads the model, and the unit can unload another model to make room.

`--think` lets the model reason before it answers: step 12 has it. `-m`, `-T` and `--think` can stand before the command or behind it.

A model that a command loads stays loaded. `state` prints the set of loaded models, and `state save` saves the set that you like.

```bash
ttt state
```

```text
Qwen/Qwen3-8B
Qwen/Qwen3-Embedding-0.6B
Supertone/supertonic-3
Qwen/Qwen3-Reranker-0.6B
Qwen/Qwen3-30B-A3B-Thinking
```

```bash
ttt state save
```

```text
[stderr]
saved 5 models to <state-dir>/ttt/kitchen.models
```

`ttt models` shows what is loaded, and `ttt fits NAME` says if a model would fit. `ttt load NAME` and `ttt unload NAME` change one model. On the mock device, `models`, `load` and `unload` reach only the `tiiny` stand-in, which does nothing.

### Set what a role means

A role is a list of models, best first. The first model on the list that your unit has installed wins. The role `fast` looks first at the models that are loaded: a small one, else a default one. `ttt models --aliases` shows the choice from the installed models, for each role on your unit. Here it shows the first three roles:

```bash
ttt models --aliases | head -3
```

```text
fast    Qwen/Qwen3-8B
smart   Qwen/Qwen3-30B-A3B-Thinking
coder   Qwen/Qwen3-Coder-30B-A3B-Instruct
```

To change a choice, put a line `name = model id` in the file `models` in the ttt config directory. `name` is a role, or a name of your own. A role that you name takes the model that you give. A new name works after `-m` and as the `model` setting. Here `coder` gets another model, and `deep` is a new name:

```bash
cat > "$cfg/models" <<'EOF'
deep  = Qwen/Qwen3-30B-A3B-Thinking
coder = Qwen/Qwen3-30B-A3B-Instruct
EOF
ttt models --aliases | head -3
```

```text
fast    Qwen/Qwen3-8B
smart   Qwen/Qwen3-30B-A3B-Thinking
coder   Qwen/Qwen3-30B-A3B-Instruct
```

`models --aliases` lists the roles only, so `deep` is not in it. Use the name with `-m`:

```bash
ttt -v -m deep ask "why is the sky blue?"
```

```text
Rayleigh scattering: air scatters blue light more than red light.
[stderr]
ttt: device kitchen at <unit-ip>, key from TIINY_AUTH_KEY
ttt: GET /v1/models 200 4 ms
ttt: model Qwen/Qwen3-30B-A3B-Thinking (--model)
ttt: POST /v1/chat/completions 200 1 ms
```

To use the name for every call, make it the `model` setting. `--model-list` names first the model that a call would use. `config unset` takes the setting away again:

```bash
ttt config set model deep
ttt ask --model-list 2>/dev/null | head -1
ttt config unset model
ttt ask --model-list 2>/dev/null | head -1
```

```text
Qwen/Qwen3-30B-A3B-Thinking
Qwen/Qwen3-8B
[stderr]
model = deep  (<config-dir>/ttt/config)
```

- `fast` runs with reasoning off. `--think` turns it on. The setting `chat.think` does not turn it on when you name `fast`.
- `ttt load fast` names the model that `fast` means now, so it loads no other model when a small or default model is loaded.
- `-m` on one call wins over the setting. An agent's `model:` line wins over the setting too.
- To undo the example, remove the two lines from `models`. `TTT_MODELS` names another file for it.
- On a real unit, the roles show your own models, and a model that is not loaded makes `ttt` load it, as above. Use model ids that `ttt ask --model-list` or `ttt models --all` shows.

## 12. Limit and shape an answer

`--max-tokens N` sets the limit of an answer, in tokens. `--as` sets how the text looks: `plain` (the default), `rich`, `html` or `json`. `--think`, `--max-tokens` and `--as` work on the nine chat commands.

```bash
ttt ask --max-tokens 200 "why is the sky blue?"
```

```text
Rayleigh scattering: air scatters blue light more than red light.
```

```bash
ttt ask --as json "why is the sky blue?"
```

```text
{"n": 1, "label": "why is the sky blue?", "text": "why is the sky blue?", "result": "Rayleigh scattering: air scatters blue light more than red light."}
```

```bash
ttt ask --think "why is the sky blue?"
```

```text
Rayleigh scattering: air scatters blue light more than red light.
[stderr]
note: --think wants reasoning, but the device has 'Qwen/Qwen3-8B' loaded (Instruct).
      run 'ttt load smart' first for real reasoning; proceeding on the loaded model.
```

- When the limit cuts an answer, `ttt` prints one warning line and exits with code 4. The answer is still printed. `-x LEVEL` (`--cutoff`) changes that: `ok` and `warn` exit with 0, `error` is the default, and `fail` prints no answer.
- The mock device never cuts an answer, so you cannot see the warning there. On a real unit, try `--max-tokens 5`. A real unit writes longer answers: it can cut the 200-token example above too, and then exits with 4.
- `--as rich` lays the answer out for a terminal, and `--as html` gives one page. Into a pipe, `rich` is plain text.
- `--think` lets the model reason first. It needs a reasoning model, and step 11 loaded one with `-m smart`. The mock device does not really load it, so it prints a note here. `--no-think` turns reasoning off for one call.
- `chat.max_tokens`, `chat.cutoff` and `chat.think` are settings for these options: step 15 shows how a setting works. [Text options](manual.md#text-options-think-max-tokens-cutoff-as) in the manual has the rules.

## 13. Speech and pictures

```bash
ttt say "dinner is ready" --out dinner.wav
```

```text
[stderr]
wrote dinner.wav
```

```bash
ttt image "a bowl of soup" --out soup.png
```

```text
soup.png
[stderr]
loading abenzerps/Qwen-Image-2.1-Uncensored-Quantized on the device…
generating 512x512 with abenzerps/Qwen-Image-2.1-Uncensored-Quantized (about 30s)…
```

On the mock device, the two files are a few bytes: they are not real audio and not a real picture. On a real unit, the image takes longer, and the time that `ttt` prints is for your unit.

The image model is now loaded too. `state load` goes back to the set that step 11 saved:

```bash
ttt state load
```

```text
[stderr]
unloaded abenzerps/Qwen-Image-2.1-Uncensored-Quantized
```

- A large image model does not fit beside a large chat model on a real unit. The unit then unloads models to load it, and `ttt` names them. `-R` loads them again after the command.
- `ttt say "…" --play` plays the speech, and `--volume N` sets how loud.
- The other direction is `ttt asr FILE` for a recording and `ttt listen` for the microphone. `ttt ocr IMAGE` reads the text in a picture.
- The mock device has no model for `asr`, `listen` and `ocr`, so these three give an error there.

## 14. Have a conversation that continues

`ttt chat` keeps a conversation between calls. Each call sends the earlier turns of its thread, then the new text, and stores the answer. A turn is one text of yours and the answer to it.

```bash
ttt chat "what is a list?"
```

```text
A list is an ordered group of items. You can add and remove items.
[stderr]
ttt chat: new thread mock-1
```

```bash
ttt chat "and a tuple?"
```

```text
A tuple is like a list, but it cannot change.
```

```bash
ttt chat
```

```text
thread: mock-1
file: <runtime-dir>/ttt/chat/threads/mock-1.jsonl
length: 2 turns
```

- A thread is one file, and you can read it with `cat`.
- Each terminal has a current thread. With your unit, the thread has the name of your tmux session or of your terminal, not `mock`.
- Threads are temporary: they go when their terminal is gone. `ttt chat save` keeps one.
- A call that fails, or a ctrl-c, stores nothing.

**Which thread: `-t`.** `-t +NAME` starts a new thread. `-t -` goes to the thread before this one. `ttt chat list` shows the threads of this terminal, the current one with `*`.

```bash
ttt chat -t +side "why is the sky blue?"
```

```text
Rayleigh scattering: air scatters blue light more than red light.
[stderr]
ttt chat: new thread side (before: mock-1)
```

```bash
ttt chat -t - "give an example"
```

```text
For example: [1, 2, 3] is a list, and (1, 2, 3) is a tuple.
```

```bash
ttt chat list
```

```text
* mock-1  3 turns
  side  1 turn
```

**Settings stay.** `-A`, `-m`, `--think`, `-M` and `-C` stay with the thread until a call gives another value. A call with a setting and no text stores the setting and sends nothing. `rewind` removes the last turn, and `unset` removes a setting.

```bash
ttt chat -A terse
ttt chat "why is the sky blue?"
```

```text
Air scatters blue light most.
```

```bash
ttt chat rewind
```

```text
[stderr]
ttt chat: removed 1 turn from the thread mock-1
```

```bash
ttt chat unset agent
ttt chat
```

```text
thread: mock-1
file: <runtime-dir>/ttt/chat/threads/mock-1.jsonl
length: 3 turns
```

**Keep a thread.** `save` copies a thread to a file that stays. With no file, the copy goes to ttt's state directory, and `ttt` prints the path.

```bash
ttt chat save
```

```text
<state-dir>/ttt/chats/mock-1.jsonl
```

If `ttt` says that the state directory is not a folder that only you can write, run `chmod 700` on that folder.

**Secret values stay out.** Before `ttt` sends or stores a text of a chat, it replaces each value of a secret variable with the name in brackets. A variable is secret when its name has a word such as `KEY`, `TOKEN`, `SECRET` or `PASSW` in it. [Chat](manual.md#chat-a-conversation-that-continues) in the manual has the full list. `ttt` prints the names, not the values.

```bash
export NOTES_TOKEN=not-a-real-token
ttt chat "why does this fail? token=$NOTES_TOKEN"
```

```text
This is a canned answer of the mock device.
[stderr]
ttt chat: secret values removed from the text: NOTES_TOKEN
```

```bash
ttt chat save 1 ./lists.jsonl
```

```text
~/work/lists.jsonl
```

```bash
grep -o 'token=[^"]*' lists.jsonl
```

```text
token=[NOTES_TOKEN]
```

`ttt chat save 1 FILE` copies thread 1 to a file of your choice. `ttt config set secrets.scrub "NAME…"` adds names to the scrub list. This is in `ttt chat` only.

**A transcript file and trust.** A transcript file is a thread in a file, such as `lists.jsonl`. `-t` with a path continues it:

```bash
ttt chat -t ./lists.jsonl "give an example"
```

```text
For example: [1, 2, 3] is a list, and (1, 2, 3) is a tuple.
```

A transcript file can come from another place. Its settings can start programs, or send your text to another unit. So `ttt` lets a setting of a file act only if you or `ttt` wrote it. This file is not from `ttt`, and its agent is a path:

```bash
echo "Answer in one short sentence." > helper.md
cat > shared.jsonl <<EOF
{"ttt_chat": 1, "name": "shared", "scope": "other", "created": "2026-12-27T10:00:00Z"}
{"set": {"agent": "$PWD/helper.md"}}
EOF
```

```bash
ttt chat -t ./shared.jsonl "why is the sky blue?"
```

```text
[stderr]
ttt chat: this transcript sets: agent=~/work/helper.md
  ttt did not write these settings for you, and they can start programs or send your text to another device.
  Give them yourself (-A, -M, -C, --device), accept them with -Y (--trusted), or go on without them with -U (--untrusted).
[exit 2]
```

```bash
ttt chat -t ./shared.jsonl -U "why is the sky blue?"
```

```text
Rayleigh scattering: air scatters blue light more than red light.
```

```bash
ttt chat -t ./shared.jsonl -Y "why is the sky blue?"
```

```text
Air scatters blue light most.
```

```bash
ttt chat -t ./shared.jsonl "give an example"
```

```text
For example: [1, 2, 3] is a list, and (1, 2, 3) is a tuple.
```

`-U` goes on without the settings of the file. `-Y` lets them act and signs them, so the last call needs no flag. [Chat](manual.md#chat-a-conversation-that-continues) in the manual has the other commands, the trust policy and the limits.

## 15. Make it yours

```bash
ttt config set volume 40
```

```text
[stderr]
volume = 40  (<config-dir>/ttt/config)
```

```bash
ttt config list
```

```text
device        kitchen                  file (line 1)
volume        40                       file (line 2)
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
| Continue a conversation | [Chat](manual.md#chat-a-conversation-that-continues) |
| Fix something that is broken | [Troubleshooting](troubleshooting.md) |
