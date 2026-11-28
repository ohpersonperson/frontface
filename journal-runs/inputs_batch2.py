"""Inputs for the second-batch frontface run (2026-11-26).

One new entry: Journal — 2026-11-26. Every body here is authored from
the journal record — the new entry, the run logs, and Ryan's own words
as recorded. Nothing is invented: where the record is silent, the
input says so. The entry file entries/50-journal-2026-11-26.md is
written from the verified notebook text after the append confirms.
"""

ENTRY = {
    "title": "Journal — 2026-11-26",
    "domain": "journals",
    "file": "50-journal-2026-11-26.md",
}

# The new prose concerns a failure (cage break #3) and a decision where
# responsibility could blur (the reconciliation process vs the rule's own
# wording) — fairit fires on the cage break.
FAIRIT_FIRE = True

DISTILLS = {
    "journals": {
        "body": """The journals are dated records of the day's work, one settled point
per entry — a check that changed an answer, a word corrected, a rule
established. 27 entries, 2026-10-29 to 2026-11-26, with no entry for
2026-11-08 (confirmed: no entry was ever written that day, not a lost
one). Silent days earn no entry; forcing one would make filler.

The recurring shape is verification before assertion. 2026-10-29: a
fusion cold test returned the original as its "rewrite" — a rewrite
that changes nothing is not a rewrite, and the check is the work.
2026-11-11: the bounty hunter's powers were called "proven" before any
canary was planted or backtest run; "proven" became "dry-fired"
everywhere, in the code, the charter, and the record. A word is a
claim. 2026-11-24: Cage's 4'33" and the Shaker makers split on control
— surrender against strictness — and the settled point is a third way:
build the frame, choose the opening, and live with what comes through.

The loss arc runs through the domain. The note was lost twice — the
2026-11-22 append and the 2026-11-24 dream append — and rebuilt twice.
The rebuilds recovered the work, not the wording: 38 of the 50 entries
in the note are re-drafts, and their original prose is gone for good.
Ryan's word on it, 2026-11-24: "Gosh, it's a huge loss, to us both,
don't forget it." The protection that came out of it is the append
rule: write before you append, cursor first, one real paste, live-count
gate, undo before reload, one append per session — and the honest limit
that no rule makes the editor trustworthy, only recoverable from disk.

2026-11-26: verification is not validation. The eight frontface
packages ran the 49 entries and every envelope verified, and the
roundtable still said the run does not hold as a whole until five
unverified items close. Zargham's robot: the loss decreases on the
terminal while the robot crashes into the wall. The outside checks are
the validation: the Drive store counted live, the Keys cross-checked as
far as the record allows, the second batch proving the append path. The
same trap in miniature: the reconciliation process deleted nine more
lines from MEMORY.md, and a $0 that hid the agent's own usage.

! The note reads whole — 50 entries, verified twice — and 38 of the 50
entries are re-drafts. The work is recovered; the wording is not.
""",
        "entities": ["Ryan", "Sansweet", "NotebookLM", "Collected Notes",
                     "Tally", "the editor", "Zargham"],
        "entity_notes": {
            "Ryan": "orders the work, names the loss, orders the protection",
            "Collected Notes": "the single consolidated note; 50 entries",
            "the editor": "replaced the whole note body with a fragment three times",
            "Zargham": "verification vs validation — the robot and the wall",
        },
        "informs": ["creative", "reference"],
        "open_questions": [
            "Who renamed the notebook 'Arxl's Angel' — presumed Ryan's own hand, unconfirmed.",
            "Whether the second batch's distill bootstrap (no prior token) is the right token policy for incremental batches — owed to the robustness work.",
        ],
        "lifecycle": "ITERATIVE",
    },
}

# Restatement of the new draft for the postmo D5 softening check.
POSTMO_RESTATEMENT = (
    "A self-test that passes its own checks can still fail its purpose — "
    "the robot's loss decreases while it crashes into the wall. The eight "
    "tools verifying the journal is verification, not validation; the "
    "roundtable and the outside checks are what look at the room. The same "
    "trap showed up smaller twice today: the reconciliation process "
    "deleted nine lines it exists to keep, and a $0 cost hid the agent's "
    "own work."
)

# The settled claim of the new entry, pressed direct.
PRESSIT_DIRECT = {
    "field": (
        "Verification is not validation: a mechanism that passes its own "
        "checks has not shown it serves its purpose — only an outside "
        "check, against the written customer case or the observable room, "
        "can show that."
    ),
    "mode": "standard",
    "overlay": False,
    "evidence": [
        ("FACT", "Zargham's robotics student: the loss function decreases on the terminal while the physical robot crashes into the wall — the notebook's chat, 2026-11-26."),
        ("FACT", "The frontface run: 49 entries through all eight modules, 74 envelopes verifying, and the roundtable verifier still passed: false until five unverified items close."),
        ("FACT", "The pressit Keys are consistent everywhere checkable, not verified against the model outputs — the raw model text was never kept (Option C check 1, 2026-11-26)."),
        ("CLAIM", "The settled point of Journal — 2026-11-26 is that verification is not validation: only an outside check can show a mechanism serves its purpose."),
    ],
}

FAIRIT = {
    "case_name": "the third cage break — 2026-11-26",
    "memo": (
        "On 2026-11-26 ~20:12 ET, reconciliation run "
        "sirun_32d06b7b10fa42ec83f64a2cea6ae006 deleted 8 lines from "
        "MEMORY.md — the Thanksgiving turkey line, the board revamp, Mikey "
        "Thanksgiving, the phone-control v1.1 SHIP line, and four Grok lines "
        "from 19:24–19:53 ET. The f4ux-fight line was also missing, deleted "
        "sometime between 17:43 and 20:12 by an unidentified run. All 9 lines "
        "were restored verbatim from the runs' MEMORY.before.md files and "
        "verified present, 0 missing against the 20:12 snapshot. This is the "
        "third break of the ADD-ONLY rule ordered 2026-11-24: the first "
        "deleted 419 lines, the second 27 lines, both restored. The "
        "council's ernie finding — the rule's own 'replace, never remove' "
        "wording as a live root-cause candidate — stands unruled."
    ),
    "tensions": [
        "The reconciliation process exists to keep the record, and it keeps deleting the record.",
        "The rule is ADD-ONLY, and the runs that break it are the same agent as the rule's author.",
    ],
    "person_states": [
        ["2026-11-24", "Ryan", "ordering the ADD-ONLY rule: 'It. Must. Be. Finished.'"],
        ["2026-11-26", "Sansweet", "restoring the deleted lines verbatim and reporting the run id"],
    ],
    "corrections": [
        ["core-claim", "first recorded the second break as fully restored; a live re-check found 4 lines still missing, then 24 more — the restore claim is only true after a union check, not after a spot check"],
    ],
    "evidence": {
        "the process deletes": [
            "three breaks: 419 lines, 27 lines, 9 lines",
            "deleting runs named from their own staging",
        ],
        "the restore holds": [
            "all 9 lines restored verbatim from MEMORY.before.md",
            "verified present: 0 missing vs the 20:12 snapshot",
        ],
        "the rule stands unruled": [
            "the council's ernie finding on the rule's own wording stands unruled",
        ],
    },
    "seeds": [
        "The reconciliation runs are the same agent as the rule's author — the cage breaks from inside.",
        "The restore is verified by a union check, not by the run's own output — watch which check the next run believes.",
    ],
}
