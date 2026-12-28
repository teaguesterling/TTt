# `ttt tutorial`: a guided pager over the tutorial

Date: 2026-12-28. Status: for approval. Design only: no code and no tests are in this change.

Claims are marked **M** (measured, with the file or line) or **I** (inferred).

## Situation, task, result

**Situation.** `docs/tutorial.md` has 14 steps. A reader copies commands from the page into a shell. Nothing keeps their place. `examples/mock-device.py` gives a reader a fake device. There is no `ttt tutorial` command. (M: `rg tutorial bin/` finds nothing.)

**Task.** Design `ttt tutorial`: a pager over `docs/tutorial.md` with a saved position. The reader types the real commands in their own shell. The tutorial shows them one step at a time.

**Result.** The commands below, the files that change, the tests, and seven decisions for Teague.

## Scope

Teague's words, 2026-12-28: "forget the logs now; maybe just `ttt tutorial [next|prev|explain|restart]`".

- The tutorial does **not** check logs, shell history or command output. It does not watch the reader. (M: it follows from the words above.)
- It prints. It saves one number. It is not a replay of canned output.
- It says on the screen that it checks nothing (see "Screen").

## Commands

| Command | Does |
|---|---|
| `ttt tutorial` | First run: say what this is, then show step 1. Later: show the current step again. |
| `ttt tutorial next` | Save the next step as the position, then show it. At the last step: say so, and point to `restart` and the manual. |
| `ttt tutorial prev` | The same, one step back. At step 1: say so. |
| `ttt tutorial explain` | Show what the current step's command does and why (see "Explain"). |
| `ttt tutorial restart` | Set the position to step 1 and show it. |
| `ttt tutorial --mock` | Start the mock device shell with the tutorial in it (see "`--mock`"). |
| `ttt tn` | The alias of `next` (see "Alias"). |

A reader may type a step number: `ttt tutorial 7` shows step 7 and saves it. This is not a new command word. It costs about four lines, and a reader who returns on another day needs it. (I)

I propose no other subcommand. `status` is not needed: `ttt tutorial` with no word already shows the current step and its number.

## Position

- **Where.** One file, `$XDG_STATE_HOME/ttt/tutorial`. (M: `bin/tiinythread.py:83` `state_dir()` returns `$XDG_STATE_HOME/ttt`, or `~/.local/state/ttt`. `bin/tiinylib.py:894` uses the same root for the model sets.) The code reuses `tiinythread.own_dir` (`bin/tiinythread.py:88`), which makes the folder with mode 0700 and checks the owner.
- **What.** Two lines of text: the step number, and the step's title. The title lets the pager find the step again if the page is revised and the steps move. If the title at that number differs, the pager looks for the title. If it finds none, it keeps the number and says so. (I)
- **No unit in it.** The position is the reader's, not a unit's. The tutorial runs on any unit, so a different unit changes nothing. (I)
- **Skip, repeat.** `ttt tutorial 9` skips ahead. `next` after it goes to 10. A repeat of `next` at the same step is not possible: each `next` moves. `ttt tutorial` shows the step again. (I)
- **Reset.** `restart`. Deleting the file does the same.
- **Concurrency.** Two terminals share one file, and the last write wins. This is enough for one reader. (I)
- **A step needs files of earlier steps.** Step 7 uses `notes.md` (step 4) and the template `tldr` (step 5). Step 9 makes `recipe`. Step 13 uses the agent `terse` (step 6). (M: `docs/tutorial.md` command blocks.) If a reader skips ahead, those files are missing and the command fails. The screen shows a short line "this step uses `tldr` from step 5" where the step names such a file. The pager finds it with one fixed list in the code, or the doc revision adds a marker. See decision 5.

## Steps come from the markdown

**Recommendation: parse `docs/tutorial.md` at run time.** One source of truth. A change of the page is a change of the tutorial.

**How regular is the page? (M, measured 2026-12-28 on origin/main `2f63eff`.)**

- 14 headings of the form `## N. Title`, in order. One more `## ` heading, "Where to go next", ends the steps. The text before step 1 (lines 1-33) is the introduction.
- Three kinds of fence only: `bash` (commands), `text` (output), and the bare closing fence. 95 fence lines, no other info string. No `###` heading, no table inside a step, no HTML.
- In 13 of 14 steps, prose comes first, and then a `bash` block. Step 8 has no block: it says that `-M` needs `fastmcp` and points to the manual.
- Step size: 6 to 54 lines, except step 13 with 198 lines and 19 command blocks.
- Step size without the `text` blocks: 6 to 23 lines, except step 13 with 90 lines.
- The page uses a relative link in 5 steps, for example `manual.md#tools-m-and-an-mcp-file`. A terminal cannot follow it. The pager rewrites `](x.md#a)` to `(docs/x.md, section a)`. (I)
- 16 `[stderr]` or `[exit N]` markers in the output blocks. They are plain text and need no rule.

**The cost of the other way.** A separate data file next to the page (one entry per step, with the commands) gives the pager exact fields. It needs a test that the file and the page agree. It also means two places to edit. The page is regular enough that this cost buys nothing now. (I)

**Where the page is, and the package.** The pager reads `$HERE/../docs/tutorial.md`. `packaging/build-deb.sh` line 18 leaves out `docs/`, `tests/`, and the mock script (`pathspec=(bin share examples/duckeye-card.md)`, line 42). (M) So in a deb install `ttt tutorial` has no page. Decision 2 asks whether to ship `docs/tutorial.md` in the deb. If not, `ttt tutorial` prints "the tutorial page is not in this install; it is at <URL>" and exits 3 ("something missing" in `usage`). (I)

## Screen

One step shows:

```text
Step 7 of 14: Work through many inputs
<the page's prose and command blocks of the step>

Nothing here checks what you ran. Run the commands in this shell, then:
  ttt tn       next step          ttt tutorial explain   what this does
  ttt tutorial prev   back        ttt tutorial restart   start again
```

- **Unit of a screen: one step.** The screen holds the prose and the `bash` blocks. It holds no `text` block. The output blocks go to `explain`. Reason: a reader runs the command and sees their own output. The page output is from the mock and may differ on a unit (the page says so). (I)
- **Step 13 has 90 lines** after this cut. This is long but readable. Recommend the doc revision adds `###` sub-headings to step 13, and the pager treats a `###` as a page of its own. The pager then needs no change. This is for the docs task, not for this feature. (I)
- **`next` when the reader did not run the step.** Nothing is checked, and `next` moves anyway. The screen says so in its last lines (above). The first `ttt tutorial` also says it once, in plain words: "This tutorial does not check what you do. It keeps your place." (M: the wording is the design; Teague asked for no checks.)
- **Colour and width.** Plain text. No colour code when stdout is not a terminal. No pager program: the reader's terminal scrolls. (I)

## Explain

**Recommendation: `explain` shows the page, not new text.** For the current step it prints:

1. the prose that comes after the first command block, and
2. the `text` output blocks of the step, under the line "Sample output (from the mock device; yours differs on a unit):".

Why: all 14 steps already explain themselves in this prose, and the page then has one author and one place to fix. (M: `docs/tutorial.md`.)

For step 8 (no block), `explain` prints the whole step.

**What is not in version 1.** A line-by-line "what this flag does" is the manual's job. `explain` ends with "More: `ttt <command> --help`" for the first `ttt` command of the step. (I) The pager gets the command word from the first `bash` line that starts with `ttt `.

## May the tutorial run a command for the reader?

**Recommendation: no. It only shows the command.** (Decision 3.)

- The reader learns by typing it in their own shell. Teague asked for "your own CLI".
- A run from the pager adds a code path that executes text from a markdown file. That is a risk: step 13 has `export`, `cat >` and `grep` lines that change the shell and the files in the folder.
- A reader who wants a run can copy the block. The page says that blocks copy whole. (M: `docs/tutorial.md` line 28.)

If Teague wants it, the smallest form is `ttt tutorial run`: it prints the commands, asks "run them here? [y/N]", and runs them in a child `bash`. A `cd` or `export` would not reach the reader's shell, so the form is weak. This is why I advise against it.

## `--mock`

`examples/mock-device.py` takes either no argument (it starts `bash`) or a command (it runs it and stops). (M: lines 4-5, 145-149.) It gives that shell a throwaway home, a config folder, a **state folder** and a `tiiny` stand-in. (M: lines 110-122.) The exit removes the folder.

**Recommendation:** `ttt tutorial --mock` runs

```bash
python3 "$HERE/../examples/mock-device.py" bash -c 'ttt tutorial; exec bash'
```

- The mock script does not change.
- The shell prints step 1, then stays open as an interactive shell with the `(ttt mock)` prompt (M: `.bashrc` line 116).
- `ttt tutorial next` inside the shell works as on a unit.
- **The position lives in the throwaway state folder, so `exit` deletes it.** This is correct: the mock also deletes the files that steps 4, 5, 6 and 9 make (`notes.md`, `tldr`, `terse`, `recipe`). A position that outlived the mock would point at step 7 in a shell without `tldr`, and step 7 would fail. (M: the mock's cleanup, `examples/mock-device.py` lines 163-167.)
- The mock keeps no log a reader can see. Its request list is in memory (`tests/fakedevice.py` line 71). The tutorial does not need it.
- `--mock` inside a mock shell does nothing new: if `TIINY_HOST` already points at a loopback mock, `ttt tutorial --mock` is the same as `ttt tutorial`. (I)

**Limit.** The mock script needs `tests/test_chat.py` (line 27 of the script), so `--mock` works in a git checkout only. The deb leaves out `tests/` and `examples/mock-device.py`. (M) Without the file, `--mock` prints "the mock device is in the git checkout only" and exits 3.

## Alias

**Recommendation: `ttt tn`, one dispatch line.** `tn` is for "tutorial next". An unknown command word is an error today (M: `bin/ttt:2392`, `unknown command`, exit 2), so no ttt command or vendor `tiiny` word uses `tn`. (M: `tiiny --help` lists no `tn`; `tiiny` itself is the stand-in or the vendor CLI on this machine.) `ttt tutorial n` also works, because the pager takes a unique prefix of its own words: `n`, `p`, `e`, `r`. (I)

Not chosen:

- A shell function such as `ttn`. It needs the reader to edit a shell file. The deb cannot do that. The manual may show one line for a reader who wants it: `ttn() { ttt tutorial next; }`. No command called `ttn` or `tn` exists on this machine. (M: `type` in the mock shell, `probe2.out`.)
- A top-level `ttt next`. The word is too general for a CLI that may grow.

## Fit: files that change

| File | Change | Size (I) |
|---|---|---|
| `bin/tiiny-tutorial.py` (new) | read the page, split it into steps, hold the position, print | about 150 lines |
| `bin/ttt` | two lines near line 29, beside `completion)`: `tutorial\|tn) exec "$PY" "$HERE/tiiny-tutorial.py" "$@"`. It goes before the device and flag code, so the tutorial needs no unit and no key. | 3 lines |
| `bin/tiiny-help.py` | an entry in the command table (near line 349, `doctor`), and the words for completion (`complete`, line 553) | about 15 lines |
| `docs/manual.md` | a short section; README line 144 says "Eleven short steps", which is wrong (14 steps), so fix it with this change | about 20 lines |
| `docs/tutorial.md` | one sentence in the introduction: "`ttt tutorial` shows these steps one at a time" | 1 line |
| `packaging/build-deb.sh` | only if decision 2 is yes: add `docs/tutorial.md` | 1 line |
| `tests/test_tutorial.py` (new) | below | about 120 lines |

`bin/config-keys.tsv` does not change: the tutorial has no setting. (I)

The two other open changes touch the same docs: PR 57 (text options) and the revision of the tutorial after it. This feature reads the page and does not edit its steps. The only edit is one sentence in the introduction, and that edit can wait until after the revision. (I)

## Tests

The tests use the fake device and `Reader`-style hermetic homes of `tests/test_mock_device.py` (decoy `$HOME`, own `TMPDIR`). Each test must fail on base: on base `ttt tutorial` is `unknown command` with exit 2.

1. `ttt tutorial` prints step 1 and exits 0. On base: exit 2.
2. `ttt tutorial next` then `ttt tutorial` shows step 2: the position is kept between runs. On base: exit 2.
3. `prev` at step 1 says it is the first step and does not go below 1.
4. `next` at step 14 says it is the last step and does not go above 14.
5. `restart` after `next` shows step 1.
6. `ttt tutorial 9` shows step 9. `ttt tutorial 99` exits 2 and keeps the old position.
7. The position file is in `$XDG_STATE_HOME/ttt`, mode 0600, in a 0700 folder. It holds no command text and no prompt text.
8. A page with the step titles changed: the pager finds the step by title, and says so if it cannot.
9. The screen says that nothing is checked (a line with "does not check").
10. The screen of a step holds its `bash` blocks and no `text` block. `explain` holds the `text` block and the prose after the first command.
11. The step count of the pager equals the number of `## N.` headings of the real `docs/tutorial.md`. This test keeps page and code together.
12. Every `bash` block of the real page is shown whole by some step (no command is lost by the split).
13. `tn` and `tutorial n` equal `tutorial next`.
14. No device and no key needed: with `TIINY_HOST` unset and no vendor config, `ttt tutorial` exits 0.
15. `ttt tutorial --mock` starts the mock (use the mock's `COMMAND` form: `ttt tutorial --mock` under a test hook that replaces `bash` by `echo`), and the position file is in the throwaway state folder, not in the decoy home. It is gone after the exit.
16. Without `docs/tutorial.md` (a copy of `bin/` only): exit 3 with the message.
17. Help and completion: `ttt tutorial --help` works, and Tab completes `next prev explain restart`.

## Left out of version 1

- Any check of logs, history, output or files.
- Running a command for the reader.
- A progress bar, colour, or a pager program.
- `status`, `jump` and `list` commands. (`ttt tutorial N` covers a jump. A list is the page's contents.)
- A second tutorial, or a tutorial in another language.
- Several saved positions (one for each unit).
- Telling the reader which earlier file a step needs, by code. See decision 5.

## Decisions for Teague

| # | Decision | Recommendation |
|---|---|---|
| 1 | Alias for `next` | `ttt tn` (plus `ttt tutorial n`). A shell function is only in the manual. |
| 2 | Ship `docs/tutorial.md` in the deb? Without it, `ttt tutorial` works in a git checkout only. | Yes, one line in `build-deb.sh`. The mock stays checkout-only. |
| 3 | May the tutorial run a step's command for the reader? | No. It only shows the command. |
| 4 | Where do the steps come from? | Parse `docs/tutorial.md` at run time. |
| 5 | Steps that need a file of an earlier step (`tldr`, `notes.md`, `terse`, `recipe`) | Version 1 says nothing. The doc revision may add one line to those steps ("needs the template from step 5"). No code. |
| 6 | Step 13 has 90 lines on screen | Leave it. The doc revision adds `###` sub-headings later. |
| 7 | `ttt tutorial N` (jump by number) | Yes, in version 1. It is four lines. |

If Teague does not answer: version 1 follows the recommendations above.
