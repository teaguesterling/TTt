# `ttt update`, `ttt install` and `ttt --version`

Date: 2026-12-29. Status: for approval. Design only: no code and no tests are in this change.

Claims are marked **M** (measured, with the file or line) or **I** (inferred).

## Situation, task, result

**Situation.** An install of `ttt` is a git checkout. A symlink, `~/.local/bin/ttt`, points to its `bin/ttt`. (M: `ls -l`.) To get new code, the owner runs `git fetch` and `git merge --ff-only` by hand. One checkout was 18 commits behind `main` and nothing said so. A Debian package also exists (`packaging/build-deb.sh`).

**Task.** Design three things: `ttt update`, `ttt install` and `ttt --version`.

**Result.** The commands, the safety rules, the files that change, the tests, and two decisions.

## Measured facts

| Fact | M or I |
|---|---|
| `bin/ttt:11` sets `HERE` to the folder of `readlink -f "${BASH_SOURCE[0]}"`. A symlink is followed. The checkout root is `HERE/..`. | M |
| `bin/ttt` has no `--version`. `ttt --version` falls to `bin/ttt:2583`: "unknown command", exit 2. | M |
| Exit codes in use: 0 ok, 1 failed, 2 usage, 3 missing part, 4 answer cut. No `exit 5` is in `bin/`. | M (`rg 'exit 5' bin/`) |
| `tutorial`, `tn`, `__complete` and `completion` leave early, by `exec "$PY" helper.py`, before any device or key is looked for (`bin/ttt:25-33`). | M |
| `VERSION` holds `0.1.0`. Only `packaging/build-deb.sh` and `tests/test_deb_build.py` read it. `ttt` does not. | M (`rg VERSION`, outside `docs/` and `launcher/`) |
| The package holds `bin`, `share`, `examples/duckeye-card.md` (`pathspec`, `build-deb.sh:42`). **It does not hold `VERSION`.** PR #66 adds `docs/tutorial.md`; it is open and is not on `main`. | M |
| The package version is `<VERSION>+git<UTC time>.<sha7>-1homelab1`, for example `0.1.0+git202612290000.8bb899e-1homelab1`. | M (`build-deb.sh:10`) |
| The remote is `git@github.com:<owner>/TTt`, an ssh URL. `git fetch origin` worked with no extra setup. The repository is public, so an https URL needs no credential. | M (fetch ran; the URL has no secret) |
| A global `core.hooksPath` is set. A `post-merge` hook there would run on a `git merge`. | M (`git config --get core.hooksPath` is not empty) |
| `ttt` writes nothing beside its own files (`build-deb.sh:15`). The package folder can be root-owned. | M |
| A script that git rewrites while bash reads it can break the read. A test of the inode (`ls -i` before and after a checkout) gave the same number, so it did not decide. | I |

The brief gave `0.3.1 (8bb899e)` as an example. The real file says `0.1.0`. The example is only a form.

## Terms

- **checkout install**: `ttt` runs from a git working tree.
- **package install**: `ttt` runs from the `.deb`. There is no `.git`.
- **behind**: `origin/main` has commits that `HEAD` lacks, and `HEAD` is an ancestor of `origin/main`.

## How `ttt` knows which install it is

One rule, used by all three commands. `ROOT` is `HERE/..`.

1. If `git -C ROOT rev-parse --show-toplevel` prints `ROOT`, it is a checkout install. (I: a copy of `ttt` inside another repository must not count as a checkout, so the printed folder must equal `ROOT`.)
2. Else, if `dpkg-query -W ttt` succeeds, it is a package install.
3. Else it is neither. `update` says so and exits 1.

This differs from the brief, which tests the path `/usr/lib/ttt`. A path test cannot run in the test suite, because a test cannot write under `/usr/lib`. The `dpkg-query` test can use a fake on `PATH`. (I)

## Commands

### Where the code lives

`update`, `install` and `--version` leave early, as `tutorial` does: `exec "$PY" "$HERE/tiiny-update.py" "$@"`, placed before the global-flag loop. They need no device, no key and no config. `exec` has a second use: bash stops reading `bin/ttt` before `update` rewrites it. (I: this removes the rewrite risk in the last row of the table.)

The helper is Python. It calls `git` as a child with an argument list, never through a shell.

### `ttt --version`

- Checkout install: `VERSION`, then the short sha: `0.1.0 (8bb899e)`. A tree with changes adds `-dirty`.
- Package install: the output of `dpkg-query -W -f '${Version}' ttt`: the package version.
- Neither: `VERSION` if the file exists, else `unknown`.
- One line, exit 0. `ttt -V` is not added.

The package version is read from `dpkg`, not from `VERSION`. Reason: the package does not hold `VERSION` (M). The other way is to add `VERSION` to `pathspec`. That changes the build script and its tests, for one word of output. Not recommended. (I)

### `ttt update` (checkout install)

1. Run `git fetch origin`, with a 60 second limit, `GIT_TERMINAL_PROMPT=0`, and no tags (`--no-tags`).
2. Compare `HEAD` and `origin/main`. Current: print `already current (8bb899e)`, exit 0.
3. Behind: run `git merge --ff-only origin/main`. Print `8bb899e -> 1a2b3c4`, then one line per new commit subject, oldest first. At most 20 lines. Then `... and N more`.
4. It changes only tracked files. It does not read or touch untracked files.

It refuses, prints one line with the reason and the remedy, and exits 1, when:

| Case | Test | Line |
|---|---|---|
| tracked files differ | `git status --porcelain --untracked-files=no` is not empty | `ttt update: tracked files have changes. Commit or restore them, then run it again.` |
| not a fast-forward | `HEAD` is not an ancestor of `origin/main` | `ttt update: this branch has commits that main lacks. Merge or rebase by hand.` |
| no `origin` | `git remote get-url origin` fails | `ttt update: this checkout has no remote named origin.` |
| no branch | `git symbolic-ref -q HEAD` fails | `ttt update: HEAD is not on a branch. Check out a branch first.` |
| fetch failed | `git fetch` exits not 0, or times out | `ttt update: fetch failed (git exit N). Check the network and the remote.` |
| not the owner | `ROOT` is not owned by the user who runs it | `ttt update: this checkout is not yours. Update it as its owner.` |

The fetch failure line does not repeat git's own text. A remote URL can hold a token, and git can print the URL. (I) With `-v`, `update` prints git's text, and the reader asks for that.

`update` never runs `reset`, `stash`, `clean`, `checkout -f` or `rebase`. It sets no timer. No other command calls it.

A checkout that is on a branch other than `main` and is behind `main` is moved by `merge --ff-only origin/main`. That is what the brief says. The line printed names the branch, so it is not silent. (I)

### `ttt update --check`

It fetches, then reports, and changes no file.

| Result | Line | Exit |
|---|---|---|
| current | `current (8bb899e)` | 0 |
| behind by N | `N commits behind origin/main` and the same subject lines as `update` | **5** |
| refused (any row of the table above) | the same line | 1 |

Exit 5 is new. It clashes with none of 0 to 4 (M). It means "a newer version exists". A script can run `ttt update --check` and branch on 5. (I) `--check` has no short form.

### `ttt update` (package install)

It does not fetch and does not run `sudo`. It prints one line and exits 0:

`ttt is installed as a package. Update it with your package tool, for example: apt install --only-upgrade ttt`

I do not know the name of the apt source. (I) The line names the package only. `--check` on a package install prints the same line and exits 0.

### `ttt install`

For a checkout install only. On a package install: `ttt install: the package already put ttt in the PATH`, exit 0.

It makes `BIN/ttt` a symlink to `ROOT/bin/ttt`. `BIN` is `~/.local/bin`, or the folder that `--dir DIR` names.

| State of `BIN/ttt` | Result | Exit |
|---|---|---|
| absent | create the link; print `installed: BIN/ttt -> ROOT/bin/ttt` | 0 |
| a link to the right file (`readlink -f` equal) | print `already installed` | 0 |
| another link, or a file | print what is there; change nothing | 1 |
| as above, with `--force` | replace it, and print what it was | 0 |

- `BIN` absent: `install` makes it only when it is the default `~/.local/bin`. For `--dir`, it exits 1 and says the folder is absent.
- A `BIN` that the user does not own: refuse, exit 1.
- After the link, it checks that `BIN` is in `PATH`. If it is not, it prints one line that says so and names no profile file. It edits no profile.
- No `sudo`, no network, no config read.
- `--force` replaces a plain file or a link. It does not replace a folder.
- `--uninstall` is **left out**. It is a `rm` of a link that the reader can type. (The brief allowed it only at two lines of code; it takes more, with the check that the link is ours.)

## Safety

1. **Can a pulled change run code during `update`?** Four ways exist. Each has an answer.
   - *Hooks.* A hook is not a tracked file, so a pull cannot add one in `.git/hooks`. A global `core.hooksPath` is set (M). It would run `post-merge` and `reference-transaction` hooks of someone's folder. If `hooksPath` named a folder inside the tree, a pull could change it. The design stops both: every `git` call in `update` carries `-c core.hooksPath=/dev/null`. (I: git accepts this; the test proves it.)
   - *Filters and `fsmonitor`.* The commands of a filter driver and of `core.fsmonitor` come from config, and config is not tracked. A pull cannot add one. `update` adds `-c core.fsmonitor=false`. A filter that the owner set is the owner's own code. It is not blocked. (I)
   - *Submodules.* `update` does not run `submodule update`, and `-c submodule.recurse=false` is set.
   - *The new `bin/ttt`.* It runs on the next start, as it would after a manual merge. `update` does not run it, and does not run any file of the new tree.
2. **Remote helpers.** Every call carries `-c protocol.ext.allow=never`, so a changed `origin` URL cannot use `ext::`. (I)
3. **Prompts.** `GIT_TERMINAL_PROMPT=0`. A fetch that asks for a password fails with exit 1.
4. **Ownership.** `update` refuses a checkout the user does not own. `install` refuses a `BIN` the user does not own. Neither reads or writes a config or state folder. (M by design: the helper never opens `~/.config`, `XDG_STATE_HOME` or `~/.local/tiiny`.)
5. **Secrets.** No key is read. No device is contacted. The remote URL is not printed unless the reader passes `-v`.
6. **Nothing is deleted.** The only write of `update` is the fast-forward. The only write of `install` is one link.

## Files that change in phase 2

| File | Change |
|---|---|
| `bin/tiiny-update.py` | new: `update`, `install`, `--version` |
| `bin/ttt` | one `case` arm, before the global-flag loop, for `update`, `install`, `--version` |
| `bin/tiiny-help.py` | a `HELP` entry for `update` and for `install`; the three words in the command list and in the completion lists (`:608` is the model) |
| `docs/manual.md` | one section, "Updating ttt", with the exit codes |
| `README.md` | one line in the install part: `ttt update` |
| `tests/test_update.py` | new (see below) |

## Exit codes

| Code | `update` | `install` | `--version` |
|---|---|---|---|
| 0 | done, current, or package line | done, already installed | printed |
| 1 | refused or failed | refused or failed | |
| 2 | wrong flag or extra word | wrong flag or extra word | |
| 5 | `--check`: behind | | |

Codes 3 and 4 are not used.

## Tests (phase 2: written first)

Style of `tests/test_tutorial.py`: a decoy `$HOME`, no device, no key, no network. The origin is a bare repository in a temporary folder.

| # | Test | Intent it guards |
|---|---|---|
| 1 | Origin 3 commits ahead: `update` moves `HEAD`, prints old and new sha and 3 subjects, exit 0 | the main path |
| 2 | 25 new commits: 20 subject lines, then `... and 5 more` | the cap |
| 3 | Current: `already current`, exit 0, and `HEAD` unchanged | no needless write |
| 4 | A tracked file changed: exit 1, file and `HEAD` unchanged | never lose work |
| 5 | An untracked file: not touched, update still runs | brief default |
| 6 | A local commit that `main` lacks: exit 1, nothing moves | fast-forward only |
| 7 | No `origin`; detached `HEAD`: exit 1 each, one line each | refusals |
| 8 | Origin removed after clone: exit 1, one line, no URL in the output | fetch failure |
| 9 | `--check` when behind: exit 5, and the tree is unchanged byte for byte | `--check` writes nothing |
| 10 | A `post-merge` hook in the global `hooksPath` writes a marker: after `update`, the marker is absent | hooks cannot run |
| 11 | A fake `dpkg-query` and a tree with no `.git`: `update` prints the package line, exit 0, and no `git` ran (a fake `git` on `PATH` writes a marker) | package case |
| 12 | `install` on an empty `BIN`: link made; again: `already installed`, exit 0 | idempotent |
| 13 | `install` over another link and over a file: exit 1, unchanged; with `--force`: replaced | no silent replace |
| 14 | `install --dir` not on `PATH`: says so; no profile file is written | no profile edit |
| 15 | `--version` in a checkout, in a dirty tree, with a fake `dpkg-query`, and in a bare copy | the four forms |
| 16 | A copy of `ttt` inside another git repository: not taken for a checkout | the toplevel rule |
| 17 | `update`, `install` and `--version` run with no config and no key, and read none (the decoy home has no files) | no secret read |
| 18 | The completion output holds the three words | completion |

Test 10 must fail on a build with no `-c core.hooksPath=/dev/null`. Phase 2 shows that first. It is the one claim here that only a test can prove.

## Left out of version 1

- `--branch` (see decision 1).
- A package-index check (see decision 2).
- A timer, an automatic check on another command, a "new version" notice. The brief rules these out.
- `--uninstall`.
- Signature checks of commits. `origin` is trusted as much as it is today. (I: the risk is the same as a manual `git merge`.)

## Decisions for the owner

**1. Should `update` take `--branch NAME` for a branch other than `main`?** Recommendation: **no**. A reader who needs another branch knows `git`. The flag adds a second refusal path (a branch that is not on `origin`), a second test group, and a way to move a checkout to unreviewed code. Cost of "no": a tester of a pull request branch uses `git` by hand, as today.

**2. Should `update --check` also ask the package index?** Recommendation: **no**. It needs a network call to a source that I cannot name (I), a root-owned cache, and a second set of exit rules. A package install already has `apt`. Cost of "no": a package install gets no "behind" signal from `ttt`.

If you do not answer, phase 2 builds as written above: no `--branch`, no index check.
