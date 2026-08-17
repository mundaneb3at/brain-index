# Not indexed

Falls through to the bare `records/` rule (tier `skip`) since it doesn't
match `records/keep/`, `records/archive/`, or `records/scratch/`. If this
ever shows up in a search, the skip rule has regressed.
