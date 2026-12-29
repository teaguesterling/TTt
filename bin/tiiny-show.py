#!/usr/bin/env python3
"""How ttt shows an answer or a picture to a person.

    tiiny-show.py layout [--colour]     text on stdin -> laid-out text on stdout
    tiiny-show.py html [--plain]        text on stdin -> the path of one HTML page
    tiiny-show.py tk-text --title T [--rich]   text on stdin -> a window
    tiiny-show.py tk-entry --label L    a one-line entry window -> the text on stdout
    tiiny-show.py pick --via zenity|terminal|tk [--title T] [--other]
                                        options as a JSON list on stdin -> the picked one as JSON
    tiiny-show.py open OPENER FILE      start the desktop's opener on FILE; do not wait
    tiiny-show.py image --via NAME [--open OPENER] FILE     draw or open a picture

Nothing here talks to the device. Every engine is optional and found at run time:
duckeye first, then a Python module, then the text as it was written. A person
always gets the answer; a missing or failing engine costs the layout only.
"""
import argparse
import html
import html.parser
import io
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
import tiinylib  # noqa: E402  (note, trace)

CSI = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]")
PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; form-action 'none'; base-uri 'none'">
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
    except (OSError, ValueError, subprocess.SubprocessError):   # ValueError: bytes that are not text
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
    try:
        buf = io.StringIO()
        Console(file=buf, width=width, force_terminal=colour,
                color_system="standard" if colour else None).print(Markdown(text))
    except Exception as e:     # the layout is a nicety; the answer is not
        tiinylib.note("the rich module could not lay this out (%s); showing it as written"
                      % type(e).__name__)
        return text, "none"
    return "\n".join(line.rstrip() for line in buf.getvalue().split("\n")), "rich"


# What a rendered answer may hold. Everything else is left out: the answer comes
# from a model, and a model repeats what it was given.
TAGS = frozenset("h1 h2 h3 h4 h5 h6 p br hr blockquote pre code em strong b i u s del ins "
                 "sub sup kbd mark ul ol li dl dt dd table thead tbody tfoot tr th td caption "
                 "a span div".split())
VOID = frozenset(("br", "hr"))
SKIP = frozenset(("script", "style"))    # their text is code, so it is not shown either
ATTRS = {"a": ("href", "title"), "td": ("colspan", "rowspan", "align"),
         "th": ("colspan", "rowspan", "align", "scope"), "ol": ("start",), "code": ("class",)}
LINK = re.compile(r"(https?://|mailto:|#)", re.I)


class Tamer(html.parser.HTMLParser):
    """Write a converter's HTML again from an allowlist of tags and attributes."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out, self.open, self.skip = [], [], 0

    def handle_starttag(self, tag, attrs):
        if tag in SKIP:
            self.skip += 1
        if self.skip:
            return
        if tag == "img":                     # no picture is loaded; its description stays
            alt = dict(attrs).get("alt") or ""
            self.out.append(html.escape("[%s]" % alt, quote=False) if alt else "")
            return
        if tag not in TAGS:
            return
        kept = []
        for name, value in attrs:
            value = value or ""
            if name not in ATTRS.get(tag, ()) and name != "id":
                continue
            if name == "href" and not LINK.match(value.strip()):
                continue
            if name in ("id", "class") and not re.fullmatch(r"[\w -]{1,80}", value):
                continue
            kept.append(' %s="%s"' % (name, html.escape(value, quote=True)))
        self.out.append("<%s%s>" % (tag, "".join(kept)))
        if tag not in VOID:
            self.open.append(tag)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag in SKIP:
            self.skip -= 1

    def handle_endtag(self, tag):
        if tag in SKIP:
            self.skip = max(0, self.skip - 1)
            return
        if self.skip or tag not in self.open:
            return
        while self.open:                     # close what is open inside it, too
            inner = self.open.pop()
            self.out.append("</%s>" % inner)
            if inner == tag:
                break

    def handle_data(self, data):
        if not self.skip:
            self.out.append(html.escape(data, quote=False))

    def result(self):
        self.close()
        if self.skip:                        # a script or style that never closes hides the rest
            raise ValueError("an unclosed script or style tag")
        return "".join(self.out) + "".join("</%s>" % t for t in reversed(self.open))


def tame(body):
    """A converter's HTML, written again with the allowed tags and attributes only."""
    parser = Tamer()
    parser.feed(body)
    return parser.result()


def to_html(text, plain=False):
    """(a whole HTML document, engine): engine is "duckeye", "markdown" or "pre"."""
    if plain:
        return PAGE % ("<pre>%s</pre>" % html.escape(text)), "pre"
    body, engine = duckeye(text, "html"), "duckeye"
    if not body:
        try:
            import markdown
            body, engine = markdown.markdown(text, extensions=["tables", "fenced_code"]), "markdown"
        except ImportError:
            return PAGE % ("<pre>%s</pre>" % html.escape(text)), "pre"
        except Exception as e:      # a converter that breaks costs the layout, not the page
            tiinylib.note("the markdown module could not lay this out (%s); showing it as written"
                          % type(e).__name__)
            return PAGE % ("<pre>%s</pre>" % html.escape(text)), "pre"
    try:
        return PAGE % tame(body), engine
    except ValueError as e:
        tiinylib.note("the page could not be laid out safely (%s); showing the text as written" % e)
        return PAGE % ("<pre>%s</pre>" % html.escape(text)), "pre"


runtime_dir = tiinylib.runtime_dir


def sweep(folder, days=1):
    """Remove ttt's own pages in `folder` that are older than `days`."""
    limit = time.time() - days * 86400
    for name in os.listdir(folder):
        path = os.path.join(folder, name)
        try:
            if name.startswith("answer-") and name.endswith(".html") and os.lstat(path).st_mtime < limit:
                os.remove(path)
        except OSError:
            pass


def html_file(text, plain=False):
    """Write the page for `text`; return its path. mkstemp makes it 0600."""
    doc, engine = to_html(text, plain)
    folder = runtime_dir()
    sweep(folder)
    fd, path = tempfile.mkstemp(prefix="answer-", suffix=".html", dir=folder)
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


CONTROL = re.compile(r"\x1b\][^\x07\x1b]*(\x07|\x1b\\)?|\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b.?|[\x00-\x1f\x7f-\x9f]")
BIDI = re.compile("[\u061c\u200e\u200f\u202a-\u202e\u2066-\u2069]")    # marks that turn the text direction
OTHER = "Something else…"


def clean(text):
    """`text` on one line, with no escape sequence and no control character."""
    return " ".join(CONTROL.sub(" ", BIDI.sub("", text)).split())


def read_options(raw):
    """The list of {"label", "detail"} that `pick` was given; ValueError when it is not one."""
    items = json.loads(raw)
    if not isinstance(items, list) or not items:
        raise ValueError("no options")
    out = []
    for item in items:
        if not isinstance(item, dict) or not str(item.get("label") or "").strip():
            raise ValueError("an option with no label")
        out.append({"label": str(item["label"]), "detail": str(item.get("detail") or "")})
    return out


def typed(text):
    return {"label": text, "detail": "", "other": True}


def pick_zenity(options, title, other):
    """A zenity list. Row numbers are a hidden column, so two equal labels stay apart."""
    rows = []
    for i, o in enumerate(options, 1):
        rows += [str(i), clean(o["label"]), clean(o["detail"])]
    if other:
        rows += ["0", OTHER, ""]
    # zenity 4.0.1 (measured) shifts every cell when one starts with -, also after
    # `--`. A word joiner before it is not shown, and the answer is a row number.
    rows = ["\u2060" + c if c.startswith("-") else c for c in rows]
    # zenity reads the text of a list as Pango markup (4.0.1, measured), so it is escaped.
    p = subprocess.run(["zenity", "--list", "--title=ttt", "--text=" + html.escape(clean(title), quote=False),
                        "--width=640",
                        "--height=360", "--column=#", "--column=Option", "--column=", "--hide-column=1",
                        "--print-column=1", "--hide-header", "--"] + rows,
                       capture_output=True, text=True)
    got = p.stdout.strip().split("|")[0]
    if p.returncode or not got:
        return None
    if not (got.isascii() and got.isdigit()) or int(got) > len(options) or (got == "0" and not other):
        raise RuntimeError("zenity answered %r, which is not a row" % got[:40])
    if got == "0":
        e = subprocess.run(["zenity", "--entry", "--title=ttt", "--width=420", "--text=" + clean(title)],
                           capture_output=True, text=True)
        text = e.stdout.strip()
        return typed(text) if not e.returncode and text else None
    return dict(options[int(got) - 1], index=int(got) - 1)


def pick_terminal(options, title, other):
    """A numbered prompt on /dev/tty, so stdout and stdin stay free for a pipe. OSError: no terminal."""
    with open("/dev/tty") as keys, open("/dev/tty", "w") as tty:
        tty.write("%s\n" % clean(title))
        for i, o in enumerate(options, 1):
            tty.write("  %d  %s%s\n" % (i, clean(o["label"]),
                                         "  —  " + clean(o["detail"]) if o["detail"] else ""))
        ask = "Number%s (Enter to cancel): " % (
            ", or type your own (digits only are a row number)" if other else "")
        for _ in range(3):
            tty.write(ask)
            tty.flush()
            line = keys.readline()
            answer = line.strip()
            if not line or not answer or answer.lower() == "q":
                return None
            if (answer.isascii() and answer.isdigit()) and 1 <= int(answer) <= len(options):
                return dict(options[int(answer) - 1], index=int(answer) - 1)
            for i, o in enumerate(options):
                if clean(o["label"]).lower() == answer.lower():
                    return dict(o, index=i)
            if other and not (answer.isascii() and answer.isdigit()):
                return typed(answer)
            tty.write("That is not one of them.\n")
    return None


def pick_tk(options, title, other):
    """A tkinter list: double-click or Enter picks, Escape cancels."""
    import tkinter
    root = tkinter.Tk()
    root.title("ttt")
    got = []
    tkinter.Label(root, text=clean(title)).pack(padx=12, pady=(12, 4))
    box = tkinter.Listbox(root, width=80, height=min(12, len(options) + 1))
    for o in options:
        box.insert("end", clean(o["label"]) + ("  —  " + clean(o["detail"]) if o["detail"] else ""))
    box.pack(padx=12, pady=4, fill="both", expand=True)
    box.selection_set(0)            # the keyboard works at once: arrows move, Enter picks
    box.activate(0)
    box.focus_set()
    entry = None
    if other:
        entry = tkinter.Entry(root, width=60)
        entry.pack(padx=12, pady=(0, 12))

    def done(event=None):
        text = entry.get().strip() if entry is not None else ""
        chosen = box.curselection()
        if text:
            got.append(typed(text))
        elif chosen:
            got.append(dict(options[chosen[0]], index=chosen[0]))
        root.destroy()

    box.bind("<Double-Button-1>", done)
    root.bind("<Return>", done)
    root.bind("<Escape>", lambda e: root.destroy())
    root.mainloop()
    return got[0] if got else None


def pick(argv):
    """The `pick` command: options as JSON on stdin, the picked one as JSON on stdout."""
    ap = argparse.ArgumentParser(prog="tiiny-show pick")
    ap.add_argument("--via", default="terminal")
    ap.add_argument("--title", default="Pick one")      # --title=TEXT, when TEXT may start with -
    ap.add_argument("--other", action="store_true")
    a = ap.parse_args(argv)
    via = a.via
    ways = {"zenity": pick_zenity, "terminal": pick_terminal, "tk": pick_tk}
    if via not in ways:
        print("tiiny-show: pick --via takes zenity, terminal or tk, not '%s'" % via, file=sys.stderr)
        return 2
    try:
        options = read_options(sys.stdin.read())
    except ValueError as e:
        print("tiiny-show: pick needs a JSON list of options with a label (%s)" % e, file=sys.stderr)
        return 2
    try:
        got = ways[via](options, a.title or "Pick one", a.other)
    except ImportError:
        print("tiiny-show: no tkinter in this Python; install the python3-tk package", file=sys.stderr)
        return 3
    except OSError as e:
        print("tiiny-show: no %s to ask on (%s)" % ("terminal" if via == "terminal" else via,
                                                    e.strerror or e), file=sys.stderr)
        return 3
    except Exception as e:      # the UI broke: not the exit 1 of a person who cancels
        print("tiiny-show: %s could not show the list (%s)" % (via, e), file=sys.stderr)
        return 3
    if got is None:
        return 1
    print(json.dumps(got, ensure_ascii=False))
    return 0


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
    if path.startswith("-"):        # a name like -x.png must not read as an option
        path = "./" + path
    if opener:
        start(opener, path)
    for argv, out in ((viewer(via), sys.stderr),):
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


def start(opener, path):
    """Hand `path` to the desktop's opener and do not wait: a viewer can stay open for hours."""
    try:
        subprocess.Popen([opener, path], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True)
    except OSError as e:
        tiinylib.warn("ttt: %s could not open %s (%s)" % (opener, path, type(e).__name__))


def option(argv, name, default=""):
    return argv[argv.index(name) + 1] if name in argv[:-1] else default


def main(argv):
    # Nothing here talks to the device. A viewer or a browser can stay open for
    # hours, so no child of this helper gets the device key.
    for name in ("TIINY_AUTH_KEY", "TTT_KEY_SOURCE"):
        os.environ.pop(name, None)
    what = argv[0] if argv else ""
    if what == "open":                       # open OPENER FILE
        start(argv[1], argv[2])
        return 0
    if what == "pick":
        return pick(argv[1:])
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
        except Exception as e:
            print("tiiny-show: tkinter could not open a window (%s)" % e, file=sys.stderr)
            return 1
        if got is None:
            return 1
        print(got)
        return 0
    if what == "as":                         # as json|html|rich [--colour]: text on stdin
        text = sys.stdin.read()
        form = argv[1] if len(argv) > 1 else ""
        if form == "json":
            print(json.dumps({"result": text.rstrip("\n")}, ensure_ascii=False))
        elif form == "html":
            doc, engine = to_html(text)
            tiinylib.trace("engine=%s" % engine)
            sys.stdout.write(doc if doc.endswith("\n") else doc + "\n")
        elif form == "rich":
            out, engine = layout(text, "--colour" in argv[2:])
            tiinylib.trace("engine=%s" % engine)
            sys.stdout.write(out)
        else:
            print("usage: tiiny-show.py as json|html|rich [--colour]   (text on stdin)", file=sys.stderr)
            return 2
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
        try:
            print(html_file(text, "--plain" in argv[1:]))
        except Exception as e:
            print("tiiny-show: could not make the page (%s: %s)" % (type(e).__name__, e), file=sys.stderr)
            return 1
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
        except Exception as e:
            print("tiiny-show: tkinter could not open a window (%s)" % e, file=sys.stderr)
            return 1
        return 0
    out, engine = layout(text, "--colour" in argv[1:])
    tiinylib.trace("engine=%s" % engine)
    sys.stdout.write(out)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
