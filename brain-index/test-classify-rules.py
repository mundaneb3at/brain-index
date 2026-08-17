#!/usr/bin/env python3
"""Trip-test for classify()'s rule ordering and the exclude_suffixes escape hatch.

classify() decides what is searchable. A bug here is SILENT: files just never
appear in the index, and nobody notices until they go looking for something
they wrote months ago and it isn't there. The real workspace this tool was
built for hit exactly that: hundreds of durable write-ups sat unsearchable
for weeks while a volatile scratch cache was indexed at full weight, because
one rule was missing an exclude-suffix escape hatch and another was ordered
wrong. This test reproduces the same *shape* of bug against the example
tiers.json shipped in this repo (records/keep/, records/archive/,
records/scratch/, records/) rather than the real, private rule set.

Run: python brain-index/test-classify-rules.py
"""
import importlib.util
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("brain", os.path.join(HERE, "brain.py"))
brain = importlib.util.module_from_spec(spec)
spec.loader.exec_module(brain)

cfg = json.loads(open(os.path.join(HERE, "tiers.json"), encoding="utf-8").read())


def tier_of(path):
    r = brain.classify(path, cfg)
    return None if r is None else r[0]


# --- the exclude_suffixes escape hatch: durable notes indexed, raw logs not -
assert tier_of("records/archive/plan.md") == "notes", \
    "a durable record must be indexed"
assert tier_of("records/archive/plan-raw.md") is None, \
    "a verbatim -raw.md must be EXCLUDED by the rule's exclude_suffixes list"
assert tier_of("records/archive/nested/plan.md") == "notes", \
    "nested subdirs under the same prefix must still match (prefix, not exact-dir)"

# --- rule ORDER still holds: a specific rule beats the broader records/ skip
# listed after it in the file. classify() takes the FIRST matching prefix in
# LIST order (no re-sorting) -- so this also proves tiers.json itself is
# ordered longest/most-specific-prefix-first, same discipline the real config
# uses.
assert tier_of("records/keep/pinned.md") == "notes", \
    "records/keep/ must win over the records/ skip listed below it"
assert tier_of("records/other.md") is None, \
    "the rest of records/ must still be skipped"

# --- regression: a rule WITHOUT exclude_suffixes is unaffected by the escape
# hatch on a sibling rule -- a -raw.md-shaped suffix elsewhere must not leak
# an exclusion it was never configured for.
assert tier_of("records/scratch/note-raw.md") == "notes", \
    "records/scratch/ has no exclude_suffixes -- a -raw.md file there must still index"

assert tier_of("docs/intro.md") == "docs", "unrelated rules unchanged"
assert tier_of("GOVERNANCE.md") == "core", "root governance (catch-all) rule unchanged"
assert tier_of("brain-index/brain.py") is None, "the tool's own folder is still skipped"

# --- the escape hatch must not fire when the list is absent or empty --------
probe = {"tiers": cfg["tiers"], "rules": [{"prefix": "x/", "tier": "core"},
                                          {"prefix": "y/", "tier": "core", "exclude_suffixes": []}]}
assert brain.classify("x/a-raw.md", probe)[0] == "core", "absent list must not exclude"
assert brain.classify("y/a-raw.md", probe)[0] == "core", "empty list must not exclude"

print("PASS -- durable records indexed, raw logs excluded, rule order and other rules intact")
