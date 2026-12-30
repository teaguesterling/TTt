# One coherent `ttt` interface: design

Date: 2026-12-30. Status: design, approved fork by fork by the owner in one session. No code, no tests.
Base: main `777ac09`. Line numbers are from that commit.
Builds on the short-flags survey (`2026-12-29-short-flags-survey.md`, PR #70) and replaces its letter proposal.

Labels: **M** = measured (I read the line or ran the command). **I** = inferred. **Owner** = the owner decided it. **Call** = a default that I set and the owner can change.

## Intent

`ttt` has about 45 commands in one flat list, and a set of short flags that grew one at a time. The owner wants one interface with a clear hierarchy:

- the plain model call has no name;
- things that you manage (a device, a model, the config) are groups, with short verb letters;
- the task commands are verbs;
- one plan for short flags, capitals allowed;
- heavy, optional features move out to plugins.

## Goals, non-goals, anti-goals

- **Goal.** A new user can guess a command from the help. A daily user types less.
- **Goal.** Every name and long flag that works today keeps working (limit 1), with two exceptions that the owner made (see "Changes in behaviour").
- **Non-goal.** New features. `dev lock`, `mod download` and `mod update` get names and letters here, but building them is separate work.
- **Anti-goal.** A typed line that changes meaning without a word. Every new rule either keeps the old meaning or exits 2 with a hint.
- **Anti-goal.** A typo that reaches the model. `ttt stauts` must exit 2, as it does now (`tests/test_usage_errors.py`, M).

## Limits

1. Nothing is removed or renamed. A new name is an alias, kept for good.
2. One letter, one concept, for flags across the whole CLI. Verb letters behind a group word are a separate space (Owner).
3. No short form for a dangerous flag (`--trust`, `--all` on unload, `--post`). **Exception, Owner:** `-f` is `--force`.
4. Exit codes: 0 ok, 1 failed, 2 bad usage, 3 missing, 4 answer cut, 5 `update --check` behind.
5. Spec first. Code only on the owner's word, with tests first.

## Approaches considered (the shape)

| Approach | Result |
|---|---|
| **A. Group the nouns, keep the verbs flat** | **Chosen (Owner).** You manage a device, a model, the config: those are groups. Task verbs stay one word, because they are typed most (`chat` on 126 doc lines, `ask` on 102; M). |
| B. Group everything (`ttt text options`, `ttt media image`) | Rejected. Every call gets longer, and the docs carry two names for each verb. |
| C. Optional groups (`ttt options` and `ttt text options` both canonical) | Rejected. Two canonical names for one thing. |

## 1. The top level

```
ttt [GLOBAL FLAGS] "a question"          the nameless default (was ask / prompt)
ttt [GLOBAL FLAGS] VERB ...              a task
ttt [GLOBAL FLAGS] GROUP [VERB] ...      dev, mod, api, config
ttt [GLOBAL FLAGS] update|install|completion|tutorial   ttt itself
ttt [GLOBAL FLAGS] NAME ...              a plugin (ttt-NAME), when NAME is none of the above
```

### 1.1 Task verbs (stay at the top level; Owner)

| Canonical | Aliases kept | What |
|---|---|---|
| (none) | `ask`, `prompt` | ask the chat model; see section 2 |
| `chat` | | a chat that continues |
| `code` | | write code |
| `review` | | review a file |
| `judge` | | grade an answer |
| `decide` | | pick one option |
| `options` | | lay out the choices; the picker (section 4) |
| `classify` | | yes/no, choice or score |
| `rerank` | | order by relevance |
| `embed` | | text to vector |
| `draw` | `image` | make a picture (Owner) |
| `scan` | `ocr` | picture to text (Owner) |
| `say` | | text to speech |
| `transcribe` | `asr` | speech to text (Owner) |
| `listen` | | microphone to text |
| `compose` | `music` | text to music (Owner) |
| `do` | | not in the help today (M, `bin/ttt:1377`); stays as it is |

`dialog` stays as an alias of `ttt --dialog` (section 2).

### 1.2 Groups (Owner)

Group words: `dev` (also `device`), `mod` (also `model`), `api`, `config`. There are no single-capital group words (Owner): `-D`, `-M` and `-A` are flags with other meanings, and `ttt D` would read like `ttt -D`.

A verb letter has a meaning only right after its group word (Owner). Lowercase goes to the verb that the docs use more; the capital goes to the rarer one.

**`dev`** — alone: `status`.

| Letter | Verb | Flat alias kept |
|---|---|---|
| `s` | status | `status` |
| `t` | top | `top` |
| `u` | unlock | `unlock` |
| `U` | usage | `usage` |
| `d` | doctor | `doctor` |
| `D` | disk | `disk` |
| `a` | apps | `apps` |
| `l` | logs | `logs` |
| `L` | lock (new; not built) | — |
| `c` | cli (the vendor CLI) | `tiiny` |

**`mod`** — alone: `ls`.

| Letter | Verb | Flat alias kept |
|---|---|---|
| `ls` | ls | `models` |
| `l` | load | `load` |
| `u` | unload | `unload` |
| `f` | fits | `fits` |
| `c` | changes | `changes` |
| `s` | state | `state` |
| `d` | download (new; not built) | — |
| `U` | update (new; not built) | — |

`state` is under `mod`, not `dev` (Call, accepted): M, `ttt state --help` says it is "the set of loaded models". `mod update` updates a model; `ttt update` updates ttt. The help names both.

**`config`** — alone: list the devices (M, as today).

| Letter | Verb |
|---|---|
| `a` | add |
| `d` | default |
| `r` | remove |
| `l` | list |
| `k` | keys |
| `g` | get |
| `s` | set |
| `u` | unset |

**`api`** — `ttt api PATH`, as today. No verbs.

Rules for every group:

- An unknown verb or letter exits 2. The message lists the verbs and letters of that group.
- `ttt GROUP -h` prints the table.
- `dev status`, `dev top` and `mod ls` pass their words to the vendor CLI, as `status`, `top` and `models` do today (M, `bin/ttt:1102`).
- Global flags may stand before the group word or after the verb, as today.

### 1.3 ttt itself (Owner)

`update`, `install`, `completion`, `tutorial` stay at the top level. The help lists them under one heading.

## 2. The nameless default (Owner)

`ask` and `prompt` become one. M: both make the same call, `device_chat` (`bin/ttt:1376`, `:2392`), so the merge changes no answer. The merged command takes every mode of both:

- `--code [DIR]` (now through the `code` plugin, section 5),
- `--librarian` and its knobs (now through the `library` plugin),
- `--dialog` / `-D`, `--via` (was `prompt --dialog` and `ttt dialog`).

**When is a word a question?** (Owner: strict, `--` joins; the near-miss hint is for errors only.)

| Line | Result |
|---|---|
| `ttt "why is the sky blue"` (one word with a space or newline) | a question |
| `echo "why?" \| ttt` (text on stdin, no words) | a question |
| `ttt -- why is the sky blue` | one question: the words after `--`, joined with spaces |
| `ttt status` (a command, group or plugin name) | that command |
| `ttt stauts` (one bare word, no such name) | exit 2: `unknown command: stauts (did you mean status?)` |
| `ttt why is the sky blue` (several unquoted words, first not a name) | exit 2: `quote the question, or put -- before it` |

The near-miss hint names a command within one edit of the word. It never turns the words into a question.

The same rule covers the other commands that read one input. M: `ask prompt code options image say music` use the first word only, and drop the rest without a word (I: read, not run). New: extra words exit 2 with the same hint. `review`, `embed` and `rerank` keep "every word is an input". `chat`, `dialog` and `do` keep "the words are joined".

## 3. Flags

All flag letters are global: one letter, one concept (limit 2). M: 16 letters are taken on main, one more than in the survey, because `-a` is now `--attach` (`bin/ttt:105`).

| Short | Long | State |
|---|---|---|
| `-a` | `--attach` | kept (M) |
| `-A` | `--agent` | kept |
| `-C` | `--config` (also `--device`) | kept |
| `-h` | `--help` | kept |
| `-m` | `--model` | kept |
| `-M` | `--mcp` | kept |
| `-n` | `--lines` (a count of results) | kept |
| `-q` | `--quiet` | kept |
| `-R` | `--restore` | kept |
| `-s` | `--seconds` | kept (D2: add it to the help) |
| `-t` | `--thread` | kept |
| `-T` | `--template` | kept |
| `-U` / `-Y` | `--untrusted` / `--trusted` | kept |
| `-v` | `--verbose` | kept |
| `-x` | `--cutoff` | kept |
| `-i` | `--input` (new long name; `--text` stays its alias) | **new** |
| `-I` | `--file` | **new** (Owner) |
| `-b` | `--batch` | **new** |
| `-J` | `--json` | **new** |
| `-S` | `--max-steps` | **new** |
| `-D` | `--dialog` (also `--pick`) | **new** |
| `-k` | `--think` (also `--smart`) | **new** (Call: the most used flag, 24 doc lines) |
| `-o` | `--out` | **new** (Owner; see 3.1) |
| `-f` | `--force` | **new** (Owner; exception to limit 3) |
| — | `--via`, `--as`, `--trust`, `--all`, `--post` | long only |

`-i` and `-I` are one concept, input, from two sources: a typed text and a file. On `rerank` and `embed`, `--file` means one input for each line (D3, M). `-I` takes the meaning of `--file` on each command, so D3 stays until a later change makes the two meanings one.

### 3.1 `--out` never overwrites (Owner)

- `-o FILE` / `--out FILE` refuses a file that exists.
- On a terminal, ttt asks `overwrite FILE? [y/N]` first. Yes writes; anything else exits 1.
- With no terminal, ttt exits 1 with `FILE exists; add --force (-f) to replace it` (Call: 1, not 2, since the line is valid).
- `-f` / `--force` writes without asking.

M: today `prompt --out` overwrites (`bin/ttt:2391-2392`), and `image`, `say` and `music` write an explicit name as given. This is a change in behaviour, listed below.

### 3.2 Parser rules for every flag

- **Bundling.** `-qv` is `-q -v` (fixes `ttt -qv` exit 2, M). A letter that takes a value ends the bundle: `-qm NAME`.
- **A missing value exits 2** with `FLAG needs a value` (D1: today `ttt say --voice` exits 1 with "unbound variable", M).
- **One table.** The global loop, the command loop and the helper parsers (`tiiny-decide.py`, `tiiny-routes.py`, `tiiny-config.py`, `tiinychanges.py`, `tiiny-thread.py`, `tiiny-tutorial.py`) take their short letters from one table. M: a letter added only to the command loop does not reach the helpers (survey, parser layer 3).

## 4. The picker (Owner)

- `ttt options Q` prints the list. No window.
- `ttt options Q --dialog` (`-D`) asks the model for the list and opens the chooser.
- `ttt options --dialog [LIST]`: LIST is `-` (stdin) or a file. The chooser shows that list, and no model is asked.
- **`-` is optional** (Owner). With a pipe and no question, `options --dialog` reads stdin as the list.
- A list is JSON (`[{"label": ..., "detail": ...}]`, as `options --json` prints, M) or one choice for each line, `label<TAB>detail`, detail optional (Call).
- To give the question on stdin with the chooser, use `-i -`: `echo "dinner?" | ttt options -i - -D`.
- `--pick` stays as a hidden alias of `--dialog`. `ttt dialog --choices` stays as it is.
- Exit codes as today (M): cancel 1, no terminal or display 3.

## 5. Plugins (Owner: executables)

- If `ttt NAME` is not a command, a group or an alias, ttt runs the executable `ttt-NAME`. It looks first in the ttt plugins folder, then on PATH.
- Before it runs the plugin, ttt parses the global flags and resolves the device. It passes the result in the environment: device address, key, model, `TTT_QUIET`, `TTT_VERBOSE`. The plugin gets the other words as typed.
- The plugin owns its flags, its help (`ttt NAME -h` runs `ttt-NAME -h`) and its completion (`ttt-NAME --complete WORDS...`). Its flags are not bound by limit 2, but they must not reuse the global letters of section 3.
- The lookup comes before the typo error. If no plugin is found, `ttt stauts` still exits 2.
- `ttt --help` lists the plugins that it finds, under their own heading.
- First plugins, moved out of the core: `library` (was `ask --librarian`; needs duckdb), `code` (the `ask --code` mode; needs fastmcp and squackit), `duckeye`. The old spellings (`ask --librarian`, `ask --code`, `ttt duckeye`) stay as aliases that call the plugin. If the plugin is missing, they exit 3 with the install hint, as they do now when the dependency is missing (M, `bin/ttt:1331`, `:1358`).
- Agents (`-A`, `share/agents/`) do not change. The builtin agents `code` and `librarian` call the plugins.
- `ttt code TEXT` (write code with the device's coder model) stays in the core.

## 6. Help

`ttt --help` order: the nameless default; task verbs under the headings that exist today ("Text and code", "Image, speech, music"); one line each for `dev`, `mod`, `api`, `config`; "ttt itself"; plugins found; options; exit codes. Aliases show in each command's own help as "older name". Completion offers group verbs and letters after a group word.

## Changes in behaviour (each an Owner decision)

| Line | Today (M) | After |
|---|---|---|
| `echo "dinner?" \| ttt options --pick` | stdin is the question | stdin is the choice list. Use `-i -` for a question. |
| `ttt prompt --out FILE`, FILE exists | overwritten | asks on a terminal, else exit 1; `-f` to replace |
| `ttt ask why is it blue` (unquoted) | sends `why` (I) | exit 2 with a hint |
| `ttt ask --dialog` | `--dialog` dropped without a word (I, survey) | a dialog (the merged default) |

## Migration order

Each step is one PR, with its tests written first, and each keeps every old spelling.

1. **Parser fixes.** One table of short letters for all three parser layers; bundling; a missing value exits 2.
2. **New short flags** (section 3) and `--input`.
3. **`--out` safety** and `-f`.
4. **Groups and verb letters** (section 1.2).
5. **Nameless default** and the merge of `ask` and `prompt`.
6. **New verb names** (`draw`, `scan`, `transcribe`, `compose`) and the picker (section 4).
7. **Plugins** (section 5): the lookup, then `library`, `code`, `duckeye`, one each.
8. **Docs.** First mentions use the new names; the rest stay.

## Tests

One table-driven test file for each step. Each test encodes why the behaviour matters.

- **Aliases are the same command.** For each alias pair (`ask`/default, `image`/`draw`, `models`/`mod ls`, `--pick`/`--dialog`/`-D`, `--text`/`--input`/`-i`, ...): the same exit code and the same request to a fake device.
- **Typo guard.** `ttt stauts` exits 2 and names `status`. `ttt why is it blue` exits 2. `ttt -- why is it blue` sends one question. Stdin with no words sends one question.
- **Group letters.** Each letter equals its verb; an unknown letter exits 2 and lists the group.
- **Letters reach every parser.** Each new short works on a command that the helpers parse (`decide`, `classify`, `config`).
- **Bundling and values.** `-qv` equals `-q -v`; `ttt say --voice` exits 2.
- **`--out` never overwrites.** An existing file is unchanged after a run with no terminal (exit 1); `-f` replaces it; a fake tty answer `n` leaves it.
- **Picker.** A piped JSON list and a piped line list give the same chooser input; `-i -` makes stdin the question.
- **Plugins.** A `ttt-NAME` on a test PATH runs with the device in its environment; a missing plugin keeps exit 2 for a bare word; `ask --librarian` with no plugin exits 3.

## Left to the builder

- The plugins folder path and the exact environment variable names.
- The near-miss distance function (one edit; `difflib` or a short loop).
- How the one letter table is shared between bash and the Python helpers.
- Help wording.

## Open (not decided)

- `mod update`, `mod download` and `dev lock` are names only. Each needs its own design.
- D3 (`--file` on `rerank`/`embed`) and D4 (`--as json` versus `--json`) stay as they are.
- `options` returning a `recommended` field, and `options -M`: later (owner, on PR #70).
