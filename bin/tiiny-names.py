#!/usr/bin/env python3
"""Lookup by name for `-T`, `-M` and `-A`. No device, no key.

    tiiny-names.py find KIND VALUE      KIND: templates | mcp | agents
    tiiny-names.py agent VALUE          the fields of an agent file, one on a line
    tiiny-names.py agent-body PATH      its system prompt
    tiiny-names.py agent-list           NAME<TAB>DESCRIPTION
    tiiny-names.py template-list        NAME<TAB>DESCRIPTION
    tiiny-names.py template-text PATH   a template without its front matter

A value with a `/` is a path. Any other value is a name: KIND/NAME.EXT in the
ttt config directory, and for a template or an agent also the shipped ones beside bin/. A
file in the current folder is never found by its bare name: an agent or MCP
file can start a program, so the person types `./NAME` for it.
"""
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
EXT = {"templates": ".md", "mcp": ".json", "agents": ".md"}
NAME = re.compile(r"[A-Za-z0-9_-][A-Za-z0-9._-]*\Z")


class NotFound(Exception):
    pass


def config_dir():
    return os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "ttt")


def shipped_dir(kind):
    return os.path.join(os.path.dirname(HERE), "share", kind) if kind in ("agents", "templates") else None


def places(kind, name):
    """Each file that NAME can mean, the person's own first."""
    out = [os.path.join(config_dir(), kind, name + EXT[kind])]
    if shipped_dir(kind):
        out.append(os.path.join(shipped_dir(kind), name + EXT[kind]))
    return out


def find(kind, value, base=None):
    """The absolute path of the file that VALUE means for KIND."""
    if kind not in EXT:
        raise NotFound("no such kind of name: %s (templates, mcp, agents)" % kind)
    if "/" in value:
        path = os.path.expanduser(value)
        if not os.path.isabs(path):
            path = os.path.join(base or os.getcwd(), path)
        if not os.path.isfile(path):
            raise NotFound("no such file: %s" % value)
        return os.path.abspath(path)
    here = "; for the file in this folder, give ./%s" % value if os.path.isfile(value) else ""
    if not NAME.match(value):
        raise NotFound("not a name: %r (letters, digits, dot, dash, underscore)%s" % (value, here))
    if value.endswith(EXT[kind]):
        raise NotFound("a name is given without %s: %s%s" % (EXT[kind], value[:-len(EXT[kind])], here))
    tried = places(kind, value)
    for path in tried:
        if os.path.isfile(path):
            return os.path.abspath(path)
    raise NotFound("nothing is named %s: no %s%s" % (value, " and no ".join(tried), here))


KEYS = ("name", "description", "model", "mcp", "template", "max_steps", "builtin")
LIMIT = 4 * 1024 * 1024                        # bytes of an agent file; a prompt is far smaller
BAD = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")   # a value is one printable line


class BadAgent(Exception):
    pass


def _scalar(text):
    """One frontmatter value: a comment after a space goes, and so do quotes.
    A # inside the quotes is part of the value."""
    text = text.strip()
    m = re.match(r"""(["'])(.*?)\1\s*(#.*)?$""", text)
    if m:
        return m.group(2)
    return re.sub(r"(^|\s)#.*$", "", text).strip()


def split_agent(path):
    """(frontmatter lines, body) of an agent file. No frontmatter: all of it is the body.
    The file is UTF-8 (a byte order mark is skipped) and at most LIMIT bytes."""
    big = BadAgent("the file is larger than 4 MiB, the limit for an agent")
    if not os.path.isfile(path):          # a FIFO or a device would hang or never end
        raise BadAgent("%s is not a regular file" % path)
    if os.path.getsize(path) > LIMIT:
        raise big
    try:
        with open(path, encoding="utf-8-sig", newline="") as f:
            text = f.read(LIMIT + 1)
    except UnicodeDecodeError:
        raise BadAgent("the file is not UTF-8 text") from None
    if len(text) > LIMIT:                 # it grew after its size was read
        raise big
    lines = text.split("\n")
    if lines[0].rstrip("\r") != "---":
        return [], text
    for i in range(1, len(lines)):
        if lines[i].rstrip("\r") == "---":
            return lines[1:i], "\n".join(lines[i + 1:])
    raise BadAgent("the frontmatter has no closing --- line")


def read_agent(path):
    """({key: value or list}, warnings) from the frontmatter. Our own reader: no PyYAML."""
    front, _ = split_agent(path)
    out, warnings, key = {}, [], None
    for raw in front:
        raw = raw.rstrip("\r")            # a file with CRLF line ends is fine
        if BAD.search(raw):
            raise BadAgent("a control character in the frontmatter")
        line = raw.rstrip()
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        item = re.match(r"\s+-\s+(.*)$", line)
        if item and key and isinstance(out.get(key), list):
            out[key].append(_scalar(item.group(1)))
            continue
        m = re.match(r"([A-Za-z_][A-Za-z0-9_-]*):(.*)$", line)
        if not m:
            raise BadAgent("not a `key: value` line: %r" % line[:60])
        key, value = m.group(1), _scalar(m.group(2))
        if key in out:
            raise BadAgent("%s: is given twice" % key)
        if value.startswith("[") and value.endswith("]"):
            out[key] = [_scalar(v) for v in value[1:-1].split(",") if v.strip()]
        elif value == "":
            out[key] = []          # `- item` lines may follow
        else:
            out[key] = value
    for k in list(out):
        if k not in KEYS:
            warnings.append("%s: is not read by ttt" % k)
            del out[k]
    return out, warnings


def one(fields, key):
    v = fields.get(key, "")
    if isinstance(v, list):
        if len(v) > 1:
            raise BadAgent("%s: takes one value" % key)
        v = v[0] if v else ""
    return v


def agent(value):
    """The lines that bin/ttt reads: path, model, template, max_steps, builtin, MCP files."""
    path = find("agents", value)
    try:
        fields, warnings = read_agent(path)
        base = os.path.dirname(path)
        model, builtin, steps = one(fields, "model"), one(fields, "builtin"), one(fields, "max_steps")
        if model.startswith("-") or builtin.startswith("-"):
            raise BadAgent("a value cannot start with a dash")
        if steps and not (steps.isascii() and steps.isdigit() and int(steps) > 0):
            raise BadAgent("max_steps: is a whole number above 0, not %r" % steps[:20])
        template = one(fields, "template")
        template = find("templates", template, base) if template else ""
        mcp = fields.get("mcp", [])
        mcp = [find("mcp", v, base) for v in ([mcp] if isinstance(mcp, str) else mcp)]
    except (BadAgent, NotFound) as e:
        raise BadAgent("agent file %s: %s" % (path, e)) from None
    for w in warnings:
        print("ttt: agent file %s: %s" % (path, w), file=sys.stderr)
    return [path, model, template, steps, builtin] + mcp


def agent_list():
    """NAME<TAB>DESCRIPTION, the person's agents first, then the shipped ones not replaced."""
    seen, out = set(), []
    for d in (os.path.join(config_dir(), "agents"), shipped_dir("agents")):
        try:
            names = sorted(f[:-3] for f in os.listdir(d) if f.endswith(".md") and NAME.match(f[:-3]))
        except OSError:
            continue
        for name in names:
            if name in seen:
                continue
            seen.add(name)
            try:
                text = one(read_agent(os.path.join(d, name + ".md"))[0], "description")
            except (BadAgent, OSError):
                text = "(this file cannot be read as an agent)"
            out.append("%s\t%s" % (name, " ".join(text.split())))
    return out


SHOWN = re.compile(r"\x1b\][^\x07\x1b]*(\x07|\x1b\\)?|\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b.?|[\x00-\x1f\x7f-\x9f]")


def split_template(text):
    """(fields, body) of a template. The first line is exactly `---`, then `key: value`
    lines, then `---`. A block that does not parse is not front matter: ({}, all of text).
    Only role and description are read; any other key (a model too) is ignored."""
    lines = text.split("\n")
    if lines[0].rstrip("\r") != "---":
        return {}, text
    for end in range(1, len(lines)):
        if lines[end].rstrip("\r") == "---":
            break
    else:
        return {}, text
    fields = {}
    for raw in lines[1:end]:
        line = raw.rstrip()
        if not line.strip():
            continue
        m = re.match(r"([A-Za-z_][A-Za-z0-9_-]*):(.*)$", line)
        if not m or m.group(1) in fields:
            return {}, text
        fields[m.group(1)] = _scalar(m.group(2))
    return {k: fields[k] for k in ("role", "description") if k in fields}, "\n".join(lines[end + 1:])


def read_template(path):
    if not os.path.isfile(path) or os.path.getsize(path) > LIMIT:
        raise NotFound("%s is not a template file of at most 4 MiB" % path)
    try:
        with open(path, encoding="utf-8-sig", newline="") as f:
            return split_template(f.read())
    except UnicodeDecodeError:
        raise NotFound("%s is not UTF-8 text" % path) from None


def shown(text):
    """TEXT on one line with no control character or escape sequence, for a terminal."""
    return " ".join(SHOWN.sub(" ", text).split())


def template_meta(name):
    """{"text", "role", "description"} of the template NAME: the person's folder, then the
    shipped one. NAME is a plain name; a path or a `..` is refused."""
    if not NAME.match(name or ""):
        raise NotFound("not a template name: %r (letters, digits, dot, dash, underscore)" % shown(name or ""))
    fields, body = read_template(find("templates", name))
    return {"text": body, "role": shown(fields.get("role", "")), "description": shown(fields.get("description", ""))}


def template_list():
    """NAME<TAB>DESCRIPTION, the person's templates first, then the shipped ones not replaced."""
    seen, out = set(), []
    for d in (os.path.join(config_dir(), "templates"), shipped_dir("templates")):
        try:
            names = sorted(f[:-3] for f in os.listdir(d) if f.endswith(".md") and NAME.match(f[:-3]))
        except OSError:
            continue
        for name in names:
            if name in seen:
                continue
            seen.add(name)
            try:
                text = template_meta(name)["description"]
            except (NotFound, OSError):
                text = "(this file cannot be read as a template)"
            out.append("%s\t%s" % (name, text))
    return out


def main(argv):
    try:
        if len(argv) == 3 and argv[0] == "find":
            print(find(argv[1], argv[2]))
        elif len(argv) == 2 and argv[0] == "agent":
            print("\n".join(agent(argv[1])))
        elif len(argv) == 2 and argv[0] == "agent-body":
            sys.stdout.write(split_agent(argv[1])[1])
        elif argv == ["template-list"]:
            for line in template_list():
                print(line)
        elif len(argv) == 2 and argv[0] == "template-text":
            sys.stdout.write(read_template(argv[1])[1])
        elif argv == ["agent-list"]:
            for line in agent_list():
                print(line)
        else:
            print("ttt: usage: tiiny-names.py find KIND VALUE | agent VALUE | agent-body PATH | agent-list | template-list | template-text PATH",
                  file=sys.stderr)
            return 2
    except (NotFound, BadAgent, OSError) as e:
        print("ttt: %s" % e, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
