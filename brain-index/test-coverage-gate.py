#!/usr/bin/env python3
"""Assert the coverage gate goes RED on a known-broken index and GREEN on a good one.

A green check that has never been shown to go red is not evidence. The real
system this tool was built for keeps its negative control as an actual backup
of the broken database from a real 2026-08-02 incident (a whole 11,656-file
root silently vanished from the index -- see README.md "Story 1"). That
backup is private-workspace data and isn't shipped here.

Instead, `ci_helpers.py broken-db` reproduces the SAME failure shape against
this repo's own synthetic corpus: it builds a real index, copies it, and
deletes every row under big-root/ (55 files on disk, engineered to cross the
gate's real >=50-file alarm threshold in brain.py's coverage_report()) --
simulating "files exist on disk, the index has zero of them" without needing
the original incident's data.

Run:
    python brain-index/brain.py build --full
    python brain-index/ci_helpers.py big-root      # before the build, or --full again after
    python brain-index/ci_helpers.py broken-db
    python brain-index/test-coverage-gate.py --broken brain-index/brain.db.broken
"""

import argparse
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import brain  # noqa: E402

DEFAULT_BROKEN = str(Path(__file__).resolve().parent / "brain.db.broken")


def run(db, label):
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    rows, alarms = brain.coverage_report(brain.load_config(), con)
    con.close()
    idx = {r[0]: r[3] for r in rows}
    print(f"\n[{label}] roots={len(rows)}  big-root/ indexed={idx.get('big-root', 0):,}  "
          f"alarms={len(alarms)}")
    for a in alarms:
        print("    " + a)
    return alarms


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--broken", default=DEFAULT_BROKEN,
                    help="path to a known-broken index; generate one with "
                         "`python brain-index/ci_helpers.py broken-db`")
    args = ap.parse_args()
    failures = []

    # POSITIVE: the live, freshly-built index must be clean.
    if not brain.DB_PATH.exists():
        failures.append("live brain.db missing -- run `python brain-index/brain.py build` first")
    else:
        if run(brain.DB_PATH, "live") != []:
            failures.append("live index raised an alarm -- expected clean")

    # NEGATIVE CONTROL: the engineered broken index must trip the gate on big-root/.
    if not Path(args.broken).exists():
        print(f"\nSKIP negative control -- broken db not found at {args.broken}")
        print("   (this test is WEAK without it; run "
              "`python brain-index/ci_helpers.py broken-db` first, or pass --broken)")
        failures.append("negative control unavailable -- gate never shown to go red")
    else:
        alarms = run(args.broken, "known-broken")
        if not any("big-root/" in a for a in alarms):
            failures.append("gate did NOT fire on the known-broken index")

    print()
    if failures:
        for f in failures:
            print("FAIL: " + f)
        return 1
    print("PASS -- gate is clean on the live index and fires on the broken one")
    return 0


if __name__ == "__main__":
    sys.exit(main())
