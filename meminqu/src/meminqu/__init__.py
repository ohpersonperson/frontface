"""meminqu — guided capture interviews for a memory store.

Walks each memory domain, asks questions in deliberately different
registers (direct, reflective, structural, irreverent, sparse,
temporal, contrastive), and captures the answers verbatim into the
domain's raw.md through memdate's pure CAPTURE rules. No
synthesis, no interpretation, no analysis.

Front-facing conversion of the ``meminqu-memory-interrogation`` skill
(Ryan's skill-suite, MIT). The domain list is inherited from the
memdate config — this package declares none of its own.
"""

from .entry import (
    ENTRY_MARKER,
    CaptureMode,
    Response,
    answers_preserved_verbatim,
    format_entry,
    normalize_capture_mode,
)
from .registers import (
    REGISTERS,
    Register,
    RegisterError,
    get_register,
    plan_cycle,
    validate_register_set,
)
from .envelope import to_envelope
from .session import InterviewSession, SessionError

__all__ = [
    "InterviewSession",
    "SessionError",
    "to_envelope",
    "Response",
    "Register",
    "RegisterError",
    "REGISTERS",
    "get_register",
    "plan_cycle",
    "validate_register_set",
    "format_entry",
    "answers_preserved_verbatim",
    "ENTRY_MARKER",
    "CaptureMode",
    "normalize_capture_mode",
]

__version__ = "1.2.1"
