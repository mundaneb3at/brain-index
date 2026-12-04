# brain-index

<!-- mobile-diagram -->
<p align="center"><picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/diagram-mobile-dark.svg">
  <img src="docs/diagram-mobile-light.svg" width="360" alt="Local text search example">
</picture></p>

A stdlib-only Python CLI (`brain.py`) that builds a local SQLite FTS5/BM25
search index over a personal markdown workspace -- no dependencies, no API
calls, no embeddings. Point it at a folder of notes and get fast, ranked,
tier-weighted full-text search from the command line.

## Why this exists (the incident that shaped it)

On 2026-08-02, this index silently held **0 of 11,656 markdown files** under
one entire root of the workspace it indexes -- for days. Nothing errored.
Searches kept returning confident, plausible answers assembled from whatever
survived in the other tiers.

The cause: two directories held completely **empty** `.git` folders -- no
`HEAD`, no objects, no config. Git itself ignored them entirely. But the
indexer's nested-repo guard was a bare existence check --
`Path(dir, ".git").exists()` -- not an identity check, so it treated both as
"this is a nested repo, skip it" and pruned everything beneath them. The bug
was found by accident, while probing an unrelated question, by noticing 3 of
6 configured tiers held zero files.

The fix (`is_nested_repo()` in `brain-index/brain.py`, lines 220-233):

```python
g = Path(dirpath) / d / ".git"
# .exists() alone was NOT enough ... A real repo has .git/HEAD; a real
# worktree has .git as a FILE. A husk is neither, so it no longer counts.
return g.is_file() or (g / "HEAD").exists()
```

And because a checker that reuses the buggy function will happily agree with
the bug, the coverage gate (`coverage_report()`, `brain.py` lines 258-320)
is built to **not** call `is_nested_repo()` or `classify()` at all. It
independently re-walks the tree counting files on disk against only the
exclude list, then fails the build past two blunt thresholds (lines 315-319):

```python
if disk >= 50 and idx == 0:
    alarms.append(...)
elif disk >= 200 and idx < disk * 0.10:
    alarms.append(...)
```

This repo reproduces the same failure shape against its own tiny synthetic
corpus rather than shipping the real incident's data: `ci_helpers.py husk`
writes an empty `.git` husk fixture and CI asserts the file inside it still
gets indexed; `ci_helpers.py broken-db` builds a real index, copies it, and
deletes every row under a 55-file `big-root/` fixture to simulate "files on
disk, zero indexed" -- so `test-coverage-gate.py` proves the gate is clean
on a good index **and** fires on a broken one, not just that the script runs
without crashing.

## The other tradeoff: lexical search, not embeddings (measured, not guessed)

This is deliberately BM25 keyword search, not vector/embedding search:
the corpus is private (an embeddings API call would leak it), the tool needs
to run on any bare Python install with zero dependencies, ranking needs to
be deterministic and explainable, and a personal note corpus is dense with
distinctive literal tokens (filenames, project names, slugs) where lexical
search already puts the right answer first.

The known cost is measured, not hand-waved -- `brain.py`'s own docstring
for the fallback mechanism (lines 427-435) cites it directly:

```python
def or_fallback_query(sanitized_match):
    """Relax an AND-quoted FTS5 match string into an OR-joined one.

    One absent token in a paraphrase makes the implicit-AND match zero rows
    (measured 0/36 top-5 on held-out paraphrases, memory-index-structural-
    2026-08-05). Reusing the same quoted tokens with OR keeps FTS5 syntax
    valid without re-deriving from the raw query string.
    """
```

**0 out of 36** top-5 recall on held-out *paraphrase* queries -- queries
that don't share a literal token with their target document. FTS5's
implicit AND across query tokens returns zero rows the moment one token is
missing; `brain.py search` retries the same tokens OR-joined when that
happens (`cmd_search`, around line 480). `test-or-fallback.py` unit-tests
the pure relaxation function; `ci_helpers.py verify-or-fallback` proves it
end to end through the real `search` CLI, against two fixture docs
(`docs/gizmo-note.md`, `docs/sprocket-note.md`) that deliberately never
share a word, so an AND query for both returns nothing and only the
fallback finds either one.

## Commands

```
python brain-index/brain.py build              # incremental index refresh
python brain-index/brain.py build --full       # drop + rebuild
python brain-index/brain.py search "some terms"
python brain-index/brain.py search "terms" --tier notes --limit 5
python brain-index/brain.py search "terms" --dir "docs"
python brain-index/brain.py search "terms" --json          # for scripts
python brain-index/brain.py search 'NEAR(a b, 5)' --raw    # raw FTS5 syntax
python brain-index/brain.py manifest            # write PRIMARY-SOURCE.md catalog
python brain-index/brain.py doctor              # lint against your own conventions
python brain-index/brain.py coverage            # on-disk vs. indexed counts, exit 1 on drift
```

Results rank by `bm25 x tier weight` -- edit `brain-index/tiers.json` to
define your own tiers, weights, path-prefix rules, and exclusions. Longest
matching prefix wins; rules are checked in file order, so put your most
specific rules first (see `test-classify-rules.py`).

## Point it at your own corpus

1. Drop `brain-index/` (this whole folder) at the root of the workspace you
   want to index.
2. Copy `brain-index/tiers.json` and edit `tiers`, `exclude_dirs`, and
   `rules` to match your own folder layout. The shipped file is a synthetic
   example (`records/`, `docs/`, `projects/`) -- not a real workspace's
   structure.
3. `python brain-index/brain.py build --full`
4. `python brain-index/brain.py search "whatever you're looking for"`

`brain.db` and `usage.log` are gitignored -- each machine builds its own
index and keeps its own query log; neither is meant to be shared or
committed.

## What's NOT shipped, and why

| Not shipped | Why |
|---|---|
| `brain.db` | The real index -- 427 MB, contains full text of a private personal workspace |
| `usage.log` | Per-query search history -- personal by construction |
| `nightly-build.log` | Operational log from a scheduled task on the original machine |
| `_extracted/` | Local PDF/docx text extraction output for that workspace's course material |

Only the tool (`brain.py`), an example config, the test suite, and a tiny
synthetic fixture corpus are here.

## Tests

| File | What it protects |
|---|---|
| `test-classify-rules.py` | Rule ordering + the `exclude_suffixes` escape hatch in `classify()` |
| `test-coverage-gate.py` | The coverage gate fires on a broken index and stays quiet on a good one |
| `test-or-fallback.py` | The AND -> OR query-relaxation helper (pure function) |
| `smoke-find.py` | A 3-hop "where is X" search waterfall (MAP.md -> optional session ledger -> `brain.py search`) |
| `ci_helpers.py` | Generates the CI-only fixtures above and the two end-to-end verification checks that don't fit as a plain assertion script |

CI (`.github/workflows/ci.yml`) runs all of the above on both Ubuntu and
Windows for every push and PR.

## License

MIT -- see `LICENSE`.
