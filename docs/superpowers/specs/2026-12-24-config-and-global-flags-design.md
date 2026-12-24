# Config system and global flags: design

Date: 2026-12-24. Status: for Teague's approval. Author: Claude (TTt session).

## Intent

Two requests from Teague, 2026-12-24:

1. "`-m` should be short form of `--model` and should probably also not be verb specific but global. Maybe we can make others global too (eg `ttt -m qwen... prompt`)."
2. "We should have a config system now I suppose."

The why, as I read it (my reading, not his words): the flags of plan C are now the same on many commands, so their place on the line should not matter; and the defaults a person wants (a model, a volume, the tool limits) are spread over files that no command can read or write.

## What exists (measured on main b991518)

- Global flags, before or after the command: `-C`/`--device`, `-q`, `-v`, `-R`, `-A`/`--agent`, `--agent-list`.
- Parsed by each command: `--model`, `-T`, `--smart` and the rest. `-m` is not used anywhere.
- `ttt config add|default|remove` manages device names. It does not show or change settings.
- `ttt/config` in the config directory: `KEY=VALUE` lines with environment names (`TTT_VOLUME=60`). `bin/ttt` reads it in bash at each start; a value in the environment wins.
- Other stores: `ttt/devices.toml` (devices described by hand), `ttt/models` (model aliases), the vendor's `NAME.json` files, and a `ttt/tools` file that plan C stage C2 planned (not built; this design replaces it with `tools.` keys).

## Goals

- `-m` is `--model`. `-m`/`--model`, `--model-list`, `-T`/`--template` and `--smart` work before or after the command.
- One settings file with plain keys, general settings and settings for each device.
- `ttt config get|set|unset|list` reads and writes it, and `list` says where each value comes from.
- Every existing `TTT_` line and environment variable keeps its effect.

## Non-goals

- No change to `ttt/devices.toml`, `ttt/models` or the vendor files.
- woollama as a device (`-C woollama`) is not built here. The `device.NAME.` keys are the place it will use.
- No default agent or default template setting in this version (candidates for later).
- No secret in the file: ttt never writes a device key or a token there, and `set` takes known keys only.

## Anti-goals

- A slower start. The file is read in bash, with no Python start for it.
- A setting that changes a run in silence: a wrong key is reported, and `list` shows every source.

## Approaches

Teague chose in two dialogs on 2026-12-24.

Scope: "Same, plus settings for each device" (over one file with general settings only, and over commands on the old file).

File shape:

- **A, chosen: one flat file, a device prefix on the key.** `model = X`, `device.kitchen.model = Y`. The bash loop of today reads it with a small change. Cost: long keys, one growing file.
- B: one TOML file with a table for each device. Reads best. Bash cannot read it, so each start pays a Python start or needs a cache, and ttt must write TOML itself.
- C: one flat file for each device. Short files. More than one place to look.

## Design

### Global flags

- The global parser of `bin/ttt` takes `-m ID`, `--model ID`, `--model=ID`, `--model-list`, `-T NAME|FILE`, `--template NAME|FILE`, `--template=…` and `--smart` at any place on the line, as it takes `-A` now.
- A command that has no model refuses `-m` with exit 2, as today. The same for `-T` and `--smart`.
- After `--`, and after `ttt tiiny`, nothing is taken. `status`, `top` and `models` hand `-T` and `-m` to the vendor CLI as its own words.
- Known trait, kept: a global flag with a value takes the next word, whatever it is (`-C` and `-A` do this now).
- When stage C2 adds `-M`/`--mcp` and `--max-steps`, they are global too.

### The file

- Path: `ttt/config` in the config directory, as now (`TTT_CONFIG` names another).
- A line is `KEY = VALUE`, a comment that starts with `#`, or empty. Spaces around `=` are optional. Quotes around the value are removed. A value is one line.
- A general key: `model`, `volume`, `ocr.engine`. A device key: `device.NAME.KEY`, with the same KEY set. NAME is a device name as `ttt config add` takes it.
- `device.NAME.` keys apply when the run uses the device NAME: from `-C NAME`, `--device NAME`, `TTT_DEVICE`, or the `device` setting. With `-C FILE`, or the vendor login with no name, no device key applies.
- An old line `TTT_VOLUME=60` means the same as `volume = 60`. A key on two lines, in either form: the later line wins, with a warning (Teague, 2026-12-24; on main the first line wins).
- A key that ttt does not know: one warning on stderr with the line number, on each run, and the line has no effect. `-q` does not hide it (it is a warning).

### The order of values

Flag, then environment variable, then the device key, then the general key, then the built-in default.

For the chat model, the full order is: `-m`, the agent's `model:`, `--smart`, the `model` setting (device key, then general key), the command's role.

### The keys (first version)

| Key | Old name | Device key allowed |
|---|---|---|
| `device` | `TTT_DEVICE` | no |
| `model` | none (new; environment form `TTT_DEFAULT_MODEL`) | yes |
| `quiet`, `verbose`, `restore` | `TTT_QUIET`, `TTT_VERBOSE`, `TTT_RESTORE` | yes |
| `volume`, `voice`, `say.lang`, `opener` | `TTT_VOLUME`, `TTT_VOICE`, `TTT_SAY_LANG`, `TTT_OPENER` | yes |
| `timeout`, `load.timeout` | `TTT_TIMEOUT`, `TTT_LOAD_TIMEOUT` | yes |
| `ocr.engine`, `ocr.model` | `TTT_OCR_ENGINE`, `TTT_OCR_MODEL` | yes |
| `image.model`, `embed.model`, `tts.model`, `asr.model`, `rerank.model`, `music.model` | `TTT_IMAGE_MODEL` … `TTT_MUSIC_MODEL` | yes |
| `changes.dir` | `TTT_CHANGES_DIR` | yes |
| `tools.pass`, `tools.deny` (repeatable), `tools.max_steps`, `tools.chars`, `tools.timeout` | the `ttt/tools` file of plan C stage C2 | yes |

The `tools.` keys replace the planned `ttt/tools` file. Plan C stage C2 changes: `tool_config()` reads these keys, and no second file exists. The rules of that plan stay: the deny list always holds `TIINY_*`, `WOOLLAMA*`, `TTT_*`, `TL_*`; a repeated number key follows the duplicate rule of the file (the later line wins, with a warning); `tools.pass` and `tools.deny` may repeat.

### The commands

- `ttt config` alone lists the devices, as now. `add`, `default`, `remove` stay.
- `ttt config list`: every key that has a value, the value, and its source (`flag`, `environment`, `device NAME`, `file line N`, `default`). With `-C NAME` it shows what a run on that device gets.
- `ttt config get KEY`: the value that a run gets, on stdout; exit 1 when the key has no value.
- `ttt config set KEY VALUE`: writes the general line. `ttt -C NAME config set KEY VALUE` writes `device.NAME.KEY`. It replaces the line in place, in either form, and keeps every other line and comment. The write is atomic. An unknown key, or a value with a control character, is exit 2.
- `ttt config unset KEY`: removes the line (general, or the device's with `-C NAME`).
- `ttt config keys`: the known keys, one line of help each.
- None of these contacts a device, and none prints a key of a device.
- Help and Tab know the new words; Tab offers the key names after `get`, `set`, `unset`.

## Changes after the plan review (2026-12-24)

- The config file is trusted like a shell start file: a line with an environment name is exported, as today. Teague, 2026-12-24: open, but a short list of risky names (`PATH`, `LD_*`, `BASH_ENV`, `ENV`, `IFS`, `PYTHONPATH`, `PYTHONSTARTUP`) is not read and gives a warning.
- A key is checked as a name before bash uses it. A line such as `x[$(cmd)]=1` ran `cmd` on main; pull request 37 fixed that (merged, `35596be`).
- Only a name that is all upper-case is an environment name. `http_proxy=x` in the file stops being exported and gives a warning (plan ruling R10), because the setting keys are lower-case words and a wrong key must be reported.
- `ttt config default NAME` writes `device = NAME` and removes an old `TTT_DEVICE` line.
- The plan lists its rulings R1 to R10 against this text; the plan wins where they differ.

## Left to the builder

- How the bash reader holds the lines (one pass into an associative array, then the device keys over the general ones).
- The exact wording of messages.

## My calls, for Teague to veto

- `--smart` and `-T` become global with `-m`; `--json`, `--out`, `--voice` and the other flags stay with their commands.
- An unknown key in the file is a warning on each run, not an error.
- `model` gets the environment form `TTT_DEFAULT_MODEL`, because `TTT_CHAT_MODEL` is ttt's own and a value from the environment is dropped.
- No default `agent` or `template` setting yet.
- The order of work: this comes before stage C2 of plan C, because C2 would otherwise build the `ttt/tools` file and then lose it.
