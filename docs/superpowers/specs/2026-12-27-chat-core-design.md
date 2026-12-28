# `ttt chat`: the chat core (project 1 of 4)

Date: 2026-12-27. Status: for approval.

## Intent

`ttt chat` is a very light, temporary chat harness for work in a terminal. A
person asks something, reads the answer, runs commands of their own, and asks
the next thing in the same conversation. Each terminal has its own default
conversation. Nothing stays after the terminal ends, unless the person saves it.

Today every chat command of ttt is one turn. Nothing keeps the messages between
calls.

## The four projects

Teague's request has four parts. This document is the first one only. The
others get a design of their own, in this order (decided 2026-12-27).

| # | Project | In this document |
|---|---|---|
| 1 | Chat core: threads, `-t`, default thread for each terminal, sticky settings, management verbs, completion | yes |
| 2 | Attachments (`--attach`, `name=value`) and context for each message from the agent file | no |
| 3 | Background runs: `--bg`, `fg`, `bg`, answer modes | no |
| 4 | A tool that runs commands, `ttt agent`, and the security model for tools | no |

## Goals

1. A thread keeps its messages between calls of `ttt chat`.
2. `-t` selects a thread by number, name, `+`, `-` or file path.
3. Each terminal has a current thread. `ttt chat "text"` continues it.
4. A thread continues with its last settings. A flag on a call changes them.
5. Threads are volatile: they are in memory-backed storage and go away when the
   terminal ends.
6. A person can make, list, save, rename, delete, clear, rewind and edit threads.
7. Tab completion offers thread names.

## Non-goals (version 1)

- Attachments, context for each message, background runs, a command tool, and
  `ttt agent`. They are projects 2 to 4.
- Automatic trimming or summarising of a long thread.
- Storing the steps of a tool run. The tool runner returns only the final
  answer, and only that is stored.
- A dialog window (`--dialog`, `--as`, `--via`) on `chat`.
- Any change to `ttt prompt`. It stays without memory, so no script changes.

## Anti-goals

- A long-lived program. No daemon, no server.
- A thread that a person cannot read with `cat` or change with an editor.
- A sub-verb that sends a message or deletes a thread by accident.
- A thread that stays on disk when nobody asked for that.

## Approaches

Three ways to keep the threads were compared. Teague picked A (2026-12-27).

| | A. One file for each thread | B. One SQLite file for each terminal | C. A server for each terminal |
|---|---|---|---|
| Edit, file-path threads | direct | export and import | export and import |
| Rewind, rename, save | cut lines, move, copy | SQL | messages to the server |
| Cost | a lock for two calls on one thread | not readable with `cat` | a new program and its lifecycle |

A fits "light and bash-centric": the thread is the file. C would help the
background runs of project 3, but a detached process that writes to the same
files does that job too.

## The design

### Words

- **Thread**: one conversation. One file.
- **Scope**: the terminal that a thread belongs to.
- **Current thread**: the thread that a scope used last.
- **Previous thread**: the one that was current before that.
- **Turn**: one user message and the answer to it.

### The store

The store is `chat/` in ttt's run-time directory. That directory comes from the
function `runtime_dir()` that `bin/tiiny-show.py` has now: `$XDG_RUNTIME_DIR/ttt`,
or a folder for the user in the temporary directory. The function moves to
`bin/tiinylib.py` so both use it. Directories have mode 0700 and files 0600.
That function has a last fallback, a new random folder for each call. A store
there would lose every thread, so `ttt chat` stops with an error in that case.

```
chat/
  threads/NAME.jsonl     one file for each thread
  scopes/SCOPE.json      current, previous, next number, and how to tell
                         that the terminal is still there
```

`$XDG_RUNTIME_DIR` is memory-backed. The operating system clears it at logout,
or at the next start of the computer when the user's services stay after
logout (`Linger=yes`, as on the development computer). So the wipe below, not
the operating system, is what removes the threads of a closed terminal. Where
the variable is not set, the fallback is a disk folder; the wipe still applies.

### The thread file

JSON Lines, append-only in normal use. Three kinds of line:

```
{"ttt_chat": 1, "name": "work-1", "scope": "work", "created": "2026-12-27T20:00:00Z"}
{"set": {"agent": "terse", "model": null, "mcp": ["notes"], "smart": false, "config": null, "max_steps": null}, "at": "..."}
{"role": "user", "content": "…", "at": "..."}
{"role": "assistant", "content": "…", "at": "...", "finish": "stop"}
```

- The first line is the header.
- A `set` line holds the whole set of settings from that point. The last `set`
  line gives the settings of the thread. So the file also records which
  settings gave which answer, and a rewind brings back the settings of that time.
- A message line is what the model got or gave. A user line holds the text
  after the template, as sent.

### The scope

- In tmux: the name of the tmux session, with every character outside
  `[A-Za-z0-9_]` changed to `_`, and `s` in front when the first character is
  not a letter. All panes of one tmux session share the scope. (Teague asked
  for the tmux session.)
- Outside tmux: `t` and the process ID of the session leader of the terminal
  (`os.getsid(0)`), such as `t48213`. A script that runs in the terminal has
  the same scope as its shell.
- `TTT_CHAT_SCOPE`, when set, is the scope. It must match `[A-Za-z][A-Za-z0-9_]*`.

A scope is alive while its tmux session exists, or while its session leader
exists with the same start time (the start time guards against a reused
process ID). The wipe has no test for a scope from `TTT_CHAT_SCOPE`, so it
never removes one. Its threads stay until the system clears the run-time
directory or the person deletes them. `ttt chat list --all` shows them.

**The wipe.** Each `ttt chat` call first removes the threads and the scope file
of every scope that is not alive. That is the only clean-up. It needs no
daemon. A thread with a name of its own (`-t +name`) belongs to the scope that
made it and goes with that scope.

### Names

- A numbered thread N of scope S has the full name `S-N`, such as `work-3`.
- A named thread has the name the person gave. It matches
  `[A-Za-z][A-Za-z0-9_]*` and is not the full name of another thread.
- A full name works from every terminal of the user.
- A scope never uses a number twice. The scope file holds the next number.
  After a delete of thread 2 of 1 to 3, `+` makes thread 4. A rename of
  thread 3 to `foo` does not free the number 3.
- ttt builds a file name only from a name that matches these patterns.

### `-t`: which thread

| Value | Meaning |
|---|---|
| none | the current thread of the scope; thread 1 when the scope has none |
| `N` (digits) | thread N of this scope; made if it does not exist |
| `+` | a new thread with the next free number |
| `+NAME` | a new thread with that name; an error if the name exists |
| `-` | the previous thread of the scope; an error if there is none |
| `NAME` (starts with a letter) | the thread with that full name; an error if it does not exist. The message names `-t +NAME` |
| a value with a `/` | a transcript file at that path; made if it does not exist |

- The thread that a call with a message or with setting flags uses becomes the
  current thread. The old current thread becomes the previous one. A
  file-path thread can be current too.
- Of the sub-verbs, only `new` changes the current thread. After a delete of
  the current thread, the previous one becomes current. With no previous
  thread the scope has no current thread, and the next call makes a new
  numbered one.
- When a call makes a thread, ttt prints one line on stderr with the name of
  the new thread and of the one that was current. `-q` hides it.
- A file-path thread is the person's file. ttt never wipes or deletes it.
- `-t` is free today (`-T` is the template). `-t+side` and `-t +side` both work.

### A call with a message

`ttt chat [flags] [-t THREAD] "message"`

1. Resolve the thread and take a lock on its file (`flock`, no wait). If
   another call holds it, stop with one line and exit code 1.
2. Read the settings from the last `set` line. Apply the flags of this call.
3. Build the messages: the system message from the agent, as the other chat
   commands build it now; then the stored messages; then the new user message.
4. Send them through `stream_reply` in `bin/tiinylib.py`, which takes a
   message list: streamed without tools, printed at the end with tools. The
   answer goes to stdout. (`ttt prompt` itself does not stream and sends one
   string, so `chat` does not use that path.)
5. On success, append: a `set` line if the settings changed, the user line, the
   assistant line. A `finish` of `length` is stored too, with ttt's usual note.
6. On a failure or a stop (ctrl-c, a device error), append nothing. The thread
   is as it was. One line on stderr says so.

The message has one source, in the order that `ttt prompt` uses: `--text`,
else `--file`, else the words, else stdin. Two things differ from `prompt`:
all the words are joined with one space (`ttt chat -- clear the cache` sends
three words), and several `--file` values make one message (the existing
`join` mode), not several turns.

The system message is built for each call and is not stored. So a new agent
applies at once to the whole thread.

### Settings

These are sticky: `-A`/`--agent`, `-m`/`--model`, `--smart`, `-M`/`--mcp`,
`--max-steps`, `-C` (the device configuration) and `--device`. A flag on a
call sets the value for that call and for the later ones. A file value with a
`/` (`-A ./x.md`, `-M ./y.json`) is stored as an absolute path, so it still
works after `cd`.

`ttt chat unset KEY…` clears settings. KEY is `agent`, `model`, `smart`, `mcp`,
`max-steps`, `config`, `device` or `all`. The shared flag parser refuses an
empty value today (`-A ''`), and this design does not change it.

**How the stored settings get in.** `bin/ttt` reads `-C`, the agent and the
MCP files before the parser of a command runs. So for `chat`, ttt resolves the
thread first and puts the stored settings, as flags, in front of the arguments
of the call. The flags of the call come later and win. The mechanism (a helper
that prints the flags, or a second start of ttt) is the builder's choice; a
stored flag followed by one from the call gives no warning.

`-T` (a template) is not sticky. It shapes the message of that call only. The
`template:` line of an agent applies on every call, as it does now.

`ttt chat [flags]` with no message changes the settings and sends nothing.
`ttt chat --agent terse` on a scope without a thread makes thread 1 with that
agent. With no flags and no message, `ttt chat` prints the current thread: its
name, its file, its settings, and the number of turns.

### Sub-verbs

The first word after `chat` is a sub-verb when it is one of the words below.

| Command | What it does |
|---|---|
| `ttt chat new [--name=NAME]` | the same as `ttt chat -t +[NAME]` with no message |
| `ttt chat list` | the threads of this scope, the current one marked; `--all` for every scope |
| `ttt chat save [ID] [FILE]` | copies the thread to FILE; with no FILE, to `chats/NAME.jsonl` in ttt's state directory (`$XDG_STATE_HOME/ttt`, or `.local/state/ttt` in the home directory). Prints the path. Does not overwrite without `--force` |
| `ttt chat rename OLD NEW` | gives the thread a new name; an error if NEW exists |
| `ttt chat delete [ID]` | removes the thread; refuses a file-path thread and names `rm` |
| `ttt chat clear [ID]` | removes the messages; keeps the header and the last settings |
| `ttt chat rewind [N]` | removes the last N turns (1 if not given), and the `set` lines after the new end. `-t ID` names another thread |
| `ttt chat unset KEY…` | clears settings (see Settings) |
| `ttt chat edit [ID]` | opens a copy in `$VISUAL`, then `$EDITOR`, then `vi`; puts it back only if every line is valid; else keeps the thread and names the copy |

- ID is any value that `-t` takes, but not `+`. With no ID, it is the current
  thread. `-t ID` works on every sub-verb too. For `save`, one argument is the
  ID, and the second is the file.
- A sub-verb with more words than it takes stops with exit code 2. It sends
  nothing and changes nothing. The message says how to send the words:
  `ttt chat -- clear the cache` or `ttt chat --text "…"`.
- `fg` and `bg` are kept for project 3. In version 1 they stop with one line
  that says so.

### Completion

`ttt __complete` (in `bin/tiiny-help.py`) offers, after `-t` and after a
sub-verb that takes an ID: the numbers and full names of the threads of this
scope, `+` and `-`. After `chat` it offers the sub-verbs.

### Help and documents

`ttt chat --help`, a section in `docs/manual.md`, and the command lists. The
manual says that a transcript file can start programs (see the next section).

## Safety

- Threads hold what the person typed and what the model said. Mode 0600 in a
  0700 directory, in memory-backed storage where the system has it.
- A name never becomes a path unless it matches the name pattern. A value with
  a `/` is a path that the person gave, and ttt uses only that path.
- **A transcript file names settings, and `mcp` settings start programs.** That
  is the same trust as an agent file today. For a file-path thread, when the
  stored settings name MCP files, ttt prints one line on stderr with their
  names before it starts them. (My call. The other choice is to ignore `mcp`
  and `agent` from a file-path thread, which breaks "continue a saved chat".)
- The wipe removes only files in `chat/threads/` and `chat/scopes/` whose names
  match the patterns.
- `edit` validates before it replaces. `save` does not overwrite without
  `--force`. `delete` refuses a file-path thread.

## Known limits

- A thread that outgrows the context of the model fails with the device's
  error. ttt adds one line that names `rewind` and `clear`.
- A later turn sees the answer of a tool run, not the raw tool results.
- A renamed tmux session is a new scope. The old threads stay reachable by
  their full names until the wipe finds the old scope gone.
- Without `$XDG_RUNTIME_DIR`, the threads are on disk until the wipe.

## Tests

A new file `tests/test_chat.py`, with the test device of the suite, in groups:

- `thread`: a second call sends the first turn again; a failed call stores
  nothing; two calls on one thread, the second stops.
- `select`: each row of the `-t` table; current and previous; a bad name.
- `scope`: tmux name, session leader, `TTT_CHAT_SCOPE`; the wipe removes a dead
  scope and keeps a live one and a file-path thread.
- `settings`: sticky agent, model and `-M`; a cleared value; `-T` for one call.
- `verbs`: each sub-verb; too many words sends and changes nothing; `edit`
  with an invalid line keeps the thread.
- `safety`: file modes; a name with `/` or `..`; the MCP line for a file-path
  thread.
- `complete`: thread names after `-t`.

## Left to the builder

- Where the code goes. A helper `bin/tiiny-thread.py` for the store and the
  sub-verbs, and a `chat)` branch in `bin/ttt`, is the expected shape.
- The exact words of each message.
- How `list` and the status print look.

## Addendum, 2026-12-28: trust and secrets (decided after the review of pull request 53)

The first design accepted that a transcript file can start programs, with a warning line. Two reviews and a security screen showed more: a `config` in the file sends the conversation to another address, and with `TIINY_AUTH_KEY` in the environment the key goes too. Teague chose five guards for this pull request, by a page ("Nine Ways Out") and two dialogs.

- **A, trust.** `mcp`, `agent`, `config` and `device` of a transcript file act by themselves only when (1) the value is a bare name of the person's own config, (2) ttt signed the settings line, (3) the file is in ttt's folder of saved chats, or (4) the call gives the setting again. Else the call stops with exit code 2. Flags: `-Y/--trusted` (act and sign), `-U/--untrusted` (go on without them), `--trust=all|none|known|warn|ask|LIST`; setting `chat.trust`; default `known`. Teague's words: signed with a local key, "only needed for save/load or file paths"; files in the run directory or other trusted directories need none.
- **The signature** is an HMAC-SHA256 of the settings with a random key in ttt's state directory. It is not bound to the file, and it does not cover the files that the settings name. Rejected: a hash of host, user, shell and parent PID, because a person who writes a hostile file can compute it.
- **B, key.** A device that a file picked, and that acts by policy only (`warn`, a list), does not get `TIINY_AUTH_KEY`.
- **C, scrub list.** Values of secret variables are replaced by `[NAME]` before a text is sent or stored: names with `KEY`, `TOKEN`, `SECRET`, `PASSW`, plus `secrets.scrub` and `tools.deny`. Not ttt's own `TTT_`/`TL_` names. Not values under 8 characters. Only in `ttt chat` for now; not tool results.
- **D, one list.** Not a plain merge: many MCP servers need an API key in their `env` map. A secret name reaches a tool server only by its whole name, not by a glob of `tools.pass`.
- **E.** The save folder is for the owner only; edit copies older than a day are removed.
- **My call:** only ttt's default save folder is a trusted place. A setting for more trusted folders can follow.
- **Not tested:** `--trust=ask` on a real terminal (the tests have none).
