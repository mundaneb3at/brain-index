# Excluded verbatim log (should never appear in a search)

If `brain.py search` ever returns this file, the `exclude_suffixes` escape
hatch in `brain-index/tiers.json` (or `classify()` in `brain-index/brain.py`)
has regressed. See `test-classify-rules.py`.
