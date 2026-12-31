#!/usr/bin/env python3
"""Map, crawl and scrape a web site with duckeye; rank URLs with the Tiiny.

    webcrawl.py map URL [--search QUERY] [--limit N] [--keep-query]
    webcrawl.py crawl URL --out DIR [--depth N] [--limit N] [--include RE] [--exclude RE]
    webcrawl.py scrape URL...

A local stand-in for a hosted scraping API. duckeye does the reading: a page's
main content as markdown (`--reader -t md`), its links (`-Q a`), and a sitemap
(`-d -c loc`, through webbed's read_xml). `ttt rerank` orders `map --search`.

- map    the site's sitemap.xml and the start page's links: this host only, no
         fragments, query strings dropped unless --keep-query. One URL per line.
- crawl  breadth first from URL, within its host. robots.txt is obeyed. Each page
         is written to DIR as markdown, one file per page. The start page is always
         fetched; --include and --exclude (regexes on the full URL) decide which
         links join the queue.
- scrape each URL's main content as markdown, in order, to stdout.

It does not run JavaScript, so a page that builds itself in the browser comes
back nearly empty. Links inside a table used for layout are lost (a webbed
limit), so such a page maps and crawls short.

Environment: WEBCRAWL_DELAY (seconds between requests, default 1),
WEBCRAWL_TTT (the ttt to call, default `ttt`).
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import urllib.robotparser
from collections import deque

AGENT = "webcrawl/0.1 (duckeye)"
MAX_BYTES = 10 * 1024 * 1024
DELAY = float(os.environ.get("WEBCRAWL_DELAY", "1"))
TTT = os.environ.get("WEBCRAWL_TTT", "ttt")
WORK = tempfile.mkdtemp(prefix="webcrawl-")


def say(msg):
    print(f"webcrawl: {msg}", file=sys.stderr)


_last = [0.0]


def fetch(url):
    """-> (final_url, body bytes, content type), or None on any failure (said on stderr)."""
    wait = _last[0] + DELAY - time.monotonic()
    if wait > 0:
        time.sleep(wait)
    _last[0] = time.monotonic()
    try:
        req = urllib.request.Request(url, headers={"User-Agent": AGENT})
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.geturl(), r.read(MAX_BYTES), r.headers.get_content_type()
    except (urllib.error.URLError, OSError, ValueError) as e:
        say(f"{url}: {e}")
        return None


def save(body, suffix):
    fd, path = tempfile.mkstemp(suffix=suffix, dir=WORK)
    with os.fdopen(fd, "wb") as f:
        f.write(body)
    return path


def duckeye(*args):
    r = subprocess.run(["duckeye", *args], capture_output=True, text=True)
    return r.stdout if r.returncode == 0 else ""


def clean(url, keep_query=False):
    """Absolute http(s) URL without fragment (and query), or None."""
    p = urllib.parse.urlsplit(url)
    if p.scheme not in ("http", "https") or not p.netloc:
        return None
    return urllib.parse.urlunsplit((p.scheme, p.netloc, p.path or "/", p.query if keep_query else "", ""))


def links(html_path, base, keep_query=False):
    """The page's links, resolved against base, in page order, once each."""
    seen, out = set(), []
    for line in duckeye("-Q", "a", "-d", "-c", "attributes", "-t", "jsonl", html_path).splitlines():
        try:
            href = (json.loads(line).get("attributes") or {}).get("href")
        except json.JSONDecodeError:
            continue
        u = clean(urllib.parse.urljoin(base, href), keep_query) if href else None
        if u and u not in seen:
            seen.add(u)
            out.append(u)
    return out


def markdown(html_path):
    return duckeye("--reader", "-t", "md", html_path)


def same_host(a, b):
    return urllib.parse.urlsplit(a).netloc == urllib.parse.urlsplit(b).netloc


def robots_for(url):
    p = urllib.parse.urlsplit(url)
    rp = urllib.robotparser.RobotFileParser()
    got = fetch(f"{p.scheme}://{p.netloc}/robots.txt")
    rp.parse(got[1].decode("utf-8", "replace").splitlines() if got else [])
    return rp


def sitemap(url, keep_query):
    p = urllib.parse.urlsplit(url)
    got = fetch(f"{p.scheme}://{p.netloc}/sitemap.xml")
    if not got:
        return []
    out = []
    for line in duckeye("-d", "-c", "loc", "-t", "jsonl", save(got[1], ".xml")).splitlines():
        try:
            u = clean(json.loads(line).get("loc") or "", keep_query)
        except json.JSONDecodeError:
            continue
        if u:
            out.append(u)
    return out


def cmd_map(a):
    start = clean(a.url, True)
    urls, seen = [], set()
    got = fetch(start)
    page = links(save(got[1], ".html"), got[0], a.keep_query) if got else []
    for u in sitemap(start, a.keep_query) + page:
        if u not in seen and same_host(u, start):
            seen.add(u)
            urls.append(u)
    if a.search:
        words = [w for w in re.split(r"\W+", a.search.lower()) if w]
        # Keep the URLs that match the most words, so the cap cannot drop the best:
        # on duckdb.org "functions" alone matched hundreds of URLs.
        score = {u: sum(w in u.lower() for w in words) for u in urls}
        hits = sorted((u for u in urls if score[u]), key=lambda u: -score[u])[:a.rerank_max]
        if hits:
            path = save("\n".join(hits).encode() + b"\n", ".txt")
            r = subprocess.run([TTT, "-q", "rerank", a.search, "--file", path], capture_output=True, text=True)
            if r.returncode != 0:
                raise SystemExit(f"webcrawl: {TTT} rerank failed: {r.stderr.strip()[:300]}")
            hits = [ln.split(". ", 1)[1] for ln in r.stdout.splitlines() if ". " in ln]
        urls = hits
    print("\n".join(urls[:a.limit]))


def cmd_crawl(a):
    start = clean(a.url, a.keep_query)
    inc = re.compile(a.include) if a.include else None
    exc = re.compile(a.exclude) if a.exclude else None
    rp = robots_for(start)
    os.makedirs(a.out, exist_ok=True)
    queue, seen, done, written = deque([(start, 1)]), {start}, set(), 0
    while queue and written < a.limit:
        url, depth = queue.popleft()
        if not rp.can_fetch(AGENT, url):
            say(f"robots.txt disallows {url}")
            continue
        got = fetch(url)
        if not got or got[2] not in ("text/html", "application/xhtml+xml"):
            continue
        # A redirect can land on a page already crawled (duckdb.org: select.html
        # -> select). Name and dedupe by where it landed, not by what was asked.
        url = clean(got[0], a.keep_query) or url
        if url in done or not same_host(url, start):
            continue
        done.add(url)
        path = save(got[1], ".html")
        name = re.sub(r"[^A-Za-z0-9._-]+", "_", urllib.parse.urlsplit(url).path.strip("/")) or "index"
        name = re.sub(r"\.html?$", "", name)
        with open(os.path.join(a.out, name + ".md"), "w") as f:
            f.write(f"<!-- source: {url} -->\n" + markdown(path))
        written += 1
        print(url)
        if depth >= a.depth:
            continue
        for u in links(path, got[0], a.keep_query):
            if u in seen or not same_host(u, start):
                continue
            if (inc and not inc.search(u)) or (exc and exc.search(u)):
                continue
            seen.add(u)
            queue.append((u, depth + 1))


def cmd_scrape(a):
    rc = 0
    for url in a.urls:
        got = fetch(url)
        if not got:
            rc = 1
            continue
        sys.stdout.write(f"<!-- source: {url} -->\n" + markdown(save(got[1], ".html")) + "\n")
    return rc


def main():
    if shutil.which("duckeye") is None:
        raise SystemExit("webcrawl: duckeye is not on PATH")
    ap = argparse.ArgumentParser(description="map, crawl and scrape a site with duckeye")
    sub = ap.add_subparsers(dest="cmd", required=True)
    m = sub.add_parser("map", help="list a site's URLs")
    m.add_argument("url")
    m.add_argument("--search", help="keep URLs with these words, ranked by ttt rerank")
    m.add_argument("--limit", type=int, default=5000)
    m.add_argument("--rerank-max", type=int, default=200, help="most URLs sent to the reranker")
    m.add_argument("--keep-query", action="store_true")
    c = sub.add_parser("crawl", help="fetch a site's pages as markdown files")
    c.add_argument("url")
    c.add_argument("--out", required=True)
    c.add_argument("--depth", type=int, default=3, help="the start page is depth 1")
    c.add_argument("--limit", type=int, default=50)
    c.add_argument("--include", help="regex a link's full URL must match")
    c.add_argument("--exclude", help="regex a link's full URL must not match")
    c.add_argument("--keep-query", action="store_true")
    s = sub.add_parser("scrape", help="main content of each URL as markdown")
    s.add_argument("urls", nargs="+")
    a = ap.parse_args()
    try:
        return {"map": cmd_map, "crawl": cmd_crawl, "scrape": cmd_scrape}[a.cmd](a) or 0
    finally:
        shutil.rmtree(WORK, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
