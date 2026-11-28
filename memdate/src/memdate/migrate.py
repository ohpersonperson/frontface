"""MIGRATION (P6): import a legacy memory corpus into a memdate store.

One-time tool (design §1/P6, §2, §4 step 5). It imports EVERYTHING —
MEMORY.md and the daily logs, line for line — with a manifest covering
every imported entry (digest + source file + line number). "High-stakes
first" is ordering, not scope: money, hard lines, and facts about people
are tagged first in the manifest; the remainder follows in the same run.
Nothing is left behind in a frozen file with no read path — the manifest
IS the read path back to every legacy line.

Reading of "line for line", stated so the proof can be checked: every
NON-BLANK line of every legacy source is imported exactly once. Blank
lines carry no content and ``capture()`` refuses empty text by design,
so they are the only exclusion — the manifest's completeness is verified
against the non-blank line count, not the raw line count. ``##`` headings
are content (they name the section a line belongs to) and ARE imported.

The domain decision gates the run. The domains are RULED (2026-11-28):
personal, people, projects, money, health, home, reference. A run whose
config carries an empty or different domain set refuses before any
write. There is no default line-to-domain mapping: the caller supplies
``classify(source_file, line_number, text) -> domain``. A silent default
would misfile everything; the tool refuses without one.

Two passes, so a refused run writes nothing: pass 1 reads every legacy
source, classifies every line, and validates every domain, bank target,
and entity page. Pass 2 writes: import-mode captures into raw.md (in
manifest order, high-stakes first), bank content distilled per domain
with provenance OBSERVED, people/groups named as entities in distill
frontmatter, the manifest, and the regenerated index.

Store layout (§2): ``memory/people/`` and ``memory/groups/`` stay as
they are — reference pages with their own format, never copied into the
store — and are named as entities in distill frontmatter, so the index
links them. ``memory/bank/`` is superseded by per-domain ``distilled.md``;
bank content is imported as distilled bodies with provenance OBSERVED
(machine-derived, not SAID). The daily logs become raw captures by date,
per domain, via the import mode.

The freeze is NOT part of ``migrate_legacy()``: ``freeze_legacy()`` is a
separate function the live run calls afterwards. It sets the legacy file
read-only and verifies the mode, and deletes the reconciler's write path
(or paths), verifying each deletion. It is tested on scratch copies only
— never on the real ~/MEMORY.md, never on the real reconciler.

No model calls, no Drive backend, no live migration in this module:
``migrate_legacy()`` takes an explicit ``legacy_root`` and operates on
whatever corpus is handed to it. Running it on Ryan's real memory is a
separate order on his word.
"""

from __future__ import annotations

import json
import os
import re
import stat
from dataclasses import dataclass, field
from datetime import datetime
from typing import Callable

from .adapters import StorageAdapter, default_adapter
from .capture import Provenance, capture, stamp
from .config import MemoryConfig
from .distill import distill
from .index import regenerate_index

# The domain decision, ruled by Ryan 2026-11-28 05:32 ET. The migration
# tool refuses to run on any other domain set (empty or different).
RULED_DOMAINS = ("personal", "people", "projects", "money", "health", "home", "reference")

MANIFEST_PATH = "MIGRATION-manifest.json"
MANIFEST_ARTIFACT = "memdate-migration-manifest"
MANIFEST_PROTOCOL = "memdate/2.0.0"

# The hard lines, exactly as the design names them (§1/P2): the spend
# cap and the never-send gate. Deliberately narrow — "STANDING RULE"
# or "ADD-ONLY" would tag half the file and dilute the ordering.
# Case-insensitive; matched against the line text.
HARD_LINE_MARKERS = ("HARD CAP", "never send")

# Domains whose lines are high-stakes by kind (design §1/P6).
HIGH_STAKES_DOMAINS = ("money", "people")

DATE_RE = re.compile(r"\b(\d{4}-\d{2}-\d{2})\b")
LOG_FILENAME_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})\.md$")


class MigrationError(ValueError):
    """The migration is refused (bad gate, bad mapping, bad corpus)."""


class FreezeError(ValueError):
    """The freeze did not land (missing file, mode still writable)."""


@dataclass
class MigrationResult:
    manifest_path: str
    migrated_at: str
    entries_total: int
    high_stakes_total: int
    per_domain: dict[str, int] = field(default_factory=dict)
    per_source: dict[str, int] = field(default_factory=dict)
    bank_imported: list[tuple[str, str]] = field(default_factory=list)
    entities: dict[str, list[str]] = field(default_factory=dict)
    anchors_written: list[str] = field(default_factory=list)
    index_skipped: bool = True
    index_reason: str = ""


@dataclass
class FreezeResult:
    path: str
    mode: int
    deleted: tuple[str, ...] = ()


def is_high_stakes(domain: str, text: str) -> bool:
    """True when a line is tagged first in the manifest (design §1/P6).

    Money lines and facts about people are high-stakes by kind; so are
    the hard lines — the spend cap and the never-send gate, named in
    the design (§1/P2). Everything else follows in the same run.
    """
    if domain.strip().lower() in HIGH_STAKES_DOMAINS:
        return True
    lowered = text.lower()
    return any(marker.lower() in lowered for marker in HARD_LINE_MARKERS)


def _original_date_for_line(text: str) -> str | None:
    """First ISO date in a legacy line, or None (no date to preserve)."""
    match = DATE_RE.search(text)
    return match.group(1) if match else None


def _original_date_for_log(filename: str, text: str) -> str | None:
    """A log file's date comes from its filename (YYYY-MM-DD.md);
    a line's own date is the fallback; None when neither exists."""
    match = LOG_FILENAME_RE.match(filename)
    if match:
        return match.group(1)
    return _original_date_for_line(text)


def _entity_name(page_text: str, filename: str) -> str:
    """Entity name for a people/groups page: its first ``# `` heading.

    Falls back to the filename slug, prettified
    (``rebecca-anne-hitchcock`` -> ``Rebecca Anne Hitchcock``).
    """
    for line in page_text.splitlines():
        stripped = line.strip()
        if stripped.startswith("# "):
            name = stripped[2:].strip()
            if name:
                return name
    slug = filename[:-3] if filename.endswith(".md") else filename
    return slug.replace("-", " ").replace("_", " ").title()


def _read_text(path: str, what: str) -> str:
    try:
        with open(path, encoding="utf-8") as f:
            return f.read()
    except OSError as exc:
        raise MigrationError(f"Cannot read {what} at {path!r}: {exc}.") from exc


def _list_md_files(directory: str) -> list[str]:
    """Sorted ``*.md`` filenames directly inside a directory (none if absent)."""
    if not os.path.isdir(directory):
        return []
    return sorted(
        name for name in os.listdir(directory)
        if name.endswith(".md")
        and os.path.isfile(os.path.join(directory, name))
    )


def migrate_legacy(
    config: MemoryConfig,
    legacy_root,
    *,
    classify: Callable[[str, str, str], str] | None = None,
    bank_domains: dict[str, str] | None = None,
    high_stakes: Callable[[str, str], bool] | None = None,
    operator: str = "operator",
    now: datetime | None = None,
    adapter: StorageAdapter | None = None,
) -> MigrationResult:
    """Import a legacy corpus into the store, line for line, manifest-first.

    ``legacy_root`` is a directory holding ``MEMORY.md`` and a ``memory/``
    subtree (daily logs as ``memory/*.md``, ``memory/bank/*.md``,
    ``memory/people/*.md``, ``memory/groups/*.md``). ``classify`` maps
    each legacy line to a domain — ``classify(source_file, line_number,
    text)`` where ``source_file`` is relative to ``legacy_root``
    (``MEMORY.md``, ``memory/2026-11-28.md``). It is required: no
    default classifier exists, because a silent default would misfile
    the corpus. ``bank_domains`` maps a bank filename (``experience.md``)
    to its target domain; unmapped bank files go to ``reference``.
    ``high_stakes`` overrides the built-in tagging rule
    (``is_high_stakes``).

    Refusals, all before the first write: a config whose domain set is
    not exactly the ruled seven; no ``classify``; a ``classify`` result
    that is not a known domain; a ``bank_domains`` value that is not a
    known domain; a missing ``MEMORY.md``; an existing manifest (the
    migration is one-time — a completed run is never run twice over the
    same store).

    Writes, in order: import-mode captures into each domain's raw.md
    (manifest order — high-stakes first, source order inside each
    group); one distill per domain that has bank content and/or
    entities, with provenance OBSERVED; the manifest; the regenerated
    index. A domain distilled with no raw record yet gets one
    import-mode anchor capture first, so every distilled.md rests on
    a raw.md (the anchor is a migration record, not a legacy line —
    it is counted in the result, never in the manifest).
    """
    root = os.fspath(legacy_root)
    if not os.path.isdir(root):
        raise MigrationError(f"Legacy root {root!r} is not a directory.")
    if set(config.domains) != set(RULED_DOMAINS):
        raise MigrationError(
            "Migration refused: the domain decision is the ruled seven "
            f"({', '.join(RULED_DOMAINS)}); this config carries "
            f"({', '.join(config.domains)}). The tool runs only on the "
            f"ruled set."
        )
    if classify is None:
        raise MigrationError(
            "Migration refused: no line-to-domain mapping supplied. Pass "
            "classify=(source_file, line_number, text) -> domain. There "
            "is no default classifier — a silent default would misfile "
            "the corpus."
        )
    bank_targets: dict[str, str] = dict(bank_domains or {})
    for filename, domain in bank_targets.items():
        config.require_domain(domain)
    stake = high_stakes or is_high_stakes

    store = adapter or default_adapter(config.root)
    if store.exists(MANIFEST_PATH):
        raise MigrationError(
            f"Migration refused: {MANIFEST_PATH} already exists in this "
            f"store — a completed migration is never run twice over the "
            f"same store."
        )
    memory_path = os.path.join(root, "MEMORY.md")
    if not os.path.isfile(memory_path):
        raise MigrationError(
            f"Migration refused: no MEMORY.md in legacy root {root!r} — "
            f"the corpus is incomplete."
        )

    # ---- Pass 1: read everything, classify everything, validate. ----
    # Each record: (source_file, line_number, text, domain,
    # original_date, high_stakes).
    records: list[tuple[str, int, str, str, str | None, bool]] = []

    def _collect(source_file: str, text: str, date_for) -> None:
        for lineno, raw_line in enumerate(text.splitlines(), 1):
            line = raw_line.strip()
            if not line:
                continue  # blank lines carry no content (see module docstring)
            domain = classify(source_file, lineno, line)
            name = config.require_domain(domain)
            records.append(
                (
                    source_file,
                    lineno,
                    line,
                    name,
                    date_for(line),
                    stake(name, line),
                )
            )

    _collect("MEMORY.md", _read_text(memory_path, "MEMORY.md"),
             _original_date_for_line)

    memory_dir = os.path.join(root, "memory")
    log_files = _list_md_files(memory_dir)
    for filename in log_files:
        log_path = os.path.join(memory_dir, filename)
        _collect(
            f"memory/{filename}",
            _read_text(log_path, f"daily log {filename}"),
            lambda line, _f=filename: _original_date_for_log(_f, line),
        )

    bank_dir = os.path.join(memory_dir, "bank")
    bank_plan: list[tuple[str, str, str]] = []  # (filename, domain, content)
    for filename in _list_md_files(bank_dir):
        content = _read_text(
            os.path.join(bank_dir, filename), f"bank file {filename}"
        ).strip()
        if not content:
            continue  # an empty bank file has nothing to import
        bank_plan.append(
            (filename, bank_targets.get(filename, "reference"), content)
        )

    # People/groups stay as they are — only their names travel, as
    # entities in distill frontmatter (design §2).
    entity_plan: dict[str, list[tuple[str, str]]] = {}
    for subdir, domain in (("people", "people"), ("groups", "reference")):
        pages_dir = os.path.join(memory_dir, subdir)
        for filename in _list_md_files(pages_dir):
            page = _read_text(
                os.path.join(pages_dir, filename),
                f"{subdir} page {filename}",
            )
            name = _entity_name(page, filename)
            note = f"memory/{subdir}/{filename}"
            entity_plan.setdefault(domain, []).append((name, note))

    # Manifest order: high-stakes first (source order inside each
    # group), the remainder after, in the same run.
    ordered = [r for r in records if r[5]] + [r for r in records if not r[5]]

    # ---- Pass 2: write. ----
    migrated_at = stamp(now)
    per_domain: dict[str, int] = {}
    per_source: dict[str, int] = {}
    manifest_entries: list[dict[str, object]] = []

    for order, (source_file, lineno, line, domain, original_date, stakes) in enumerate(ordered):
        result = capture(
            config,
            domain,
            line,
            source=f"legacy:{source_file}:{lineno}",
            now=now,
            import_mode=True,
            original_timestamp=original_date,
            provenance=Provenance.OBSERVED,
            adapter=store,
            operator=operator,
        )
        manifest_entries.append(
            {
                "digest": result.digest,
                "source_file": source_file,
                "line_number": lineno,
                "domain": domain,
                "original_timestamp": original_date,
                "high_stakes": stakes,
                "order": order,
            }
        )
        per_domain[domain] = per_domain.get(domain, 0) + 1
        per_source[source_file] = per_source.get(source_file, 0) + 1

    # Bank content + entities, one distill per domain that has either.
    # A distilled body is the bank content (if any) plus a roster of
    # the migrated entities (if any); a domain with neither gets no
    # distilled.md — its content lives in raw.md only.
    bank_by_domain: dict[str, list[tuple[str, str]]] = {}
    for filename, domain, content in bank_plan:
        bank_by_domain.setdefault(domain, []).append((filename, content))
    distill_domains = sorted(set(bank_by_domain) | set(entity_plan))
    anchors: list[str] = []
    bank_imported: list[tuple[str, str]] = []
    for domain in distill_domains:
        if not store.exists(f"{domain}/raw.md"):
            capture(
                config,
                domain,
                f"Bank import anchor: no legacy lines in domain "
                f"{domain!r}; this record exists so the bank/entity "
                f"distillation has a raw record.",
                source="legacy:migration-anchor",
                now=now,
                import_mode=True,
                provenance=Provenance.OBSERVED,
                adapter=store,
                operator=operator,
            )
            anchors.append(domain)
        parts: list[str] = []
        for filename, content in bank_by_domain.get(domain, []):
            parts.append(content)
            bank_imported.append((filename, domain))
        entities_here = entity_plan.get(domain, [])
        if entities_here:
            roster = ["## Migrated entities", ""]
            for name, note in entities_here:
                roster.append(f"- {name} ({note})")
            parts.append("\n".join(roster))
        body = "\n\n".join(parts)
        distill(
            config,
            domain,
            body,
            entities=[name for name, _note in entities_here],
            entity_notes={name: note for name, note in entities_here},
            provenance=Provenance.OBSERVED,
            adapter=store,
            operator=operator,
            now=now,
        )

    manifest = {
        "artifact": MANIFEST_ARTIFACT,
        "protocol": MANIFEST_PROTOCOL,
        "migrated_at": migrated_at,
        "operator": operator,
        "domains": list(RULED_DOMAINS),
        "entries_total": len(manifest_entries),
        "high_stakes_total": sum(1 for e in manifest_entries if e["high_stakes"]),
        "entries": manifest_entries,
    }
    store.write(MANIFEST_PATH, json.dumps(manifest, indent=2) + "\n")

    index_result = regenerate_index(
        config, sorted(distill_domains), adapter=store
    )

    return MigrationResult(
        manifest_path=MANIFEST_PATH,
        migrated_at=migrated_at,
        entries_total=len(manifest_entries),
        high_stakes_total=manifest["high_stakes_total"],  # type: ignore[arg-type]
        per_domain=dict(sorted(per_domain.items())),
        per_source=dict(sorted(per_source.items())),
        bank_imported=sorted(bank_imported),
        entities={
            domain: [name for name, _note in entity_plan[domain]]
            for domain in sorted(entity_plan)
        },
        anchors_written=sorted(anchors),
        index_skipped=index_result.skipped,
        index_reason=index_result.reason,
    )


def freeze_legacy(
    legacy_path,
    *,
    delete_paths: tuple = (),
    operator: str = "operator",
) -> FreezeResult:
    """Freeze a legacy file read-only and delete the reconciler's write path.

    The live run calls this AFTER ``migrate_legacy()`` succeeds. It sets
    ``legacy_path`` read-only (mode 444) and verifies the mode bits
    (no write bit set for anyone), then deletes each path in
    ``delete_paths`` (the reconciler's write entry point — deleted, not
    paused) and verifies each deletion. Every input is verified before
    any change: a missing legacy file or a missing delete target refuses
    the whole freeze. The content is never read or altered — the freeze
    changes permissions and deletes the write path, nothing else.

    Tested on scratch copies only — never on the real ~/MEMORY.md,
    never on the real reconciler.
    """
    path = os.fspath(legacy_path)
    if not os.path.isfile(path):
        raise FreezeError(f"Cannot freeze {path!r}: not a file.")
    targets = [os.fspath(p) for p in delete_paths]
    for target in targets:
        if not os.path.isfile(target):
            raise FreezeError(
                f"Cannot freeze: delete target {target!r} is not a file — "
                f"refusing with a missing delete target so the freeze "
                f"never lands half-done."
            )
    os.chmod(path, 0o444)
    mode = stat.S_IMODE(os.stat(path).st_mode)
    if mode & 0o222:
        raise FreezeError(
            f"Freeze failed: {path!r} is still writable (mode "
            f"{oct(mode)}). Operator: {operator}."
        )
    deleted: list[str] = []
    for target in targets:
        os.unlink(target)
        if os.path.exists(target):
            raise FreezeError(
                f"Freeze failed: delete target {target!r} still exists "
                f"after unlink."
            )
        deleted.append(target)
    return FreezeResult(path=path, mode=mode, deleted=tuple(deleted))
