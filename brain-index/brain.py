#!/usr/bin/env python3
"""brain.py — SQLite FTS5 retrieval + tiered catalog over the main workspace.

Stdlib only. Path-agnostic: works from any Windows checkout and from remote
Linux clones alike — the repo root is derived from this file's location,
never hardcoded.

Commands:
    python brain-index/brain.py build [--full]
    python brain-index/brain.py search "terms" [--tier core] [--dir PREFIX]
                                      [--limit N] [--json] [--raw]
    python brain-index/brain.py manifest [--no-date]

Index policy (ADR-2026-06-11): rebuild is MANUAL — no scheduled task, no hook.
Every search appends one line to brain-index/usage.log so the "demonstrated
consumer" question stays answerable at the next right-sizing review.

Exit codes: 0 success; 1 search with zero hits, missing index, or bad config.
"""

import argparse
import collections
import json
import os
import re
import sqlite3
import subprocess
import sys
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
DB_PATH = HERE / "brain.db"
TIERS_PATH = HERE / "tiers.json"
USAGE_LOG = HERE / "usage.log"
SCHEMA_VERSION = "1"
MAX_CHUNK_CHARS = 6000

# Windows consoles default to cp1252; vault filenames contain em-dashes.
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

HEADING_RE = re.compile(r"^(#{1,3})\s+(.+?)\s*#*\s*$")
ANY_HEADING_RE = re.compile(r"^#{1,6}\s+")


def fail(msg):
    print(f"brain: {msg}", file=sys.stderr)
    sys.exit(1)


def load_config():
    try:
        cfg = json.loads(TIERS_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        fail(f"cannot read {TIERS_PATH.name}: {e}")
    # Negative weights would invert the bm25 ORDER BY — the one config error
    # that silently breaks ranking, so refuse to run with one.
    for tier, spec in cfg["tiers"].items():
        if not spec.get("weight", 0) > 0:
            fail(f"tier '{tier}' has non-positive weight in {TIERS_PATH.name}")
    # Longest prefix wins regardless of order in the file.
    cfg["rules"].sort(key=lambda r: len(r["prefix"]), reverse=True)
    return cfg


def config_hash():
    import hashlib
    return hashlib.sha256(TIERS_PATH.read_bytes()).hexdigest()


def classify(relpath, cfg):
    """Return (tier, weight, rule) for a repo-relative POSIX path, or None to skip."""
    for rule in cfg["rules"]:
        if relpath.startswith(rule["prefix"]):
            # Optional per-rule suffix escape hatch (2026-08-01). A prefix rule alone cannot
            # say "index this folder's curated handoffs but NOT its verbatim transcripts",
            # and in plans-archive that distinction is the whole ballgame: 226 -transcript.md
            # files carry 81.9 MB while all 787 handoffs carry 8.6 MB. Indexing both would
            # push ~90 MB of verbatim log into a 380 MB index -- the same drowning that got
            # reel-digest demoted from core in 2026-07-13.
            if any(relpath.endswith(s) for s in rule.get("exclude_suffixes", ())):
                return None
            tier = rule["tier"]
            if tier == "skip":
                return None
            return tier, cfg["tiers"][tier]["weight"], rule
    return None


def connect(create=False):
    if not create and not DB_PATH.exists():
        fail(f"no index at {DB_PATH}. Run: python brain-index/brain.py build")
    con = sqlite3.connect(DB_PATH)
    try:
        con.execute("CREATE VIRTUAL TABLE IF NOT EXISTS _fts5_probe USING fts5(x)")
        con.execute("DROP TABLE _fts5_probe")
    except sqlite3.OperationalError as e:
        # OperationalError covers BOTH "no such module: fts5" AND "database is locked".
        # Reporting the former for the latter sends you to rebuild Python when the real
        # answer is "a build is running, wait for it" (cost a real session 2026-07-26).
        msg = str(e).lower()
        if "locked" in msg or "busy" in msg:
            fail(f"brain.db is busy ({e}) -- a build/rebuild is probably running. "
                 "Check: Get-CimInstance Win32_Process -Filter \"Name='python.exe'\" | "
                 "Where-Object { $_.CommandLine -match 'brain' }")
        if "no such module" in msg or "fts5" in msg:
            fail("this Python's sqlite3 lacks FTS5; use a Python built against SQLite>=3.9")
        fail(f"brain.db could not be opened: {e}")
    return con


def ensure_schema(con):
    con.executescript(
        """
        CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT);
        CREATE TABLE IF NOT EXISTS files(
            path TEXT PRIMARY KEY,
            tier TEXT NOT NULL,
            weight REAL NOT NULL,
            mtime REAL NOT NULL,
            size INTEGER NOT NULL,
            title TEXT,
            fm_date TEXT, fm_type TEXT, fm_tags TEXT
        );
        CREATE VIRTUAL TABLE IF NOT EXISTS chunks USING fts5(
            path UNINDEXED, tier UNINDEXED, weight UNINDEXED, line_start UNINDEXED,
            title, heading, body,
            tokenize = 'porter unicode61 remove_diacritics 2'
        );
        """
    )


def parse_frontmatter(lines):
    """Minimal YAML-ish frontmatter parser. Returns (dict, body_start_line_index)."""
    if not lines or lines[0].strip() != "---":
        return {}, 0
    fm = {}
    i = 1
    current_list_key = None
    while i < len(lines):
        line = lines[i]
        if line.strip() in ("---", "..."):
            return fm, i + 1
        stripped = line.rstrip()
        if current_list_key and stripped.lstrip().startswith("- "):
            fm.setdefault(current_list_key, []).append(
                stripped.lstrip()[2:].strip().strip("'\""))
            i += 1
            continue
        current_list_key = None
        m = re.match(r"^([A-Za-z0-9_-]+):\s*(.*)$", stripped)
        if m:
            key, value = m.group(1), m.group(2)
            # Strip trailing inline comments (vault uses `source-tier: green  # ...`).
            value = re.sub(r"\s+#.*$", "", value).strip()
            if value.startswith("[") and value.endswith("]"):
                fm[key] = [v.strip().strip("'\"") for v in value[1:-1].split(",") if v.strip()]
            elif value == "":
                current_list_key = key  # possible dash-list follows
                fm[key] = []
            else:
                fm[key] = value.strip("'\"")
        i += 1
    return fm, 0  # unterminated frontmatter: treat file as plain body


def chunk_file(text, title):
    """Split markdown into (heading, line_start, body) chunks on h1-h3 headings."""
    lines = text.split("\n")
    fm, body_start = parse_frontmatter(lines)
    chunks = []
    heading, start = title, body_start + 1
    buf = []

    def flush():
        body = "\n".join(buf).strip()
        if body or heading:
            for piece_start, piece in split_long(body, start):
                chunks.append((heading, piece_start, piece))

    in_fence = False
    for idx in range(body_start, len(lines)):
        line = lines[idx]
        if line.lstrip().startswith(("```", "~~~")):
            in_fence = not in_fence
        m = None if in_fence else HEADING_RE.match(line)
        if m:
            flush()
            heading, start, buf = m.group(2), idx + 1, []
        else:
            buf.append(line)
    flush()
    return fm, chunks


def split_long(body, line_start):
    """Yield (line_start, piece) with pieces <= MAX_CHUNK_CHARS, split at blank lines."""
    if len(body) <= MAX_CHUNK_CHARS:
        yield line_start, body
        return
    paras = body.split("\n\n")
    piece, piece_line, cur_line = [], line_start, line_start
    size = 0
    for para in paras:
        para_lines = para.count("\n") + 2  # + blank separator
        if size and size + len(para) > MAX_CHUNK_CHARS:
            yield piece_line, "\n\n".join(piece)
            piece, piece_line, size = [], cur_line, 0
        piece.append(para)
        size += len(para) + 2
        cur_line += para_lines
    if piece:
        yield piece_line, "\n\n".join(piece)


def is_nested_repo(dirpath, d):
    """True if dir d under dirpath is itself a git repo or worktree (has a .git
    entry) — a full duplicate tree that must not be indexed. Guards against the
    Agent worktree-isolation dirs, which copy the whole repo and otherwise get
    indexed many times over, drowning real hits."""
    if (Path(dirpath) / d) == ROOT:
        return False
    g = Path(dirpath) / d / ".git"
    # .exists() alone was NOT enough. On 2026-08-02 two EMPTY .git husks (public/
    # had 0 entries inside it) passed that test and silently removed 11,656 files
    # from the index for days. Git itself ignored those husks, so no git command
    # could surface them. A real repo has .git/HEAD; a real worktree has .git as a
    # FILE. A husk is neither, so it no longer counts.
    return g.is_file() or (g / "HEAD").exists()


def walk_markdown(cfg, announce_nested=False):
    """Yield (relpath_posix, abspath) for every candidate .md, deterministically."""
    exclude = set(cfg["exclude_dirs"])
    for dirpath, dirnames, filenames in os.walk(ROOT):
        keep = []
        for d in sorted(dirnames):
            if d in exclude:
                continue
            if is_nested_repo(dirpath, d):
                if announce_nested:
                    rel = (Path(dirpath) / d).relative_to(ROOT).as_posix()
                    print(f"brain: skipping nested repo {rel}/", file=sys.stderr)
                continue
            keep.append(d)
        dirnames[:] = keep
        for name in sorted(filenames):
            if not name.lower().endswith(".md"):
                continue
            abspath = Path(dirpath) / name
            yield abspath.relative_to(ROOT).as_posix(), abspath


def coverage_report(cfg, con):
    """Compare what is ON DISK to what is INDEXED, per top-level root.

    Exists because on 2026-08-02 this index silently held 0 of 11,656 markdown
    files under public/ for days. Nothing errored: two EMPTY .git husks made
    is_nested_repo() skip both trees, git itself ignored those husks, and the
    only symptom was plausible answers assembled from the surviving minority.

    NON-CIRCULAR BY CONSTRUCTION, which is the whole point: the on-disk side
    honours ONLY exclude_dirs. It deliberately does NOT consult is_nested_repo()
    or classify() -- the two mechanisms that did the hiding. A check that reused
    them would have agreed with the bug and reported all-clear.

    Returns (rows, alarms). rows = per-root (name, on_disk, nested, indexed).
    """
    exclude = set(cfg["exclude_dirs"])
    on_disk, nested_md = collections.Counter(), collections.Counter()
    nested_roots = []

    for dirpath, dirnames, filenames in os.walk(ROOT):
        dirnames[:] = [d for d in sorted(dirnames) if d not in exclude]
        for d in dirnames:
            if is_nested_repo(dirpath, d):
                nested_roots.append((Path(dirpath) / d).as_posix())
        n = sum(1 for f in filenames if f.lower().endswith(".md"))
        if not n:
            continue
        here = Path(dirpath).as_posix()
        try:
            rel = Path(dirpath).relative_to(ROOT).as_posix()
        except ValueError:
            continue
        # relative_to gives "." for ROOT itself; the indexed side keys those as
        # "<root>". Without this they land in two different buckets and the root
        # reads as "N on disk, 0 indexed" — a false alarm waiting for the 50th file.
        top = "<root>" if rel == "." else rel.split("/")[0]
        on_disk[top] += n
        if any(here == r or here.startswith(r + "/") for r in nested_roots):
            nested_md[top] += n

    indexed = collections.Counter()
    for (p,) in con.execute("SELECT path FROM files"):
        indexed[p.split("/")[0] if "/" in p else "<root>"] += 1

    # A root legitimately holds zero when a skip rule covers the root itself.
    skips = [r["prefix"] for r in cfg["rules"] if r["tier"] == "skip" and r["prefix"]]
    def skipped(root):
        return any((root + "/").startswith(s) for s in skips)

    rows, alarms = [], []
    for root in sorted(set(on_disk) | set(indexed)):
        disk, nest, idx = on_disk[root], nested_md[root], indexed[root]
        rows.append((root, disk, nest, idx))
        if skipped(root):
            continue
        # ponytail: two blunt thresholds, not a drift model. This class of failure
        # is catastrophic (a whole root vanishes), never a 3% wobble.
        if disk >= 50 and idx == 0:
            alarms.append(f"FAIL {root}/ — {disk} markdown files on disk, 0 indexed"
                          + (f" ({nest} under a nested repo)" if nest else ""))
        elif disk >= 200 and idx < disk * 0.10:
            alarms.append(f"FAIL {root}/ — {disk} on disk, only {idx} indexed")
    return rows, alarms


def cmd_coverage(args):
    cfg = load_config()
    con = connect()
    rows, alarms = coverage_report(cfg, con)
    con.close()
    print(f"{'root':<28}{'on disk':>9}{'nested':>9}{'indexed':>9}")
    for root, disk, nest, idx in rows:
        print(f"{root:<28}{disk:>9,}{nest:>9,}{idx:>9,}")
    if alarms:
        print("\nCOVERAGE ALARM:")
        for a in alarms:
            print("  " + a)
        print("\nThe index is NOT trustworthy — do not treat a zero-hit search as "
              "proof the corpus lacks something.")
        sys.exit(1)
    print("\ncoverage OK — every unskipped root has content in the index")


def cmd_build(args):
    cfg = load_config()
    con = connect(create=True)
    ensure_schema(con)
    # tiers.json drives tier/weight columns baked into every row — an edit to it
    # must force a full rebuild or search silently ranks by the OLD config.
    cfg_hash = config_hash()
    stored = (con.execute("SELECT value FROM meta WHERE key='config_hash'").fetchone()
              or [None])[0]
    if stored is not None and stored != cfg_hash and not args.full:
        print("tiers.json changed — full rebuild")
        args.full = True
    known = {p: (m, s) for p, m, s in con.execute("SELECT path, mtime, size FROM files")}
    if args.full:
        con.execute("DELETE FROM files")
        con.execute("DELETE FROM chunks")
        known = {}

    seen, changed = set(), 0
    for relpath, abspath in walk_markdown(cfg, announce_nested=True):
        cls = classify(relpath, cfg)
        if cls is None:
            continue
        tier, weight, _rule = cls
        try:
            st = abspath.stat()
        except OSError:
            continue
        seen.add(relpath)
        if known.get(relpath) == (st.st_mtime, st.st_size):
            continue
        try:
            text = abspath.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        text = text.replace("\r\n", "\n").replace("\r", "\n")
        first_heading = next(
            (HEADING_RE.match(l).group(2) for l in text.split("\n")
             if HEADING_RE.match(l)), None)
        fm, chunks = chunk_file(text, abspath.stem)
        title = fm.get("title") or first_heading or abspath.stem
        tags = fm.get("tags")
        con.execute("DELETE FROM chunks WHERE path = ?", (relpath,))
        con.execute(
            "INSERT OR REPLACE INTO files VALUES (?,?,?,?,?,?,?,?,?)",
            (relpath, tier, weight, st.st_mtime, st.st_size, title,
             str(fm.get("date", "")) or None, fm.get("type") or None,
             ", ".join(tags) if isinstance(tags, list) else (tags or None)))
        con.executemany(
            "INSERT INTO chunks VALUES (?,?,?,?,?,?,?)",
            [(relpath, tier, weight, line, title, heading, body)
             for heading, line, body in chunks])
        changed += 1

    vanished = set(known) - seen
    for relpath in sorted(vanished):
        con.execute("DELETE FROM files WHERE path = ?", (relpath,))
        con.execute("DELETE FROM chunks WHERE path = ?", (relpath,))

    con.execute("INSERT OR REPLACE INTO meta VALUES ('config_hash', ?)", (cfg_hash,))
    con.execute("INSERT OR REPLACE INTO meta VALUES ('schema_version', ?)", (SCHEMA_VERSION,))
    con.execute("INSERT OR REPLACE INTO meta VALUES ('built_at', ?)",
                (datetime.now().isoformat(timespec="seconds"),))
    con.execute("INSERT OR REPLACE INTO meta VALUES ('root', ?)", (str(ROOT),))
    con.commit()
    n_files = con.execute("SELECT COUNT(*) FROM files").fetchone()[0]
    n_chunks = con.execute("SELECT COUNT(*) FROM chunks").fetchone()[0]
    print(f"{changed} changed, {len(vanished)} removed — index: {n_files} files, {n_chunks} chunks")
    # Gate: a build that "succeeded" while a whole root vanished is the failure
    # this exists to make loud. Exit nonzero so callers and schedulers notice.
    _rows, alarms = coverage_report(cfg, con)
    con.close()
    if alarms:
        print("\nCOVERAGE ALARM — build finished but the index is INCOMPLETE:")
        for a in alarms:
            print("  " + a)
        print("Run: python brain-index/brain.py coverage")
        sys.exit(1)


def sanitize_query(query):
    """Quote every token so hyphens/#/AND cannot break FTS5 syntax; implicit AND."""
    tokens = [t for t in query.split() if t]
    return " ".join('"' + t.replace('"', '""') + '"' for t in tokens)


def or_fallback_query(sanitized_match):
    """Relax an AND-quoted FTS5 match string into an OR-joined one.

    One absent token in a paraphrase makes the implicit-AND match zero rows
    (measured 0/36 top-5 on held-out paraphrases, memory-index-structural-
    2026-08-05). Reusing the same quoted tokens with OR keeps FTS5 syntax
    valid without re-deriving from the raw query string.
    """
    return " OR ".join(sanitized_match.split())


def log_usage(query, n_hits, top_path, used_fallback=False):
    # 6th field added 2026-08-06 (OR-fallback build) so the fallback's
    # fire-rate is measurable later, not just its existence — the workspace
    # has a standing incident about replacement mechanisms nobody measured
    # the fire-rate of. Confirmed safe: the one real reader
    # (audits/memory-audit-2026-07-28/replay_real_queries.py) checks
    # `len(p) >= 5` and only reads indices 1-4, so a trailing 6th field is
    # backward-compatible.
    try:
        with USAGE_LOG.open("a", encoding="utf-8") as f:
            f.write(f"{datetime.now().isoformat(timespec='seconds')}\tsearch\t"
                    f"{query}\t{n_hits}\t{top_path or '-'}\t{int(used_fallback)}\n")
    except OSError:
        pass  # measurement must never break retrieval


def cmd_search(args):
    con = connect()
    built_at = (con.execute("SELECT value FROM meta WHERE key='built_at'").fetchone()
                or ["unknown"])[0]
    match = args.query if args.raw else sanitize_query(args.query)
    if not match:
        fail("empty query")
    sql = ("SELECT path, tier, weight, line_start, title, heading, "
           "snippet(chunks, 6, '**', '**', ' … ', 20) AS snip, "
           "bm25(chunks, 0,0,0,0, 3.0, 2.0, 1.0) * CAST(weight AS REAL) AS score "
           "FROM chunks WHERE chunks MATCH ?")
    params = [match]
    if args.tier:
        sql += " AND tier = ?"
        params.append(args.tier)
    if args.dir:
        prefix = args.dir.replace("\\", "/").strip("/") + "/"
        sql += " AND substr(path, 1, ?) = ?"
        params.extend([len(prefix), prefix])
    sql += " ORDER BY score ASC LIMIT ?"
    params.append(args.limit)
    try:
        rows = con.execute(sql, params).fetchall()
    except sqlite3.OperationalError as e:
        fail(f"FTS5 query error: {e} (try without --raw)")

    used_fallback = False
    if not rows and not args.raw:
        or_params = [or_fallback_query(match)] + params[1:]
        try:
            rows = con.execute(sql, or_params).fetchall()
            used_fallback = bool(rows)
        except sqlite3.OperationalError:
            pass  # fall through to the "no hits" path below

    con.close()

    # Note: this comment used to claim bm25() "can legitimately go positive" for
    # very common terms, which would make the tier multiplier invert meaning.
    # MEASURED FALSE on this index 2026-08-02: zero positive scores across six
    # tokens including "the" (36,160 chunks = 68% of the corpus), min/max both
    # saturating at -0.0000 but never crossing. FTS5 clamps non-positive IDF
    # before negating, so scores stay non-positive and the multiplier is
    # sign-consistent. Negative control fired (<0 -> 36,160 rows, >0 -> 0).
    log_usage(args.query, len(rows), rows[0][0] if rows else None, used_fallback)

    if args.json:
        print(json.dumps(
            [{"path": p, "title": t, "heading": h, "line": int(l), "tier": tier,
              "score": round(s, 4), "snippet": snip}
             for p, tier, w, l, t, h, snip, s in rows],
            ensure_ascii=False, indent=2))
    else:
        print(f"# brain index (built {built_at}) — {len(rows)} hit(s) for: {args.query}")
        for i, (p, tier, w, line, title, heading, snip, score) in enumerate(rows, 1):
            anchor = f"#{heading}" if heading and heading != title else ""
            print(f"{i}. [{tier} {float(w):g}] {p}{anchor}:{line}")
            print(f"   {' '.join(snip.split())}")
    if not rows:
        print("no hits — brain lacks this; consider the web next")
        sys.exit(1)


def git_add_dates():
    """One batched pass: repo-relative path -> date the file was first added (YYYY-MM-DD).
    Untracked/unknown paths are absent (caller treats them as new)."""
    try:
        out = subprocess.run(
            ["git", "-C", str(ROOT), "log", "--diff-filter=A",
             "--format=%%%cs", "--name-only"],
            capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return {}
    dates, current = {}, None
    for line in out.stdout.splitlines():
        if line.startswith("%"):
            current = line[1:]
        elif line.strip() and current:
            dates[line.strip()] = current  # later (older) entries overwrite = first add
    return dates


DATE_PREFIX_RE = re.compile(r"^\d{4}-\d{2}-\d{2}[- ]")
BUCKET_RE = re.compile(r"^\d{4}-\d{2}-\d{2}")


def walk_archives():
    """Yield absolute paths of every _archive directory (any depth), pruning noise."""
    noise = {".git", "node_modules", "__pycache__", ".obsidian", "private"}
    for dirpath, dirnames, _files in os.walk(ROOT):
        dirnames[:] = sorted(d for d in dirnames if d not in noise)
        for d in list(dirnames):
            if d == "_archive":
                yield Path(dirpath) / d
                dirnames.remove(d)  # don't descend; bucket scan handles contents


def cmd_doctor(args):
    cfg = load_config()
    doc = cfg.get("doctor", {})
    cutoff = doc.get("cutoff", "1970-01-01")
    added = git_add_dates()
    findings = []  # (check, path, problem, fix)

    def is_new(relpath):
        return added.get(relpath, "9999-12-31") >= cutoff

    # naming — point-in-time records must be date-prefixed
    for record_dir in doc.get("record_dirs", []):
        base = ROOT / record_dir
        if not base.is_dir():
            continue
        for p in sorted(base.rglob("*.md")):
            rel = p.relative_to(ROOT).as_posix()
            if "_archive" in rel.split("/"):
                continue
            if is_new(rel) and not DATE_PREFIX_RE.match(p.name):
                findings.append(("naming", rel,
                                 "record file without YYYY-MM-DD- prefix",
                                 f"rename to {datetime.now().date()}-{p.name}"))

    # frontmatter — new core-tier notes need type + tags
    for rel, abspath in walk_markdown(cfg):
        cls = classify(rel, cfg)
        if cls is None or cls[0] != "core" or not is_new(rel):
            continue
        try:
            lines = abspath.read_text(encoding="utf-8", errors="replace").split("\n")
        except OSError:
            continue
        fm, _ = parse_frontmatter(lines)
        missing = [k for k in ("type", "tags") if not fm.get(k)]
        if missing:
            findings.append(("frontmatter", rel,
                             f"missing frontmatter: {', '.join(missing)}",
                             "add a --- block with type + tags"))

    # handoffs — template compliance (new files) + index count drift
    handoff_dir = ROOT / doc.get("handoff_dir", "handoffs")
    if handoff_dir.is_dir():
        pages = [p for p in sorted(handoff_dir.glob("*.html")) if p.name != "index.html"]
        for p in pages:
            rel = p.relative_to(ROOT).as_posix()
            if is_new(rel):
                try:
                    if "const STEPS" not in p.read_text(encoding="utf-8", errors="replace"):
                        findings.append(("handoff-template", rel,
                                         "new handoff not built from the /handoff template",
                                         "regenerate via the /handoff skill (const STEPS schema)"))
                except OSError:
                    pass
        index = handoff_dir / "index.html"
        if index.exists():
            m = re.search(r"(\d+)\s+session handoffs",
                          index.read_text(encoding="utf-8", errors="replace"))
            if m and int(m.group(1)) != len(pages):
                findings.append(("handoff-index", "handoffs/index.html",
                                 f"index says {m.group(1)} handoffs, disk has {len(pages)}",
                                 "regenerate handoffs/index.html via hub-generator"))

    # generated dirs must carry a _GENERATED.md marker
    for gen in doc.get("generated_dirs", []):
        d = ROOT / gen
        if d.is_dir() and not (d / "_GENERATED.md").exists():
            findings.append(("generated-markers", gen,
                             "generated dir lacks _GENERATED.md marker",
                             "add marker: derived content, never hand-edit"))

    # archive buckets must be date-named
    for arch in sorted(walk_archives()):
        rel = arch.relative_to(ROOT).as_posix()
        for child in sorted(arch.iterdir()):
            if child.is_dir() and not BUCKET_RE.match(child.name):
                findings.append(("archive-buckets", f"{rel}/{child.name}",
                                 "archive bucket not YYYY-MM-DD named",
                                 "rename bucket to its archive date"))

    # root hygiene — loose root files outside the allowlist
    allow = set(doc.get("root_allowlist", []))
    if allow:
        for p in sorted(ROOT.iterdir()):
            if p.is_file() and p.name not in allow and not p.name.startswith("."):
                findings.append(("root-loose", p.name,
                                 "loose root file outside CONVENTIONS allowlist",
                                 "move to its tier folder (or add to root_allowlist)"))

    # stale root-hub references in CLAUDE.md
    claude_md = ROOT / "CLAUDE.md"
    if claude_md.exists():
        ignore = set(doc.get("claude_ref_ignore", []))
        text = claude_md.read_text(encoding="utf-8", errors="replace")
        for name in sorted(set(re.findall(r"`([A-Z][A-Z0-9_-]+\.md)`", text))):
            if name not in ignore and not (ROOT / name).exists():
                findings.append(("stale-claude-refs", f"CLAUDE.md -> {name}",
                                 "CLAUDE.md references a root doc that no longer exists",
                                 "update CLAUDE.md or restore the file"))

    # index staleness — brain.db older than the newest commit
    if DB_PATH.exists():
        con = sqlite3.connect(DB_PATH)
        built = (con.execute("SELECT value FROM meta WHERE key='built_at'").fetchone()
                 or [""])[0][:10]
        con.close()
        newest = git_date(["."])
        if built and newest not in ("", "—") and built < newest:
            findings.append(("index-staleness", "brain-index/brain.db",
                             f"index built {built}, newest commit {newest}",
                             "run: python brain-index/brain.py build"))
    else:
        findings.append(("index-staleness", "brain-index/brain.db",
                         "no index built on this machine",
                         "run: python brain-index/brain.py build"))

    try:
        with USAGE_LOG.open("a", encoding="utf-8") as f:
            f.write(f"{datetime.now().isoformat(timespec='seconds')}\tdoctor\t-\t"
                    f"{len(findings)}\t-\n")
    except OSError:
        pass

    if args.json:
        print(json.dumps([{"check": c, "path": p, "problem": w, "fix": fix}
                          for c, p, w, fix in findings], ensure_ascii=False, indent=2))
    else:
        for check, path, problem, fix in findings:
            print(f"[{check}] {path}\n    problem: {problem}\n    fix: {fix}")
        print(f"doctor: {len(findings)} finding(s)"
              + ("" if findings else " — all conventions hold"))
    sys.exit(1 if findings else 0)


def human_size(n):
    for unit in ("B", "K", "M", "G"):
        if n < 1024 or unit == "G":
            return f"{n:.0f}{unit}" if unit == "B" else f"{n:.1f}{unit}".replace(".0", "")
        n /= 1024
    return f"{n:.1f}G"


def dir_stats(path, cfg, respect_skip=True):
    """(md_count, total_count, bytes) under path. With respect_skip, prune both
    excluded dir names and skip-ruled subtrees so counts match what build indexes."""
    exclude = set(cfg["exclude_dirs"])
    skip_prefixes = [r["prefix"] for r in cfg["rules"] if r["tier"] == "skip"]
    md = total = size = 0
    if path.is_file():
        return (1 if path.suffix.lower() == ".md" else 0), 1, path.stat().st_size

    def pruned(dirpath, d):
        if is_nested_repo(dirpath, d):
            return True
        if not respect_skip:
            return d in (".git", "node_modules", "__pycache__", ".obsidian")
        if d in exclude:
            return True
        rel = (Path(dirpath) / d).relative_to(ROOT).as_posix() + "/"
        return any(rel.startswith(p) for p in skip_prefixes)

    for dirpath, dirnames, filenames in os.walk(path):
        dirnames[:] = [d for d in dirnames if not pruned(dirpath, d)]
        for name in filenames:
            total += 1
            if name.lower().endswith(".md"):
                md += 1
            try:
                size += (Path(dirpath) / name).stat().st_size
            except OSError:
                pass
    return md, total, size


def git_date(pathspecs):
    try:
        out = subprocess.run(
            ["git", "-C", str(ROOT), "log", "-1", "--format=%cs", "--"] + pathspecs,
            capture_output=True, text=True, timeout=30)
        return out.stdout.strip() or "—"
    except (OSError, subprocess.SubprocessError):
        return "—"


def cmd_manifest(args):
    cfg = load_config()
    tier_rank = {t: i for i, t in enumerate(cfg["tiers"])}
    exclude = set(cfg["exclude_dirs"])
    rows, excluded_rows = [], []

    def add_row(relpath, display=None):
        cls = classify(relpath.rstrip("/") + "/", cfg)
        abspath = ROOT / relpath
        if cls is None:
            md, total, size = dir_stats(abspath, cfg, respect_skip=False)
            excluded_rows.append((display or relpath, md, total, size))
            return
        tier, weight, rule = cls
        md, total, size = dir_stats(abspath, cfg)
        rows.append((tier_rank.get(tier, 9), display or relpath, tier, md, total, size,
                     git_date([relpath]), rule.get("purpose", "")))

    def add_excluded(relpath):
        md, total, size = dir_stats(ROOT / relpath, cfg, respect_skip=False)
        excluded_rows.append((relpath, md, total, size))

    for entry in sorted(ROOT.iterdir(), key=lambda p: p.name.lower()):
        if entry.name in ("public", "brain-index") or entry.name.startswith("."):
            continue
        if entry.is_dir():
            add_excluded(entry.name) if entry.name in exclude else add_row(entry.name)

    public = ROOT / "public"
    if public.is_dir():
        for entry in sorted(public.iterdir(), key=lambda p: p.name.lower()):
            if entry.name.startswith("."):
                continue
            if entry.is_dir():
                rel = f"public/{entry.name}"
                add_excluded(rel) if entry.name in exclude else add_row(rel)
    # Skip-ruled deep subtrees worth cataloging explicitly (generated exports).
    for rel in ("public/wiki/graphs", "public/wiki/_notebooklm-export",
                "public/codex/reports"):
        if (ROOT / rel).is_dir():
            add_excluded(rel)

    # Root loose markdown (TASKS.md, PLAYBOOK.md, ...).
    loose = sorted(p.name for p in ROOT.iterdir() if p.is_file() and p.suffix.lower() == ".md")
    if loose:
        size = sum((ROOT / n).stat().st_size for n in loose)
        root_rule = next(r for r in cfg["rules"] if r["prefix"] == "")
        rows.append((tier_rank.get(root_rule["tier"], 9), "(root loose .md)",
                     root_rule["tier"], len(loose), len(loose), size,
                     git_date(loose), root_rule.get("purpose", "")))

    rows.sort(key=lambda r: (r[0], r[1].lower()))

    out = []
    out.append("---")
    out.append("type: manifest")
    out.append("tags: [index, generated]")
    out.append("---")
    out.append("")
    out.append("# PRIMARY-SOURCE.md — tiered catalog of `main/`")
    out.append("")
    out.append("Generated by `python brain-index/brain.py manifest` — do not hand-edit; "
               "regenerate after moving folders. Full-text search over everything below: "
               '`python brain-index/brain.py search "<terms>"`.')
    out.append("")
    out.append("Tiers (search ranking weight): " + " · ".join(
        f"**{t}** = {v['label']} (×{v['weight']:g})" for t, v in cfg["tiers"].items()))
    out.append("")
    out.append("| Path | Tier | .md | Files | Size | Last change | Purpose |")
    out.append("|---|---|---|---|---|---|---|")
    for _rank, path, tier, md, total, size, date, purpose in rows:
        out.append(f"| `{path}` | {tier} | {md} | {total} | {human_size(size)} "
                   f"| {date} | {purpose} |")
    if excluded_rows:
        out.append("")
        out.append("## Not indexed (generated / archive / transcripts / third-party)")
        out.append("")
        out.append("| Path | .md | Files | Size |")
        out.append("|---|---|---|---|")
        for path, md, total, size in sorted(excluded_rows, key=lambda r: r[0].lower()):
            out.append(f"| `{path}` | {md} | {total} | {human_size(size)} |")
    # Archive index — generated from disk, replaces the failed append-log discipline.
    buckets = []
    for arch in sorted(walk_archives()):
        arch_rel = arch.relative_to(ROOT).as_posix()
        loose = [c for c in arch.iterdir() if c.is_file()]
        if loose:
            size = sum(c.stat().st_size for c in loose)
            buckets.append((f"{arch_rel}/ (loose)", len(loose), size))
        for child in sorted(arch.iterdir(), key=lambda c: c.name):
            if child.is_dir():
                _md, total, size = dir_stats(child, cfg, respect_skip=False)
                buckets.append((f"{arch_rel}/{child.name}", total, size))
    if buckets:
        out.append("")
        out.append("## Archive index")
        out.append("")
        out.append("Every `_archive/` bucket on disk (generated — the authoritative "
                   "'what got archived when'):")
        out.append("")
        out.append("| Bucket | Files | Size |")
        out.append("|---|---|---|")
        for path, total, size in buckets:
            out.append(f"| `{path}` | {total} | {human_size(size)} |")
    out.append("")
    out.append("Index rebuild is manual per ADR-2026-06-11 (no automation without a "
               "demonstrated consumer); `brain-index/usage.log` is the consumption measure.")
    if not args.no_date:
        out.append("")
        out.append(f"Generated: {datetime.now().date().isoformat()}")
    out.append("")
    (ROOT / "PRIMARY-SOURCE.md").write_text("\n".join(out), encoding="utf-8")
    print(f"wrote PRIMARY-SOURCE.md ({len(rows)} indexed rows, {len(excluded_rows)} excluded rows)")


def main():
    ap = argparse.ArgumentParser(prog="brain.py", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    b = sub.add_parser("build", help="build/refresh the FTS5 index (incremental)")
    b.add_argument("--full", action="store_true", help="drop and rebuild from scratch")

    s = sub.add_parser("search", help="BM25 search, tier-weighted")
    s.add_argument("query")
    s.add_argument("--tier", choices=None,
                   help="filter to one tier (core/coursework/extract/code)")
    s.add_argument("--dir", help="restrict to a path prefix, e.g. 'public/PHYS 111'")
    s.add_argument("--limit", type=lambda v: max(1, int(v)), default=10)
    s.add_argument("--json", action="store_true", help="machine-readable output")
    s.add_argument("--raw", action="store_true",
                   help="pass query straight to FTS5 (NEAR/OR/etc.)")

    m = sub.add_parser("manifest", help="regenerate PRIMARY-SOURCE.md")
    m.add_argument("--no-date", action="store_true",
                   help="omit the Generated: footer (byte-stable output)")

    d = sub.add_parser("doctor", help="lint the workspace against CONVENTIONS.md")
    d.add_argument("--json", action="store_true", help="machine-readable output")

    sub.add_parser("coverage", help="on-disk vs indexed file counts per root; "
                                    "exits 1 if a root silently vanished")

    args = ap.parse_args()
    {"build": cmd_build, "search": cmd_search, "manifest": cmd_manifest,
     "doctor": cmd_doctor, "coverage": cmd_coverage}[args.cmd](args)


if __name__ == "__main__":
    main()
