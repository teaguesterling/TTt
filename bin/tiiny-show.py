#!/usr/bin/env python3
"""How ttt shows an answer or a picture to a person.

    tiiny-show.py layout [--colour]     text on stdin -> laid-out text on stdout
    tiiny-show.py html                  text on stdin -> the path of one HTML page

Nothing here talks to the device. Every engine is optional and found at run time:
duckeye first, then a Python module, then the text as it was written. A person
always gets the answer; a missing or failing engine costs the layout only.
"""
import html as html_lib
import io
import os
import re
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
import tiinylib  # noqa: E402  (note, trace)

CSI = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]")
PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; img-src data:">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>ttt</title>
<style>
body { font: 16px/1.5 system-ui, sans-serif; max-width: 46rem; margin: 2rem auto; padding: 0 1rem; }
pre { overflow-x: auto; padding: .75rem; border: 1px solid #8884; border-radius: 4px; }
table { border-collapse: collapse; } td, th { border: 1px solid #8886; padding: .25rem .5rem; }
@media (prefers-color-scheme: dark) { body { background: #111; color: #ddd; } a { color: #8bf; } }
</style></head><body>
%s
</body></html>
"""


def duckeye(text, to):
    """duckeye's rendering of markdown `text`, or "" when it is absent, fails or is empty."""
    exe = shutil.which("duckeye")
    if not exe:
        return ""
    try:
        p = subprocess.run([exe, "-f", "md", "-t", to, "-"], input=text, capture_output=True,
                           text=True, timeout=20)
    except (OSError, subprocess.SubprocessError):
        p = None
    if p is None or p.returncode or not p.stdout.strip():
        tiinylib.note("duckeye could not lay this out; showing it another way")
        return ""
    return p.stdout


def layout(text, colour, width=100):
    """(laid-out text, engine): engine is "duckeye", "rich" or "none" (text unchanged)."""
    out = duckeye(text, "ansi")
    if out:
        return (out if colour else CSI.sub("", out)), "duckeye"
    try:
        from rich.console import Console
        from rich.markdown import Markdown
    except ImportError:
        return text, "none"
    buf = io.StringIO()
    Console(file=buf, width=width, force_terminal=colour,
            color_system="standard" if colour else None).print(Markdown(text))
    return "\n".join(line.rstrip() for line in buf.getvalue().split("\n")), "rich"


def tame(body):
    """Take the active parts out of a converter's HTML.

    A guard for a page of our own that opens from a local file, not a sanitiser:
    the page's content policy is what stops a script that this misses.
    """
    body = re.sub(r"(?is)<script\b.*?</script\s*>", "", body)
    body = re.sub(r"(?is)</?script\b[^>]*>", "", body)
    return re.sub(r"""(?is)\son\w+\s*=\s*("[^"]*"|'[^']*'|[^\s>]+)""", "", body)


def to_html(text):
    """(a whole HTML document, engine): engine is "duckeye", "markdown" or "pre"."""
    body, engine = duckeye(text, "html"), "duckeye"
    if not body:
        try:
            import markdown
            body, engine = markdown.markdown(text, extensions=["tables", "fenced_code"]), "markdown"
        except ImportError:
            return PAGE % ("<pre>%s</pre>" % html_lib.escape(text)), "pre"
    return PAGE % tame(body), engine


def runtime_dir():
    """ttt's own directory for files of one session: only the owner reads it."""
    base = os.environ.get("XDG_RUNTIME_DIR")
    if base and os.path.isdir(base):
        path = os.path.join(base, "ttt")
        os.makedirs(path, mode=0o700, exist_ok=True)
        if os.stat(path).st_uid == os.getuid():
            os.chmod(path, 0o700)
            return path
    return tempfile.mkdtemp(prefix="ttt-")


def html_file(text):
    """Write the page for `text`; return its path. mkstemp makes it 0600."""
    doc, engine = to_html(text)
    fd, path = tempfile.mkstemp(prefix="answer-", suffix=".html", dir=runtime_dir())
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(doc)
    tiinylib.trace("engine=%s" % engine)
    return path


def main(argv):
    what = argv[0] if argv else ""
    if what not in ("layout", "html"):
        print("usage: tiiny-show.py layout [--colour] | html   (text on stdin)", file=sys.stderr)
        return 2
    text = sys.stdin.read()
    if not text.strip():
        print("tiiny-show: no text to show", file=sys.stderr)
        return 2
    if what == "html":
        print(html_file(text))
        return 0
    out, engine = layout(text, "--colour" in argv[1:])
    tiinylib.trace("engine=%s" % engine)
    sys.stdout.write(out)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
