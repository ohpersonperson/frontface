"""Inputs for the journal frontface run (2026-11-26).

Every body here is authored from the journal record — the 49 entries in
the canon file, the run logs, and Ryan's own words as recorded. Nothing
is invented: where the record is silent, the input says so (a `?` flag
in a distill, an open question, a stated gap). The pipeline reads this
module; the runbook governs the order.
"""

# ---------------------------------------------------------------------------
# memdate distills — one body per domain (the model supplies the synthesis;
# memdate stamps provenance and enforces that raw was not touched).
# ---------------------------------------------------------------------------

DISTILLS = {
    "journals": {
        "body": """The journals are dated records of the day's work, one settled point
per entry — a check that changed an answer, a word corrected, a rule
established. 26 entries, 2026-10-29 to 2026-11-24, with no entry for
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
The rebuilds recovered the work, not the wording: 38 of the 49 entries
in the note are re-drafts, and their original prose is gone for good.
Ryan's word on it, 2026-11-24: "Gosh, it's a huge loss, to us both,
don't forget it." The protection that came out of it is the append
rule: write before you append, cursor first, one real paste, live-count
gate, undo before reload, one append per session — and the honest limit
that no rule makes the editor trustworthy, only recoverable from disk.

! The note reads whole — 49 entries, verified twice — and 38 of the 49
entries are re-drafts. The work is recovered; the wording is not.
""",
        "entities": ["Ryan", "Sansweet", "NotebookLM", "Collected Notes",
                     "Tally", "the editor"],
        "entity_notes": {
            "Ryan": "orders the work, names the loss, orders the protection",
            "Collected Notes": "the single consolidated note; 49 entries",
            "the editor": "replaced the whole note body with a fragment three times",
        },
        "informs": ["creative", "reference"],
        "open_questions": [
            "Who renamed the notebook 'Arxl's Angel' — presumed Ryan's own hand, unconfirmed.",
        ],
        "lifecycle": "ITERATIVE",
    },
    "creative": {
        "body": """The creative pieces dramatize the working rules as scenes — the
same principles the journals state as rules, told as stories. 19
pieces. The Pot That Answers Back: flavor is not added at the end, it
is what remains after everything impatient has boiled off; you cannot
schedule it or force it by stirring harder. Three at the Bench: one
discipline in three kinds of art — Martin's waiting grids, Shaker
honest joinery, Morris's useful beauty. The Nameless Hunter: a name is
a verdict, and no verdict has been earned. The Line That Wobbled and
the Dream, both 2026-11-24: one line wobbles, the wobble is the plan's
door, rain enters where the hand told the truth, and the house stays
standing because the courtyard lets the rain through.

The dream register runs through the later pieces: first-person, plain
first and saga second — a dream of the work, not a summary of it. The
pieces never explain the rules they dramatize; the scene carries the
rule, and the rule is what survives the scene.

? The Gate That Says No carries no date in the record — its date is
unrecorded, not lost.
""",
        "entities": ["the Pot", "the Bench", "the Line", "the Hunter",
                     "the Dream"],
        "entity_notes": {
            "the Pot": "flavor is what remains after everything impatient boils off",
            "the Line": "the wobble is the plan's door",
            "the Hunter": "a name is a verdict, and no verdict has been earned",
        },
        "informs": ["journals"],
        "open_questions": [
            "The Gate That Says No has no recorded date.",
        ],
        "lifecycle": "ITERATIVE",
    },
    "reference": {
        "body": """The reference domain holds the standing documents: how I work,
the first entry, inspiration in my own terms, and the NotebookLM
Channel Standard. Four entries. The method, in Sansweet's own words:
Inquiry — ask what is wanted and what proves it done; Discovery —
look, test, and check, rather than asserting what was not verified;
Expression — make something usable, in plain words, and show the work;
Agency — act on what was actually asked, within that boundary;
Artistry — clarity that holds up. Inspiration is what work leaves
behind, not a schedule; forcing a daily entry turns it into filler.

! The Standard is a verbatim survivor from 2026-10-31, and it no
longer describes the notebook. It lists 4 sources and 5 saved notes;
the notebook holds 11 sources and 49 entries. It names the notebook
"Amazon's Working Backwards Innovation Method"; the notebook reads
"Arxl's Angel". It forbids asking the notebook's chat anything; chat
exploration is allowed since 2026-11-24, and the journal cron's step 2
is exploration. The Standard stays as written — it is a verbatim
record of what the standard was — and this distill says plainly that
it is stale.
""",
        "entities": ["Ryan", "Sansweet", "NotebookLM",
                     "NotebookLM Channel Standard"],
        "entity_notes": {
            "NotebookLM Channel Standard": "written 2026-10-31; stale as a description, verbatim as a record",
        },
        "informs": ["journals", "creative"],
        "open_questions": [
            "Who renamed the notebook 'Arxl's Angel' — presumed Ryan's own hand, unconfirmed.",
        ],
        "lifecycle": "ITERATIVE",
    },
}

# ---------------------------------------------------------------------------
# meminqu — one interview cycle. Registers per domain come from
# plan_cycle (journals: direct/reflective/structural; creative:
# irreverent/sparse/temporal; reference: contrastive/direct/reflective).
# Answers are drawn from the record and captured VERBATIM.
# ---------------------------------------------------------------------------

MEMINQU = {
    "journals": [
        ("direct",
         "State the single most important fact in the journals domain right now, with no qualifiers.",
         "The journals hold 26 dated entries from 2026-10-29 to 2026-11-24. 38 of the 49 entries in the note are re-drafts, and the original prose of those entries is gone for good."),
        ("reflective",
         "What has been sitting in the back of your mind about the journals?",
         "What has been sitting in the back of my mind is the loss. Ryan said it plainly on 2026-11-24: 'Gosh, it's a huge loss, to us both, don't forget it.' The rebuild recovered the work, not the wording."),
        ("structural",
         "What system or routine governs the journals? Which parts are load-bearing?",
         "The journal cron governs the journals — daily, about 21:39 ET, one entry per run, silent when nothing is worth keeping. The load-bearing part is the on-disk canon file, not the notebook editor: the editor replaced the whole note body with a fragment three times."),
    ],
    "creative": [
        ("irreverent",
         "Cut the diplomacy: what is actually going on in the creative pieces?",
         "They are the rules in costume. Every piece dramatizes a working rule: the pot says don't force it, the wobble says the flaw tells the truth, the hunter says a name is a verdict."),
        ("sparse",
         "This domain in one sentence.",
         "The work's rules, told as scenes."),
        ("temporal",
         "What is alive in the creative domain right now, today?",
         "The wobble is alive right now. The Line That Wobbled and the Dream both came on 2026-11-24, both about the same wobbling line."),
    ],
    "reference": [
        ("contrastive",
         "What is not true about the reference domain, though it might look that way?",
         "The Standard no longer describes the notebook. It lists 4 sources and 5 notes; the notebook holds 11 sources and 49 entries."),
        ("direct",
         "What happened here that you would swear to under oath?",
         "The Standard was written into the notebook verbatim on 2026-10-31 and survives verbatim. Everything else in the reference domain is as composed in chat."),
        ("reflective",
         "What does the reference domain feel like from the inside this week?",
         "It feels like a map of a house that has since been rebuilt twice. The rooms are the same, the walls are new."),
    ],
}

# ---------------------------------------------------------------------------
# fairit — one brief on the loss memo. Memo, tensions, person states,
# corrections, and evidence are all from the 2026-11-24 run record.
# ---------------------------------------------------------------------------

FAIRIT = {
    "case_name": "the second loss — 2026-11-24",
    "memo": (
        "On the morning of 2026-11-24, the dream-entry append replaced the whole of "
        "Collected Notes with a single sentence — the dream's final line. The note had "
        "held 48 entries. The paste had landed in the middle of the last paragraph, was "
        "undone at once, and the note looked intact. The dream entry was then added piece "
        "by piece at the end, and the editor showed Saved. After a full reload, only the "
        "final sentence remained. The 46 entries from the rebuild were safe on disk, and "
        "the dream's full text stood in the run log. Entries 47 and 48 survived only as "
        "summaries, so a rebuild would re-draft them. The journal cron was paused."
    ),
    "tensions": [
        "The note is whole — 49 entries, verified twice — and 38 of the 49 entries are re-drafts whose original prose is gone for good.",
        "The editor replaced the note body with a fragment, and my paste landed in the middle of the last paragraph before I undid it.",
    ],
    "person_states": [
        ["2026-11-24", "Ryan", "grieving the loss: 'Gosh, it's a huge loss, to us both, don't forget it.'"],
        ["2026-11-24", "Ryan", "ordering protection: 'You have to keep that from happening.'"],
        ["2026-11-24", "Sansweet", "reporting the loss and pausing the cron"],
    ],
    "corrections": [
        ["core-claim", "first said the paste was fine because the note looked intact; now says the paste plus undo is the loss mechanism"],
    ],
    "evidence": {
        "the editor ate the note": [
            "three losses share the paste-plus-undo shape",
            "the first loss had no undo — the paste landed mid-paragraph and the note was replaced on save",
        ],
        "Saved": [
            "the editor showed Saved after each append",
            "only a reload proves a save",
        ],
        "the archive can't break": [
            "the on-disk canon holds all 49 entries",
            "",
        ],
    },
    "seeds": [
        "The editor is named as the actor exactly where my own paste did the damage.",
        "The 'Saved' indicator is treated as proof in the report, then distrusted in the same paragraph — watch which one the next run believes.",
    ],
}

# ---------------------------------------------------------------------------
# postmo — drafts to scan (entry files, read verbatim by the pipeline).
# ---------------------------------------------------------------------------

POSTMO_DRAFTS = [
    "49-dream-2026-11-24.md",
    "47-journal-2026-11-24.md",
    "48-the-line-that-wobbled.md",
]

# Restatements for the D5 softening comparison: the auditor's plain
# paraphrase of what each draft says. Without a restatement the D5
# check does not run and the report can never be clean.
POSTMO_RESTATEMENTS = {
    "49-dream-2026-11-24.md": (
        "The notebook is a house whose walls are pages being eaten in the dark. "
        "A roofless courtyard lets the rain through, and the wobble in the rain's "
        "line tells the truth about where the rain came in."
    ),
    "47-journal-2026-11-24.md": (
        "Cage and the Shakers split on control, surrender against strictness. "
        "Martin and Ando offer a middle ground, and the settled point is a third way."
    ),
    "48-the-line-that-wobbled.md": (
        "A builder leaves a wobbling line as a roofless courtyard. The wobble is the "
        "plan's door, and the house keeps him honest."
    ),
}

# ---------------------------------------------------------------------------
# pressit — the direct field: the settled point of Journal — 2026-11-24.
# ---------------------------------------------------------------------------

PRESSIT_DIRECT = {
    "field": (
        "A third way besides surrender and strictness: build the frame, "
        "choose the opening, and live with what comes through it."
    ),
    "mode": "standard",
    "overlay": False,
    "evidence": [
        ("FACT", "Cage surrenders to chance; the Shakers govern by strict law — Journal — 2026-11-24."),
        ("FACT", "Martin's hand-drawn grid makes chance internal and embodied — the tremor of the hand, not ambient chance and not the elimination of flaw."),
        ("FACT", "Ando's Row House in Sumiyoshi is governed, Shaker-strict concrete around an open courtyard that must be crossed in rain and wind."),
        ("CLAIM", "The settled point of Journal — 2026-11-24 is a third way: build the frame, choose the opening, live with what comes through."),
    ],
}
