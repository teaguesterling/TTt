# One `ttt model` tree, local settings under `config`, and model tags

Date: 2026-12-29. Status: draft for the owner. Design only: no code, no tests.

Facts are marked **M** (measured in `origin/main` at 8bb899e, or in a named
open PR) or **I** (inferred, not run).

## Intent

The owner asked on 2026-12-29:

- Model management on the device goes under one `model` word: load, unload,
  list and the rest.
- Local settings go under `config`.
- A person can tag models: `ttt model tags <model or pattern> +fast +image -audio`.
- The tags need a default logic, so a new model has tags before anyone edits
  anything (added the same day).

Rule kept: the role `fast` means a loaded small model first. Another session
builds that rule after PR 67. This design must not break it (see Resolution).

Terms, each used with one meaning:

- **role**: a name in `ROLES` (`bin/tiinylib.py:59`) such as `fast`. It maps to
  an ordered list of model ids. The first installed id wins.
- **alias**: a line `name = model id` in the user's `ttt/models` file.
- **tag**: a lower-case word that the person or `ttt` puts on a model.
- **rule**: one line of the new `ttt/tags` file: a pattern and `+tag`/`-tag` words.

## 1. What exists today (measured)

| Word | Dispatched at | Reads | Writes |
|---|---|---|---|
| `models` | `bin/ttt:1871` (after flag parsing) | device, via vendor `ls -l` / `ls -d` | nothing |
| `models --aliases` | `bin/ttt:1874` -> `tinylib.py aliases` | device (`installed()`), `ttt/models` | nothing |
| `load` | `bin/ttt:1879` | device, `ttt/models` | device (start); change log if `changes.dir` |
| `unload` | `bin/ttt:1903` | same | device (stop) |
| `fits` | `bin/ttt:1911` -> `tiiny-routes.py fits` | device | nothing |
| `state save/load` | `bin/ttt:829` (before flag parsing) -> `tiinylib.py _state` | device; the state file | the state file (`$XDG_STATE_HOME/ttt/NAME.models`); device on `load` |
| `disk` | `bin/ttt:1919` -> `tiiny-routes.py` | device | nothing |
| `changes` | `bin/ttt:828` -> `tiinychanges.py` | the log folder (`changes.dir`) | nothing |
| `usage` | `bin/ttt:1919` | device (tokens, 7 days) | nothing |
| `apps` | `bin/ttt:1919` | device | nothing |
| `status`, `top` | `bin/ttt:1037` -> vendor | device | nothing |
| `config ...` | `bin/ttt:827` -> `tiiny-config.py` | `ttt/config`, `devices.toml`, vendor files | `ttt/config`, vendor `NAME.json` |

`ttt model` is not a word today (M: `rg 'ttt model\b'` over `docs/superpowers/specs` finds nothing).
The command word is read once, at `bin/ttt:632` (`cmd="$1"; shift`).

### How a model name resolves today (M)

`resolve_model` in `bin/tiinylib.py:797`, reached from `bin/ttt:365`:

1. A line in `ttt/models` whose name equals the word (`user_alias`, `:194`). It wins over everything.
2. If the word is not a role (`is_role`, `:197`; `SAME_AS` maps `instruct`, `thinking`, `voice`, `speech` to a role), it is a model id, unchanged.
3. A role: `pick()` returns the user alias for the role, else the first id of
   `roles(role)` that is installed. `roles()` puts the `chat` id of the unit's
   `devices.toml` entry first, for `fast`, `coder` and `ocr` only (`CHAT_ROLES`, `:88`).
4. No installed id: `DeviceError` kind `not-installed`: "no ROLE model on LABEL: FIRST is not installed, nor any other; get it with: ttt tiiny download FIRST". Exit 1 (M: `sys.exit("ttt: ...")`).

Where a command gets its model, in order (M, `bin/ttt:1157-1165`, `:1523-2024`):

- Chat commands: `-m`/`--model`, else the agent's `model:`, else `--smart`/`--fast`, else the `model` setting (`TTT_DEFAULT_MODEL`), else the loaded chat model, else the command's role.
- Other commands: `-m`, else a per-command setting (`image.model`, `ocr.model`, `embed.model`, `tts.model`, `asr.model`, `rerank.model`, `music.model`), else the command's role.
- `ttt load X`, `unload`, `fits`: `resolve_model`, then `full_id` (the part after `/` works if one installed model has it).

The `fast` rule that is changing (I, from the brief; not in main): a loaded small
model first, else the loaded default chat model, else the first small installed
model; `-m default`; reasoning off unless `--think`. Today main does only step 3.

### Where local model data lives (M)

| File | Scope | Written by |
|---|---|---|
| `ttt/models` (`TTT_MODELS`) | user-wide | the person, by hand |
| `ttt/config` (`TTT_CONFIG`) | user-wide, with per-device keys `NAME.key` | `ttt config set` |
| `ttt/devices.toml` (field `chat`) | per device | the person, by hand |
| `$XDG_STATE_HOME/ttt/NAME.models` | per device | `ttt state save` |
| changes log folder (`changes.dir`) | user-wide | `ttt` on each change |

### What the device reports (M or I)

- `GET /v1/models` items have `id`, `supports_chat` and `type` (M: `chat_models()`, `:698`).
  Type strings seen in code or docs: "Text Generation", "Text Embedding",
  "Text-to-Speech", "ASR", "Text Reranking", "Music Generation".
  Older firmware has no `supports_chat`; `ttt` then falls back to the type
  and to `SERVICE_RE` (`:49`), a name pattern for non-chat models.
- `GET /v1/capabilities` reports `supports_vision`, `supports_images`, `supports_video`, `is_ocr`
  **for the currently loaded model only** (M: `docs/where-tiiny-fits.md:114`).
  So image reading and audio cannot be derived for an installed, unloaded model
  without loading it. This is the main limit on a derived tag.
- `/models/running` carries `npu_usage` per loaded model (M: `_no_room_notice`).
  I do not know if `/models/` lists `npu_usage` for installed models (not measured).
- The id often holds the size: `Qwen3-8B`, `Qwen3.6-35B-A3B`, `Qwen3-Embedding-0.6B` (M from `ROLES`). Parsing it is name matching (I).

### Usage counts (M, `rg -c "ttt WORD\b"`)

| Word | tutorial | manual | README |
|---|---|---|---|
| models | 2 | 1 | 1 |
| load | 2 | 7 | 1 |
| unload | 1 | 6 | 1 |
| fits | 1 | 1 | 1 |
| state | 3 | 4 | 1 |
| disk | 0 | 0 | 1 |
| changes | 0 | 2 | 1 |
| usage | 0 | 0 | 0 |

Completion and help come from `bin/tiiny-help.py` (`__complete`, `--completion`,
the `HELP` table, e.g. `fits` at `:237`, `changes` at `:245`, `state` at `:356`).

## 2. The `ttt model` tree

### Rules

- Old words stay working for ever as aliases (`ttt load X` = `ttt model load X`).
  No removal, no stderr line. Help and docs teach the new names first; the old
  names appear in one "older names" table in `ttt --help` and the manual.
- Only the word changes. Flags, exit codes and output stay as they are.
- `-m`, `--model`, `--smart` and the `model` setting are flags and a key, not
  commands. They do not move.

### Move table

| Old | New | Notes |
|---|---|---|
| `ttt models` | `ttt model list` | `--all` stays a flag of `list` |
| `ttt models --aliases` | `ttt model aliases` | same output |
| `ttt load NAME` | `ttt model load NAME` | |
| `ttt unload NAME` | `ttt model unload NAME` | |
| `ttt fits NAME` | `ttt model fits NAME` | |
| `ttt state [save\|load]` | `ttt model state [save\|load]` | |
| `ttt disk` | `ttt model disk` | |
| `ttt changes` | `ttt model changes` | |
| (new) | `ttt model tags` | section 4 |

Eight old forms move (seven words and one flag form). Nine words exist under `model`.

Stay top-level, with the reason:

| Word | Why |
|---|---|
| `status`, `top` | Device health and NPU use. They are not about one model. |
| `usage` | Tokens per device, not per model. (`ttt model usage` would be wrong: it counts a device.) |
| `apps` | Apps, not models. |
| `doctor`, `logs`, `unlock`, `api`, `tiiny` | Device or path, not models. |

### Mechanics (I; nothing here was built)

- At `bin/ttt:632`, if `cmd` is `model`: take the next word, map it to the old
  word in the table, set `cmd` and go on. Every later `case "$cmd"` then works
  unchanged. This is one `case` of about ten lines.
- Two messages print `ttt $cmd`; after the rewrite they would say `ttt changes`.
  The mapped word must print as `ttt model changes`. A test in phase 2 covers it.
- The flag guard at `bin/ttt:179-182` lists `config|changes|state` by name; it
  needs no change if the rewrite comes first.
- `ttt model` alone prints its subcommand list (fork d). An unknown word exits 2
  with the same list.
- `models` keeps its current behaviour: it lists the loaded models.

### Completion and help

- `ttt model <Tab>` completes the nine words. `ttt model tags <Tab>` completes
  installed ids, aliases, roles, tag names with a leading `@`, then `+tag`/`-tag`.
  The ids come from `installed()` (one device call); with no device it offers
  the names in `ttt/models` and `ttt/tags` only.
- `ttt --help` lists `model` in the Device group and moves the seven old words
  to a one-line "older names: models, load, unload, fits, state, disk, changes".
- `ttt WORD --help` for an old word prints the help of the new one and says "also: ttt model WORD".

## 3. What goes under `config`

`config` already has `get/set/unset/list/keys/dir`. Extend; rename nothing.

| Item | Where it lives | `config` key, subcommand or file |
|---|---|---|
| Default chat model | `ttt/config` | key `model` (exists). Its value may be a tag: `config set model @fast`. |
| Per-command models (`image.model`, `ocr.model`, ...) | `ttt/config` | keys (exist). Values may be tags. No change. |
| Per-device chat model | `devices.toml` `chat` | stays a file the person edits (the `config` docstring says so). |
| Aliases | `ttt/models` | **file stays the store.** Add `config alias` (`list`, `set NAME ID`, `unset NAME`) that edits it. Optional; last in phase 2. |
| Tags | `ttt/tags` (new) | edited through `ttt model tags`, the owner's word. `config dir` prints the folder. No `config` key. |
| Saved model sets | `$XDG_STATE_HOME/ttt/NAME.models` | not config: device state kept on this computer. Stays `model state`. |
| Change log folder | `ttt/config` | key `changes.dir` (exists). |
| Load wait | `ttt/config` | key `load.timeout` (exists). |

`ttt model aliases` shows the device view (what each role means here, from the
device). `config alias list` shows the file. Two commands, two questions.

One new environment name: `TTT_TAGS`, a path to the tags file, like `TTT_MODELS`.
Tests set it; no test writes under the owner's home.

## 4. Tags

### Syntax

```
ttt model tags                         every tag and its models
ttt model tags PATTERN                 the tags of the matching models
ttt model tags PATTERN +fast +image -audio     change tags
ttt model tags @fast                   the models that carry a tag
```

`PATTERN` is one of:

1. a model id, or the part after `/` (as `full_id` accepts today);
2. an alias from `ttt/models`;
3. a role name (resolved as `-m` resolves it: one model; needs the device);
4. a glob over ids, case-insensitive (`*whisper*`, `Qwen/*-Embedding-*`);
5. `@tag` (listing only: the models that carry the tag).

A pattern with `*`, `?` or `[` is a glob and is stored as written, so it also
covers models installed later. Any other pattern is stored as the id it resolves to.

### Grammar

- A tag is `[a-z][a-z0-9_-]{0,31}`. Input is case-folded. Anything else exits 2 with one line.
- `+tag` adds, `-tag` removes. Both in one call is fine. `+x -x` in one call exits 2.
- Tag names may not start with `@` or contain `/` (they must never look like an id or a path).

### Storage

User-wide, one text file `ttt/tags` in the config directory (fork b). One rule per line:

```
# pattern            changes
Qwen/Qwen3-8B        +fast
*whisper*            -asr +audio
Tongyi-MAI/*         +image
```

- A rule is a pattern and words. It never holds a path to code, a command or a
  URL. The file is read as text, never run. Reading stops at 64 KiB.
- Rules apply in file order; a later rule wins. `-tag` is the negative override:
  it is a stored word, so `-audio` on a model that is audio by type is one line.
- `ttt model tags P +x` merges into the line with the same pattern text if there
  is one (an opposite `-x` there is dropped), else appends a line. Writes are
  atomic (temp file, then rename), as `config set` does.
- A tag never changes what the device does. It changes which model a name
  resolves to, nothing else.
- Every model id from the device goes through `printable()` before it reaches
  the terminal (M: `:282`). The tag grammar bars control characters.

### Default tags and layers

A model's tags are computed in three layers, later layers win:

1. **Derived** from what the device reports and from the id (section 5).
2. **Roles**: each id in a role's list in `ROLES` carries that role as a tag.
   The eleven roles become built-in tags; `35b` and `small` stay as older tags.
3. **User rules**: `ttt/tags`, in file order.

### Use

Pick `-m @fast`, next to the existing `-m fast`:

- `-m fast` keeps today's order: alias, then role, then user tag, then a model id.
- `-m @fast` means the tag `fast` only. It skips an alias that is also named `fast`.
- A user tag with no role of that name works the same way: `-m cheap` and `-m @cheap`.
- The `model` setting and the `*.model` keys take the same values.

Why `@`: `+`/`-` are the edit syntax and clash with flag parsing; `--tag fast` is
one more flag in a CLI that already has 41 (see the vocabulary design). `@` is
unused in a model id. It is used for `@path` in PR 65, but there it starts a word
of the prompt, not the value of `-m`.

### Resolution when several models carry a tag

For tag `T`, the candidates are the installed models that carry `T` after the
three layers. One is chosen in this order:

1. A loaded candidate. If several are loaded, the first by the order below.
2. For a chat tag (`fast`, `coder`, `ocr`, and any chat tag): the loaded default
   chat model, if it carries `T`'s role class and fits.
   *(This is the rule "fast means a loaded small model first, else the loaded
   default chat model" and it is kept as written. The other session owns its
   exact test. This design adds no step before it.)*
3. The first installed candidate by this order: user-added models (`+T` rules)
   in file order; then, for a role tag, the `devices.toml` `chat` id (chat roles
   only) and the role's list order from `ROLES`; then the rest by id, A to Z.

A rule `-fast` on a model removes it from the candidates at every step.
A user alias with the name of the tag still wins, as today.

No candidate installed: exit 1, kind `not-installed`, one line:

- role tag: the line shown today (it names the first id and the download command);
- user tag: `no model tagged T on LABEL; see: ttt model tags @T`.

### Roles and tags (fork a)

Recommendation: **roles become built-in tags.** One mechanism; `ROLES` stays as
the ordered list that gives the built-in order. A person who never uses tags
sees no change. Roles beside tags would give two lookups and a question for
every model: "is `fast` a role or a tag?"

## 5. Default tagging logic (fork e)

The owner asked for a default so a new model has tags without any edit. Three options:

| | A. Derived only | B. Config rules only | C. Both, user rules on top |
|---|---|---|---|
| What | Tags come from device facts and the id | Tags come only from `ttt/tags` and `ROLES` | Layers 1, 2, 3 above |
| New model | Tagged at once, if the device or id says enough | No tags until someone writes a rule | Tagged at once; the person corrects it |
| Wrong guess | Cannot be fixed | Cannot occur; nothing is guessed | One `-tag` line fixes it |
| Offline | Needs the device for some tags | Works | Works; derived tags from the id still work |
| Cost | Fragile name matching; no override | Empty by default: `model tags @image` shows nothing | A derivation table to maintain |

### What can be derived (and how reliably)

| Tag | Source | Reliability |
|---|---|---|
| `chat` | `/v1/models` `supports_chat` (M) | measured; older firmware: the type string |
| `embed`, `rerank`, `tts`, `asr`, `music`, `image` (generation) | `type` string, else `SERVICE_RE`-style name match (M that both exist) | good; name match is a guess for new families |
| `audio` | `tts`, `asr`, `music` imply `audio` | derived from the tags above |
| `vision` (reads images) | only `/v1/capabilities` of the loaded model (M) | **not available for an unloaded model.** Use the role list `ocr` (M) and a user `+vision`; do not guess from the id. |
| `small`, `large` | parameter count in the id: `small` up to 10B total, `large` from 30B (I) | name parsing; the `small` rule of `fast` must use the same test (see Work in flight) |
| `loaded` | `/models/running` (M) | live state, not a tag. Shown by `model tags`, never stored, never matched by a rule. |

The derivation runs on data that commands already fetch (`installed()` and
`/v1/models`), so it adds no device call to `-m @fast`. `model tags` makes one
call. The result is not cached on disk.

### Recommendation: C, with these rules

- Derived tags are the floor. A user `-tag` removes one; a user `+tag` adds one.
  Example: `ttt model tags '*whisper*' -audio` removes `audio` from every Whisper model.
- A derived tag is never written to `ttt/tags`. The file holds only what the person said.
- `ttt model tags PATTERN` marks the source of each tag: `fast (role)`,
  `audio (derived)`, `cheap (you)`. A removed tag shows as `-audio (you)`.
- `ttt model tags --reset PATTERN` deletes the user lines for that pattern.
- Only `+`/`-` words exist. No second override syntax.

A has no way out of a wrong guess; B hides the model families `ttt` already knows.
C costs one table in code (about the size of `SERVICE_RE` and `ROLES` together).

## 6. Safety

- Tags, aliases and rules are local text. None names code to run.
- A tag changes only which id a name resolves to. `load`, `unload` and `state`
  act on the resolved id and keep their own checks (`require_installed`, `full_id`).
- The device's ids and types go through `printable()` before print. A hostile id
  with escape codes shows as spaces (M: `printable` replaces `\x00-\x1f\x7f-\x9f`).
- A glob matches ids with `fnmatch` on lower-cased text; it never reaches a shell.
- A tag with `/` or a leading `@` is refused, so a tag cannot pass for an id or a path.

## 7. Work in flight

I read the PRs on origin with `gh pr diff --name-only`. No worktree was opened.

| Work | Does this design change it? | Recommended order |
|---|---|---|
| `ttt update/install/--version` (PR 69, design only, one spec file) | No. The spec adds three words; none touch models. Its help lines go into the same `HELP` table. | Any time. |
| `ttt config dir` (branch `config-dir`; no PR found on origin when I looked) | Gives `config dir` that this design points to. Adds no key. | **First.** Section 3 relies on it. |
| Short flags survey (PR 70, design only) | It may give `--all` and `--model` short forms. `model list --all` and `model tags` take the same flags. The survey should list the new words. | Before phase 2 code, so new words get free short flags. |
| Tutorial text (branch `tutorial-models-ask-prompt`; no PR found) | It teaches `models`, `load`, `fast`. Those still work. The text should teach `ttt model list` and say what a tag is once the tree lands. | After the tree, or write both names. |
| Loaded-first `fast` rule (after PR 67) | Must land **first**. Tag resolution (section 4) calls the same step; it must not fork it. The derived `small` test must be the one this rule uses. | After PR 67, before tags. |

Order I recommend: `config dir`, PR 67, the `fast` rule, the `model` tree
(rename only), then tags with derived layer, then `config alias`. The tree is
pure rename and can ship without tags.

## 8. Forks for the owner

**(a) Roles as built-in tags, or tags beside roles?**
Recommend: built-in tags. One lookup; `ROLES` stays the order. Cost: the old
role names and tag names share one space, so a user tag named `fast` extends the
role instead of shadowing it. Beside: two lookups and a rule for clashes.

**(b) Tags per device, or user-wide?**
Recommend: user-wide, one `ttt/tags` file. A model id means the same thing on
every unit. Cost: two units with different taste for the same id need a
`NAME.` prefix later; that is not built. Per device: a file for each unit, and
a tag set again when a second unit joins.

**(c) A one-line hint when an old name is used?**
Recommend: no. Old names stay as full aliases, and a line on stderr breaks
scripts that read it. Cost: people learn the new names from help and docs only.

**(d) `ttt model` alone: list models, or print help?**
Recommend: print the subcommand list. `models` and `model list` keep the list.
Cost: a person who types `ttt model` expecting a list gets help, and one more
word. Listing instead would make `model` act like one subcommand among nine.

**(e) Default tag logic: A, B or C of section 5?**
Recommend: C (derived and roles as the floor, user `+tag`/`-tag` on top).
Cost: a derivation table to maintain; `vision` is not derivable for an
unloaded model, so it comes from the `ocr` role and user tags only.

If no answer comes, phase 2 starts with the rename (a, c, d as recommended) and
leaves tags until (a), (b) and (e) are answered.

## 9. Phase 2 outline (not started)

1. Tests first, with `TTT_TAGS` and `TTT_MODELS` set to a temp folder: old word = new word
   (stdout, exit code); `ttt model` alone; unknown word exits 2; error text says `ttt model changes`.
2. The rewrite at `bin/ttt:632`; help, completion and the manual table.
3. Tags: grammar and file tests (including `-audio` on an audio-by-type model);
   resolution tests with a fake device (`tests/fakedevice.py`) for loaded-first, no
   candidate, and a user alias that shadows a tag; then the code.
4. `config alias`, last.

Each step changes tests or code, not both at once.
