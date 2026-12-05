# Usage & Quick-Check Matrix (Pins 1, 3, 4, 6)

All commands run from the respective repository root using Python 3 standard library only (no external packages required).

## `ai-courier`

```sh
python3 -m unittest discover -s tests
```

- **Expected:** Exit code `0`, 3 tests.
- **Checks:** Declared contents are accepted; a modified payload is refused; an undeclared file is refused.

## `brain-index`

```sh
python3 -m unittest discover -s tests
```

- **Expected:** Exit code `0`, 3 tests.
- **Checks:** Exact query returns the matching title and passage; an absent word and a word fragment return nothing.

## `coach-cue-engine`

```sh
python3 -m unittest discover -s tests
```

- **Expected:** Exit code `0`, 3 tests.
- **Checks:** First delivery records a receipt; a repeat claim leaves the delivery count at 1; a distinct cue ID records a second delivery.

## `session-backbone`

```sh
python3 -m unittest discover -s tests
```

- **Expected:** Exit code `0` and at least one passing test.
- **Core CLI entry points:**
  - `export-convert.py` — verify and convert a fixture export.
  - `census.py` — emit a repository file-tree census.
  - `threads-build.py` — build the thread ledger from converted exports.
  - `threads-query.py` — search the built thread ledger.
- **Safety rule:** Always run against synthetic fixtures, never real personal session exports.
