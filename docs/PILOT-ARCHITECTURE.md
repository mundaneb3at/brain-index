# Pilot Architecture — Scope, Deterministic Boundaries & Verification Contracts

All six pinned repositories in the [`mundaneb3at`](https://github.com/mundaneb3at) showroom (`ai-courier`, `codex-token-tracker`, `brain-index`, `coach-cue-engine`, `ai-starter-kit`, `session-backbone`) are staged under a single **Pilot Architecture** discipline.

## 1. Pilot Scope

- **What this pilot demonstrates:** Small, inspectable, local-first components that solve recurring reliability problems in AI-assisted workflows—manifest verification, quota accounting, local note search, deduplicated reminder delivery, Windows workspace setup, and auditable session ledgers.
- **What is explicitly out of scope:** Production multi-tenant hosting, live cloud API billing pipelines, unverified third-party connectors, or claims of general-purpose pass rates beyond the recorded fixture runs.
- **Fixtures & data:** Every runnable check uses synthetic fixtures or disposable local directories—never real personal transcripts, credentials, or private folders.

## 2. Deterministic Boundaries

Each tool separates **deterministic execution** (code that enforces an invariant with zero model judgment) from **probabilistic or human steps** (drafting, triage, or approval):

| Repo Slug | Deterministic Gate / Boundary | Outside the Gate (Human / AI Layer) |
|---|---|---|
| `ai-courier` | Exact manifest file-list match + SHA-256 digest check; fail-closed on undeclared or modified files. | Authoring notes and deciding whether to accept a verified package. |
| `codex-token-tracker` | Idempotent aggregation of `token_count` / `rate_limits` JSONL events; reconciled model totals; read-only over logs. | Choosing which model or budget tier to run next. |
| `brain-index` | Case-insensitive exact-word index lookup returning deterministic passage and source matches. | Deciding how to organize or synthesize retrieved notes. |
| `coach-cue-engine` | Stable cue-ID claim gate: first claim delivers and writes a receipt; repeat claim is skipped. | Scheduling policy, wording, and restart/transport recovery. |
| `ai-starter-kit` | Non-overwriting `setup.ps1` scaffold + three-way `update-kit.ps1` merge plan with archive backup. | Tool-specific read sandboxing (documented in [SECURITY-MODEL.md](SECURITY-MODEL.md)). |
| `session-backbone` | Stdlib integrity verification, structured transcript conversion, and searchable thread ledger generation. | Interpreting open threads and prioritizing follow-up work. |

## 3. Pilot API & Integration Contracts

Where a component exposes a local CLI, JSON output, or localhost HTTP dashboard:

- **No hidden network calls:** Core verification and reporting paths run offline using standard libraries or local files only.
- **Explicit I/O schemas:** Machine-readable outputs (`--json`, manifest JSON, receipt records, ledger entries) are versioned by fixture tests so schema drift fails fast.
- **Fail-closed defaults:** Missing manifests, mismatched digests, duplicate cue IDs, or existing user-edited files halt or skip rather than silently overwriting or delivering twice.
- **Composable handoffs:** Outputs from one pilot tool (e.g., `session-backbone` converted records or `ai-courier` verified packages) can feed another without sharing private state.

## 4. Verification Contracts

Every staged pin carries a minimal, reproducible verification contract:

1. **Smoke command:** Runs in seconds from a clean checkout with exit code `0`.
2. **Fixture-backed assertions:** Covers both the happy path and the core refusal/idempotency path.
3. **Honest provenance:** Distinguishes between sealed local runs, synthetic smoke tests, and pending release-candidate checks (see [VERIFICATION.md](VERIFICATION.md)).
4. **Showroom link:** Interactive 3D views live on the static portfolio at [mundaneb3at.github.io/showroom](https://mundaneb3at.github.io/showroom/); GitHub READMEs stay static, lightweight, and JavaScript-free.
