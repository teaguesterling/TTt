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

What is real: the retrieval. Vector search over page embeddings, done by
tiibrarian. The query MUST be embedded by the same NPU encoder that built the
index; corpus.embed_query raises rather than falling back to another one, whose
vectors are close enough to look fine and retrieve worse.

Needs: the NPU embedder resident, a chat model resident (unless --raw), and a
corpus. tiibrarian's own settings say where the corpus is (TIIBRARIAN_VORTEX_SHARDS,
TIIBRARIAN_SL_DB, or its paths file); TIIBRARIAN_HOME names the checkout.
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
import tiinylib  # noqa: E402  (which device, its key, and the request)

TIIBRARIAN = os.path.expanduser(os.environ.get("TIIBRARIAN_HOME", "~/Projects/tiibrarian"))
ROUTE = os.environ.get("TIINY_ROUTE") or ""   # empty: the loaded chat model, asked for late


def device():
    try:
        return tiinylib.resolve()
    except tiinylib.DeviceError as e:
        raise SystemExit(f"tiiny-librarian: {e}")


# The encoder the corpus index was built with. Another embedding model would
# retrieve, plausibly and worse, so this one is not chosen by role.
EMBEDDER = os.environ.get("TIINY_EMBED_MODEL", "Qwen/Qwen3-Embedding-0.6B")


def missing(why):
    print(f"tiiny-librarian: {why}", file=sys.stderr)
    raise SystemExit(3)


def import_corpus(config_path):
    """Import tiibrarian's corpus module and check it is configured.

    The module reads its paths, the embedder's address and the key AT IMPORT
    TIME, so they are placed in the environment first.
    """
    if config_path:
        os.environ["TIIBRARIAN_CONFIG"] = os.path.abspath(os.path.expanduser(config_path))
    d = device()
    os.environ["TIINY_AUTH_KEY"] = d.key
    os.environ["TIINY_EMBED_URL"] = d.base + "/v1/embeddings"
    if not os.path.isdir(TIIBRARIAN):
        missing(f"no tiibrarian checkout at {TIIBRARIAN}; set TIIBRARIAN_HOME to point at one.")
    sys.path.insert(0, TIIBRARIAN)
    try:
        import corpus                                    # noqa: E402
    except Exception as e:                               # duckdb, cordexa, …
        missing(f"cannot import tiibrarian's corpus module ({type(e).__name__}: {e})")
    # Checked HERE, before the caller embeds anything: the embedding is an NPU
    # round trip, and spending it on a question that cannot be answered is waste.
    for value, name in ((corpus.SHARDS, "TIIBRARIAN_VORTEX_SHARDS"),
                        (corpus.SL_DB, "TIIBRARIAN_SL_DB")):
        if not value:
            missing(f"the corpus is not configured: {name} is not set. Set it, or give "
                    "tiibrarian's paths file with --corpus.")
    return corpus


def chat(prompt, max_tokens=1200):
    """The device's answer. An empty one raises, saying which kind of empty."""
    try:
        # Asked for here, after the embedding: that step may have unloaded it.
        d = device()
        return d.ask(prompt, ROUTE or d.require_chat_model(), max_tokens, temperature=0)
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
    ap.add_argument("--chars", type=int, default=1200, help="max chars per passage")
    ap.add_argument("--corpus", help="tiibrarian's paths file (default: $TIIBRARIAN_CONFIG)")
    ap.add_argument("--raw", action="store_true",
                    help="print the retrieved passages and stop — no model, no summary")
    ap.add_argument("--quiet", action="store_true")
    a = ap.parse_args()

    log = (lambda m: None) if a.quiet else tiinylib.note
    corpus = import_corpus(a.corpus)

    def step(what, fn):
        try:
            return fn()
        except Exception as e:                          # locked, unreadable, refused…
            why = (str(e).splitlines() or [""])[0]
            raise SystemExit(f"tiiny-librarian: cannot {what}: {type(e).__name__}: {why}")

    def embed():
        d = device()
        with d.lock(), d.borrowed(EMBEDDER):            # the device serves one at a time
            return step("embed the question", lambda: corpus.embed_query(a.question))

    qvec = tiinylib.run("ask --librarian", embed)
    con = step("open the corpus", corpus.connect)
    try:
        hits = step("search the corpus", lambda: corpus.retrieve(qvec, topk=a.topk, con=con))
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
    # The instruction is the body of the agent file (share/agents/librarian.md, or the
    # person's own with `builtin: librarian`). The name leaves the environment:
    # tiinylib would add the body a second time, as a system message.
    # With -A NAME of the person's own, the shipped file is in TTT_BUILTIN_FILE and
    # that agent stays the system file.
    agent = os.environ.pop("TTT_BUILTIN_FILE", "") or os.environ.pop("TTT_SYSTEM_FILE", "") or os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "share", "agents", "librarian.md")
    if not os.path.isfile(agent):
        raise SystemExit(f"tiiny-librarian: the agent file {agent} is not there; ask --librarian "
                         "reads its prompt from it (ttt needs its share/ folder beside bin/)")
    instruction = tiinylib.names().split_agent(agent)[1].strip()
    prompt = f"{instruction}\n\nQuestion: {a.question}\n\nPassages:\n{body}"
    print(chat(prompt))
    print("\nSources")
    for n, loc, _ in numbered:
        print(f"  [{n}] {loc}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
