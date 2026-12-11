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
"""
import argparse, asyncio, glob, json, os, re, shutil, sys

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
    # cwd (not env PWD) is what scopes squackit to the target repo — the stdio
    # transport otherwise spawns it in the parent's cwd and analyzes the wrong tree.
    cfg = {"mcpServers": {"squackit": {"command": squackit_bin(), # --init false: otherwise a .fledgling-init.sql in the analysed
                                       # folder runs as SQL before the sandbox closes.
                                       "args": ["mcp", "serve", "--init", "false"]
                                               + [a for m in MODULES for a in ("-m", m)],
                                       "cwd": path,
                                       # quiet the MCP subprocess so its banner/INFO
                                       # logs don't pollute the companion's output
                                       "env": {"PWD": path, "PYTHONSAFEPATH": "1",
                                               "FASTMCP_SHOW_SERVER_BANNER": "false",
                                               "FASTMCP_LOG_LEVEL": "ERROR"}}}}
    def log(m):
        if not quiet: print(m, file=sys.stderr, flush=True)
    async with Client(cfg) as sq:
        avail = {t.name: t for t in await sq.list_tools()}
        oai = [{"type": "function", "function": {
                    "name": n, "description": TOOLSET[n],
                    "parameters": avail[n].inputSchema or {"type": "object", "properties": {}}}}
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
                print((msg.get("content") or "").strip())
                return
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
                        out = "".join(getattr(b, "text", "") for b in (res.content or []))[:2000]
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
