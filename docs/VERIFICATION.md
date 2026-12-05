# Verification & Provenance Ledger

This document preserves the verification status, limits, and provenance notes moved off the main pin READMEs. All six pins were authored with AI coding agents under owner direction and are staged for owner review before release cutover.

---

## `ai-courier`

- **Smoke check:** `python3 -m unittest discover -s tests` — expects exit code `0`, 3 tests (declared contents accepted; changed payload refused; undeclared file refused).
- **Recorded local run:** Quarantined note reader passed 26 of 26 tests on scratch copies and refused 5 of 5 attack cases in an earlier agent-run local verification.
- **Pending before release:** Install parity check for the release path.
- **Limits:** The smoke suite is a synthetic example; the earlier local run covers a point-in-time snapshot. Neither establishes a general pass rate.

## `codex-token-tracker`

- **Smoke check:** `python3 -m unittest discover -s tests` (staged Python smoke suite) — expects exit code `0`, 3 tests (report matches text equivalent, record order invariant, totals reconcile).
- **Pending before release:** Run the Node release candidate on a fixture (`node codex-token-tracker.js --all --data-dir=tests/fixtures/codex-home`) and compare its report against a text equivalent; owner to select a licence file before public release.
- **Limits:** The staged smoke suite uses invented counts and labels; claims are limited to a plain-text terminal report and local dashboard over logged metadata.

## `brain-index`

- **Smoke check:** `python3 -m unittest discover -s tests` — expects exit code `0`, 3 tests (exact word returns matching passage; absent word and word fragment return nothing).
- **Pending before release:** Record a local text search receipt on the release candidate.
- **Limits:** Notes are invented and the smoke suite is a small exact-word example, not the full release index. Claim is limited to local text search.
- **Licence:** MIT licence file present in the source folder.

## `coach-cue-engine`

- **Smoke check:** `python3 -m unittest discover -s tests` — expects exit code `0`, 3 tests (first delivery records a receipt; repeat claim leaves count at 1; different cue ID records a second delivery).
- **Recorded local run:** A pytest rerun on a repository clone recorded 27 tests passed.
- **Pending before release:** Capture a duplicate-delivery receipt from the release candidate; owner to select a licence file before public release.
- **Limits:** The smoke suite uses invented cues and an in-memory mock. Process restarts and transport delivery failures require separate checks.

## `ai-starter-kit`

- **Smoke check:** On a disposable Windows account, `powershell -NoProfile -File ./setup.ps1 -Tool none -Base ./smoke-base` — expects exit code `0`; edit one created file, re-run, and confirm the edit is preserved.
- **Recorded local run:** 21 reusable skills and 3 tool configs; setup passed a fresh Windows 11 account test; an external adaptation review produced 27 findings, of which 17 were confirmed and fixed.
- **Pending before release:** Re-run the Quick Check on the final staged draft; owner to decide whether the three Setup Lite playbooks ([PLAYBOOKS.md](PLAYBOOKS.md)) ship in this repo.
- **Licence:** MIT.

## `session-backbone`

- **Smoke check:** `python3 -m unittest discover -s tests` — expects exit code `0` and at least one passing test.
- **Recorded local run:** On 2026-09-17, the suite ran 14 tests in 14.118 s on a fresh scratch clone and exited `0`. A 2026-09-04 census recorded 68 files, ~24 test and fixture paths, 14 unittest definitions, and 1 green CI workflow.
- **Pending before release:** Rerun the full suite on the release candidate; owner to select a licence file before public release.
- **Limits:** Census counts are dated and may have changed. Always test with invented fixtures, never real session exports.
