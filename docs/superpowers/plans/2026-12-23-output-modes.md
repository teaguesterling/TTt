# Output Modes Implementation Plan (plan A of the vocabulary design)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `ttt dialog` can show a laid-out answer (`--as rich`) in zenity, a terminal, a browser page or a tkinter window (`--via`), and works with no zenity. `ttt image` can show or open the picture (`--via`, `--open`) and write it to stdout (`--out -`).

**Architecture:** One new helper, `bin/tiiny-show.py`, holds everything about showing: layout, HTML, windows, picture viewers. `bin/ttt` parses three new flags (`--as`, `--via`, `--open`) in its command flag parser, checks their values, and calls the helper. The answer and the picture path keep going to stdout exactly as today.

**Tech Stack:** bash; Python 3 standard library. Optional and found at run time: `duckeye`, the Python modules `rich`, `markdown`, `tkinter`; the programs `zenity`, `xdg-open`, `chafa`, `jp2a`, `img2sixel`. Tests are plain scripts against `tests/fakedevice.py`, with stub programs on PATH.

**Spec:** `docs/superpowers/specs/2026-12-23-cli-vocabulary-design.md`, sections "Output modes: `dialog`" and "Output modes: `image`".

## Global Constraints

- No flag that exists today changes its spelling or meaning.
- Without the new flags, `dialog`, `prompt` and `image` print byte for byte what they print today, on stdout and on stderr.
- The answer of `dialog` goes to stdout as the model wrote it, in every mode, when stdout is not a terminal. One exception, for a person who reads the terminal: with `--as rich --via terminal` and stdout a terminal, stdout gets the layout in place of the raw answer.
- The default never opens a browser and never fails for a missing viewer. Only an explicit `--via` that cannot work is an error: exit 3, and the message names the missing program or package.
- A wrong value for `--as` or `--via` is exit 2, and the message lists the values for that command.
- No new required dependency. No Python image library.
- Notices go through `note()` (hidden by `-q`); warnings and errors do not.
- The HTML file goes in `$XDG_RUNTIME_DIR/ttt/` (else a `mkdtemp` directory), directory 0700, file 0600, and the answer is escaped when no converter is used.
- Golden rule: tests first, seen failing, committed alone; then the implementation. An existing test that pins changed text moves in its own commit.
- Help (`bin/tiiny-help.py`), `usage()` and `docs/manual.md` change in the task that changes the behaviour. Completion reads the help table, so new flags complete without more code; the value lists for `--as` and `--via` go in `PICKS` by command.

## Review Focus

1. An answer that holds HTML (`<script>alert(1)</script>`): the browser page must show it as text when no converter runs, and a converter's output must not carry a live `<script>`.
2. `duckeye` (or `rich`) is present and fails, or prints nothing: the person still sees the answer, as written, with one notice.
3. `ttt dialog --as rich "q" | cat`: stdout holds the raw answer only, never laid-out text or colour codes.
4. No display: the default uses the terminal and exits 0; `--via zenity` is exit 3.
5. `ttt image "x" --out -` with stdout on a terminal: refused (exit 2) before the device is asked; no PNG bytes on a terminal.

---

### Task 1: The show helper: layout and HTML

**Files:**
- Create: `bin/tiiny-show.py`
- Test: `tests/test_output_modes.py` (new; groups as in `tests/test_cli_polish.py`, with `GROUPS`)

**Interfaces:**
- Produces, as functions in `tiiny-show.py`:
  - `layout(text: str, colour: bool, width: int = 100) -> tuple[str, str]` returns the laid-out text and the engine name: `"duckeye"`, `"rich"` or `"none"`. `"none"` returns `text` unchanged.
  - `to_html(text: str) -> tuple[str, str]` returns a full HTML document and the engine: `"duckeye"`, `"markdown"` or `"pre"`.
  - `html_file(text: str) -> str` writes the document and returns its path.
- Produces, as a command line (bash calls these): `tiiny-show.py layout [--colour]` and `tiiny-show.py html`, both reading the text on stdin. `layout` prints the text; `html` prints the path. Both print `engine=NAME` as the first line on stderr only when `TTT_VERBOSE=1`.

- [ ] **Step 1: Write the failing tests** (group `layout`). Stubs: a `duckeye` on PATH that records its arguments and prints a fixed layout with colour codes; a second home with no `duckeye`.
  - with the stub: `layout` output has no `\x1b[` when `colour` is off, and has it when on; the stub was called with `-f md -t ansi`.
  - the stub exits 1: output equals the input, and stderr has one notice.
  - the stub prints nothing: the same.
  - no `duckeye`: the engine is `rich` when `import rich` works in the test's Python, else `none` (the case reads which).
  - `html` with no converter (the test hides `duckeye` and runs with `python3 -S -I`-style isolation that the builder chooses so `markdown` is not importable): the input `<script>alert(1)</script>` appears as `&lt;script&gt;` and the document has a `<pre>`.
  - `html` with the `duckeye` stub printing `<p>ok</p><script>x</script>`: the document has no `<script`.
  - the file is mode 0600 in a 0700 directory under `$XDG_RUNTIME_DIR/ttt/`.
- [ ] **Step 2: Run** `python3 tests/test_output_modes.py layout`. Expected: every case fails, "No such file" for `tiiny-show.py`.
- [ ] **Step 3: Commit the tests.**
- [ ] **Step 4: Implement.** `duckeye` is found with `shutil.which`, run with a 20 s timeout, text on stdin. Colour codes are removed with one regular expression for CSI sequences. From a converter's HTML, remove `<script>…</script>` and `on*=` attributes; this is a guard for a local page, not a sanitiser, and a comment says so. The page has a small inline style (system font, max width, `pre` scroll) and no script.
- [ ] **Step 5: Run the group.** Expected: all pass.
- [ ] **Step 6: Commit.**

### Task 2: `dialog --as` and `--via`

**Files:**
- Modify: `bin/ttt` (command flag parser; the `prompt|dialog` arm), `bin/tiiny-show.py`, `bin/tiiny-help.py`, `docs/manual.md`
- Test: `tests/test_output_modes.py` (group `dialog`)

**Interfaces:**
- Consumes: `layout`, `html_file` from Task 1.
- Produces: in `tiiny-show.py`, `tk_text(title: str, text: str) -> None`, `tk_entry(title: str, label: str) -> str | None`, and the commands `tiiny-show.py tk-text --title T` (text on stdin) and `tiiny-show.py tk-entry --label L` (prints the entry; exit 1 on cancel). In `bin/ttt`: variables `AS_ARG`, `VIA_ARG`; function `dialog_via()` that prints the resolved place: the explicit value, else `zenity` when there is a display and zenity, else `terminal`.

Behaviour to build:

| Case | Result |
|---|---|
| no new flag | as today, byte for byte (zenity window with the raw answer, or the "using text instead" notice) |
| `--as rich`, via `zenity` | `zenity --text-info --font=monospace` gets `layout(colour=False)` |
| `--as rich`, via `terminal` | stdout gets the raw answer; when stderr is a terminal, stderr gets `layout(colour=True)` after a blank line. When stdout is a terminal too, the raw answer is not printed twice: only the layout is shown, on stdout |
| `--via browser` | `xdg-open` gets the path from `html_file`; with `--as plain` the page is the `<pre>` form |
| `--via tk` | `tk-text`; with `--as rich` it gets `layout(colour=False)` and a monospace font |
| the entry (no text given, stdin a terminal) | zenity entry for `zenity`; `tk-entry` for `tk`; `read -r` on `/dev/tty` with the prompt on stderr for `terminal` and `browser` |
| `--via zenity` with no zenity or no display; `--via tk` with no `tkinter`; `--via browser` with no `xdg-open` | exit 3, names what is missing (`python3-tk` for tk) |
| `--as`/`--via` on `prompt` without `--dialog` | exit 2: "these flags are for ttt dialog" |

- [ ] **Step 1: Write the failing tests.** Stub `zenity`, `xdg-open` and `duckeye` record arguments and stdin. Cases: one for each table row; the pinning case (no new flag, `DISPLAY=:0`, zenity stub: same stdout, stderr and zenity arguments as on the commit before this task, captured into the test as literals); Review Focus 3 and 4; wrong value is exit 2 and lists `plain rich` or `zenity terminal browser tk`; `-q` hides the "using text instead" notice and keeps exit-3 messages. The tk cases run only when `import tkinter` works; else they are counted as skipped and one case checks the exit-3 message.
- [ ] **Step 2: Run** the group. Expected: the new-flag cases fail (the flags fall into the text today); the pinning case passes.
- [ ] **Step 3: Commit the tests.**
- [ ] **Step 4: Implement.** Parse `--as V`, `--as=V`, `--via V`, `--via=V` in the command flag parser. Check values where the command is known.
- [ ] **Step 5: Run the group, then every test file.** Expected: all pass, except `tests/test_music_port.py` (port-80 bind, known).
- [ ] **Step 6: Help and manual.** `dialog` entry: `--as plain|rich`, `--via zenity|terminal|browser|tk`; drop "Needs zenity". `PICKS` for completion. Manual: a section "Dialog: how the answer is shown", with the table above in words and one real transcript of `--via terminal`.
- [ ] **Step 7: Commit.**

### Task 3: `image --via`, `--open`, `--out -`

**Files:**
- Modify: `bin/ttt` (the `image` arm; flag `--open`), `bin/tiiny-show.py`, `bin/tiiny-help.py`, `docs/manual.md`
- Test: `tests/test_output_modes.py` (group `image`; reuse `vendor_painter` and the setup of `image_run` in `tests/test_2b_fix.py`)

**Interfaces:**
- Produces: `tiiny-show.py image --via NAME FILE` (exit 3 when the viewer is missing), and `image_via(explicit: str, out_tty: bool, err_tty: bool) -> str` in it.

Behaviour to build:

| Case | Result |
|---|---|
| no new flag, not on a terminal | as today, byte for byte: the path on stdout |
| no new flag, stdout and stderr both terminals | `chafa` when on PATH, else `file` |
| `--via chafa` | `chafa FILE`, its output on stderr; the path still on stdout |
| `--via jp2a` | `jp2a --colors FILE` on stderr |
| `--via sixel` | `chafa -f sixels FILE` when chafa exists, else `img2sixel FILE` |
| `--via open`, or `--open` | `xdg-open FILE`, started and not waited for; `--open` can go with another `--via` |
| `--via file` | nothing shown |
| `--out -` | the PNG bytes on stdout, no path printed, nothing shown; the temporary file is removed |
| `--out -` with stdout a terminal | exit 2 before any device request |
| a named viewer is missing | exit 3 before any device request; names it |
| the viewer fails after the picture is written | exit 0, one warning; the path is still printed |

- [ ] **Step 1: Write the failing tests.** Stub `chafa`, `jp2a`, `img2sixel`, `xdg-open`. One case for each row. The two terminal rows run `ttt` under a pseudo-terminal (`pty.openpty` for stdout and stderr). "Before any device request" is checked with `dev.requests` and the vendor stub's record.
- [ ] **Step 2: Run** the group. Expected: new-flag cases fail; the pinning case passes.
- [ ] **Step 3: Commit the tests.**
- [ ] **Step 4: Implement.** The viewer check and the terminal check for `--out -` go before `resolve_model`. The picture is shown after `finish()` and after the model give-back, outside the device lock.
- [ ] **Step 5: Run the group, then every test file.**
- [ ] **Step 6: Help and manual.** `image` entry: `--via chafa|jp2a|sixel|open|file`, `--open`, and `--out` says `-` is stdout. Manual: "Image: see the picture", with the default rule in one sentence.
- [ ] **Step 7: Commit.**

### Task 4: Try it on the real unit and record it

**Files:**
- Modify: `docs/manual.md` (transcripts only)

- [ ] **Step 1:** On the workstation with the unit, run `ttt -R dialog --as rich --via terminal "three tips for sharpening a knife, as a short list"` and `ttt -R image "a red apple" --via chafa --out <scratch>/apple.png`. `-R` gives back what was loaded; check the loaded set before and after with `ttt state`, and unload by hand anything that stayed.
- [ ] **Step 2:** Put the two transcripts in the manual sections of Tasks 2 and 3 (the picture as "[picture shown here]").
- [ ] **Step 3: Commit.** If the unit is not reachable, do not invent a transcript: say so in the ledger and in the final message.
