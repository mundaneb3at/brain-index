# Brain Index

Local notes stop being useful once you forget the title and folder, so this local word index jumps straight from one remembered term back to the matching passage and source note.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/diagrams/search-dark.svg">
  <img width="480" src="docs/diagrams/search-light.svg" alt="Invented notes feed a local word index. The seedlings query returns the garden note.">
</picture>

- **What:** A local, offline Python 3 (stdlib) word index for jumping from a remembered term to its source passage (`mundaneb3at/brain-index`).
- **How:** Builds a case-insensitive exact-word map over local notes and returns the matching title and passage with zero external services.
- **Run:** `python3 -m unittest discover -s tests` (expects exit `0`, 3 tests: exact word match, absent word empty, partial fragment empty).

Interactive 3D view: [mundaneb3at.github.io/showroom](https://mundaneb3at.github.io/showroom/)

## Pilot Architecture

- **Scope & boundary:** Offline local-text pilot over synthetic note fixtures; deterministic exact-word indexing sits cleanly outside any LLM synthesis step.
- **Verification contract:** Exit-`0` stdlib smoke suite verifying hit and non-hit boundaries; see [Pilot Architecture](docs/PILOT-ARCHITECTURE.md).

## Deep Docs

- [Architecture & Flow](docs/ARCHITECTURE.md#brain-index)
- [Usage & Quick-Check Matrix](docs/USAGE.md#brain-index)
- [Verification & Provenance](docs/VERIFICATION.md#brain-index)
