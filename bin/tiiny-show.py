#!/usr/bin/env python3
"""How ttt shows an answer or a picture to a person.

    tiiny-show.py layout [--colour]     text on stdin -> laid-out text on stdout
    tiiny-show.py html [--plain]        text on stdin -> the path of one HTML page
    tiiny-show.py tk-text --title T [--rich]   text on stdin -> a window
    tiiny-show.py tk-entry --label L    a one-line entry window -> the text on stdout
    tiiny-show.py image --via NAME [--open OPENER] FILE     draw or open a picture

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


def to_html(text, plain=False):
    """(a whole HTML document, engine): engine is "duckeye", "markdown" or "pre"."""
    if plain:
        return PAGE % ("<pre>%s</pre>" % html_lib.escape(text)), "pre"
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


def html_file(text, plain=False):
    """Write the page for `text`; return its path. mkstemp makes it 0600."""
    doc, engine = to_html(text, plain)
    fd, path = tempfile.mkstemp(prefix="answer-", suffix=".html", dir=runtime_dir())
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(doc)
    tiinylib.trace("engine=%s" % engine)
    return path


def tk_text(title, text):
    """A window with `text` in a monospace font, scrollable. Returns when it is closed."""
    import tkinter
    from tkinter import scrolledtext
    root = tkinter.Tk()
    root.title(title)
    box = scrolledtext.ScrolledText(root, width=96, height=30, wrap="word", font=("monospace", 11))
    box.insert("1.0", text)
    box.configure(state="disabled")
    box.pack(fill="both", expand=True)
    root.bind("<Escape>", lambda e: root.destroy())
    root.mainloop()


def tk_entry(title, label):
    """One line from the person, or None when they close the window."""
    import tkinter
    root = tkinter.Tk()
    root.title(title)
    got = []
    tkinter.Label(root, text=label).pack(padx=12, pady=(12, 4))
    entry = tkinter.Entry(root, width=60)
    entry.pack(padx=12, pady=(0, 12))
    entry.focus_set()
    entry.bind("<Return>", lambda e: (got.append(entry.get()), root.destroy()))
    root.bind("<Escape>", lambda e: root.destroy())
    root.mainloop()
    return got[0] if got else None


def viewer(via):
    """The command that draws a picture for `via`, without the file; [] for none."""
    if via == "chafa":
        return ["chafa"]
    if via == "jp2a":
        return ["jp2a", "--colors"]
    if via == "sixel":
        return ["chafa", "-f", "sixels"] if shutil.which("chafa") else ["img2sixel"]
    return []


def show_image(path, via, opener=""):
    """Draw `path` on stderr and/or open it. The picture exists: a failure here is a warning."""
    for argv, out in ((viewer(via), sys.stderr), ([opener] if opener else [], subprocess.DEVNULL)):
        if not argv:
            continue
        try:
            code = subprocess.run(argv + [path], stdin=subprocess.DEVNULL, stdout=out,
                                  stderr=out, timeout=60).returncode
        except (OSError, subprocess.SubprocessError) as e:
            code = "%s" % type(e).__name__
        if code:
            tiinylib.warn("ttt image: %s could not show the picture (%s); it is at %s"
                          % (argv[0], code, path))


def option(argv, name, default=""):
    return argv[argv.index(name) + 1] if name in argv[:-1] else default


def main(argv):
    what = argv[0] if argv else ""
    if what == "image":
        show_image(argv[-1], option(argv, "--via", "file"), option(argv, "--open"))
        return 0
    if what == "tk-entry":
        try:
            got = tk_entry("ttt", option(argv, "--label", "Ask the Tiiny device:"))
        except ImportError:
            print("tiiny-show: no tkinter in this Python; install the python3-tk package",
                  file=sys.stderr)
            return 3
        if got is None:
            return 1
        print(got)
        return 0
    if what not in ("layout", "html", "tk-text"):
        print("usage: tiiny-show.py layout [--colour] | html [--plain] | tk-text --title T "
              "[--rich]   (text on stdin)", file=sys.stderr)
        return 2
    text = sys.stdin.read()
    if not text.strip():
        print("tiiny-show: no text to show", file=sys.stderr)
        return 2
    if what == "html":
        print(html_file(text, "--plain" in argv[1:]))
        return 0
    if what == "tk-text":
        if "--rich" in argv[1:]:
            text = layout(text, False)[0]
        try:
            tk_text(option(argv, "--title", "ttt"), text)
        except ImportError:
            print("tiiny-show: no tkinter in this Python; install the python3-tk package",
                  file=sys.stderr)
            return 3
        return 0
    out, engine = layout(text, "--colour" in argv[1:])
    tiinylib.trace("engine=%s" % engine)
    sys.stdout.write(out)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
