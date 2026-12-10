#!/usr/bin/env python3
"""tiiny librarian — answer a question from a tiibrarian corpus. LOOSE mode.

  ./tiiny-librarian.py "how do you purify water with bleach"
  ./tiiny-librarian.py --raw --topk 5 "field expedient antenna"

This is a RELAXED cordexa. The full pipeline retrieves, synthesizes, and then
grounds: a claim survives only if it quotes a span verbatim from the page it
cites, and the answer abstains when none survive. That check is deliberately
NOT here.

What that costs you, stated plainly: the model can say things the passages do
not support, and the citations tell you which pages were RETRIEVED, not that
the sentence next to [3] is actually in page 3. Treat the answer as a lead and
the locators as where to look. The grounded path is `corpus.ask_grounded`.

What is real: the retrieval. Two-stage vector search over page embeddings —
HNSW on a stored 256-d truncation, then an exact re-rank on the full 1024-d
vector (recall 0.987 at shortlist 100, 0.996 at 200). The query MUST be
embedded by the same NPU encoder that built the index; corpus.embed_query
raises rather than falling back to the device's CPU embedder, whose vectors
are close enough to look fine and retrieve worse.

Needs: the NPU embedder resident, a chat model resident (unless --raw), and a
corpus. TIIBRARIAN_CORPUS names the database; TIIBRARIAN_HOME the checkout.
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
import tiinylib  # noqa: E402  (which device, its key, and the request)

TIIBRARIAN = os.path.expanduser(os.environ.get("TIIBRARIAN_HOME", "~/Projects/tiibrarian"))
ROUTE = os.environ.get("TIINY_ROUTE", "default")


def device():
    try:
        return tiinylib.resolve()
    except tiinylib.DeviceError as e:
        raise SystemExit(f"tiiny-librarian: {e}")


def import_corpus(corpus_path):
    """Import tiibrarian's corpus module.

    Both the corpus path and the token are read by that module AT IMPORT TIME,
    so they are placed in the environment first — setting them afterwards binds
    nothing and fails later, at the embedder, with a confusing message.
    """
    if corpus_path:
        os.environ["TIIBRARIAN_CORPUS"] = os.path.abspath(os.path.expanduser(corpus_path))
    d = device()  # corpus reads both from the environment
    os.environ.setdefault("TIINY_AUTH_KEY", d.key)
    os.environ.setdefault("TIINY_IP", d.addr)
    if not os.path.isdir(TIIBRARIAN):
        raise SystemExit(f"tiiny-librarian: no tiibrarian checkout at {TIIBRARIAN}\n"
                         f"                 set TIIBRARIAN_HOME to point at one.")
    sys.path.insert(0, TIIBRARIAN)
    try:
        import corpus                                    # noqa: E402
    except ImportError as e:
        raise SystemExit(f"tiiny-librarian: cannot import tiibrarian's corpus module "
                         f"({e}).\n                 duckdb is required — this needs an "
                         f"interpreter that has it,\n                 not necessarily the "
                         f"one `ttt` runs by default.")
    # Checked HERE, before the caller embeds anything: the embedding is an NPU
    # round trip, and spending it on a question that cannot be answered — then
    # failing with a duckdb traceback — is the wrong order and the wrong error.
    if not os.path.exists(corpus.CORPUS):
        raise SystemExit(f"tiiny-librarian: no corpus at {corpus.CORPUS}\n"
                         f"                 set TIIBRARIAN_CORPUS or pass --corpus.")
    return corpus


def chat(prompt, max_tokens=1200):
    """The device's answer. An empty one raises, saying which kind of empty."""
    try:
        return device().ask(prompt, ROUTE, max_tokens, temperature=0)
    except tiinylib.DeviceError as e:
        raise SystemExit(f"tiiny-librarian: {e}")


def passage(corpus, hit, chars):
    text = " ".join((hit["text"] or "").split())
    if len(text) > chars:
        text = text[:chars].rsplit(" ", 1)[0] + " …"
    return text


def main():
    ap = argparse.ArgumentParser(description="loose retrieval over a tiibrarian corpus")
    ap.add_argument("question")
    ap.add_argument("--topk", type=int, default=8, help="passages to retrieve (default 8)")
    ap.add_argument("--shortlist", type=int, default=200,
                    help="coarse shortlist before the exact re-rank (default 200)")
    ap.add_argument("--chars", type=int, default=1200, help="max chars per passage")
    ap.add_argument("--corpus", help="corpus .duckdb (default: $TIIBRARIAN_CORPUS)")
    ap.add_argument("--raw", action="store_true",
                    help="print the retrieved passages and stop — no model, no summary")
    ap.add_argument("--quiet", action="store_true")
    a = ap.parse_args()

    log = (lambda m: None) if a.quiet else (lambda m: print(m, file=sys.stderr, flush=True))
    corpus = import_corpus(a.corpus)
    log(f"[librarian] corpus={corpus.CORPUS}")

    qvec = corpus.embed_query(a.question)               # NPU embedder; raises if absent
    try:
        con = corpus.connect()
    except Exception as e:                              # locked, unreadable, not a database
        raise SystemExit(f"tiiny-librarian: cannot open {corpus.CORPUS}: "
                         f"{type(e).__name__}: {str(e).splitlines()[0]}")
    try:
        hits = corpus.retrieve(qvec, topk=a.topk, shortlist=a.shortlist, con=con)
    finally:
        con.close()
    if not hits:
        print("tiiny-librarian: nothing retrieved", file=sys.stderr)
        return 1
    log(f"[librarian] {len(hits)} passages, best score {hits[0]['score']:.3f}")

    # Said on stderr so it cannot be mistaken for part of the answer, and on BOTH
    # paths: --raw is the one most likely to be piped somewhere that keeps it.
    log("[librarian] loose mode — retrieval is exact, claims are NOT checked "
        "against the passages")

    numbered = [(h["n"], corpus.locator_str(h), passage(corpus, h, a.chars)) for h in hits]
    if a.raw:
        for n, loc, text in numbered:
            print(f"[{n}] {loc}\n{text}\n")
        return 0

    body = "\n\n".join(f"[{n}] {loc}\n{text}" for n, loc, text in numbered)
    prompt = ("Answer the question using ONLY the numbered passages below. Cite the "
              "passages you rely on as [n]. If they do not answer the question, say so "
              "plainly rather than filling the gap.\n\n"
              f"Question: {a.question}\n\nPassages:\n{body}")
    print(chat(prompt))
    print("\nSources")
    for n, loc, _ in numbered:
        print(f"  [{n}] {loc}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
