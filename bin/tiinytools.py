"""The tool loop of ttt: a chat model calls the tools of an MCP session until it
gives an answer. Imported by tiiny-ask.py (`ask --code`) and tiiny-chat.py (`-M`);
never run. It needs no MCP library: the session is any object with `call_tool`.

The limits, each with its order (the first that is set wins):
  steps    --max-steps N, TTT_MAX_STEPS of the shell, max_steps: of the agent file,
           the tools.max_steps setting, 12
  chars    TTT_TOOL_CHARS, the tools.chars setting, 8000
  timeout  TTT_TOOL_TIMEOUT, the tools.timeout setting, 120 (seconds for one call)
The reader of the config file in bin/ttt exports a setting under the name of its
variable, and lists it in TTT_CONFIG_SOURCES: that is how a setting is told from
a value of the shell.
"""
import asyncio
import fnmatch
import json
import os
import time

import tiinylib as t

MAX_STEPS, CHARS, TIMEOUT = 12, 8000, 120
# A tool server never gets these, whatever a setting or an MCP file says.
DENY = ("TIINY_*", "WOOLLAMA*", "TTT_*", "TL_*")
SETTING = {"TTT_MAX_STEPS": "tools.max_steps", "TTT_TOOL_CHARS": "tools.chars",
           "TTT_TOOL_TIMEOUT": "tools.timeout"}


def schema_of(tool):
    # fastmcp warns on `inputSchema` since MCP SDK v2; older fastmcp has only that.
    return tool.input_schema if hasattr(tool, "input_schema") else tool.inputSchema


def as_functions(tools, describe=None):
    """MCP tools -> the `tools` list of a chat request. With `describe`
    ({name: description}), only those names, in that order, with those texts."""
    by_name = {tool.name: tool for tool in tools}
    names = [n for n in describe if n in by_name] if describe is not None else list(by_name)
    return [{"type": "function", "function": {
                "name": n,
                "description": describe[n] if describe is not None else (by_name[n].description or ""),
                "parameters": schema_of(by_name[n]) or {"type": "object", "properties": {}}}}
            for n in names]


def result_text(result, limit, rewrite=None):
    """What the model gets of a tool result: the text parts, one line for each
    part that is not text, cut at `limit` characters."""
    parts = [part.text if isinstance(getattr(part, "text", None), str) else "[image omitted]"
             for part in (getattr(result, "content", None) or [])]
    text = "\n".join(parts)
    if rewrite:
        text = rewrite(text)
    if not text.strip():
        return "(no results)"
    if len(text) > limit:
        return "%s\n[cut: %d more characters]" % (text[:limit], len(text) - limit)
    return text


def sent_result(text, environ=None):
    """The result of a tool as the model gets it. In `ttt chat` the scrub list
    applies to it, as to each other text that a chat sends."""
    environ = os.environ if environ is None else environ
    return t.scrub(text, environ)[0] if environ.get("TTT_CHAT_FILE") else text


async def loop(session, messages, chat, functions, *, max_steps, limit, on_call=None,
               refuse=None, rewrite=None, timeout=TIMEOUT):
    """Ask the model; make each tool call it wants; ask again. -> the answer, or
    None when `max_steps` chat requests gave none. `messages` grows in place.

    chat(messages, functions) -> {"message": …}. refuse(name, args) -> a reason, or
    None. rewrite(text) -> text, before the cut. on_call(name, seconds) after a call.
    A call that fails, is late, or names no tool gives the model `tool error: …`."""
    known = {f["function"]["name"] for f in functions}
    for _step in range(max_steps):
        message = chat(messages, functions)["message"]
        messages.append(message)
        calls = message.get("tool_calls") or []
        if not calls:
            return (message.get("content") or "").strip()
        for c in calls:
            name = c["function"]["name"]
            try:
                args = json.loads(c["function"]["arguments"] or "{}")
            except Exception:
                args = {}
            began = time.time()
            try:
                why = refuse(name, args) if refuse else None
                if why:
                    out = "refused: %s" % why
                elif name not in known:
                    out = "tool error: there is no tool named %r" % name
                else:
                    result = await asyncio.wait_for(session.call_tool(name, args), timeout)
                    out = result_text(result, limit, rewrite)
            except asyncio.TimeoutError:
                out = "tool error: no answer in %g s" % timeout
            except Exception as e:
                out = "tool error: %s" % e
            if on_call:
                on_call(name, time.time() - began)
            messages.append({"role": "tool", "tool_call_id": c["id"], "content": sent_result(out)})
    return None


def _sources():
    """{environment name: line} of what the config file set for this run."""
    out = {}
    for row in os.environ.get("TTT_CONFIG_SOURCES", "").splitlines():
        cells = row.split("\t")
        if len(cells) == 3:
            out[cells[0]] = cells[1]
    return out


def _whole(value, source):
    if not (value.isascii() and value.isdigit() and int(value) > 0):
        raise t.DeviceError("%s must be a whole number above 0, not '%s'"
                            % (source, t.printable(value[:20])), "config")
    return int(value)


def _limit(env, default, flag=None, agent=None):
    if flag is not None:
        return _whole(str(flag), "--max-steps")
    value, line = os.environ.get(env, ""), _sources().get(env)
    if value and line is None:
        return _whole(value, env)                     # the person's shell
    if agent:
        return _whole(str(agent), "max_steps: in the agent file")
    if value:
        return _whole(value, "%s (%s line %s)" % (SETTING[env], os.environ.get("TTT_CONFIG", "the config file"), line))
    return default


def steps(flag=None, agent=None):
    return _limit("TTT_MAX_STEPS", MAX_STEPS, flag, agent)


def chars():
    return _limit("TTT_TOOL_CHARS", CHARS)


def timeout():
    return _limit("TTT_TOOL_TIMEOUT", TIMEOUT)


def tool_config():
    """The tools. settings as bin/ttt exported them: the two lists of names or
    shell globs, and the numbers that are set."""
    return {"pass": os.environ.get("TTT_TOOLS_PASS", "").split(),
            "deny": os.environ.get("TTT_TOOLS_DENY", "").split(),
            "max_steps": os.environ.get("TTT_MAX_STEPS", ""),
            "chars": os.environ.get("TTT_TOOL_CHARS", ""),
            "timeout": os.environ.get("TTT_TOOL_TIMEOUT", "")}


def server_env(environ, own, say=True):
    """What ttt adds to the environment of one tool server, beyond the short list
    that the MCP client passes by itself: the names of the pass list that `environ`
    holds, with `own` (the server's env map) over them, less each name that a deny
    pattern matches. A name that goes from `own` gets one line, without its value."""
    config = tool_config()
    deny = list(DENY) + config["deny"]
    exact = [p for p in config["pass"] if not any(c in p for c in "*?[")]
    wide = [n for n in environ if n not in exact and any(fnmatch.fnmatchcase(n, p) for p in config["pass"])]
    out = {n: v for n, v in environ.items() if n in exact or (n in wide and not t.secret_name(n))}
    for name in sorted(n for n in wide if t.secret_name(n)) if say else ():
        t.warn("ttt: a tool server does not get %s: a pattern of tools.pass matches it, and a secret name "
               "must be in tools.pass as the whole name" % t.printable(name))
    out.update(own)
    for name in sorted(out):
        if any(fnmatch.fnmatchcase(name, p) for p in deny):
            del out[name]
            if say and name in own:
                t.warn("ttt: a tool server does not get %s from its env map: the name is on the deny list"
                       % t.printable(name))
    return out


def read_mcp(paths, say=True):
    """MCP files -> one {"mcpServers": {…}}, each server with the environment of
    server_env. ValueError names the file, and the server where there is one."""
    servers, source = {}, {}
    for path in paths:
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError) as e:
            raise ValueError("%s is not an MCP file: %s" % (path, e)) from None
        found = data.get("mcpServers") if isinstance(data, dict) else None
        if not isinstance(found, dict) or not found:
            raise ValueError("%s is not an MCP file: it has no mcpServers map" % path)
        for name, entry in found.items():
            if name in servers:
                raise ValueError("the tool server %s is in %s and in %s: give each server one name"
                                 % (t.printable(name), source[name], path))
            own = entry.get("env", {}) if isinstance(entry, dict) else None
            if own is None or not isinstance(own, dict) or not all(isinstance(v, str) for v in own.values()):
                raise ValueError("%s: the server %s is not a map, or its env is not a map of text"
                                 % (path, t.printable(name)))
            entry = {k: v for k, v in entry.items() if k != "env"}
            env = server_env(os.environ, own, say)
            if env:
                entry["env"] = env
            servers[name], source[name] = entry, path
    return {"mcpServers": servers}
