"""memdate — file-based memory with a hard CAPTURE/DISTILL split.

CAPTURE preserves raw records (append-only, timestamped, never
interpreted). DISTILL consolidates raw into derived distilled.md files
(never touching raw). INDEX regenerates the cross-domain connective
tissue after multi-domain distills.

Front-facing conversion of the ``memdate-v2`` skill (Ryan's
skill-suite, MIT). The original skill's Ryan-specific domains and Google
Drive root are configuration here, not defaults: domains come from
``MemoryConfig`` (neutral defaults shipped), storage is a
``StorageAdapter`` (local filesystem default, Drive an optional seam).
"""

from .adapters import (
    DriveNotConfigured,
    GoogleDriveAdapter,
    LocalFilesystemAdapter,
    StorageAdapter,
    StorageError,
    default_adapter,
)
from .capture import (
    CaptureError,
    CaptureResult,
    EvidenceError,
    InterpretationError,
    Provenance,
    capture,
    read_raw,
    route,
    scan_interpretation,
    validate_strength,
)
from .evidence import (
    EvidenceRecord,
    applied_digests,
    applied_stamp,
    archived_digests,
    defer_kind,
    evidence_for,
    kind_pass_complete,
    record_evidence,
    record_kind_pass_complete,
    restore,
    set_kind,
    set_unknown_clock,
    supersede,
    superseded_by,
    verify_evidence_log,
)
from .kind import (
    CompositeKindError,
    Kind,
    KindError,
    scan_composite,
    validate_kind,
)
from .classify import (
    MARGIN,
    ClassifyError,
    classify_line,
    score_line,
)
# NOTE: the `classify` adapter itself is NOT re-exported here on purpose:
# a top-level name `classify` would shadow the `memdate.classify`
# submodule (`import memdate.classify` would bind the function, not the
# module). Reach it as `from memdate.classify import classify`.
from .config import (
    DEFAULT_DOMAINS,
    ConfigError,
    MemoryConfig,
)
from .distill import (
    DistillError,
    DistillResult,
    distill,
    read_distilled,
)
from .dream import (
    CutRecord,
    DreamResult,
    FactState,
    archived_with_later_strong,
    compute_fact_states,
    compute_proposal_digest,
    dream,
    parse_proposal,
    read_pinned_digests,
)
from .drop import SweepItem, ensure_layout, sweep_new
from .frontmatter import FrontmatterError
from .index import IndexError, IndexResult, read_index, regenerate_index
from .migrate import (
    MANIFEST_ARTIFACT,
    MANIFEST_PATH,
    MANIFEST_PROTOCOL,
    RULED_DOMAINS,
    FreezeError,
    FreezeResult,
    MigrationError,
    MigrationResult,
    freeze_legacy,
    is_high_stakes,
    migrate_legacy,
)
from .pinned import (
    PINNED_ARTIFACT,
    PINNED_FILE,
    PINNED_LOG,
    PinEntry,
    PinnedError,
    is_pinned,
    pin,
    pinned_digests,
    read_pin_log,
    read_pinned,
    regenerate_pinned,
    unpin,
)
from .promotion import (
    Citation,
    PromotionError,
    parse_citations,
    verify_promotion,
)

__all__ = [
    "MemoryConfig",
    "ConfigError",
    "DEFAULT_DOMAINS",
    "StorageAdapter",
    "StorageError",
    "LocalFilesystemAdapter",
    "GoogleDriveAdapter",
    "DriveNotConfigured",
    "default_adapter",
    "CaptureError",
    "CaptureResult",
    "EvidenceError",
    "InterpretationError",
    "Provenance",
    "capture",
    "read_raw",
    "route",
    "scan_interpretation",
    "validate_strength",
    "Kind",
    "KindError",
    "CompositeKindError",
    "scan_composite",
    "validate_kind",
    "EvidenceRecord",
    "applied_digests",
    "applied_stamp",
    "archived_digests",
    "defer_kind",
    "evidence_for",
    "kind_pass_complete",
    "record_evidence",
    "record_kind_pass_complete",
    "restore",
    "set_kind",
    "set_unknown_clock",
    "supersede",
    "superseded_by",
    "verify_evidence_log",
    "DistillError",
    "DistillResult",
    "distill",
    "read_distilled",
    "CutRecord",
    "DreamResult",
    "FactState",
    "archived_with_later_strong",
    "compute_fact_states",
    "compute_proposal_digest",
    "dream",
    "parse_proposal",
    "read_pinned_digests",
    "Citation",
    "PromotionError",
    "parse_citations",
    "verify_promotion",
    "MARGIN",
    "ClassifyError",
    "classify_line",
    "score_line",
    "SweepItem",
    "ensure_layout",
    "sweep_new",
    "FrontmatterError",
    "IndexError",
    "IndexResult",
    "read_index",
    "regenerate_index",
    "MANIFEST_ARTIFACT",
    "MANIFEST_PATH",
    "MANIFEST_PROTOCOL",
    "RULED_DOMAINS",
    "FreezeError",
    "FreezeResult",
    "MigrationError",
    "MigrationResult",
    "freeze_legacy",
    "is_high_stakes",
    "migrate_legacy",
    "PINNED_ARTIFACT",
    "PINNED_FILE",
    "PINNED_LOG",
    "PinEntry",
    "PinnedError",
    "is_pinned",
    "pin",
    "pinned_digests",
    "read_pin_log",
    "read_pinned",
    "regenerate_pinned",
    "unpin",
]

__version__ = "2.0.0"
