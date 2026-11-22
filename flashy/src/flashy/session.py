"""Mission session: the objective, its milestones, and the live dashboard.

A session binds the three codeable pieces together — the state machine,
the quality gate, and checkpoints — around one locked objective. It also
carries the mission dashboard (objective / now / done / next / blockers)
and the end-of-response gate: a response ending is not a task ending.

Mission rule: a draft is not a delivery. Completion is measured by whether
the user actually received the usable thing they asked for.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field

from .checkpoints import Checkpoint, make_resume_token
from .ledger import Ledger
from .quality_gate import QualityGate
from .state_machine import (
    BLOCKED, DONE, EXECUTING, LOCKED, PLANNING, VERIFYING,
    ExecutionStateMachine, TransitionError,
)

PENDING = "pending"
ACTIVE = "active"
MILESTONE_DONE = "done"
DESCOPED = "descoped"


@dataclass
class Milestone:
    name: str
    status: str = PENDING
    # Envelope run_id proving the tool work behind this milestone
    # (step 9: flashy-as-wrapper). None until recorded.
    evidence_run_id: str | None = None

    def __post_init__(self) -> None:
        if not self.name.strip():
            raise TransitionError("Milestones need names.")
        if self.status not in (PENDING, ACTIVE, MILESTONE_DONE, DESCOPED):
            raise TransitionError(f"Bad milestone status: {self.status!r}")


def _validate_run_id(run_id: str) -> str:
    """An envelope run_id is a UUID. A typo is a refusal, not evidence."""
    try:
        uuid.UUID(str(run_id))
    except (ValueError, AttributeError, TypeError) as exc:
        raise ValueError(
            f"evidence run_id {run_id!r} is not a valid envelope run_id (UUID)"
        ) from exc
    return str(run_id)


class MissionSession:
    """One locked objective, driven through the state machine to DONE."""

    def __init__(self, objective: str, *, slug: str,
                 implicit_quality_bar: str = "",
                 scope_boundaries: str = "") -> None:
        self.machine = ExecutionStateMachine(objective)
        self.slug = slug
        self.implicit_quality_bar = implicit_quality_bar
        self.scope_boundaries = scope_boundaries
        self.milestones: list[Milestone] = []
        self.gate = QualityGate()
        self.constraints: list[str] = []
        self.pending_decisions: list[str] = []
        self.risks: list[str] = []
        # Step 9 (flashy-as-wrapper): when True, finish() refuses until
        # every non-descoped milestone carries an envelope run_id.
        # Default False — missions that never touch tool envelopes keep
        # the self-certification gate only, and existing sessions are
        # unaffected.
        self.require_evidence = False
        self._ledger = Ledger("flashy")
        self._ledger.record("session_start", {"slug": slug},
                            input_text=objective)

    # -- planning -----------------------------------------------------------

    def plan(self, milestones: list[str], *, require_evidence: bool = False) -> None:
        """Expand the objective into milestones and enter PLANNING.

        With require_evidence=True, the mission is evidence-bound:
        finish() refuses until every non-descoped milestone has an
        envelope run_id recorded (record_evidence, or
        complete_milestone(..., evidence_run_id=...)).
        """
        if self.machine.state != LOCKED:
            raise TransitionError("plan() runs once, from LOCKED.")
        self.milestones = [Milestone(name=m) for m in milestones]
        self.require_evidence = require_evidence
        if self.milestones:
            self.milestones[0].status = ACTIVE
        self.machine.transition(PLANNING)

    def start_executing(self) -> None:
        self.machine.transition(EXECUTING)

    # -- execution ----------------------------------------------------------

    @property
    def current_milestone(self) -> Milestone | None:
        for m in self.milestones:
            if m.status == ACTIVE:
                return m
        return None

    def complete_milestone(self, name: str, *,
                           evidence_run_id: str | None = None) -> None:
        """Mark a milestone done and advance to the next pending one.

        evidence_run_id, when given, is recorded in the same call: the
        envelope run_id of the tool run that did this milestone's work.
        """
        target = next((m for m in self.milestones if m.name == name), None)
        if target is None:
            raise TransitionError(f"Unknown milestone: {name!r}")
        if evidence_run_id is not None:
            target.evidence_run_id = _validate_run_id(evidence_run_id)
        target.status = MILESTONE_DONE
        nxt = next((m for m in self.milestones if m.status == PENDING), None)
        if nxt is not None:
            nxt.status = ACTIVE
        self._ledger.record(
            "milestone",
            {"slug": self.slug,
             "completed": len(self.completed()),
             "remaining": len(self.remaining())},
            input_text=name,
        )

    def descope(self, name: str) -> None:
        """Explicit user descope only — milestones never silently shrink."""
        target = next((m for m in self.milestones if m.name == name), None)
        if target is None:
            raise TransitionError(f"Unknown milestone: {name!r}")
        target.status = DESCOPED
        nxt = next((m for m in self.milestones if m.status == PENDING), None)
        if nxt is not None and self.current_milestone is None:
            nxt.status = ACTIVE
        self._ledger.record(
            "descope",
            {"slug": self.slug,
             "completed": len(self.completed()),
             "remaining": len(self.remaining())},
            input_text=name,
        )

    # -- envelope evidence (step 9: flashy-as-wrapper) ---------------------

    def record_evidence(self, name: str, run_id: str) -> None:
        """Attach an envelope run_id to a milestone as its evidence.

        The run_id is the run_id of the tool chain that did the
        milestone's work (e.g. a chain.py run). It must parse as a UUID
        — envelope run_ids are UUIDs, and a typo is a refusal, not
        evidence. Recording evidence does not mark the milestone done.
        """
        target = next((m for m in self.milestones if m.name == name), None)
        if target is None:
            raise TransitionError(f"Unknown milestone: {name!r}")
        target.evidence_run_id = _validate_run_id(run_id)
        self._ledger.record(
            "evidence",
            {"slug": self.slug, "milestone": name, "run_id": run_id},
            input_text=name,
        )

    def missing_evidence(self) -> list[str]:
        """Names of non-descoped milestones with no envelope run_id."""
        return [
            m.name for m in self.milestones
            if m.status != DESCOPED and not m.evidence_run_id
        ]

    def evidence_report(self) -> str:
        """One line per milestone: its envelope run_id, or that it has none."""
        lines = []
        for m in self.milestones:
            if m.evidence_run_id:
                lines.append(f"{m.name}: envelope run_id {m.evidence_run_id}")
            else:
                lines.append(f"{m.name}: (no envelope run_id)")
        return "\n".join(lines)

    def remaining(self) -> list[str]:
        return [m.name for m in self.milestones
                if m.status in (PENDING, ACTIVE)]

    def completed(self) -> list[str]:
        return [m.name for m in self.milestones if m.status == MILESTONE_DONE]

    # -- dashboard ----------------------------------------------------------

    def dashboard(self) -> str:
        """The compact mission dashboard, refreshed after every milestone."""
        current = self.current_milestone
        lines = [
            f"OBJECTIVE  -> {self.machine.objective}",
            f"NOW        -> {current.name if current else '(none — all milestones resolved)'}",
            f"DONE       -> {', '.join(self.completed()) or '(none yet)'}",
            f"NEXT       -> {self.next_action()}",
            f"BLOCKERS   -> {', '.join(self.pending_decisions) or 'none'}",
        ]
        return "\n".join(lines)

    def next_action(self) -> str:
        current = self.current_milestone
        if current:
            return f"Continue: {current.name}"
        if self.remaining():
            return f"Continue: {self.remaining()[0]}"
        return "Verify against the Quality Gate"

    # -- end-of-response gate -----------------------------------------------

    def end_of_response_gate(self) -> str:
        """A response ending is not a task ending. Returns the verdict:

        - "verify" — no milestones remain; run the Quality Gate.
        - "continue" — useful progress can still be made; keep executing.
        - "checkpoint" — genuinely blocked; emit a checkpoint.
        """
        if self.machine.state == BLOCKED:
            return "checkpoint"
        if not self.remaining():
            return "verify"
        return "continue"

    def checkpoint(self, milestone_index: int) -> Checkpoint:
        """Emit an honest checkpoint for a genuine limit. Never a soft stop."""
        return Checkpoint(
            objective=self.machine.objective,
            done=self.completed(),
            current=self.current_milestone.name if self.current_milestone else "",
            remaining=self.remaining(),
            next_action=self.next_action(),
            resume_token=make_resume_token(self.slug, milestone_index),
            blockers=list(self.pending_decisions),
        )

    # -- verification -------------------------------------------------------

    def begin_verification(self) -> None:
        self.machine.transition(VERIFYING)

    def finish(self) -> None:
        """VERIFYING -> DONE. Raises unless every Quality Gate box is checked.

        On an evidence-bound mission (plan(require_evidence=True)),
        raises first unless every non-descoped milestone carries an
        envelope run_id, naming each milestone that is missing one.
        The Quality Gate itself is untouched: it stays a
        self-certification checklist (it holds no evidence by design),
        and this evidence check runs before it.
        """
        if self.require_evidence:
            missing = self.missing_evidence()
            if missing:
                raise TransitionError(
                    "cannot finish: milestone(s) missing envelope evidence: "
                    + ", ".join(
                        f"{name!r} (no envelope run_id)" for name in missing
                    )
                )
        self.machine.transition(DONE, quality_gate=self.gate)
