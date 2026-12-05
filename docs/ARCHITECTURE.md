# Architecture Reference (Pins 1, 3, 4, 6)

Detailed problem statements, data flows, and component boundaries moved off the main pin READMEs. For the shared pilot framing across all six pins, see [PILOT-ARCHITECTURE.md](PILOT-ARCHITECTURE.md).

---

## `ai-courier`

- **Problem:** An agent may receive an update package containing an unexpected file or a modified note. A reviewer needs to compare the package against what was agreed before any handoff lands.
- **Flow:** Candidate package -> isolated inventory & SHA-256 digest check -> review decision (`accept` or `refuse`).
- **Mechanism:** The quarantined note reader checks a candidate package in isolation with no tool-execution side effects. The synthetic example compares the directory file list against a declared manifest, then verifies each file against its recorded SHA-256 digest.
- **Workflow tie-in:** Serves as the handoff and audit gate for cross-agent note exchange (see [PLAYBOOKS.md](PLAYBOOKS.md)).

## `brain-index`

- **Problem:** A collection of local notes gets harder to search as it grows. A remembered term should locate the exact passage even when the title and folder are forgotten.
- **Flow:** Local notes -> case-insensitive word index -> matching title and passage.
- **Mechanism:** Maps normalized words to the source notes containing them. Exact-word queries return the matching passage; absent words and partial fragments return empty results in the smoke suite.

## `coach-cue-engine`

- **Problem:** When a worker retries a scheduled reminder, the recipient can receive duplicates. A worker needs a stable cue identity to recognize a second attempt.
- **Flow:** Schedule -> claim by stable cue ID -> deliver (with receipt) or skip.
- **Mechanism:** A worker claims a cue ID before sending. A first claim delivers and writes a receipt; a repeat claim for the same ID is skipped, while a distinct cue ID remains eligible.

## `session-backbone`

- **Problem:** Work spread across many AI sessions is hard to audit. A reader needs to know what was recorded, what remains open, and whether an export was altered.
- **Flow:** Session export -> integrity check -> converted structured records -> searchable thread ledger.
- **Components (Python 3 standard library):**
  - `export-convert.py` — converts raw session exports into structured records.
  - `census.py` — inventories a file tree for reproducible repository snapshots.
  - `threads-build.py` — builds a consolidated thread ledger from converted records.
  - `threads-query.py` — queries the ledger by topic, status, or open items.
- **Workflow tie-in:** Provides the post-session audit ledger that pairs with receipt-checked routing (see [PLAYBOOKS.md](PLAYBOOKS.md)).

## Cross-Repo Map (Resume-Linked Slugs)

All six pinned slugs plus companion showroom and learning repos:

- [`mundaneb3at/ai-courier`](https://github.com/mundaneb3at/ai-courier)
- [`mundaneb3at/codex-token-tracker`](https://github.com/mundaneb3at/codex-token-tracker)
- [`mundaneb3at/brain-index`](https://github.com/mundaneb3at/brain-index)
- [`mundaneb3at/coach-cue-engine`](https://github.com/mundaneb3at/coach-cue-engine)
- [`mundaneb3at/ai-starter-kit`](https://github.com/mundaneb3at/ai-starter-kit)
- [`mundaneb3at/session-backbone`](https://github.com/mundaneb3at/session-backbone)
- Showroom: [mundaneb3at.github.io/showroom](https://mundaneb3at.github.io/showroom/)
- Learning Harness companion: [`mundaneb3at/sim-maker-kit`](https://github.com/mundaneb3at/sim-maker-kit)
