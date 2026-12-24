# Model change records (`--why`, `ttt changes`) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** ttt records who changes a model on the device, and why, and prints a change log that a watcher writes.

**Architecture:** One new module, `bin/tiinychanges.py`, appends one JSON line (a "claim") before ttt changes a model. `bin/tiinylib.py` calls it in the two places where every change passes: `Device._verb` (ttt's own start and stop) and `exec_vendor` (the vendor CLI). `ttt changes` reads a separate log file. A watcher outside this repo writes that file; without one, `ttt changes` says so.

**Tech Stack:** bash (`bin/ttt`), Python 3 standard library, plain test scripts against `tests/fakedevice.py`.

**Spec:** the model change log design, approved by Teague on 2026-12-23 (kept outside this public repository). This plan covers its step 2 and the reader from step 1.

## Global Constraints

- Off by default. With no `TTT_CHANGES_DIR` (environment or the ttt config file), ttt writes nothing and starts no extra process.
- A failed write prints one warning on stderr and never changes the exit code or stops the command.
- No key, prompt text or full command line in a claim.
- Everything after the word `tiiny` belongs to the vendor CLI. `--why` goes before it.
- Public repository: no unit name, host name or address in code, tests, docs or PR text.
- Tests first, seen failing, committed alone.

## Rulings in this plan

1. **One claim, written before the change.** The design says "before and after". `exec_vendor` replaces the process, so there is no "after" without a new wrapper around the vendor's terminal program. The watcher supplies the "after": it sees the change itself.
2. **One claims file for each host** (`claims/<host>.jsonl`), because several hosts can share the folder over NFS, where appends from two hosts can overwrite each other.

## Review Focus

- `TTT_CHANGES_DIR` points to a folder that is gone, read-only or on a dead mount: the command still runs. (A hung NFS mount can still block; the docs say so.)
- `--why` with a newline, quotes or 10,000 characters: one valid JSON line, cut at 200 characters.
- Two commands write at the same time on one host: two whole lines.
- A half-written or foreign line in the log: `ttt changes` skips it, counts it, and prints the rest.
- `ttt tiiny download --help`, `ttt tiiny rm` with no model, `ttt tiiny ls`: no claim.

---

### Task 1: Write a claim

**Files:** Create `bin/tiinychanges.py`. Modify `bin/tiinylib.py` (`Device._verb`, `exec_vendor` and its callers), `bin/ttt` (global flags). Test: `tests/test_changes.py`.

**Interfaces:**
- Produces: `claim(action: str, model: str, unit: str, addr: str) -> None`. It never raises.
- Produces: `vendor_change(args: list[str]) -> list[tuple[str, str]]`, the `(action, model)` pairs of a vendor command line. Actions: `load`, `unload`, `download`, `delete`. `rm` gives `delete`; `unload --all` gives `("unload", "*")`. Several models give several pairs. Flags are skipped. `-h` or `--help` gives `[]`.
- Claim line, in this key order: `v` (1), `id` (uuid4 hex), `t` (epoch seconds, float), `unit`, `addr`, `action`, `model`, `who`, `why`, `session`, `job`, `host`, `tool` (`"ttt"`).
- `who`: `TTT_CALLER`, else `claude@<first 8 of CLAUDE_CODE_SESSION_ID>`, else the login name. `session`: `CLAUDE_CODE_SESSION_ID` or `""`. `job`: `SLURM_JOB_ID` or `""`. `why`: `TTT_WHY` or `""`.
- `bin/ttt`: `--why TEXT` and `--why=TEXT` set `TTT_WHY`, before the command or after it, but not after `tiiny`.

- [ ] **Step 1: Write the failing tests** in `tests/test_changes.py`, on the `Home` and `FakeDevice` harness as `tests/test_model_state.py` does. Each case reads the claims file back with `json.loads` on each line:

| Case | Command | Expected |
|---|---|---|
| off | `ttt unload CHAT`, no `TTT_CHANGES_DIR` | no file is made |
| own start | `ttt embed x`, `EMB` not loaded | one claim: `load`, `EMB` |
| already loaded | `ttt embed x`, `EMB` loaded | no claim |
| restore | `ttt -R embed x` on a full unit | `load EMB`, then `unload EMB`, then `load CHAT` |
| vendor delete | `ttt --why "clean-up" tiiny rm CHAT` | one claim: `delete`, `CHAT`, why `clean-up`; the vendor stub's argv has no `--why` |
| vendor flag | `ttt tiiny rm CHAT --why x` | the vendor stub gets `--why x`; the claim's `why` is `""` |
| read only | `ttt tiiny ls`, `ttt tiiny rm --help`, `ttt tiiny rm` | no claim |
| who | `CLAUDE_CODE_SESSION_ID=0123456789abcdef` | `who` is `claude@01234567`; with `TTT_CALLER=night-job` it is `night-job` |
| hostile why | `--why $'a\nb"' + "x" * 10000` | one line, `len(why) == 200` |
| no folder | `TTT_CHANGES_DIR` under a plain file | exit code as without it; stderr has one line that starts `ttt: could not record this change` |
| two at once | 20 `claim()` calls from 20 processes | 20 lines, each parses |

- [ ] **Step 2: Run and see them fail.** Run: `python3 tests/test_changes.py`. Expected: every case but `off`, `already loaded` and `read only` fails. Commit the tests alone.
- [ ] **Step 3: Write `bin/tiinychanges.py`.** One `os.write` of the whole line to a file opened with `O_APPEND | O_CREAT`, mode 0600, folder mode 0700.
- [ ] **Step 4: Call it.** `Device._verb` claims `load` for `start` and `unload` for `stop`. `exec_vendor(flags, args)` claims each pair of `vendor_change(args)` before `execvp`; its callers pass the unit's name and address. Add `--why` to `bin/ttt`, `bin/tiiny-help.py` and completion.
- [ ] **Step 5: Run** `python3 tests/test_changes.py`, then every `tests/test_*.py`. Expected: all pass. Commit.

### Task 2: `ttt changes`

**Files:** Create `tests/fixtures/changes.jsonl`. Modify `bin/tiinychanges.py`, `bin/ttt`, `bin/tiiny-help.py`, `docs/manual.md`. Test: `tests/test_changes.py`.

**Interfaces:**
- Consumes: `$TTT_CHANGES_DIR/changes.jsonl`, one record a line: `v`, `unit`, `model`, `event` (`loaded`, `dropped`, `downloaded`, `deleted`, `updated`, `claimed-not-seen`, `no-answer`, `back`), `at` (ISO 8601), `not_before` (ISO 8601 or absent), `who`, `how`, `why`, `match` (`claimed`, `consistent`, `weak`, `made-room`, `none`, `no-log`), `default_after`.
- Produces: `ttt [-C UNIT] changes [-n N] [--json]`. Default 20, newest last. Columns: time, unit, event, model, who, why. `match` `none` prints `unexplained` as who, and `no-log` prints `log not available`; `consistent` and `weak` print `who?`. `--json` prints the records as they are.

- [ ] **Step 1: Write the failing tests:** default and `-n 2`; `-C UNIT` filters by unit and needs no device; an `unexplained` record; a `consistent` record ends in `?`; a broken line is skipped and stderr says `1 line could not be read`; an escape sequence in a model name is not printed raw; no `TTT_CHANGES_DIR` gives exit 2 and names the setting; the folder without a log gives exit 3 and says that a watcher writes it.
- [ ] **Step 2: Run and see them fail.** Commit the tests alone.
- [ ] **Step 3: Implement `show(argv) -> int`** in `bin/tiinychanges.py` and the `changes` arm in `bin/ttt`. Use `tiinylib.printable` on all text from the file.
- [ ] **Step 4: Document** `TTT_CHANGES_DIR`, `TTT_CALLER`, `--why`, `ttt changes` and the record format in `docs/manual.md`.
- [ ] **Step 5: Run** every `tests/test_*.py`. Expected: all pass. Commit.
