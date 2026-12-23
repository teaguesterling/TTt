# CLI polish: design

Date: 2026-12-23. Status: approved 2026-12-23, except the key cache section, which waits for the owner's changes. Stacked on the `model-state` branch (PR #28).

## Intent

After a test session, seven things made `ttt` slow or awkward to use from a
terminal. This change fixes them without a change to what any command does to
the device.

| # | Request | Section |
|---|---|---|
| 1 | Tab completion for `-C` | Completion |
| 2 | A list wherever a voice, model or option is chosen | Lists |
| 5 | `-q` / `--quiet` and `-v` / `--verbose` | Quiet and verbose |
| 6 | Faster start | Start-up |
| 7 | `doctor` shows the user and the device | Doctor |
| 8 | No trace on Ctrl-C | Ctrl-C |
| 11 | `classify` takes many inputs | Many inputs |

## Goals

- With the key in the cache, a command spends about 0.3 s or less before its
  first request to the device. Today it is about 2 s. The first command after
  a login still pays for one fetch.
- Every new flag is in `ttt help <command>` and in `docs/manual.md`.
- Each item has tests on the fake device that fail before the change.

## Non-goals

- A rewrite out of bash. The owner decided: stay in bash for now.
- One Python process for each command. That is a larger restructure.
- `--lang-list`. No measured list of languages exists in `docs/` or in the code.
- Many inputs for `ocr` and `asr`. They follow later with the same rule.
- Completion for zsh or fish.

## Anti-goals

- The key in a file on a disk, in `/tmp`, in a log, in `argv` or in `-v` output.
- A completion that calls the device or the vendor CLI. A Tab press must not
  wait on the network.
- `-q` that hides an error or changes an exit status.

## Measurements (2026-12-23, real device, one workstation)

| Step | Time |
|---|---|
| `ttt --help` | 34 ms |
| `tiinylib.py shell-env`, key in the environment | 166 ms |
| `tiinylib.py shell-env`, key from the vendor CLI | 1908 ms |
| `import tiinylib` (`-X importtime`) | 109 ms: `http.client` 31, `dataclasses` 20, module body 37 |

The 1.7 s difference is the vendor `tiiny … auth key` call. That is inferred
from the two rows; the call was not timed alone, because it prints the key.

## Start-up

### Approaches

- **A. Cache the key.** Saves about 1.7 s for each command.
- **B. Trim Python only.** Saves 0.1 to 0.2 s of about 2 s.
- **C. Both.** Picked. The owner chose "cache by default" on 2026-12-23.

### The key cache (decided by the owner: on by default)

- **Where:** `$XDG_RUNTIME_DIR/ttt/<name>.key`. `<name>` is the sanitised unit
  name plus a short hash of the real path of the vendor config, so two units
  never share a file. The directory is `0700`, the file `0600`.
- **No runtime directory, no cache.** If `XDG_RUNTIME_DIR` is unset, is not a
  directory, or is not owned by the user, ttt does not cache. It never falls
  back to `/tmp`, the cache directory or the state directory.
- **Write:** create a temporary file with mode `0600` in the same directory,
  then rename it. Never widen the mode after the write.
- **Read:** open with `O_NOFOLLOW`. Accept the file only if it is a regular
  file, the user owns it, and no group or other bit is set. Otherwise ignore
  it, delete it if the user owns it, and fetch from the vendor CLI.
- **Owner:** `tiinylib` alone reads, writes and deletes the file, inside the
  key lookup. Bash never opens it. Bash hands the key to child processes in
  `TIINY_AUTH_KEY` as today, and `TTT_KEY_SOURCE` begins with `cache ` when
  the key came from the cache. A child knows the source from that prefix.
- **A rejected cached key:** when the device answers 401 or 403 and the key
  source begins with `cache `, `Device.fetch` deletes the file, fetches the
  key from the vendor CLI (it skips the environment and the cache), updates
  its own key and `TIINY_AUTH_KEY`, and sends the request one more time. This
  applies to every method. Assumption: the device checks the key before it
  acts, so a refused request did nothing.
- **`curl` in bash:** only `ttt logs` detects a 401 today. There, ttt runs
  `key forget` and the error says to run the command again. No other `curl`
  site gets new handling.
- **Order of sources:** `TIINY_AUTH_KEY` in the environment, then the cache,
  then the vendor CLI. Only a key from the vendor CLI is written to the cache.
- **Off switch:** `TTT_KEY_CACHE=0`, in the environment or the config file.
  Values follow the `TTT_RESTORE` rule: `1 true yes on` and `0 false no off`;
  any other value is an error.
- **`ttt key forget`** deletes the cache files for the selected unit. Call of
  the designer: a user who rotates a key needs one clear command.
- **No maximum age.** Call of the designer: the 401 path covers a changed key,
  and the file has the same owner-only access as the vendor config.
- `Device.key_source` says `cache (<path>)` so `doctor` and `-v` can show the
  source. The key is never shown.

### Python trim

- Import `http.client` (31 ms; it pulls in `ssl` and `email`) inside the
  functions that send a request, so the paths that send none do not pay for
  it. Move other imports only where `-X importtime` shows a gain.
- Do not start Python for work that bash already did in the same command. The
  builder measures the helper starts for `prompt`, `say` and `classify` before
  and after, and puts both tables in the PR.
- No behaviour change. The existing suite is the guard.

## Completion

- New command: `ttt completion bash` prints a completion script. Install is one
  line: `source <(ttt completion bash)`. `deploy/` gets a note.
- The script calls `ttt __complete <words…>` for the candidates. That helper
  reads local files only.
- It completes: command names; flag names for the command; after `--device`,
  the names from `known_devices()`; after `-C` or `--config`, those names and
  files; after `--model`,
  the roles and the user's aliases; after `--voice`, `F1`–`F5` and `M1`–`M5`;
  after `--engine`, `tiiny` and `rapidocr`; after `--as` and other fixed sets,
  the set; after `--file` and `--out`, files.
- Completion reads the flag list that `tiiny-help.py` already holds for each
  command in `HELP` (for example `"--voice NAME"`). The word after the flag
  (`NAME`, `ID`, `FILE`, `DIR`) gives the kind of value. No second table
  exists, so help and completion cannot disagree. (Changed after approval:
  the first text asked for a new `FLAGS` table; `HELP` already has the data.)

## Lists

- `--voice-list` on `say` and every command with `--voice`. The voices become
  one constant, `VOICES`, in `tiinylib`; help, errors and completion use it.
- `--model-list` on every command with `--model`, `classify` included. The
  kind of a command is the role its `--model` defaults to (`image`, `embed`,
  `ocr`, `asr`, `tts`, `music`, `rerank`, `classify`). The list is the models
  in `ROLES[role]` that are installed, with the loaded ones marked, then the
  user's aliases. It needs the device. A last line says that any installed
  model id is also accepted.
- `--engine-list` on `ocr`.
- Each prints one item per line on stdout and exits 0 without running the
  command. With stdout a terminal, a short note follows each item.
- `ttt help <command>` names the list flag beside the flag it lists.
- A wrong value for one of these flags names the list flag in its error.

## Quiet and verbose

- Global flags in the first parser: `-q | --quiet` sets `TTT_QUIET=1`;
  `-v | --verbose` sets `TTT_VERBOSE=1`. Both can come from the config file.
- A `--` argument ends all flags: the global ones and the command's. Each
  word after it is text. The first parser keeps the `--`, so the command's
  parser stops there too. (Corrected after the branch review: the first
  version removed the `--`, and `ttt say -- --play` then read `--play` as a
  flag.) Call of the designer: `-q` and `-v` are
  short, so a payload must have a way to begin with them.
- For one run against a config line: `TTT_QUIET=0 ttt …`. The environment
  wins over the config file, as for every setting. No `--no-quiet` flag.
- Arguments after the `tiiny` subcommand stay untouched, as today.
- **Notice:** a line on stderr for a command that still succeeds. Examples:
  "loading … on the device…", "… stays loaded", "waiting for another request".
  "wrote FILE", "using …", "recording …". `-q` hides notices. Errors, usage
  text and stdout do not change.
- **Warning:** a line that says the result can differ from the request, for
  example "prompt is N chars" or `--smart` with no reasoning model. `-q` does
  not hide a warning.
- All notices go through one function in `tiinylib` and one in `bin/ttt`. The
  builder sorts each existing stderr line into notice or error by that rule.
- `-v` adds, on stderr: the unit name, address and key source; the model and
  the role that picked it; and one line per request with method, path, status
  and milliseconds. Never a header value or a body.
- `-q` and `-v` together: notices hidden, the `-v` lines shown.

## Doctor

Three new lines at the top:

- `user` — the account user name of the device, from the vendor CLI:
  `tiiny --config <file> auth info`, the `Username:` line. The `Email:` line
  is not shown; call of the designer, because people paste `doctor` output.
  With no vendor CLI or no answer the line says "unreadable" and `doctor`
  does not fail for it. (Owner, 2026-12-23: the user name is in the vendor
  CLI. Measured: the command prints `Username:` and `Email:` and takes about
  2.3 s, so only `doctor` calls it.)
- `device` — the selected unit name, and how it was selected (`-C`,
  `--device`, `TTT_DEVICE`, or the only one known).
- `hardware` — `device_model_name`, `device_model_version` and `sn` from
  `/api/v1/sys/device_info`. A failure of that route prints "unreadable" and
  does not fail `doctor`.

One more line: `key` — the key source, and for a cache its age.

## Ctrl-C

- `tiinylib` sets `sys.excepthook` at import. For `KeyboardInterrupt` it
  prints nothing and exits 130. `finally` blocks and context managers still
  run, so a `-R` give-back still happens.
- The helpers that do not import `tiinylib` first get the same hook from a
  two-line shared module.
- `bin/ttt` gets `trap 'exit 130' INT` so a pipeline of ttt's own children
  ends quietly, with temporary files removed by the existing traps.
- `BrokenPipeError` (for `ttt … | head`) gets the same treatment, exit 141.

## Many inputs

Owner, 2026-12-23: `--file` is one file as one input, and repeatable;
`--batch` is one input per line, with `--batch-format` to parse it.

- `ttt classify "question?" TEXT [TEXT …]`
- `--text T`, repeatable: one item each.
- `--file F`, repeatable: the whole file is one item, as today. `-` is stdin.
- `--batch F`: each non-empty line of F is an item. `-` is stdin.
- `--batch-format lines|jsonl|yaml`: `lines` is the default.
  - `jsonl`: each line is a JSON string, or a JSON object whose `text` field
    is the item. A line that does not parse is an error before any request:
    exit 2, with the line number.
  - `yaml` (owner, 2026-12-23): the batch is a stream of documents. A line
    that is exactly `---` ends one item and starts the next. Each item is the
    text between two such lines, with its line breaks kept and the blank
    lines at its ends removed. An empty document is skipped. Call of the
    designer: ttt splits the stream and does not parse YAML, because Python
    has no YAML reader in its standard library. So an item is plain text.
  - CSV waits for a need.
- A pipe with no item given is one text, as today.
- Items add up in the order: `--text`, `--file`, `--batch`, positionals.
- Stdin can be named once. A second `-` is an error, exit 2.
- **Single form:** exactly one item and no `--batch`. The output is the same
  as today, byte for byte, with and without `--json`. No existing script
  breaks.
- **List form:** every other case, also a `--batch` of one item, so the
  format does not change with the length of a batch. One line per item,
  `answer<TAB>label`, flushed as it is made. The label is the path for a
  `--file` item and the text for the others, with tabs and newlines shown as
  spaces. With `--json`: one JSON object per line, with `"input"` (the text)
  and, for a `--file` item, `"file"` (the path).
- The model loads once. Requests go one at a time under one lock.
- A failure of one item (the device answers, but refuses that request) prints
  `ERROR<TAB>label` to stdout and the cause to stderr, also under `-q`. The
  others still run. The exit status is 1.
- A failure of the device (no answer, a refused key, locked data, no model)
  stops the run at once with the usual error and status 1. Lines already
  printed stay. The same is true for Ctrl-C, with status 130.

## Left to the builder

- The names of internal functions and the layout of the completion table.
- Which imports move, guided by measurement.
- The order of work. A suggested split: key cache; trim; quiet/verbose;
  Ctrl-C; doctor; lists; completion; many inputs.

## Risks

- The key cache is new secret handling. A reviewer must read the read and
  write paths line by line; the tests must cover a symlink, a wrong owner, a
  wide mode and a missing runtime directory.
- Sorting about 100 stderr lines into notice, warning or error is judgment. A line sorted
  wrong either leaks under `-q` or hides a cause.
- Nothing here was tried on a real device except the timings above.
