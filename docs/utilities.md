# Utilities reference

Everything in `bin/`. All of it talks to the Tiiny Pocket; none of it needs the
TiinyOS desktop app running.

## Conventions shared by every tool

**Addressing — names, not IPs.** `*.tiiny` is real DNS: the bridge host's
dnsmasq answers `address=/tiiny/<bridge>`, and its Caddy proxies to the device
over the USB /30 (`172.20.19.89`). So the defaults are names. They survive the
device's DHCP drift on WiFi (its address has moved before) and its
roam-unstable radio, and they work from any host on the LAN.

**The `:8800` trap.** The management API is *not* reachable as `<ip>:8800`
through the bridge — Caddy proxies port 80 only. Use the vhost
**`p8800.api.tiiny`** on :80 instead; the device's own nginx maps it to the
internal 8800, so it rides the bridge. This is why the tools no longer dial
`:8800` directly.

**Environment:**

| Variable | Effect |
|---|---|
| `TIINY_AUTH_KEY` | Bearer token, instead of asking the vendor CLI. |
| `TIINY_IP` | Force a direct connection to the device, bypassing the bridge. For off-LAN use, the bridge host being down, or debugging the bridge itself. |
| `TIINY_HOST` | Override the `:80` vhost (default `api.tiiny`). |
| `TIINY_MGMT` | Override the management base (default `http://p8800.api.tiiny/api/v1`). |

**Which device, and its key.** One setting picks the address and the key
together:

- `ttt -C <name|file>` (or `--config`): a vendor `tiiny` config file, or a name
  meaning `~/.local/tiiny/<name>.json`. Wins over `TTT_DEVICE`.
- `TTT_DEVICE=<name>` (or `--device <name>`): a `[[device]]` in
  `ttt/devices.toml` in your config directory, else `~/.local/tiiny/<name>.json`.
- `ttt config default <name>`: the same as `TTT_DEVICE`, kept in the ttt config
  file, for when neither is given. `ttt config` lists the units it knows, and
  `ttt config add <name>` names the one `tiiny` is logged in to now.
- None of these: the vendor default, `~/.local/tiiny/config.json`. `TIINY_IP` or
  `TIINY_HOST` override its address.

The key comes from `tiiny --config <file> auth key`, so `tiiny` must be on
`PATH`. `TIINY_AUTH_KEY` overrides it. `ttt` no longer reads
`~/.tiiny/config.json`.

**Device management is the vendor CLI's.** `ttt status`, `top`, `models`, `load`
and `unload` run `tiiny` on the selected device. `ttt <cmd> --help` describes
each command; that is current where the list below is not.

---

## `ttt` — the companion CLI

The main entry point. Offloads real work to the device instead of spending
cloud tokens.

```
ttt ask    "<question>" [--think]                ask the device (general; default)
ttt ask    --code [DIR] "<question>"             agentic code-intelligence
ttt ask    --librarian "<question>" [--raw]      answer from a tiibrarian corpus
ttt prompt ["<text>"] [-T NAME|FILE]             ask the device; text in, text out
ttt dialog ["<text>"] [--as plain|rich] [--via zenity|terminal|browser|tk]
ttt chat   ["<text>"] [-t THREAD]                a conversation that continues between calls
ttt options "<question>" [-n N] [--pick [--other]] [--json]
ttt code   "<prompt>"   [--think]                write code
ttt review <file> …     [--think]                first-pass code review
ttt judge  <rubric> <candidate> [--think]        grade candidate against rubric
ttt decide "<q>" --option A --option B [--criteria T] [--json]
ttt classify "<q>" "<text>" … [--option L | --level T] [--batch F] [--json]
ttt rerank "<query>" <candidate> … | --file F    order candidates by relevance
ttt duckeye "<request>" [--path DIR] [--dry-run] [--answer]
ttt image  "<prompt>" [--size N|WxH] [--steps N] [--transparent] [--sprite N] [--out F] [--via V] [--open] [-R]
ttt ocr    <image> [--engine tiiny|rapidocr] [--model ID] [--out F]  image → text
ttt embed  "<text>" … | --file F                 1024-dim local embeddings
ttt say    "<text>" [--voice F1] [--lang L] [--play [--volume N]] [--out F]   text → speech
ttt asr    <audio> [--model ID] [--out F]        speech → text (~6x real time)
ttt listen [--seconds N] [--out F]               microphone → text
ttt music  "<description>" [--seconds N] [--full] [--play [--volume N]] [--out F] [-R]
ttt config [add NAME | default NAME | remove NAME]   name devices, pick the default
ttt config [list | keys | get KEY | set KEY VALUE | unset KEY]   settings
ttt load   <role|ID>                             load a model (roles below)
ttt unload <role|ID> | --all                     free NPU again
ttt state  [save [--out F] | load [F]]           print, save or load the loaded set
ttt models [--all | --aliases]                   loaded, installed, or role names
ttt fits   <model>                               would it load beside the others?
ttt disk | usage | apps | changes                space, tokens, apps, the change log
ttt top                                          NPU budget + resident models
ttt status                                       device health
ttt doctor                                       every check, in diagnostic order
ttt logs   ["<text>"] [--errors] [-n N]          the device's own service log
ttt api    <PATH> [--post JSON]                  raw authenticated API call
ttt tiiny  <args>                                the vendor CLI on the selected device
ttt unlock                                       unlock /data after a reboot
ttt completion bash                              Tab completion
ttt tutorial [next|prev|explain|restart|N]       a guided first session, one step at a time
ttt do     "<intent>"   [--path DIR]             read-only file task via lackpy
```

`ttt do` will move to a plugin, so `ttt --help` no longer lists it.

**Flags that many commands share.** `-C NAME` picks the device, on every
command. `-m ID` (or `--model`) picks the model, and `--think` lets a chat model
reason (`--smart` is the older name). `--max-tokens N` limits an answer, `-x LEVEL`
(`--cutoff`) says what a cut answer does, and `--as plain|rich|html|json` says how
the text looks. `-T NAME|FILE` puts the text in a template. On the nine chat commands (`ask`, `prompt`,
`dialog`, `options`, `judge`, `decide`, `code`, `review`, `chat`), `-A NAME|FILE` gives
a system prompt from an agent file, and `-M NAME|FILE` gives the model the tools
of an MCP file. `-q` hides the progress lines and `-v` shows each request. The
[manual](manual.md#agents-a-system-prompt-in-a-file) has the rules for each.

**Model names.** `load`, `unload` and `--model` take a model id, or a role:
`fast`, `smart`, `coder`, `embed`, `rerank`, `ocr`, `image`, `tts`, `asr`,
`music` (also `35b`, `small`, `default`; `instruct`, `thinking`, `voice`, `speech`). The role `fast` picks in this order: a small model that is loaded (`Qwen/Qwen3-8B`, then `Qwen/Qwen3-4B-Instruct-2507`); else a loaded general instruct default (`Qwen/Qwen4-35B-A3B`, `Qwen/Qwen3.6-35B-A3B-Turbo`, `google/gemma-4-26B-A4B-it`); else the first small model that is installed, which `ttt` loads. `fast` runs with reasoning off, as with `--no-think`; `--think` on the command line wins over that, and the setting `chat.think` does not apply to `fast`. `-m default` names the loaded default chat model. If none is loaded, it fails with one line and loads nothing. Any other role
means the first model in its preference list that the device has installed;
`ttt models --aliases` shows which. A line in `ttt/models` in your config
directory (`alias = model id`) wins. See
[`../deploy/ttt.models.example`](https://github.com/teaguesterling/TTt/blob/main/deploy/ttt.models.example).
A model that is not installed fails at once, with the `ttt tiiny download`
command that gets it.

**`do` is read-only.** The program can read files under `--path` and cannot
write any. `ttt` runs lackpy with `policy = { read_only = true }`, whatever your
own lackpy profile says.

**`do` and its model.** A template or a rule handles a simple intent with no
model. For anything else, the model on your device writes the program: the unit
that `-C`, `--device` or your vendor default selects, its loaded chat model, and
its key. The key goes to that unit only: not from `OPENAI_API_KEY`, and not
through a proxy. The request, with your intent, goes to the unit over plain HTTP.
`do` loads and unloads nothing. A provider with `plugin = "woollama"` or
`plugin = "cascade"` in your `~/.lackpy/config.toml` wins over the device. lackpy
no longer loads other kinds (`ollama`, `anthropic`), so the device is used then.
One limit: lackpy cannot connect to an IPv6 address with a zone
(`fe80::…%eth0`); give such a unit an IPv4 address.

When the program ends by assigning one name (`result = …`) instead of returning a
value, `do` shows that name's value. It runs the program a second time to get it,
which is safe because the program cannot write.

`do` ignores a `.lackpy/` folder in the target directory, because that file can
start commands and choose where your API key is sent. Put your model provider,
profiles and templates in `~/.lackpy/`. `do` starts no MCP server and loads no
configured tool, from either place. A `.claude/settings.json` in the target
directory can deny a read, but cannot allow one.

**`image` and your chat model.** A large image model does not fit beside a large
chat model, so the device unloads models to load it. `ttt image` says so first,
and after the picture is written it names every model the device unloaded. The
image model stays loaded. With `-R` (`--restore`), `ttt` unloads the image model
and loads the others again; if that fails, the picture is still written, and the
error says where. If the device drops the image model before the picture is
done, `ttt` loads it again and tries once more. If the device answers that it
is still unloading the model, every start waits and tries again, up to
`TTT_UNLOAD_WAIT` seconds (default 120, at most 600), and prints one line when
the wait starts.

The vendor `tiiny` CLI renders the picture with the key in its vendor
config file, so `TIINY_AUTH_KEY` does not reach it.

**`say` and `listen`.** Speech synthesis needs a TTS model resident — the
service returns 503 until then — so `say` loads one on demand; it costs ~0% of
the NPU and evicts nothing. Voices are `F1`–`F5` and `M1`–`M5` (the OpenAI-style
`voice` names are rejected), and 18 languages are supported, `auto` by default.
`listen` records from the default microphone for `--seconds N` (default **8**)
and hands the file to `asr`.

**`music` previews first, then resumes.** `ttt music "<description>"` renders a
short piece from a text description; `--seconds N` sets its length (default
**10**) and `--full` continues that same generation to roughly three times as
long. Both write a WAV; `--play` plays it. Reckon on **8 seconds of render per
second of audio**, which is the estimate `ttt music` prints for itself — so the
default 10 s preview takes about 80 s, a 5 s one about 40 s, and `--full`
roughly three times whichever you asked for.

Three things about this API are worth knowing before you poke at it directly:

- **`/v1/music/generate/preview` is the route that works**, and
  `config.preview_seconds` is what makes it work. Without that field it answers
  `preview_seconds must be set for preview generation`.
- **`/v1/music/generate/mp3` and `/wav` are in the device's OpenAPI and 404 at
  the music service.** The bare-string error shape (`{"error":"Endpoint not
  found"}`) is the service answering, not the gateway.
- **Bare `/v1/music/generate` needs a session id from an earlier preview.**
  Without one it fails in about three seconds with `SESSION_NOT_FOUND` — for a
  session it just minted. `resume` needs the session id *and* the config.

Everything the model takes goes inside `config`; a top-level `generation_type`
is rejected as an extra input. `ttt music` uses the unit's main port, and `:8800`
only if that port answers 404. A long render can outlive the gateway's 60 s cap;
try a shorter `--seconds` if you get HTTP 504. If the device unloads other models
to fit the music model, `ttt` names them and the music model stays loaded; `-R`
loads them again afterwards.

**Which models stay loaded.** A model that a command loads stays loaded, in every
command. `-R` (`--restore`) on one command, or `TTT_RESTORE=1` for all of them,
unloads it afterwards and loads again what the device unloaded for it. A chat
command with no chat model loaded loads one: `fast` (the first small model installed), or `coder` for `code` and
`review`, or `smart` with `--think`. `ttt state save` writes the set of loaded
models to a file for the device, and `ttt state load` returns to it.

**`rerank` uses the device's `/v1/rerank` when a reranker is installed.**
Without one it asks the resident chat model to order the candidates: fine for a
handful of strings, not a scoring function. stderr says which one ran.

**One payload rule, everywhere.** A bare argument is the payload — text for the
text commands, a path for the file ones. `-` is stdin for both. `--text` and
`--file` say the same thing explicitly, and with no argument at all a piped
stdin is read anyway, so the dash is optional in a pipeline. An argument wins:
the pipe is then ignored.

```bash
ttt say "hello"            ttt ocr shot.png          # bare argument
ttt say -                  ttt ocr -                 # stdin
ttt say --text="hello"     ttt ocr --file=shot.png   # explicit
… | ttt say                … | ttt ocr               # piped, no dash needed
```

An empty or whitespace-only stdin counts as *nothing supplied* and prints usage
— `ttt say < /dev/null` will not synthesise silence. A terminal with no
argument prints usage rather than hanging on a read.

Three commands differ, because their payload is shaped differently: `judge`
takes **two** paths (rubric, then candidate), and `embed` and `rerank` treat
`--file` as a **list** — one text or candidate per line.

**More than one input.** `--text` and `--file` can be given again, and
`--batch FILE` gives one input for each line. `ask`, `prompt`, `code`, `review`
and `options` then give one result for each input, with a line `---` between
them, or one record for each with `--json` or `--yaml`. `image`, `say` and
`music` write one file for each. `dialog` joins the inputs to one text. See
[Many inputs](manual.md#many-inputs-text-file-batch) in the manual.

Results go to **stdout**, progress and warnings to **stderr**, so they compose
like any other Unix tool, and a dialog is just another stage:

```bash
ttt listen | ttt prompt -T ./card.md | duckeye -Q -                # speech → selector → code
(echo "summarise in two sentences:"; cat notes.md) | ttt prompt | ttt say --play
ttt prompt --dialog                                              # same command, in a window
```

`ttt dialog` is `ttt prompt --dialog`: an entry for the question and a window
for the answer, for hotkeys and launchers. It still prints the answer to stdout,
so it can sit in a pipeline too. With no `--via` it takes the first that works:
zenity, then tkinter, then the terminal. `--as rich` lays the answer out, and
`--via browser` shows it as one HTML page. `ttt options` asks the model for 2 to
5 choices, and `--pick` lets you take one.

[`examples/voice-code-query.sh`](https://github.com/teaguesterling/TTt/blob/main/examples/voice-code-query.sh) wires the
whole chain together — microphone → selector → `duckeye -Q` retrieval →
summary → speech — as five pipes and nothing else.

**`logs` finds its own route.** It tries `TIINY_LOGS_BASE`, then the management
API's port. If that answers 404, as some firmware does, it tries the `:8800` of
the device it resolved (`TIINY_IP`, or the address in the vendor CLI's config).
It uses the first that actually answers. It tries no fixed address, because the
request carries your key; for the USB link, set `TIINY_LOGS_BASE`. If none answer it says
so rather than returning an empty log, which is the failure this whole command
exists to avoid.

`--think` (older name: `--smart`) selects the Thinking/35B route. It only means something if a
reasoning model is actually loaded. The device can hold several models at once
(bounded by NPU RAM), but the chat route uses whichever chat model is resident —
so `ttt load smart` first. The CLI warns rather than silently no-op'ing.

**Host requirements.** The floor is Python 3.11 or newer and `curl`. `ttt`
refuses an older `python3`, and runs every Python with `PYTHONSAFEPATH=1`, so
that a file in the directory you are in is never imported. For the same reason it
drops empty and relative entries from `PYTHONPATH`. A plain
`ttt ask "<question>"` needs nothing beyond it — the extras below belong to
particular modes, mostly `--code` and `--path`. The interpreter search is
venv-beside-script → venv-one-level-up → system `python3`.

| command | also needs |
|---|---|
| `ask --code` | `squackit` (on `PATH`, in a venv beside the script, or named by `SQUACKIT`), and a Python 3.11+ with `fastmcp`: `TTT_CODE_PY`, else `squackit`'s own interpreter, else `python3`; and `bwrap` with user namespaces |
| `do` | `lackpy`, from a venv beside the script or on `PATH` |
| `ask --librarian` | a `python3` with `duckdb`, and a `tiibrarian` checkout (`TIIBRARIAN_HOME`) |
| `code`, `review`, `judge` | nothing more; with `TTT_VIA_WOOLLAMA=1`, a woollama router on `127.0.0.1:47600` (see [`woollama.md`](woollama.md)) |
| `asr` | `ffmpeg`, which converts the input to the raw PCM16 the device expects |
| `listen` | a recorder — `parecord`, `pw-record` or `arecord` — and `ffmpeg`, since it hands the recording to `asr` |
| `say --play`, `music --play` | a player: `paplay`, `pw-play`, `aplay` or `ffplay` |
| `image --transparent`, `image --sprite` | Pillow, for the chroma-key and the pixel-art downscale |
| `ocr --engine rapidocr` | `rapidocr_onnxruntime` (`pip install`, CPU-only, no sudo — it prints the exact install line if missing) |

`ocr` has two backends. It is a *feeding* step: `ttt ocr shot.png | ttt ask "…"`.

- **`--engine tiiny`** (default) — a vision model **on the device** (an
  `Image-Text-to-Text` model). More accurate on messy/handwritten text and can
  follow instructions, but it is a **chat model, so loading it evicts the resident
  chat model** (NPU memory, not a one-model limit — the device holds several
  models at once, but a second chat model of that size does not fit beside
  the first) and it needs a device token.
  Default model `Qwen/Qwen4-35B-A3B` (Image-Text-to-Text; on-device vision is not
  tested here — `Qwen/Qwen3.6-35B-A3B-turbo` is the tested one). Override per-call with `--model ID`. Not every vision-capable model
  serves images here — `google/gemma-4-26B-A4B-it` does not — so stay on the
  default unless you have tested the one you want.
- **`--engine rapidocr`** — host CPU (RapidOCR/ONNX): ~1s, free, no device, no
  token, no eviction. Best for clean docs/screenshots; slightly weaker on odd
  glyphs (dropped an em-dash the device model kept).

Defaults come from the settings: `ttt config set ocr.engine rapidocr` writes the
ttt config file (see `deploy/ttt.config.example`), and `ttt config keys` lists
every setting, here `TTT_OCR_ENGINE` / `TTT_OCR_MODEL`. Precedence: `--flag` >
env var > the setting for the device > the general setting > default.

**Failure reporting:** `ttt models` distinguishes a rejected token (`HTTP
401`), an unreachable endpoint, and a genuinely idle device. It used to render
all three as an empty list — worth preserving, since that ambiguity is the
single most time-wasting failure mode on this platform.

## `tiiny-ask.py` — one-shot agentic question

Drives the device model through squackit's MCP tools against a directory.
Invoked by `ttt ask --code`; usable directly. Honours `TIINY_ROUTE` to name a
device model id (`default` = whatever is loaded).

`ask` is general by default: a bare `ttt ask "<question>"` is a plain question
to the device, and code intelligence is the `--code` mode rather than the
default. `--code` takes an optional directory — bare `--code` means the current
one, and a following argument is consumed only when it is an existing
directory, so `ttt ask --code "where do we parse flags"` still reads as a
question. An explicit `--path DIR` also selects code mode, since in `ask` it
never meant anything else.

squackit is started without its `conversations` module (and `fts`). That module
reads every Claude Code log under `~/.claude/projects` into memory before the
server answers: measured, 300 s and 7 GB on one workstation, against 5 s and
0.3 GB without it.

The model's tool calls are limited to the directory. It gets only the tools it
is offered, and a path argument that is absolute, starts with `~`, has `..`, or
resolves outside the directory (through a symlink too) is refused before
squackit sees it.

squackit runs under `bwrap`: no network, its own process and IPC namespaces, an
empty home, and read-only binds of only `/usr`, its interpreter and packages,
and `~/.duckdb/extensions`. It works on a copy of the directory, so the
directory itself is only read, the parse cache, `.pluckit.duckdb`, is thrown
away, and no copy is left behind even if the run is killed. The copy is a tar in
a file with no name: in RAM when `/dev/shm` is writable (tmpfs pages can swap),
else under `$TMPDIR`. A full `/dev/shm` falls back to `$TMPDIR`; if that is full
too, `ask --code` stops with one line. The jail unpacks the tar into a tmpfs
(`/work`), capped at the unpacked copy plus 1024 MB for squackit's parse cache.
A kill of `ttt` ends the run: `ttt` replaces itself with python.

- In a git repo the copy holds what `git ls-files` lists: an untracked file is
  not seen. Elsewhere it holds every regular file.
- Left out: top-level dot files and folders, and at any depth `.git`, `.env*`,
  `.pluckit.duckdb*` and `.fledgling*`. A symlink is copied only if it leads to a
  file that is inside the directory and not left out.
- Over 200 MB of tar (file data and the 512-byte headers), `ask --code` stops with exit 3. It also exits 3 when `bwrap` is
  missing or cannot make user namespaces. There is no unjailed mode.

## `tiiny-librarian.py` — answer from a corpus (loose)

Invoked by `ttt ask --librarian`; usable directly. Retrieves passages from a
[tiibrarian](https://github.com/teaguesterling/tiibrarian) corpus and has the
device answer from them, with locators like `somebook.pdf#p.27`.

**This is a relaxed cordexa, and the relaxation is the whole caveat.** The full
pipeline retrieves, synthesizes, then *grounds*: a claim survives only if it
quotes a span verbatim from the page it cites, and the answer abstains when
none survive. That check is deliberately not here. So the model can say things
the passages do not support, and a citation tells you which page was
**retrieved** — not that the sentence beside `[3]` is on page 3. Treat the
answer as a lead and the locators as where to look.

What is real is the retrieval: vector search over page embeddings, done by
tiibrarian. The query must be embedded by the same NPU encoder that built the
index — the helper raises rather than falling back to the device's CPU
embedder, whose vectors are close enough to look fine and retrieve worse.

| | |
|---|---|
| `TIIBRARIAN_VORTEX_SHARDS`, `TIIBRARIAN_SL_DB` | the corpus (tiibrarian's settings; or give its paths file with `--corpus`) |
| `TIIBRARIAN_HOME` | the checkout (default `~/Projects/tiibrarian`) |
| `TIIBRARIAN_PY` | interpreter to use — see below |

Needs the NPU embedder resident, and a chat model too unless `--raw`. `--raw`
prints the retrieved passages and stops, so it pipes; the loose-mode caveat
goes to stderr on both paths, never into stdout.

It also needs an interpreter with `duckdb`, which `$PY` frequently is not —
`$PY` only has to parse JSON, and on a host with no venv beside the script it
is the system `python3`. `ttt` probes `TIIBRARIAN_PY`, then `$PY`, then
`~/.local/share/venv/bin/python`, then `python3`, and takes the first that can
import duckdb rather than failing inside the helper with a traceback that
blames tiibrarian.

## `tiiny-duckeye.py` — the device writes a duckeye command

Invoked by `ttt duckeye`; usable directly. Turns a plain-English request into
one `duckeye` invocation and runs it. Honours `TIINY_ROUTE` and `DUCKEYE`.

The model returns **JSON**, not a command line — `{"file", "args", "why"}` —
and `args` is handed to `subprocess` as argv with `shell=False`. Nothing is
interpolated into a shell string, so quoting stops being a security question:
a selector containing `;` or `$(…)` is just an argument duckeye will reject.
Unquoting model output correctly is the bug this avoids owning.

Three guards sit on top of argv, because argv alone is not enough:

- **A flag allow-list.** Only the read-only query surface is accepted. `-o`
  writes files, `--init`/`--update` mutate the duckeye install, `-p` spawns a
  pager that would hang a pipeline. An *unknown* flag is refused rather than
  passed through, so a duckeye upgrade cannot silently widen what the model
  can reach.
- **`-w`/`--where` is withheld.** It is a raw SQL expression evaluated by
  DuckDB — a far wider surface than a selector. `--allow-where` opts in.
- **Path containment.** The chosen file must resolve inside `--path`. The
  model picks from a listing we generate, but it can return anything, so the
  answer is checked rather than trusted.

`--dry-run` prints the command without running it, with **every token single
quoted** — not just the ones a shell would mangle. A line where some arguments
are quoted and others are bare leaves the reader deciding which is which;
quoting all of them means the line pastes anywhere, and a value carrying a
newline or a trailing space is visible rather than silently reshaping the
output. The error messages quote the offending value for the same reason:
`file` and `args` come from the model, and an unquoted string with a newline
in it could forge a second line of diagnostics.

`--plan FILE|-` skips the device entirely and feeds the JSON in directly,
which is how the guards are tested: no NPU, no network, deterministic.

```bash
python3 tests/test_duckeye_guards.py     # exits non-zero if a guard stops holding
```

`tests/test_duckeye_guards.py` exercises every refusal, both path escapes, the
bash round-trip of each quoted form, and the fact that `-o` never creates its
file. It needs `duckeye` on PATH and skips loudly without it; it never needs the
device.

There are four tests in `tests/`, no framework and nothing to install — each is
a `python3 tests/<file>` that exits non-zero on failure, and none of them need
the device or a network:

| test | what it pins |
|---|---|
| `test_duckeye_guards.py` | the `ttt duckeye` guards above — the model writes the command, so the command is checked before it runs |
| `test_unreachable_device.py` | `ttt status` against a device that cannot be reached, which is the first thing a new user hits |
| `test_vendor_config_fallback.py` | that `ttt` takes the address from the vendor config and the key from `tiiny auth key` |
| `test_helper_env_passthrough.py` | that `ttt` hands the key and address it resolved to the helpers it launches |

A no-match (`-Q`/`-S`/`-s` exit 1) is a result, not a failure — under
`--answer` the model is told the extract was empty so it can say the selector
was wrong, rather than the command going silent.

## `tiiny-decide.py` — pick one option, as a checked record

Give a question and 2–10 unique options. The device picks one, scores every
option from 0 to 10, and gives a reason of at most 600 characters.

```bash
ttt decide "Which store for a one-user CLI?" \
    --option sqlite --option postgres \
    --criteria "no daemon to run" --json
```

| Flag | Effect |
|---|---|
| `--option O` | One choice. Repeat it. |
| `--criteria C` | Something to weigh. Optional, repeatable. |
| `--route NAME` | Ask this model, not the loaded chat model. |
| `--smart` | Allow 16384 tokens instead of 2048. It does not change the route. |
| `--json` | Print the whole record. The default is a short summary. |
| `--response FILE\|-` | Parse this reply instead of calling the device. |

It asks the device directly. With `TTT_VIA_WOOLLAMA=1` it posts to a local
woollama router ([woollama.md](woollama.md)) instead, and then needs `--route`.

The record has `question`, `options`, `criteria`, `choice`, `scores`, `reason`,
`route` and `model_raw` (the reply as received, for audit).

The reply is checked. A code fence around the JSON is removed, and an option that
the model copied with its JSON quotes is read as that option. Nothing else is repaired.
Anything else that is wrong is an error: text around the JSON, a choice that is
not exactly one of the options, a missing or extra score, a score that is not an
integer from 0 to 10, or an empty or over-long reason.

| Exit | Meaning |
|---|---|
| 0 | Valid record on stdout. |
| 1 | Device error, including a reply cut off at the token limit. |
| 2 | Bad arguments or a bad reply. Nothing on stdout. |

```bash
python3 tests/test_decide.py     # no device needed
```

## `tiiny-import-model.sh` — HuggingFace import

Imports a model onto the device via the management API, encoding several
behaviours learned painfully:

- **inspect first.** A GGUF-only repo (no `config.json`) fails
  `TOOLKIT_NOT_FOUND`; you need a safetensors/transformers repo the toolkit
  matcher recognises.
- **`display_name` must equal `model_name`**, or the import POST returns
  `INVALID_REQUEST`.

⚠️ **`inspect` reporting `supported` is not a guarantee.** It will accept a
model the only shipped toolkit cannot convert, and you find out *after*
downloading tens of GB — see [`model-import-api.md`](model-import-api.md).
Check the repo's `config.json` `num_hidden_layers` / `hidden_size` against the
toolkit's golden values first.

It uses the same device and key as `ttt`. `--host <addr>` forces a direct
connection instead; it cannot be combined with a selected device.

## `tiiny-unlock.sh` — unlock `/data` after a reboot

The device boots with `/data` (LUKS2, detached header) **locked**. Until it is
unlocked, `docker.service` won't start and the model API returns **502** with no
user-facing cue that unlocking is what's needed. This drives the same unlock the
desktop app uses: `POST /api/v1/account/unlock_with_auth_key` — auth key only,
no decryption password.

**`ttt unlock` is the portable path** and does the same thing: `/api/v1/connect`
reports `data_state` without a token, and the unlock itself needs only the auth
key, so neither requires the serial or pcsvr's `auth_data`. This script stays
for scripting the unlock without the CLI; it picks the device and key the same
way `ttt` does.

Both wait for the **model API to answer**, not just for the flag to flip:
`data_state` reports `unlocked` before the backend finishes starting, and a
caller that stops at the flag gets a 502 a second later.

## `device-watch.sh` — reachability watcher

Logs **state transitions**, not every probe, so the log stays readable over
hours. Separates three things that are constantly conflated:

- **DEVICE** — is it answering on the address we think it has?
- **DRIFT** — has its IP changed under a running app? (The desktop app bakes
  `--host-resolver-rules` at launch, so a DHCP change strands the renderer until
  a full restart. This is the check that catches it.)
- **APP** — is the TiinyOS process still alive at all?

Observe-only; it never restarts anything.

**This is the tool that most wants to live on the bridge host.** It is a
monitor, and on a laptop it stops watching every time the lid closes.

## `pick-device-ip.sh` — choose a live device address

Probes and writes the pcsvr hosts file. Preference order: **USB** (fixed /30,
doesn't roam) then **WiFi** (from `TIINY_IP` if set, else UDP discovery).

**Largely superseded by real DNS.** It remains useful for the direct-connection
path (`TIINY_IP`) and for the desktop app's launcher on the workstation.
Hardcoded IPs here are appropriate — it is a *prober*, so the addresses are its
input.

## `resolve-device-ip.py` / `discover.py` — UDP discovery

`resolve-device-ip.py` discovers the device and writes the hosts file + pcsvr
DNS. `discover.py` is a standalone prober. Same note as above: these are
discovery tools, so literal addresses are the point.

`resolve-device-ip.py` is importable: `write_target(ip)` and `discover_all()`
are module-level, and its CLI is guarded under `__main__`, so importing it does
not trigger discovery. `tiiny-device` (below) reuses both.

## `tiiny-device` — switch which device the desktop app targets

The app maps every `*.api.tiiny` vhost to **one** IP through its hosts file, so
it talks to one device at a time. `tiiny-device` flips that target by name:

```
tiiny-device                       list devices + the current target
tiiny-device <name>                switch to that device and restart the app
tiiny-device <name> --no-restart   repoint only (applies on next launch)
```

It reads a registry at `~/.config/tiiny/devices.toml` (template:
[`examples/devices.toml`](https://github.com/teaguesterling/TTt/blob/main/examples/devices.toml)), finds the named unit's
live address by UDP discovery, and **verifies the serial** against
`:39218/device.json` before writing — so a DHCP reassignment can't point you at
the wrong box. It shares the vhost list and `write_target()` with
`resolve-device-ip.py` (one source of truth).

The switch survives the restart only while pcsvr is already up: on a *cold*
pcsvr start, `run-pcsvr.sh` re-runs the first-responder `resolve-device-ip.py`,
which can repoint to whichever unit answers first (see the
`resolver-first-responder-mistargets-app` note). The restart step is the one
part that touches the desktop app — on a headless bridge host that has never run
it, `--no-restart` repoints the files and the restart no-ops.

---

## What deliberately did **not** move here

- **Desktop app machinery** — `tiiny-native.sh`, the Electron build, the Wine
  prefix, `agent-catalog-proxy.py`. Workstation-only; the bridge host is
  headless.
- **Eval / bench harnesses** — `bench-*.py`, `eval-*.py`, `squackit-agent.py`,
  `escalation-probe.sh`. Work product tied to specific experiments, not
  utilities.
- **Reports and the feedback sheet** — findings, not tools.
- **Corpora, installers, builds** — 210 GB, already gitignored.

The line: *if it would be useful on a host that has never seen the desktop app,
it belongs here.*
