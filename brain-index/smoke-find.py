#!/usr/bin/env python3
"""smoke-find.py -- a scripted (no-model) walker answers canonical "where/was"
questions in <=3 hops, falling through a search waterfall:

Hop 1  MAP.md line whose text contains every keyword (case-insensitive)
Hop 2  an optional session-claim ledger (threads-query.py), hits > 0
Hop 3  brain.py search --json non-empty AND top path exists on disk

The real deployment this is adapted from also has a "sessions I've had"
ledger at hop 2 (a project-specific tool + its own JSONL log). This repo
ships neither -- hop 2 gracefully degrades to "unavailable" (no crash) so
this still demonstrates the actual mechanism: MAP.md answers what it knows
outright, and brain.py's AND->OR fallback (see README.md "Story 2") answers
everything else.

Run:        python brain-index/smoke-find.py            (exit 1 on any miss)
Self-test:  python brain-index/smoke-find.py --self-test
"""
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MAP = ROOT / "MAP.md"
THREADS_QUERY = ROOT / "brain-index" / "threads-query.py"  # not shipped -- hop 2 degrades gracefully
THREADS_JSONL = ROOT / "records" / "threads.jsonl"          # not shipped -- see above
BRAIN = ROOT / "brain-index" / "brain.py"

# q = the human question; map_keywords = what an honest MAP.md line must contain.
QUERIES = [
    {"q": "where do captured links live", "map_keywords": ["captured links"]},
    {"q": "where are the example project docs", "map_keywords": ["projects/", "example"]},
    {"q": "gizmo sprocket", "map_keywords": ["never-in-map-forces-fallback"]},  # deliberately misses MAP + hop2
]


def map_match(map_text, keywords):
    """First MAP.md line containing every keyword (ci), else None."""
    for line in map_text.splitlines():
        low = line.lower()
        if all(k.lower() in low for k in keywords):
            return line.strip()
    return None


def _run(cmd):
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", timeout=120, cwd=str(ROOT))


def threads_hits(query):
    """SUMMARY hits count from threads-query.py, -1 on tool failure/absence."""
    p = _run([sys.executable, str(THREADS_QUERY), "--threads", str(THREADS_JSONL),
              "--query", query, "--top", "3"])
    m = re.search(r'^SUMMARY:\s*(\{.*\})', p.stdout, re.MULTILINE)
    if not m:
        return -1
    return int(json.loads(m.group(1)).get("hits", 0))


def brain_top(query):
    """(path, snippet) of top brain hit whose path exists on disk, else None."""
    p = _run([sys.executable, str(BRAIN), "search", query, "--json", "--limit", "5"])
    try:
        rows = json.loads(p.stdout)
    except (json.JSONDecodeError, ValueError):
        return None
    for r in rows if isinstance(rows, list) else []:
        if (ROOT / r.get("path", "")).exists():
            return r["path"], (r.get("snippet") or "")[:80]
    return None


def ladder(item, map_text, threads_fn=threads_hits, brain_fn=brain_top):
    """Return (hop, surface, evidence) or (None, None, None)."""
    hit = map_match(map_text, item["map_keywords"])
    if hit:
        return 1, "MAP.md", hit[:120]
    if threads_fn(item["q"]) > 0:
        return 2, "threads", "threads-query hits>0"
    top = brain_fn(item["q"])
    if top:
        return 3, "brain", f"{top[0]} :: {top[1]}"
    return None, None, None


def main():
    map_text = MAP.read_text(encoding="utf-8")
    failures = 0
    print(f"# smoke-find over {len(QUERIES)} canonical queries (MAP -> threads -> brain)")
    for item in QUERIES:
        hop, surface, evidence = ladder(item, map_text)
        if hop is None:
            failures += 1
            print(f"FAIL  hop=- : {item['q']}")
        else:
            print(f"ok    hop={hop} {surface:<8}: {item['q']}  =>  {evidence}")
    print("SUMMARY: " + json.dumps(
        {"queries": len(QUERIES), "failures": failures, "max_hops": 3}))
    return 1 if failures else 0


def self_test():
    fake_map = "- `X.md` (captured links land here)\n- `projects/` example docs\n"
    assert map_match(fake_map, ["captured links"]) is not None
    assert map_match(fake_map, ["captured links", "x.md"]) is not None      # ci match
    assert map_match(fake_map, ["absent-token"]) is None
    item = {"q": "anything", "map_keywords": ["absent-token"]}
    hop, surface, _ = ladder(item, fake_map, threads_fn=lambda q: 2, brain_fn=lambda q: None)
    assert (hop, surface) == (2, "threads")
    hop, surface, _ = ladder(item, fake_map, threads_fn=lambda q: 0,
                             brain_fn=lambda q: ("a/b.md", "snip"))
    assert (hop, surface) == (3, "brain")
    hop, _, _ = ladder(item, fake_map, threads_fn=lambda q: 0, brain_fn=lambda q: None)
    assert hop is None
    m = re.search(r'^SUMMARY:\s*(\{.*\})', "x\nSUMMARY: {\"hits\": 4}", re.MULTILINE)
    assert int(json.loads(m.group(1))["hits"]) == 4
    print("SELF-TEST PASS: 7 assertions")
    return 0


if __name__ == "__main__":
    sys.exit(self_test() if "--self-test" in sys.argv else main())
