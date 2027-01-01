#!/usr/bin/env python3
"""examples/webcrawl.py: map, crawl and scrape a site with duckeye; rank with ttt.

    python3 tests/test_webcrawl.py

Hermetic: a site served from a temp folder on a loopback port, and a stand-in
for `ttt rerank` (WEBCRAWL_TTT) that ranks by reversing its candidates, so a
test can tell ranked output from input order. Needs `duckeye` on PATH, and
SKIPS loudly without it.
"""
import functools
import http.server
import os
import shutil
import subprocess
import sys
import tempfile
import threading

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import test_device as td  # noqa: E402
from test_device import check  # noqa: E402

SCRIPT = os.path.join(os.path.dirname(HERE), "examples", "webcrawl.py")

if shutil.which("duckeye") is None:
    print("SKIPPED: duckeye is not on PATH, so webcrawl was not exercised.")
    raise SystemExit(0)

NAV = '<nav><a href="/">Home</a> <a href="/docs/a.html">A</a></nav>'
PAGES = {
    "index.html": f'<html><head><title>Home</title></head><body>{NAV}<main><h1>Home</h1>'
                  '<p>Start <a href="/docs/a.html#top">here</a>, or <a href="/blog/post.html">the blog</a>.'
                  ' Off site: <a href="https://elsewhere.invalid/x">x</a>.'
                  ' Disallowed by robots.txt: <a href="/private/p.html">p</a>.'
                  ' Moved: <a href="/old.html">old</a>.</p></main></body></html>',
    "docs/a.html": f'<html><body>{NAV}<main><h1>Page A</h1><p>Alpha text. Next: '
                   '<a href="b.html">B</a>. Hidden: <a href="/private/p.html">P</a>.</p></main></body></html>',
    "docs/b.html": f'<html><body>{NAV}<main><h1>Page B</h1><p>Bravo text. '
                   '<a href="/docs/c.html">C</a></p></main></body></html>',
    "docs/c.html": f'<html><body>{NAV}<main><h1>Page C</h1><p>Charlie text.</p></main></body></html>',
    "blog/post.html": f'<html><body>{NAV}<main><h1>Post</h1><p>Blog text.</p></main></body></html>',
    "private/p.html": '<html><body><h1>Private</h1><p>Never fetched.</p></body></html>',
    "robots.txt": "User-agent: *\nDisallow: /private/\n",
    "sitemap.xml": '<?xml version="1.0"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
                   '<url><loc>{base}/docs/c.html</loc></url><url><loc>{base}/only-in-sitemap.html</loc></url>'
                   '</urlset>\n',
}


class Quiet(http.server.SimpleHTTPRequestHandler):
    hits = []

    def log_message(self, *a):
        Quiet.hits.append(self.path)

    def do_GET(self):
        if self.path == "/old.html":  # a moved page, as duckdb.org's select.html -> select
            self.send_response(301)
            self.send_header("Location", "/docs/a.html")
            self.end_headers()
            return
        super().do_GET()


def serve():
    root = tempfile.mkdtemp()
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=root))
    base = "http://127.0.0.1:%d" % srv.server_address[1]
    for name, text in PAGES.items():
        path = os.path.join(root, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            f.write(text.replace("{base}", base))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return base


def run(*args, **env):
    fake = os.path.join(tempfile.mkdtemp(), "fake-ttt")
    with open(fake, "w") as f:
        # rerank QUERY --file F  ->  the lines of F, reversed and numbered, as ttt prints them
        f.write('#!/bin/sh\nf=$(eval echo \\${$#}); tac "$f" | nl -w1 -s". "\n')
    os.chmod(fake, 0o755)
    p = subprocess.run([sys.executable, SCRIPT, *args], capture_output=True, text=True, timeout=120,
                       env=dict(os.environ, WEBCRAWL_TTT=fake, WEBCRAWL_DELAY="0", **env))
    return p.returncode, p.stdout, p.stderr


BASE = serve()

print("== map: the sitemap and the start page's links, on this host only ==")
rc, out, err = run("map", BASE + "/")
urls = all_urls = out.split()
check("exit 0", rc == 0, err)
check("a sitemap URL is listed", BASE + "/only-in-sitemap.html" in urls, urls)
check("a link from the page is listed", BASE + "/blog/post.html" in urls, urls)
check("a fragment is dropped, so a URL is listed once",
      urls.count(BASE + "/docs/a.html") == 1 and not any("#" in u for u in urls), urls)
check("an off-site link is not listed", urls and not any("elsewhere.invalid" in u for u in urls), urls)

print("\n== map --search: ranked by the reranker, filtered to the query's words ==")
rc, out, err = run("map", BASE + "/", "--search", "docs")
urls = out.split()
check("only URLs with the query's word", urls and all("docs" in u for u in urls), urls)
want = [u for u in all_urls if "docs" in u][::-1]  # the stand-in reranker reverses
check("in the reranker's order, not input order", len(want) > 1 and urls == want, (urls, want))

# The cap on what reaches the reranker keeps the URLs that match MORE of the
# query's words. Measured on duckdb.org: "window functions" matched hundreds of
# URLs on "functions" alone, and a first-200 cap could drop window_functions.
# Input order puts /docs/c.html (one word) first; /docs/a.html matches two.
rc, out, err = run("map", BASE + "/", "--search", "docs a", "--rerank-max", "1")
check("--rerank-max 1 keeps the URL matching most words", out.split() == [BASE + "/docs/a.html"], out)

print("\n== crawl: breadth first, robots.txt, depth and limit ==")
out_dir = tempfile.mkdtemp()
Quiet.hits.clear()
rc, out, err = run("crawl", BASE + "/", "--out", out_dir, "--depth", "2", "--limit", "10")
files = sorted(os.listdir(out_dir))
check("exit 0", rc == 0, err)
check("a disallowed page is never fetched", "/docs/a.html" in Quiet.hits and not any(h.startswith("/private/") for h in Quiet.hits), Quiet.hits)
check("depth 2 reaches B but not C (C is depth 3)",
      any("b" in f for f in files) and not any(f.endswith("c.md") for f in files), files)
a_md = [f for f in files if f.endswith("a.md")]
text = open(os.path.join(out_dir, a_md[0])).read() if a_md else ""
check("each page is written as main-content markdown", "Alpha text" in text, text[:300])
check("the navigation menu is not in the page's markdown", "Alpha text" in text and "Home" not in text.split("Page A", 1)[-1], text[:300])

out_lines = out.split()
check("a redirect to a page already crawled is fetched but written once",
      "/old.html" in Quiet.hits and not any(f.startswith("old") for f in files)
      and not any(u.endswith("/old.html") for u in out_lines), (out_lines, files))

print("\n== crawl --limit, --include and --exclude ==")
out_dir = tempfile.mkdtemp()
rc, out, err = run("crawl", BASE + "/", "--out", out_dir, "--limit", "2")
check("--limit 2 writes 2 pages", len(os.listdir(out_dir)) == 2, os.listdir(out_dir))
out_dir = tempfile.mkdtemp()
rc, out, err = run("crawl", BASE + "/", "--out", out_dir, "--depth", "3", "--include", "/docs/",
                   "--exclude", "c\\.html")
files = sorted(os.listdir(out_dir))
check("--include keeps only /docs/ pages (the start page is always fetched)",
      any(f.endswith("b.md") for f in files) and not any("blog" in f for f in files), files)
check("--exclude drops c.html", any(f.endswith("a.md") for f in files) and not any(f.endswith("c.md") for f in files), files)

print("\n== scrape: several URLs, one markdown document each ==")
rc, out, err = run("scrape", BASE + "/docs/a.html", BASE + "/docs/b.html")
check("exit 0", rc == 0, err)
check("both pages, in order", out.find("Alpha text") >= 0 and out.find("Alpha text") < out.find("Bravo text"), out[:400])

print("\n%d passed, %d failed" % (td.passed, td.failed))
sys.exit(1 if td.failed else 0)
