#!/usr/bin/env python3
"""ci_helpers.py -- small, deterministic fixture/negative-control generators for CI.

Three things the real test suite needs that don't fit as committed files, and
one assertion each needs to be checked cross-platform without shell-quoting
(Windows runners default to pwsh, and inline `python -c "..."` one-liners with
embedded quotes are a known trap -- see the sibling repos in this portfolio).

  husk         Writes an EMPTY .git directory (git cannot track empty dirs at
               all) plus one markdown file inside it. This is the exact shape
               of the 2026-08-02 incident described in README.md: two directories
               whose .git was an empty husk silently made is_nested_repo() in
               brain.py treat them as nested repos and skip everything inside.
  verify-husk  After `brain.py build`, asserts that file IS indexed -- proving
               the husk no longer hides its contents.
  big-root     Writes 55 trivial markdown files under big-root/ -- enough to
               cross brain.py's real coverage-gate alarm threshold (>=50 files
               on disk, see coverage_report() in brain.py). Committing 55
               near-empty files would just be repo noise, so this generates
               them at CI time instead.
  broken-db    Copies the just-built brain-index/brain.db to brain.db.broken
               and deletes every indexed row under big-root/ -- simulating the
               exact "N files on disk, 0 indexed" failure the coverage gate
               exists to catch. test-coverage-gate.py's negative control runs
               against this file.
  verify-or-fallback  Runs `brain.py search` for two words that never
               co-occur in any single doc, and asserts the AND->OR fallback
               still returns rows -- the end-to-end proof behind Story 2 in
               README.md, not just the pure-function test in
               test-or-fallback.py.

Run each subcommand from the repo root (or anywhere -- paths are derived
from this file's location, same convention as brain.py).
"""
import argparse
import json
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DB = ROOT / "brain-index" / "brain.db"
HUSK_FILE = "records/keep/husk-project/example.md"


def make_husk():
    d = ROOT / "records" / "keep" / "husk-project" / ".git"
    d.mkdir(parents=True, exist_ok=True)
    (d.parent / "example.md").write_text(
        "# Husk regression check\n\n"
        "Lives inside a directory whose `.git` is an EMPTY husk (no HEAD, no "
        "objects, no config) -- exactly the 2026-08-02 incident README.md "
        "describes. It must still get indexed.\n",
        encoding="utf-8")
    print(f"wrote husk fixture: {(d.parent).relative_to(ROOT).as_posix()}/")


def verify_husk():
    con = sqlite3.connect(DB)
    n = con.execute("SELECT COUNT(*) FROM files WHERE path = ?", (HUSK_FILE,)).fetchone()[0]
    con.close()
    if n != 1:
        sys.exit(f"FAIL: husk regression -- expected 1 indexed row for {HUSK_FILE}, got {n}")
    print("PASS: empty .git husk did not hide its file (Story 1 regression check)")


def make_big_root(n=55):
    d = ROOT / "big-root"
    d.mkdir(exist_ok=True)
    for i in range(1, n + 1):
        (d / f"note-{i:04d}.md").write_text(
            f"# Note {i:04d}\n\nPlaceholder note {i:04d} -- exists only to cross "
            "the coverage gate's real >=50-file alarm threshold.\n",
            encoding="utf-8")
    print(f"wrote {n} placeholder files under {d.relative_to(ROOT).as_posix()}/")


def make_broken_db():
    if not DB.exists():
        sys.exit("no brain.db -- run `python brain-index/brain.py build` first")
    broken = DB.with_suffix(".db.broken")
    shutil.copy(DB, broken)
    con = sqlite3.connect(broken)
    before = con.execute("SELECT COUNT(*) FROM files WHERE path LIKE 'big-root/%'").fetchone()[0]
    con.execute("DELETE FROM files WHERE path LIKE 'big-root/%'")
    con.execute("DELETE FROM chunks WHERE path LIKE 'big-root/%'")
    con.commit()
    con.close()
    print(f"wrote {broken.name}: removed {before} big-root/ rows "
          "(simulates the incident -- files on disk, 0 indexed)")


def verify_or_fallback():
    brain_py = ROOT / "brain-index" / "brain.py"
    out = subprocess.run([sys.executable, str(brain_py), "search", "gizmo sprocket", "--json"],
                         capture_output=True, text=True, cwd=str(ROOT))
    try:
        rows = json.loads(out.stdout) if out.stdout.strip() else []
    except ValueError:
        rows = []
    if not rows:
        sys.exit("FAIL: OR-fallback demo returned no rows\n"
                  f"stdout={out.stdout!r}\nstderr={out.stderr!r}")
    print(f"PASS: OR-fallback returned {len(rows)} row(s) for a query no single "
          "doc satisfies as an AND match")


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["husk", "verify-husk", "big-root", "broken-db",
                                    "verify-or-fallback"])
    args = ap.parse_args()
    {"husk": make_husk, "verify-husk": verify_husk, "big-root": make_big_root,
     "broken-db": make_broken_db, "verify-or-fallback": verify_or_fallback}[args.cmd]()


if __name__ == "__main__":
    main()
