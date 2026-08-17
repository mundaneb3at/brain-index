# Regression check: no exclude_suffixes on this rule

Named `-raw.md` like the excluded file in `records/archive/`, but the
`records/scratch/` rule that matches this path has no `exclude_suffixes`
list at all -- this file MUST still be indexed. Proves the escape hatch on
one rule doesn't leak into a sibling rule that never configured it.
