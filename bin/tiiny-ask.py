#!/usr/bin/env python3
"""tiiny ask — an agentic code-intelligence companion backed by the (free, local)
Tiiny device. The device model orchestrates squackit's MCP tools over a repo to
answer a question, so codebase exploration is offloaded off my context.

  ./tiiny-ask.py "which functions call ensure_loaded, and where is it defined?"
  ./tiiny-ask.py --path ~/code/some-project "outline the inference dispatch flow"
  TIINY_THINK=1 ./tiiny-ask.py "..."               # reasoning on, for hard ones

Design notes baked in from evaluation:
- squackit's MCP schemas DON'T document the selector DSL, so it's in the system
  prompt here (the .fn#NAME cheat-sheet) — without it the model guesses XPath.
- find_names returns NAMES; find returns FILE PATHS + ranges. Guidance included.
- device serves one model at a time; ensure the target is loaded before use.
- squackit runs in a bubblewrap jail on a throwaway copy of the folder: it, and
  the libraries under it, read config from whatever folder they start in. The
  copy is in RAM when /dev/shm is writable (tmpfs pages can swap), else in a file
  under $TMPDIR. Either way the file has no name, so it goes when the run goes,
  `kill -9` included. The unpacked copy sits in a tmpfs of its own, which is
  capped at the copy's size plus WORK_MARGIN_MB (not capped on a bwrap
  without `--size`, and a run whose /work fills up exits 3; a fill that is
  freed within 0.1 s is not seen).
"""
import argparse, asyncio, errno, glob, io, json, os, re, shutil, stat, subprocess, sys, tarfile, tempfile

# fastmcp reads `.env` in the current directory, which may be the analysed folder.
os.environ["FASTMCP_ENV_FILE"] = "/dev/null"

try:
    from fastmcp import Client
except ImportError:
    print("tiiny-ask: needs fastmcp — run it as `ttt ask --code`, which finds a python that has it",
          file=sys.stderr)
    sys.exit(3)

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
import tiinylib  # noqa: E402  (which device, its key, and the request)


def squackit_bin():
    """Locate squackit, or say so in one line.

    A venv beside this script is the workstation layout, and it is NOT what you
    get on a fresh clone. When the binary is missing, fastmcp discovers it deep
    inside an async connect and raises an ExceptionGroup whose last line is a
    FileNotFoundError naming a path the caller never chose -- 25 lines that read
    like a bug in this tool. The check belongs here, before the client opens.
    """
    env = os.environ.get("SQUACKIT")
    if env:
        if os.access(env, os.X_OK):
            return env
        raise SystemExit(f"tiiny-ask: SQUACKIT={env} is not an executable")
    local = os.path.join(HERE, ".venv/bin/squackit")
    if os.access(local, os.X_OK):
        return local
    found = shutil.which("squackit")
    if found:
        return found
    print("tiiny-ask: squackit not found — it is what drives the code-intelligence\n"
          "           tools, so `ttt ask --code` cannot run without it.\n"
          f"           Looked at: $SQUACKIT, {local}, then PATH.\n"
          "           Install squackit, or set SQUACKIT=/path/to/squackit.", file=sys.stderr)
    raise SystemExit(3)
ROUTE = os.environ.get("TIINY_ROUTE", "default")  # device model id; 'default' = the loaded one
MAX_STEPS = 12
# squackit's default modules, minus `conversations`: that one reads every Claude
# Code log under ~/.claude/projects into memory at startup (measured: 300 s and
# 7 GB on one workstation, against 5 s and 0.3 GB without), and no tool below uses
# it. `fts` is left out with it.
MODULES = "sandbox dr_fledgling source code docs repo structural workflows help".split()

# Curated, high-signal squackit tools with usage hints (the model only sees these).
TOOLSET = {
    "project_overview": "file counts by language for the project — call first to orient.",
    "explore":          "first-contact briefing: languages, key defs, docs, recent activity.",
    "find":             "AST nodes + FILE PATHS + line ranges matching a selector. USE THIS to locate where things are defined.",
    "find_names":       "just the NAMES of matching AST nodes (no paths). Use only when you want names, not locations.",
    "search":           "full-text search: definitions + call sites + docs in one call. Good for 'where is X mentioned'.",
    "investigate":      "deep dive on ONE symbol: its definition + source + callers + callees. Best for 'what calls X' / 'what does X do'.",
    "call_graph":       "call relationships within a file pattern.",
    "read_source":      "read specific lines of a file (file_path, lines?, ctx?).",
}

# Every argument of the tools above that squackit takes as a path or a file glob.
PATH_ARGS = ("source", "file_pattern", "file_path", "path", "root")


COPY_LIMIT_MB = 200  # of tar: headers and block padding count
# /work, the tmpfs the copy is unpacked into, is sized to the unpacked copy plus
# this much, for the parse cache squackit writes there. It is the most RAM that
# a run adds beyond the copy itself.
WORK_MARGIN_MB = 1024
WORK = "/work"  # where the copy appears inside the jail


def refuse(why):
    print(f"tiiny-ask: {why}", file=sys.stderr)
    raise SystemExit(3)


def inside(root, path):
    return os.path.commonpath([root, path]) == root


def wanted(rel):
    """Whether this path, relative to the folder, goes into the copy.

    Top-level dot entries are left out whole: squackit, fledgling, pluckit and
    fastmcp read several at start (.env, .pluckit.duckdb, .fledgling-init.sql,
    .fledgling-help.md, .fledgling-python/, .git), and a list of names has
    missed the next one before. The same files are left out at any depth.
    """
    parts = rel.split(os.sep)
    return not parts[0].startswith(".") and not any(
        p == ".git" or p.startswith((".env", ".pluckit.duckdb", ".fledgling")) for p in parts)


def listed(src):
    """The files to consider: what git lists, else everything under `src`."""
    # core.fsmonitor names a command, and `ls-files` would run it.
    git = ["git", "-c", "core.fsmonitor=false", "-c", "core.hooksPath=/dev/null", "-C", src,
           "ls-files", "-z"]
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    # Nor may it fetch: a repo's config chooses the command a transport runs.
    env.update(GIT_NO_LAZY_FETCH="1", GIT_ALLOW_PROTOCOL="none")
    try:
        p = subprocess.run(git, capture_output=True, env=env)
    except FileNotFoundError:
        p = None
    if p and p.returncode == 0 and (p.stdout or os.path.exists(os.path.join(src, ".git"))):
        yield from (os.fsdecode(n) for n in p.stdout.split(b"\0") if n)
        return
    for d, dirs, files in os.walk(src):  # does not descend into symlinked folders
        rel = os.path.relpath(d, src)
        rel = "" if rel == "." else rel
        dirs[:] = [n for n in dirs if wanted(os.path.join(rel, n))]
        yield from (os.path.join(rel, n) for n in files)


def copy_tree(src, tar):
    """Add the folder's own regular files to the archive `tar`.

    A symlink is copied as the file it leads to, and only if that file is inside
    the folder and would be copied under its own name.
    """
    src = os.path.realpath(src)
    limit = COPY_LIMIT_MB * 1024 * 1024
    for rel in listed(src):
        real = os.path.realpath(os.path.join(src, rel))
        if not (wanted(rel) and inside(src, real) and wanted(os.path.relpath(real, src))):
            continue
        # Not a FIFO or a device: opening one can block, or never end.
        try:
            if not stat.S_ISREG(os.stat(real).st_mode):
                continue
            f = open(real, "rb")
        except OSError:
            continue  # deleted since git listed it, or not readable
        with f:
            size = os.fstat(f.fileno()).st_size
            info = tarfile.TarInfo(rel)
            info.size, info.mode = size, 0o644
            # What the archive grows by: its header(s), and the data padded to blocks.
            grows = len(info.tobuf(tar.format, tar.encoding, tar.errors)) + -(-size // 512) * 512
            # Close now, and the end blocks follow, then padding to a whole record.
            end = tar.offset + grows + 2 * tarfile.BLOCKSIZE
            if -(-end // tarfile.RECORDSIZE) * tarfile.RECORDSIZE > limit:
                refuse(f"{src} holds more than {COPY_LIMIT_MB} MB to copy; "
                       "point `ask --code` at a smaller folder")
            try:
                data = f.read(size)
            except OSError as e:
                refuse(f"cannot read {real}: {e.strerror or e}")
        info.size = len(data)
        tar.addfile(info, io.BytesIO(data))


def flag_file():
    """A 4-byte file with no name, that needs no temp dir: memory, else /dev/shm, else $TMPDIR."""
    try:
        return os.fdopen(os.memfd_create("tiiny-ask-flag"), "r+b")
    except (AttributeError, OSError):  # not Linux, or a sandbox that refuses memfd
        shm = "/dev/shm" if os.access("/dev/shm", os.W_OK) else None
        return tempfile.TemporaryFile(dir=shm)


def pack(src):
    """The copy of `src`, as a tar in an open file that has no name.

    /dev/shm is memory. With no name to remove, the kernel frees the file when
    this process ends, however it ends.
    """
    places = (["/dev/shm"] if os.access("/dev/shm", os.W_OK) else []) + [None]  # None: $TMPDIR
    for where in places:
        f = None
        try:
            f = tempfile.TemporaryFile(dir=where)
            with tarfile.open(fileobj=f, mode="w", format=tarfile.GNU_FORMAT) as tar:
                copy_tree(src, tar)
            f.flush()
            return f
        except OSError as e:
            if f:
                try:
                    f.close()  # may raise again: the data it still held does not fit
                except OSError:
                    pass
            full = e.errno in (errno.ENOSPC, errno.EDQUOT)
            if full and where is not None:
                continue  # /dev/shm is too small: try $TMPDIR
            place = where or tempfile.gettempdir()
            refuse(f"cannot write the copy of {src} to {place}: {e.strerror or e}"
                   + ("; free space there, or set TMPDIR" if full else ""))
    raise AssertionError("unreachable")


def with_copy(jail, fd, full_fd=None):
    """`jail`, extended to unpack the archive at `fd` into the jail before the command.

    The MCP client closes inherited fds, so a shell reopens this process's one as
    fd 3, which bwrap passes through. /work is sized to the unpacked copy (a page
    per file, at least) plus WORK_MARGIN_MB, if bwrap can size it. With `full_fd`
    (a file of ours), a watcher in the jail writes to it when /work has no space left.
    """
    with open(f"/proc/self/fd/{fd}", "rb") as f, tarfile.open(fileobj=f) as tar:
        page = os.sysconf("SC_PAGE_SIZE")
        room = sum(-(-m.size // page) * page for m in tar)
    size = max(room, os.fstat(fd).st_size) + WORK_MARGIN_MB * 1024 * 1024
    if "--size" in jail:
        at = jail.index("--size")
        jail = jail[:at + 1] + [str(size)] + jail[at + 2:]
    me = f"/proc/{os.getpid()}/fd/"
    if full_fd is None:
        return (["/bin/sh", "-c", 'exec "$@" 3<"$0"', me + str(fd)] + jail
                + ["/bin/sh", "-c", 'tar -xmf - <&3 && exec 3<&- && exec "$@"', "sh"])
    watch = ('{ while sleep 0.1; do [ "$(stat -f -c %a /work)" = 0 ] && '
             '{ echo full >&4; break; }; done; } &')
    return (["/bin/sh", "-c", 'f=$1; shift; exec "$@" 3<"$0" 4>>"$f"', me + str(fd), me + str(full_fd)]
            + jail + ["/bin/sh", "-c",
                      f'tar -xmf - <&3 || exit; exec 3<&-; {watch} exec "$@" 4>&-', "sh"])


def squackit_interpreter(squackit):
    """The python in squackit's shebang, else the one running this."""
    try:
        with open(squackit, "rb") as f:
            first = f.readline(512).decode(errors="replace")
    except OSError:
        first = ""
    words = first[2:].split() if first.startswith("#!/") else []
    return words[0] if words and "python" in os.path.basename(words[0]) else sys.executable


def runtime_paths(squackit):
    """What squackit's interpreter needs to read, outside /usr."""
    py = squackit_interpreter(squackit)
    env = dict(os.environ, PYTHONSAFEPATH="1")
    env.pop("PYTHONPATH", None)
    code = "import json,sys; print(json.dumps([sys.prefix, sys.base_prefix, sys.path]))"
    try:
        p = subprocess.run([py, "-c", code], capture_output=True, text=True, env=env, cwd="/")
        prefix, base, path = json.loads(p.stdout)
    except (OSError, ValueError):
        refuse(f"cannot ask {py} where its packages are")
    need = [prefix, base, os.path.realpath(squackit)]
    # A venv's python is a chain of links, and each step must exist in the jail.
    link = py
    for _ in range(10):
        need.append(os.path.dirname(os.path.dirname(link)))
        if not os.path.islink(link):
            break
        link = os.path.normpath(os.path.join(os.path.dirname(link), os.readlink(link)))
    for entry in path:
        project = any(os.path.exists(os.path.join(entry, m)) for m in ("pyproject.toml", ".git"))
        if project and entry not in (prefix, base):
            # An editable install: the checkout, without its dotfiles.
            need += [os.path.join(entry, n) for n in os.listdir(entry) if not n.startswith(".")]
        else:
            need.append(entry)
    home = os.path.realpath(os.path.expanduser("~"))
    # Never the home directory, or anything that contains it.
    return [n for n in dict.fromkeys(need)
            if os.path.isabs(n) and os.path.exists(n)
            and not inside(os.path.realpath(n), home) and not inside("/usr", n)]


def has_size(bwrap):
    """Whether this bwrap can size a tmpfs (`--size`, added after the first releases)."""
    try:
        p = subprocess.run([bwrap, "--help"], capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return "--size" in p.stdout + p.stderr


def jail_command(squackit):
    """The bwrap argv, up to and including `--`: no network, no home, an empty /work."""
    bwrap = shutil.which("bwrap")
    if not bwrap or not os.path.isabs(bwrap):
        refuse("`ask --code` needs bwrap (package bubblewrap) to jail squackit; it is not on PATH")
    home = os.path.expanduser("~")
    cmd = [bwrap, "--unshare-net", "--unshare-ipc", "--unshare-pid", "--die-with-parent",
           "--new-session", "--ro-bind", "/usr", "/usr"]
    for d in ("/bin", "/sbin", "/lib", "/lib64"):
        if os.path.islink(d):
            cmd += ["--symlink", os.readlink(d), d]
        elif os.path.isdir(d):
            cmd += ["--ro-bind", d, d]
    cmd += ["--ro-bind-try", "/etc/ld.so.cache", "/etc/ld.so.cache",
            "--proc", "/proc", "--dev", "/dev", "--tmpfs", "/tmp", "--tmpfs", home]
    for path in runtime_paths(squackit):
        cmd += ["--ro-bind", os.path.realpath(path), path]
    # squackit's DuckDB extensions are installed here, and it cannot fetch them.
    extensions = os.path.join(home, ".duckdb", "extensions")
    cmd += ["--ro-bind-try", os.path.realpath(extensions), extensions]
    sized = has_size(bwrap)
    if sized:  # `with_copy` puts the real size here; --size applies to the next --tmpfs
        cmd += ["--size", str(WORK_MARGIN_MB * 1024 * 1024)]
    cmd += ["--tmpfs", WORK, "--chdir", WORK, "--clearenv"]
    for key, value in (("HOME", home), ("PATH", "/usr/bin:/bin"), ("PWD", WORK),
                       ("LANG", "C.UTF-8"), ("PYTHONSAFEPATH", "1"),
                       ("FASTMCP_ENV_FILE", "/dev/null"), ("FASTMCP_TRANSPORT", "stdio"),
                       # quiet the MCP subprocess so its banner/INFO logs don't
                       # pollute the companion's output
                       ("FASTMCP_SHOW_SERVER_BANNER", "false"), ("FASTMCP_LOG_LEVEL", "ERROR")):
        cmd += ["--setenv", key, value]
    cmd.append("--")
    try:
        p = subprocess.run(cmd + ["/usr/bin/true"], capture_output=True, text=True, timeout=30)
        error = p.stderr.strip() if p.returncode else None
    except (OSError, subprocess.TimeoutExpired) as e:
        error = str(e)
    if error is not None:
        # An option it does not know is not a user-namespace problem.
        hint = "" if "nknown option" in error else " (are user namespaces allowed?)"
        refuse(f"`ask --code` could not start the bwrap jail{hint}: "
               + " ".join(error.split())[:200])
    if not sized:
        print("tiiny-ask: this bwrap has no --size, so /work is not capped", file=sys.stderr)
    return cmd


def refusal(name, args, root):
    """Why this tool call must not reach squackit, or None.

    squackit reads whatever an absolute `source` names, wherever it is, and what
    it returns goes to the device. So the model gets only the tools it was
    offered, and only paths whose real location is under `root`.
    """
    if name not in TOOLSET:
        return f"there is no tool named {name!r}"
    if not isinstance(args, dict):
        return "the arguments are not an object"
    root = os.path.realpath(root)
    for key in PATH_ARGS:
        value = args.get(key)
        if value is None:
            continue
        bad = f"`{key}` must be a relative path inside the project, with no `..`"
        # `file:/x` and other URL forms are absolute paths in disguise.
        if (not isinstance(value, str) or value.startswith(("/", "~"))
                or re.match(r"[A-Za-z][A-Za-z0-9+.-]*:", value) or ".." in value.split("/")):
            return bad
        # The path itself, then whatever it matches as a glob: a symlink can
        # lead out. Lazily, so a link to `/` stops at its first match.
        matches = glob.iglob(value, root_dir=root, recursive=True, include_hidden=True)
        for found in (f for it in ([value], matches) for f in it):
            real = os.path.realpath(os.path.join(root, found))
            if os.path.commonpath([root, real]) != root:
                return bad
    return None


SELECTOR_GUIDE = (
    "squackit AST selectors are CSS-like (NOT XPath, NOT `function[name=...]`):\n"
    "  .fn = any function   .cls = any class   .fn#NAME = function named NAME   .cls#NAME = class named NAME\n"
    "  .fn:has(.call#X) = functions that call X\n"
    "Every path and glob is relative to the repo root; absolute paths and `..` are refused.\n"
    "The `source` arg is a file glob, e.g. **/*.py . Example: find(source='**/*.py', selector='.fn#ensure').\n"
    "To LOCATE definitions use `find` (returns paths); `find_names` returns only names.\n"
    "To understand ONE symbol (definition, callers, callees) use `investigate(name)`."
)

def chat(messages, tools, max_tokens):
    d = tiinylib.resolve()
    model = d.require_chat_model() if ROUTE == "default" else ROUTE
    return d.chat(messages, model, max_tokens, think=os.environ.get("TIINY_THINK") == "1",
                  timeout=400, tools=tools, tool_choice="auto")

async def ask(question, path, quiet):
    squackit = squackit_bin()
    if not os.path.isdir(path):
        refuse(f"{path} is not a folder")
    jail = jail_command(squackit)  # before the copy: no jail, no work
    with flag_file() as flag:  # no name; the jail's watcher writes here
        full = flag.fileno()
        with pack(path) as copy:
            # The real path: a link such as ~/.local/bin/squackit is not in the jail.
            command = with_copy(jail, copy.fileno(), full) + [os.path.realpath(squackit)]
            try:
                answer = await converse(question, path, quiet, command)
            except Exception:
                if not os.pread(full, 4, 0):
                    raise
                answer = None  # said below: /work was full, and that broke the run
            if os.pread(full, 4, 0):
                refuse("the copy ran out of space in the jail's /work (the copy plus "
                       f"{WORK_MARGIN_MB} MB), so squackit's answers cannot be trusted; "
                       "point `ask --code` at a smaller folder")
            if answer is not None:
                print(answer)

def schema_of(tool):
    # fastmcp warns on `inputSchema` since MCP SDK v2; older fastmcp has only that.
    return tool.input_schema if hasattr(tool, "input_schema") else tool.inputSchema


async def converse(question, path, quiet, command):
    # --init false: a .fledgling-init.sql runs as SQL before squackit's own sandbox
    # closes. It is not in the copy either.
    serve = ["mcp", "serve", "--init", "false"] + [a for m in MODULES for a in ("-m", m)]
    cfg = {"mcpServers": {"squackit": {"command": command[0], "args": command[1:] + serve}}}
    def log(m):
        if not quiet: print(m, file=sys.stderr, flush=True)
    async with Client(cfg) as sq:
        avail = {t.name: t for t in await sq.list_tools()}
        oai = [{"type": "function", "function": {
                    "name": n, "description": TOOLSET[n],
                    "parameters": schema_of(avail[n]) or {"type": "object", "properties": {}}}}
               for n in TOOLSET if n in avail]
        log(f"[tiiny-ask] repo={path} model={ROUTE} tools={[t['function']['name'] for t in oai]}")
        messages = [
            {"role": "system", "content":
             f"You are a precise code-intelligence agent working in the repo at {path}. "
             "Answer the user's question by calling tools to gather FACTS — never guess "
             "about code you haven't inspected. Analyze the PROJECT'S OWN code — ignore "
             "vendored dependency trees (.venv, node_modules, site-packages); scope globs "
             "to the project source (e.g. src/**/*.py or the top-level package), not blanket "
             "**/*.py. Prefer the fewest calls that establish the "
             f"answer, then state it plainly and concisely.\n\n{SELECTOR_GUIDE}"},
            {"role": "user", "content": question},
        ]
        for step in range(1, MAX_STEPS + 1):
            ch = chat(messages, oai, max_tokens=900)
            msg = ch["message"]; messages.append(msg)
            calls = msg.get("tool_calls") or []
            if not calls:
                return (msg.get("content") or "").strip()
            for c in calls:
                name = c["function"]["name"]
                try: args = json.loads(c["function"]["arguments"] or "{}")
                except Exception: args = {}
                log(f"  · {name}({json.dumps(args)[:100]})")
                try:
                    why = refusal(name, args, path)
                    if why:
                        out = f"refused: {why}"
                    else:
                        res = await sq.call_tool(name, args)
                        out = "".join(getattr(b, "text", "") for b in (res.content or []))
                        # paths stay relative to the project, as the model must give them
                        out = out.replace(WORK + "/", "")[:2000]
                        if not out.strip(): out = "(no results)"
                except Exception as e:
                    out = f"tool error: {e}"
                messages.append({"role": "tool", "tool_call_id": c["id"], "content": out})
        print("(tiiny-ask: reached step limit without a final answer)", file=sys.stderr)

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("question")
    ap.add_argument("--path", default=os.getcwd(), help="repo root to analyze (default: cwd)")
    ap.add_argument("--quiet", action="store_true", help="suppress the tool trail on stderr")
    a = ap.parse_args()
    tiinylib.run("ask --code", lambda: asyncio.run(ask(a.question, os.path.abspath(a.path), a.quiet)))
