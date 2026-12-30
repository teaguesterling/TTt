# Short forms for the common `ttt` flags: survey and proposal

Date: 2026-12-29. Status: phase 1 (survey and proposal). No code, no tests. Author: Claude (TTt session).
Measured on main `8bb899e`. The full table is `2026-12-29-short-flags-survey.tsv`, next to this file.

## Intent

Request, 2026-12-29: add short forms for common flags (`--file` to `-f`, `--batch` to `-b`, `--json` to `-J`, `--max-steps` to `-s`); look at all flags, find the ones that do not collide, and find the others that need a short form.

Labels in this file: **M** = measured (I read the line, or ran a command on an empty home with no device). **I** = inferred.

## Result in short

| | |
|---|---|
| Flags surveyed | 84 distinct long or short spellings, in 337 rows (one row for each command and flag), plus 15 config keys that mirror a flag |
| Taken short letters | 15: `A C M R T U Y h m n q s t v x` |
| The four requested | 3 are free: `-f`, `-b`, `-J`. **`-s` collides** with `--seconds` (`ttt listen`, `ttt music`). Proposed: `-S` |
| Shorts proposed | 11 (the four, and 7 for the most used flags); 12 with `-D`, if option B is chosen |
| Left long on purpose | 2 of the top 10 by use (`--out`, `--code`), and every dangerous flag |
| Forks for the owner | 5 (A or B for the picker; `--out`, `-s`, `-t` for `--text` (collides with `--thread`), many positional inputs, and the rest) |

## How flags are parsed (M, `bin/ttt`)

There are three layers. A short form can work in one layer and not in another. That is the main risk of phase 2.

1. **Global loop, lines 72-166.** It runs over the whole line, before and after the command. It takes `-A -M -x -m -T -C -R -q -v`, `--max-steps`, `--max-tokens`, `--think`, `--smart`, `--no-think`, `--fast`, `--why`, `--keep`, `--device`. For `status`, `top` and `models` it leaves them alone (the words are the vendor CLI's). `-m` is rewritten to `--model` and moved behind the command (line 133), so no later parser learns `-m`.
2. **Command loop, lines 842-946.** One `case` for all commands, run after the command word. It takes the long flags and these shorts: `-T`, `-s` (seconds), `-n` (with `--lines`), and, for `chat` only, `-t`, `-Y`, `-U`. Per-command refusals come later (`--as is for a command that prints text`, line 1041).
3. **Helper parsers.** `tiiny-decide.py` (`decide`), `tiiny-routes.py` (`classify`, `state`), `tiiny-config.py` (`config`), `tiinychanges.py` (`changes`), `tiiny-thread.py` (`chat` verbs), `tiiny-tutorial.py`. These get the words **as typed**. `decide` (lines 781-826), `classify` (830-833) and `config` leave before the command loop (line 842). So a short form added only to layer 2 does not work on them.

Where a flag may stand:

| Place | Flags | M/I |
|---|---|---|
| Before or after the command | `-A -M -x -m -T -C -R -q -v --max-steps --max-tokens --think --smart --no-think --fast --device --why --keep` | M (read) |
| After the command only | everything else, also `-s`, `-n`, `-t`, `-Y`, `-U` | M (read) |

Facts that I ran (`ttt` on an empty home, `--help` or a bad flag, no device):

- **Bundling does not exist.** `ttt -qv ask --help` gives `unknown command: -qv`, exit 2. `ttt -q -v ask --help` works. (M, run.) New shorts must not promise bundling either.
- **Attached value exists for `-t` only** (`-t3`, line 849). `-m3`-style does not exist for any other flag. (M, read.)
- **Defect D1: a missing value is an unbound variable, not usage.** `ttt say --voice` and `ttt listen -s` print `line 896: $2: unbound variable` and exit **1**. Exit 2 is the code for bad usage. `-m` and `-A` do it right (`-m needs a value`, exit 2). (M, run.) Many value flags of the command loop read `$2` with no check (27 lines assign `$2`). A new short form would copy this fault, so phase 2 fixes it in the same loop.
- **Defect D2: `-s` is not in any help text.** `--seconds` is documented (`tiiny-help.py`, `listen` and `music`); `-s` and `--lines` are not. (M, read.)
- **Defect D3: `--file` means two things.** On `rerank` and `embed`, `--file FILE` is the same as `--batch` (one input for each line). On every other command, `--file` is one whole input. (M, read: `tiiny-help.py`, `rerank`, `embed` and `IN_FILE`.)
- **Defect D4: `--as json` and `--json` are two spellings.** On `decide`, `--as json` becomes `--json`. On `ask`, `prompt`, `code`, `review` and `options`, it sets `JSON=1`. On `ocr`, `asr`, `listen`, `duckeye`, `judge` and `chat`, it makes one object with the text in `result` (lines 797-815 and 970). (M, read.)

## Short letters today (M)

A letter is **taken** if any command or the global loop gives it a meaning.

| Letter | Flag | Where | Concept |
|---|---|---|---|
| `-A` | `--agent` | global | agent |
| `-C` | `--config` | global | which unit |
| `-M` | `--mcp` | global | MCP file |
| `-R` | `--restore` | global | put models back |
| `-T` | `--template` | global, command loop, `decide` | template |
| `-U` | `--untrusted` | `chat` | trust policy |
| `-Y` | `--trusted` | `chat` | trust policy |
| `-h` | `--help` | every command | help |
| `-m` | `--model` | global | model |
| `-n` | `--lines` | `options` (N choices), `logs` (lines), `changes` (changes) | a count of results |
| `-q` | `--quiet` | global | hide progress |
| `-s` | `--seconds` | `listen`, `music` | length in seconds |
| `-t` | `--thread` | `chat` (also the attached form `-t3`, line 849) | thread. Existing use; asked for `--text` too: see "Later request" |
| `-v` | `--verbose` | global | show requests |
| `-x` | `--cutoff` | global | cut answer |

Also in the text of the code, but not ttt's: `-w`/`--where` (a duckeye word that `--allow-where` lets through, line 884 and `tiiny-duckeye.py:214`), and `-d`, `-y` (calls of the vendor CLI inside `ttt`, lines 1875 and 1904). A user never types these to ttt. I keep `-w` out of the new letters, so the two do not read alike.

**Free lowercase:** `a b c d e f g i j k l o p r u w y z`. **Free uppercase:** `B D E F G H I J K L N O P Q S V W X Z`.

Case pairs exist already (`-m`/`-M`, `-t`/`-T`). So `-a`/`-A` is in style. The pair `-r`/`-R` is not: `-R` unloads models, and a slip would do it. I do not use `-r`.

## The four requested

| Request | Letter | Result |
|---|---|---|
| `--file` to `-f` | free | **Proposed `-f`.** Note D3: on `rerank` and `embed` it keeps its meaning there (one input for each line). |
| `--batch` to `-b` | free | **Proposed `-b`.** |
| `--json` to `-J` | free | **Proposed `-J`.** Lowercase `-j` stays free for a later need. |
| `--max-steps` to `-s` | **taken**: `--seconds` | `-s` is in use on `listen` and `music`, and a script may use it. Moving it breaks them. **Proposed `-S`** (uppercase: 4 uses in the docs, so rare, which is the house style). |

A different cut would be: make `-s` mean steps and drop the seconds short. I do not propose it, because default 1 (nothing is removed) forbids it. It is a fork (below).

## Later request: `-t` for `--text`

Request, 2026-12-29: also propose `-t` for `--text` if it does not collide. **It collides.** (M, read: `bin/ttt:846-849`, `tiiny-help.py` `chat`.)

- `-t` is `--thread` on `ttt chat`, with an attached value (`-t3`, `-tname`).
- `ttt chat` also takes `--text`, so both flags meet on the one command where a text is typed most. `-t` cannot mean both there.
- The concepts differ (a thread, a text), so the exception "same concept" does not apply. A `-t` that means text on `ask` and thread on `chat` breaks "one letter, one concept".
- Also, `-t`/`-T` (thread/template) is the pair in use. A third `-t` meaning would make a slip silent: `ttt chat -t "hello"` would select a thread named hello today.

**Proposal stays `-i`.** Options for the owner (Fork 3 below): (a) `-i` (proposed); (b) `-t` for text on every command except `chat`, with `chat` keeping `-t` as thread. I advise against (b): it breaks default 2. A third way, moving `chat`'s `-t`, removes a working short (default 1), so I do not offer it.

## Later request 2: `--input`, and many positional inputs

Request, 2026-12-30: allow many positional inputs instead of requiring `--text`, and `--input` is probably a better name than `--text`. I read this as two proposals and answer each. Please say if you meant one.

**A. `--input` as the name, `-i` as its short.** (I) This fits: `-i` is "input", and `--file` and `--batch` are inputs too. Cost: a second long name. Default 1 keeps `--text` forever, so `--input` would be an added alias, as `--think` and `--smart` are. It is free of collisions in ttt's own parsers (M, `rg`). The word appears once: `tiiny-duckeye.py:70` lists duckeye's `--input` among the flags that a plan may not use. That is not a ttt flag, and a `ttt duckeye` plan stays refused. Phase 2 adds `--input`, `--input=*` next to `--text` in the command loop (lines 886-887) and in `tiiny-help.py` (`-i, --input TEXT`; the help would say "--text is the older name"). `-i` then needs no `--text` special case.

**B. Many positional inputs.** Measured on current main (M, read: `bin/ttt` near "The words that are inputs"):

| Command | Positional words today |
|---|---|
| `review` | every word is an input (a file each) |
| `embed`, `rerank` | every word is an input (`embed`: one line each; `rerank`: query, then candidates) |
| `chat` | all words are joined into one message |
| `dialog`, `do` | joined, one input |
| `ask`, `prompt`, `code`, `options`, `image`, `say`, `music` | **only the first word is an input**; I found no refusal or warning for the others (I: not run, since a run needs a device) |

So an unquoted call such as `ttt ask why is the sky blue` sends `why` today (I). Two risks if many positionals became many inputs:

1. That same call would send five inputs and five answers. Today's silent drop is a fault, but the fix is not harmless: a person who forgets the quotes would pay for five calls.
2. `--text` exists so that a text can start with `-` or look like a command word (`ttt chat -- list`). Positionals cannot do that without `--`.

Options for the owner (Fork 4): (a) keep one positional input, and make the extra words an error (exit 2, "quote the text, or use -i for each input"); (b) many positionals are many inputs, on the `each` commands only; (c) leave as is. **I recommend (a) now.** It removes the silent drop, adds no new meaning, and lets `-i` repeat for several inputs. (b) is the change you describe; it is cheap to build (`WORDS` takes every word, as for `review`) but it needs your yes, because it changes what a typed line means. Default if no answer: A (add `--input`/`-i`), and (a).

## Later request 3: `options --dialog`, `-D` (superseded by request 4; this is option B)

Request, 2026-12-30: `ttt options` should not be a dialog by default. Move the chooser to `--dialog`, with `-D` as its short; keep `--pick` as an alias. Does it work, and is it hard?

**It works, and it is small.** (M, read, branch base `8bb899e`.)

- **Default is already a list.** `ttt options Q` prints number, label and line. The chooser opens only with `--pick` (`bin/ttt:2257`, `tiiny-help.py:193`). So nothing changes by default; only the name of the switch.
- **`--dialog` exists** and is parsed for every command (`bin/ttt:871`, `DIALOG=1`). Only `prompt` reads it (`bin/ttt:962`, `2296`, `2595`). On `ask --dialog` it is dropped without a word (I: no refusal found by `rg`; not run).
- **One concept.** `prompt --dialog`: "ask and answer in a window". `options --dialog`: "ask for the choice in a window". Both show the result to a person. One letter fits (default 2). `--via` and `--other` keep their meaning (`prompt --dialog` takes `--via zenity|terminal|browser|tk`; `options --dialog` takes `zenity|terminal|tk`, as `--pick` does).
- **`-D` against every command (M, `rg` over `bin/`).** `-D` is in no parser of ttt, and in no help text. The one hit is `bin/tiiny-duckeye.py:61`: `-D` and `--document` are in the table of **duckeye's own flags that a plan may not use**. That does **not** clash: it is the vendor tool's word, ttt never reads it from the command line, and a plan with `-D` stays refused. One related effect: `ttt duckeye "..." -D` would be taken by ttt's loop as `--dialog` and so never reach the plan (the same today for `--dialog`). Phase 2 refuses `-D`/`--dialog` on any command but `prompt` and `options` (exit 2), which also fixes the silent drop above. For `status`, `top` and `models`, `-D` and `--dialog` join the pass-through list at `bin/ttt:864-868` (the words are the vendor CLI's).
- `-D` is uppercase and rare, as the style asks. `-d` stays free. Where it may stand: after the command only, like its long form (before the command `-D` would read as a command word, as `-n` does).
- `--pick` and `-p`: `--pick` is kept for good (default 1). I drop the `-p` I proposed: a second short for the same flag breaks one letter, one concept, and `-D` is the one that matches `prompt`.

**Effort (M for the counts; the estimate is I).**

| Part | Where | Size |
|---|---|---|
| Parser | `bin/ttt:871` (`--dialog|-D`), `:941` (`--pick`): on `options` both set `PICK=1`; a refusal for other commands next to `:1127`; pass-through list `:864-868` | about 10 lines |
| Messages and usage | `bin/ttt:964-965`, `:1126-1127`, `:2253` (usage string), `:2259`, `:2266`: say `--dialog` first | about 8 lines |
| `MULTI` | `bin/ttt:2596` is already keyed on `PICK`; no change if `PICK` is set | 0 |
| Help and completion | `bin/tiiny-help.py:193-198` and `:450`: `-D, --dialog`, "--pick is the older name"; completion reads the string, no code | about 8 lines |
| Docs | `--pick` is named on 14 lines: `manual.md` 6, `tutorial.md` 2, `README.md` 2, `utilities.md` 2, `index.md` 2. Change the first mention, keep the rest | about 14 lines |
| Tests | Existing tests use `--pick` on 29 lines in 4 files (`test_options.py` 16, `test_output_modes.py` 7, `test_text_options.py` 4, `test_shared_flags.py` 2). **None of them pins an error text that names `--pick`** (`rg`), so they stay as they are and keep proving the alias. New: one table-driven case, `--pick`, `--dialog` and `-D` give the same exit code, picked label and fake-chooser calls; `prompt -D` equals `prompt --dialog`; `ask -D` exits 2; `status -D` passes through | about 40 lines, one file |

Total: 3 source files, about 26 lines of code, about 14 lines of docs, one test file. About half an hour of work; the risk is low because the old spelling stays. The one change that a person can see is the refusal of `--dialog` on a command that ignored it before (I: could break a script that passes `--dialog` to `ask` by habit; I found none in the repo docs or tests).

**Fork 5 (owner):** keep `--pick` documented as an alias, or hide it from the help after one release. Default: keep it in the help, marked as the older name.

## Later request 4: one general picker, `ttt dialog --choices -` (decided: option A, 2026-12-30)

The owner agreed on 2026-12-30: no `ttt choices` command; the picker stays `ttt dialog --choices -` (stdin); `options` only prints the list; `--pick` is a hidden alias. Request 5 below adds two optional lines.

Request, 2026-12-30 (supersedes request 3): `--pick` should be for a general picker; maybe write the options to stderr and the pick to stdout, or remove `--pick`. **Option A:** `ttt options` only prints the list (`--json` for objects). The picker is one thing: `ttt dialog --choices -` reads the choices from stdin, prints the label on stdout, cancel is exit 1. So `ttt options Q --json | ttt dialog --choices - "Q" | next` works. `options --pick` stays as a hidden alias, with no hint. **Option B:** keep `--pick` on `options` (request 3 with `-D`, or as today).

### Measured (M, read; branch base `7146c7f`, nothing run: it needs a window or a device)

- **`--choices` has no stdin form today.** It takes one text each time and repeats (`bin/ttt:936-939`). `--choices -` is a one-character label "-", and a single choice fails with `--choices needs at least two` (`:1113`). So `--choices -` breaks no call that works now. A call with a label of "-" and a second choice would change; I found none (I).
- **The picker already reads stdin as JSON.** `tiiny-show.py pick` reads a JSON list of `{"label", "detail"}` from stdin (`read_options`, line 256). `ttt options Q --json` prints that exact list for one input (`bin/ttt:2269`; help text `--json`). So the pipe needs no new format. The plain output of `options` (number, label, line, tabs) is **not** a list the picker can read; it would exit 2 with a clear message (default; a line-by-line reader is a later option, I).
- **`dialog` must take its question as an argument** in this form, since stdin holds the choices. Today the question is `${ARGS[0]:-${TEXT_ARG:-Pick one}}` (the `--choices` block, `bin/ttt:1110-1125`), so it already does.
- **What the pick UI writes (the "stderr then stdout" idea).** The UI uses neither stream for its screen:

| `--via` | Screen | stdout | stderr |
|---|---|---|---|
| `zenity` | a window; zenity's own output is captured by `subprocess` (line 284) | the picked JSON, one line, from `tiiny-show.py`; ttt prints the label (or the object with `--json`) | nothing on success; one `tiiny-show:` line on failure |
| `terminal` | the numbered list and the prompt go to `/dev/tty`, not to stdout or stderr (line 303: "so stdout and stdin stay free for a pipe") | as above | as above |
| `tk` | a window | as above | as above |

  So the list does not need to move to stderr: it is not on stdout now. `terminal` reads the answer from `/dev/tty`, so it still works when stdin is a pipe that carries the choices. With no terminal and no display: exit 3 ("no terminal to ask on"). Cancel is exit 1 for all three.
- **`-D` clash:** none under A: I do not propose `-D` then. `--dialog` on `prompt` stays long. `-p` stays free.

### Effort (counts M; estimates I)

| Part | Option A | Option B |
|---|---|---|
| `bin/ttt` | the `--choices` block (`:1110-1125`): when the one value is `-`, read stdin, check it is a list of 2 or more, and use it as `LIST`; refuse `-` with `--choices` repeated; about 12 lines. `options`: no change (`--pick` code stays, hidden) | `-D`/`--dialog` on `options`, a refusal elsewhere, messages: about 18 lines |
| `bin/tiiny-help.py` | `options`: remove the `--pick`, `--other`, `--via` rows and the `--pick` words in `--json` and the inputs text (`:193-198`, `:450`), about 8 lines; `dialog`: `--choices -`, 3 lines | `options`: rename in 6 places, about 8 lines |
| Usage string | `bin/ttt:2253`: drop `[--pick [--other]]`, 1 line | same, 1 line |
| Docs | `--pick` is named on 14 lines (`manual.md` 6, `tutorial.md` 2, `README.md` 2, `utilities.md` 2, `index.md` 2): rewrite to the pipe form and add one paragraph on `dialog --choices -`; about 20 lines | 14 lines, first mention only |
| Tests | the 29 lines that use `--pick` stay valid (alias kept). New, in `test_output_modes.py` (it has the fake zenity): one table: stdin list gives the label; `--json` gives the object; `--other`; cancel is exit 1; bad JSON, an empty list and one choice are exit 2; no display and no terminal is exit 3; and one test of `options Q --json \| dialog --choices -` against the fake device. About 60 lines | one table, about 40 lines |
| Total | 3 source files, about 24 lines of code, about 30 lines of docs, one test file | 3 files, about 27 lines, 14 docs, one test file |

### Compare

| | A: `dialog --choices -`, `--pick` hidden | B: keep `--pick` (with `--dialog`/`-D`, request 3) |
|---|---|---|
| Verbs | `options` lists; `dialog` picks. One verb for one job | `options` both lists and picks, by a flag |
| Any list can be picked | yes: `printf` a JSON list, or `options --json` | no: only the model's own list |
| Existing scripts | unchanged (alias) | unchanged |
| Code | one new input path (stdin) for `--choices` | a rename |
| Risk | the new `-` meaning; a user who types `options Q \| dialog --choices -` gets exit 2 (plain text, not JSON) until they add `--json` | none new |
| Discoverability | worse for `options Q --pick` users: the help no longer shows it | same as today |

**Recommendation: A.** It follows the request, gives the picker to any list, and costs about the same. The one cost is the extra `--json` in the pipe. Default if no answer: A.

## Later request 5: optional lines, marked later, not built

Two ideas from the owner, 2026-12-30. Neither is in phase 2. They are here so that the design leaves room.

**5a. A `recommended` field.** `options --json` may give one object a `recommended` field, and the picker would pre-select that row.

- Today there is no such field. `tiiny-options.py:80-96` keeps `label` and `detail` only, and `read_options` in `tiiny-show.py:256-266` drops any other key. So both would change (M, read).
- Pick UIs today: `tk` selects row 1 already (`selection_set(0)`, line 340). `terminal` has no default: **Enter cancels** (line 311, "Enter to cancel"). So a default on Enter would change what Enter means; a marker and `Enter = the recommended one` needs the owner's yes. `zenity --list`: I know of no flag that selects a row (I; check in phase 2).
- The model would have to say which row it recommends: one more field in the prompt and the parser, and a retry rule when two rows carry it. Cost: about 25 lines in `tiiny-options.py` and `tiiny-show.py`, plus a test table. Not counted in the effort above.
- Compatible with option A: the field rides in the JSON list that `dialog --choices -` reads.

**5b. `ttt options` and `-M`.** **It takes `-M` today.** (M, read.) `options` is in `CHAT_CMD` (`bin/ttt:668`), so the global `-M` is accepted and not refused (the refusal at `bin/ttt:704` is for non-chat commands); its help lists `-M`, `-A` and `--max-steps` (the chat-command loop in `tiiny-help.py`); and `tiiny-options.py:109-110` asks through `tools_answer` when tools are on. I did not run it, since it needs the `fastmcp` module and a device. So there is nothing to add: the line for the proposal is "documented already; the manual could show one example".

**Does the dialog show each choice's detail line?** (M, read, `tiiny-show.py`.)

| UI | Detail |
|---|---|
| `zenity` | third column, shown (`--column=` with `--hide-header`, line 277 and 284) |
| `terminal` | `N  label  —  detail` (line 309) |
| `tk` | `label  —  detail` in the list (line 338) |

All three show it **when the list has one**. The choices of `ttt dialog --choices A --choices B` have an empty detail (`bin/ttt:1119` writes `"detail": ""`), so that form shows labels only. The stdin form (`--choices -`) takes the detail from the JSON, so `options Q --json | ttt dialog --choices -` shows it. A flag-form detail (`--choices LABEL=DETAIL`) is not proposed.

## Proposal

Rule used: one letter for one concept in every command that has the concept. Lowercase for flags used often, uppercase for rare ones. Usage = lines that name the long flag in `docs/tutorial.md`, `docs/manual.md` and `README.md` (M, `rg`, summed).

| Long flag | Short | Usage | Commands | Why this letter |
|---|---|---|---|---|
| `--file FILE` | `-f` | 21 | 14 (input commands, `rerank`, `embed`, `classify`) | requested |
| `--batch FILE` | `-b` | 21 | 14 | requested |
| `--json` | `-J` | 21 | 22 | requested; the concept is the same in each |
| `--max-steps N` | `-S` | 4 | 9 chat commands | `-s` taken (seconds) |
| `--think` | `-k` | 24 | 9 chat commands | most used flag with no short. `-t`/`-T` are taken; `-r` is a hazard (see above); `-k` is a letter of "think" |
| `--as FORM` | `-a` | 20 | 13 | first letter. `-A` is the agent, distinct by case as `-m`/`-M` are |
| `--via NAME` | `-V` | 16 | 4 | `-v` is verbose. Uppercase because `-v` and `-V` read alike, and 4 commands only. I accept the near look-alike; the other free letters of "via" do not exist |
| `--text TEXT` (new alias `--input`) | `-i` | 14 | 12 | "input". `-t` is taken by `--thread` (see "Later request") |
| `--model-list` | `-L` | 11 | 17 | list of models. Uppercase: it prints and stops. The other list flags (`--voice-list`, `--engine-list`, `--agent-list`) stay long: they are other concepts |
| `--pick` (`options`) | none (default A); `-D` with `--dialog` only under option B | 10 | `options` | see "Later request 4" |
| `--max-tokens N` | `-N` | 9 | 9 chat commands | "N tokens". `-n` counts results, `-N` counts tokens: both are counts, so the pair is a judgment call (I) |
| `--option TEXT` | `-O` | 7 | `decide`, `classify` | first letter. Same concept in both; `classify` takes `LABEL[=MEANING]` |

That is 11 shorts: 4 requested, 7 more. **Top 10 by use with no short**, after the four: `--think` 24, `--as` 20, `--out` 19, `--via` 16, `--device` 14, `--text` 14, `--model-list` 11, `--pick` 10, `--max-tokens` 9, `--code` 8 (then `--librarian` and `--option` at 7). Of these:

- `--device` is the long name of `-C`. It has a short already. Nothing to add.
- `--out` and `--code` are left long (next section). I took `--option` (7) instead, as the next in the list.

### Left long, and why (default 5)

| Flag | Why |
|---|---|
| `--out FILE` | Writes a file anywhere and may replace one. Default 5 keeps it long. **Fork 1.** |
| `--code [DIR]` | `-c` would sit next to `-C` (the unit). A slip would not be loud: `-C` takes a value, `-c` takes an optional directory. 8 uses, all in `ask` |
| `--force` | Replaces a file (`chat save`, `config add`; `update` and `install` are coming) |
| `--all` | On `unload`, it unloads every model. `config dir --all` (in flight) keeps the same word |
| `--post JSON` | Writes to the device (`api`) |
| `--trust VALUE` | Sets a security policy. `-Y` and `-U` exist already; I do not extend them |
| `--open`, `--play`, `--volume` | Start a program or make sound; rare |
| `--dry-run`, `--answer`, `--allow-where` | Rare; `--allow-where` permits raw SQL |
| `--steps N` (image) | Not the same concept as `--max-steps`. It would need its own letter for 1 use |
| `--librarian`, `--yaml`, `--batch-format`, `--agent-list`, `--engine`, the rest | 5 uses or fewer, or not typed often |

`-s` for `--seconds` stays as it is, and phase 2 documents it (D2).

## The same concept under two names (M, not renamed)

| Concept | Spellings | Note |
|---|---|---|
| Which unit | `-C`, `--config` (NAME or FILE), `--device` (NAME) | one short, two long |
| Output as JSON | `--json`, `--as json`, `--yaml`; `--batch-format yaml` is input | D4 |
| One input from a file | `--file` (whole file), `--batch` (a line each), `--file` on `rerank`/`embed` (a line each) | D3 |
| Reasoning | `--think`, `--smart` (older name); `--no-think`, `--fast` | `--smart` is in the global loop and the command loop (lines 126, 914) |
| Image side size | `--sprite`, `--px` (older name) | |
| Language | `--lang`, `--language` | `--language` is not in the help |
| Every model | `--all`, `--available` | `--available` is not in the help |
| A count | `-n`, `--lines` | three meanings of the count: choices, lines, changes |
| A choice | `--option` (`decide`, `classify`), `--choices` (`dialog`), `--level` (`classify`) | three words for one idea |
| Steps | `--max-steps` (model asked), `--steps` (image sampling) | same word, two concepts; the config keys are `tools.max_steps` and `image.steps` |
| The model to ask | `--model` and `--route` (`decide`) | |
| Length in seconds | `--seconds` (`listen` records, `music` makes) | one letter fits both |

## In-flight tasks (default 7)

- **`ttt update` (`--check`, `--force`):** `--force` stays long. `--check` is rare and exit code 5 is reserved for it. No letter reserved.
- **`ttt install` (`--dir`, `--force`):** `--force` stays long. `--dir` writes outside ttt's folders, so it stays long too. No letter reserved. (`-d` stays free.)
- **`ttt config dir --all`:** `--all` stays long (see above). No letter reserved.

None of the three has a frequent concept, so I reserve nothing.

## Phase 2: what would change

Not started. It begins on the owner's message. Tests come first.

**`bin/ttt`**

- Global loop: add `-S` to the label at line 88, `-N` to line 100, `-k` to line 126. As with `-m` (line 133), rewrite each short to its long form and move it behind the command, so that no other parser learns it.
- Command loop: add `-f|--file`, `-b|--batch`, `-J|--json`, `-a|--as`, `-V|--via`, `-i|--text`, `-L|--model-list`. (`-D` only under option B, see "Later request 4".) There is no `-f=VALUE` form (as for `-m` today).
- Fix D1 in the same loop: each flag with a value checks `$#` and exits 2 with `ttt CMD: FLAG needs a value`. One helper function, not one line for each flag.
- The `decide` block (lines 781-826, with its own `--as` scan) takes `-a`, `-J` and `-O` by the same rewrite, because `decide` reads its words as typed. `classify` and `tiiny-routes.py` get the same.
- Place: `-f -b -J -a -V -i -L -p -O` stand after the command only, like their long forms. `-S -k -N` stand before or after, like theirs.

**Helper `argparse` calls**

- `tiiny-decide.py:207-221`: `-J`, `-O`. `-T` is there as the model.
- `tiiny-routes.py:45-54` and `:270`: `-f`, `-b`, `-J`, `-O`.
- `tiiny-options.py:137-141`: `-J`.
- `tiinychanges.py:114`: `-J`.
- The other helpers (`tiiny-ask.py`, `tiiny-chat.py`, `tiiny-duckeye.py`, `tiiny-librarian.py`, `tiiny-items.py`, `tiiny-show.py`) are called by ttt with long forms. They stay as they are.
- Note: argparse accepts a bundle (`-fFILE`) and an abbreviation (`--fil`). The shell loop does not. To keep the two the same, set `allow_abbrev=False` as `tiiny-config.py` does, and say that a value is a separate word. (I)

**`bin/tiiny-help.py`**

- Change the flag strings: `JSON` to `-J, --json`, `IN_FILE` to `-f, --file FILE`, `IN_BATCH` to `-b, --batch FILE`, `IN_TEXT` to `-i, --text TEXT`, `AS` to `-a, --as ...`, `MAXSTEPS` to `-S, --max-steps N`, `MAXTOKENS` to `-N, --max-tokens N`, `SMART` to `-k, --think`, `--via`, `--pick`, `--option`. Add `-s, --seconds N` (D2).
- Completion needs no new code: `flags_of` splits on `, `, so a short in the string is offered. The branches that test `prev in ("-T", "--template")` and the like gain the new shorts (`-a` for `--as`, `-V`, `-f`, `-b`).
- Update `usage()` in `bin/ttt` (40 columns) and the `COMMON` text, which names the flags that stand before the command.

**`bin/config-keys.tsv`**

- No key changes. The help text of `chat.think`, `chat.max_tokens`, `tools.max_steps` may name the short (`as -k does`). Text only.

**Docs**: `docs/manual.md` and the tutorial use the short only where it reads better. The long form stays in the first mention.

**One data-driven test** (`tests/test_short_flags.py`)

- Input: the TSV. Each row with a `short` or `proposed_short` gives (command, long, short).
- For each row, the test builds one call per spelling, with a sample value for the metavariable, and runs both against the fake device (`tests/fakedevice.py`).
- Pass when the exit code, stdout, stderr (with the flag word masked) and the requests that the fake device logged are equal.
- Two more checks, from the same table: a short that stands where its long form may not (for example `-f` before the command) fails with the same exit code as the long form; and no letter belongs to two long flags unless the concept column says it is the same (this keeps the collision table true).
- One extra case for D1: every flag with a value, given with no value, exits 2.
- Exit codes: 0 ok, 1 failed, 2 bad usage, 3 missing, 4 answer cut; 5 is reserved by `ttt update --check`. The proposal changes none. D1 moves one case from 1 to 2.

## Forks for the owner

1. **`--out` to `-o`?** `--out` has 19 uses, the third most. A short would be natural. Default 5 says no short for a flag that writes outside ttt's folders. I follow the default. If you want `-o`: it is free, and `ttt` would write where you say, with a short word.
2. **`-s` for `--max-steps` (requested) or `-S` (proposed)?** `-s` means seconds today, undocumented, but used. I propose `-S` and no change to `-s`. The other cut breaks a letter that works now.

3. **`--text`: `-i` (proposed) or `-t`?** `-t` is `--thread` on `chat`, which also takes `--text`. See "Later request". Default: `-i`.

4. **Many positional inputs?** See "Later request 2". Default: (a), an error for extra words, plus `--input`/`-i`.

5. **The picker: decided, A.** See "Later request 4" (`dialog --choices -`; `--pick` hidden on `options`, no `-D`).

If I get no answer, phase 2 follows this file: `-S`, no `-o`, `-i` with `--input`, extra words refused, picker A.

## Not measured

- I ran no command against a device. Each "reads" above is from the source on `8bb899e`.
- I did not run the vendor CLI. Its own short flags (`status`, `top`, `models`) are outside this table, and ttt passes those words on. A vendor release could add a letter that ttt then holds; ttt does not parse after those three words, so no clash is possible there. (I)
- Usage counts are lines in three files. They show what the documents teach, not what people type.
