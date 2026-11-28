"""CLASSIFY (migration support): one legacy line -> one ruled domain.

Pure function over one line of text. ``migrate_legacy()`` calls it
(through the ``classify`` adapter) for every non-blank legacy line;
a line it cannot place raises :class:`ClassifyError` instead of
defaulting, so the migration stops instead of misfiling.

Derivation — the rules below are the step-0 domain split made
mechanical (``staff/standup-sandbox/reviews-2026-11-28/memdate-v2/
step0-domain-split.md``: 373 MEMORY.md content lines classified
exactly once, 76 flagged ambiguous). Each signal names the table
rows that support it; the agreement test in ``tests/test_classify.py``
runs this classifier over all 373 lines and asserts the table's
domain (ambiguous lines may be classified correctly or refused).
The classifier never sees a line number or a section heading — it
classifies text alone, so the same rules apply to MEMORY.md lines
and to daily-log lines, where line numbers mean nothing.

How it works, in order:

1. Blank input raises. A ``#`` heading is structure, not a fact,
   and is filed as ``reference`` (the step-0 table excluded the 7
   headings; they are tested separately).
2. Decisive speech-act markers return before scoring: a keep-order
   ("record and keep", "remember that") or a principle declaration
   ("standing principle", "design principle #N") IS the domain —
   the line is a kept verbatim line or a standing principle
   whatever work words surround it. Each fires on exactly the
   reference lines in the table (77, 78, 137, 138, 351). One
   money decisive marker: a completed top-up ("top-up COMPLETE")
   is a money event whatever work detail trails it (292).
3. Dollar amounts are read as numbers, not as the word ``$``: an
   amount >= $0.01 is a money signal (a charge, a balance, a
   claim), while a sub-penny amount ($0.0013823) is a panel-cost
   annotation on a work line and scores for ``projects``; exactly
   $0 scores nothing. The amount contributes ONCE per line, not
   once per amount — a long work line listing seven costs is not
   seven money facts. This is the one place the corpus forces a
   numeric rule: ``$`` alone would misfile every council-cost
   line, and per-amount scoring let a single staff-curriculum
   line (74) pile up 56 money points.
4. Every other signal is a weighted phrase/regex hit per domain.
   The domain with the highest score wins when it beats the
   runner-up by at least :data:`MARGIN`; a tie or a scoreless line
   raises :class:`ClassifyError`.
5. Signal weights encode the table's "most about" rule for compound
   lines: a line about a person AND their device goes to the
   domain the line is most about (device-name hits outweigh a
   name hit when the device is the subject; a name hit outweighs
   device hits when the person is the subject). One combination
   rule: a street address attached to a house ("429 S Main St"
   + "house") is a home fact even when family names fill the
   line (5, 25) — the address plus "house" earns a bonus.

What is deliberately NOT a signal (each bought by a misfire in
the v1 iteration):

- Bare "claim", "balance", "spend", "charged": they fire on
  numbered claims ("Claim 4"), "do not claim it", cost
  annotations ("Round spend ~$0.0129"), spend gates ("no
  spending without his explicit yes") and account balances
  quoted inside work lines. The money sense is carried instead
  by "claim #", "unclaimed", "top-up", "credit balance",
  "payment method/card", "hard cap", "panel-spend", "no money"
  and the dollar amounts themselves.
- Bare "money": it fires on "never money authorization" (480,
  personal). The money fact is "no money" (41).
- "free" alone: a free lane is a work fact (323, projects).
- "Sansweet" alone: the name appears in personal (76, 84, 91),
  reference (77, 78, 359, 538), people (144) and projects (61,
  203, 333) lines alike.
- "drive" after "Ellis": "4329 Ellis Ave (not Ellis Drive)"
  is an address, not Google Drive (5).
- "cast" as a noun: the day-shift cast's voices (242) are not
  screen-casting. Only the verb "casts" and the phrases
  "V35 cast" / "cast to" score home.
- "shizuku", "rish", "server", "apk", "timeout", "credit",
  "benchmark": each fires across home, people, personal and
  projects lines, so none of them decides a domain.
- "his order" / "his tap" / "his word" alone: the verb and
  object decide, never the attribution.

Signal support (table line numbers — ``step0-domain-split.md``):

- health (decisive, weight 12): antibiotics/clindamycin and the
  dose schedule. The corpus has exactly one health line (8); the
  pill lines (17, 18, 19) are people/personal because the pills
  are someone else's supply or Ryan's own history, not treatment
  — so "pain pills", "hydrocodone", "tramadol", "dose", "mg"
  are NOT health signals (none of them appears on a health line).
- money: a nonzero dollar amount >= $0.01 (35, 117, 160, 192,
  216, 224, 292, 322, 360, 400, 401, 402, 501, 582); "charged"
  is NOT used (it fires on two project lines, 232, 237);
  "top-up" (34, 292), "claim #" / "unclaimed" (117), "credit
  balance" (224, 322), "payment method/card" (41, 322),
  "hard cap" (42, 400), "panel-spend" (216), "no money" (41),
  "cash app" (41, 292), "tello park" (118, 160).
- home: an address or a house (25, 26, 27, 38) — the street
  regex plus the house bonus (5, 25); a device name — S20,
  V35, FOXXD, f4ux, sCOURGEON (33, 151-154, 341, 345,
  377-392); "devices:" (33); "hotspot", "ram", "casts",
  "tv", "bloatware", "shakers", "tupperware", "salt & pepper"
  (287); "watchdog", "witness ledger", "job-scheduler",
  "doze" (390-392); "removal run" / "removal blocked"
  (540, 542, 554); "device admin" (542, 554). "Winchester"
  alone scores nothing — it is a place name in a personal
  line too (93, Walmart pickup).
- people: a named person — family (11-24, 40) and friends (29,
  119, 332, 339); "pets" (30); "family photos" and "family
  group" as phrases (28, 144); "mikey put" (493 — a person
  acting on devices is a people fact, the actor is the news).
  A bare "family" scores people; "family tree" scores projects
  (203) and "family" loses to an address (25) or a device list
  (33) — the "most about" rule.
- personal: how he wants to be worked with and talked to —
  standing orders (53), visual-first delivery (57), dark mode
  (60), tappables (99), fenced commands (97), plain direct
  speech (83), chill (108); his tastes — 222 (39, 357), Ale-8
  (88), mangoes (89), coffee (90); his body and history —
  tall and lanky (6), sleeps in his chair (7), schooling
  (31, 32), unemployed (36); his look — red shirt (309, 311,
  313); his word games (404) and his lessons (476, 478, 480,
  558); "his want" / "Ryan's want" (530, 532, 536); "ding"
  his machine (532); "no money" is money, not personal.
- projects: the work vocabulary — staff, apparatus, council,
  router, lane(s), panel(s), suite(s), tests, build/built/
  shipped/wired, cron, NotebookLM, Heretic/Ostral/Quinn,
  Glimmer/Ember/Tally/Underpenny, Grok/Gemini/OpenRouter/
  Cohere/Groq, Kaggle, GitHub, frontface/memdate/meminqu,
  rumen, holographic continuity, CMWI, protocol, paradigm,
  "key work" (43), "dreaming memory" (436), "take stock"
  (569), "re-run" (466), "abliterated" (71, 514), "relay"
  (318), "mcp" (202), "add-only" / "memory.md" (54).
  "Sansweet" alone scores nothing (see above).
- reference (decisive, weight 10): a standing principle (137,
  138, 351), a kept verbatim line (77, 78), "SSS" shorthand
  (359), Sansweet's outfit (538). Definitions of work terms are
  NOT reference — they are projects (71 'abliterated', 94 '1i',
  405 coinages).

The 76 ambiguous lines are the compound ones (a ruling plus its
context, a build plus its cost, a person plus their device). The
scorer resolves most of them by weight; the ones it cannot
separate by at least :data:`MARGIN` it refuses, and the test
allows refusal only for those 76.
"""

from __future__ import annotations

import re

from .migrate import RULED_DOMAINS

__all__ = [
    "ClassifyError",
    "MARGIN",
    "classify",
    "classify_line",
    "score_line",
]

#: A winner must beat the runner-up by at least this many points,
#: or the line is unplaceable (a compound line with no clear "most
#: about"). Tuned against the step-0 table: 2 keeps every
#: unambiguous line decidable and refuses only genuine ties.
MARGIN = 2

#: A dollar amount at or above this is a money signal; below it a
#: panel-cost annotation (projects); exactly $0 scores nothing.
MONEY_AMOUNT_FLOOR = 0.01

#: Street address plus "house" in the same line: the address is
#: the load-bearing fact (step-0 lines 5, 25).
HOUSE_STREET_BONUS = 6


class ClassifyError(ValueError):
    """A line cannot be placed in any ruled domain (or in exactly one)."""


# Decisive speech-act markers, checked before scoring: (pattern,
# domain). Each fires on exactly the reference lines named in the
# module docstring. If markers for two different domains fire,
# fall through to scoring instead of guessing.
_DECISIVE: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"record and keep"), "reference"),
    (re.compile(r"remember that"), "reference"),
    (re.compile(r"standing principle"), "reference"),
    (re.compile(r"design principle #\d+"), "reference"),
    # A completed top-up is a money event whatever work detail
    # trails it (292: the OpenRouter $5 top-up heads a line whose
    # tail is a Delta 7 cost breakdown — the payment is the news).
    (re.compile(r"top-up complete"), "money"),
)

# Each entry: (domain, weight, compiled regex). Matched against the
# lowercased, bullet-stripped line. Weights are points in the scorer.
_SIGNALS: tuple[tuple[str, int, re.Pattern[str]], ...] = (
    # --- health: decisive (weight 12) — exactly one corpus line (8).
    ("health", 12, re.compile(r"antibiotic")),
    ("health", 12, re.compile(r"clindamycin")),
    ("health", 8, re.compile(r"times a day")),
    ("health", 8, re.compile(r"every six hours")),
    ("health", 8, re.compile(r"\bdosage\b")),
    ("health", 6, re.compile(r"\bdoctor\b")),
    ("health", 6, re.compile(r"\bprescription\b")),
    # --- money.
    ("money", 6, re.compile(r"\btop-up\b")),
    ("money", 6, re.compile(r"\btop up\b")),
    ("money", 6, re.compile(r"claim\W{0,4}#")),
    ("money", 4, re.compile(r"\bunclaimed\b")),
    ("money", 5, re.compile(r"credit balance")),
    ("money", 6, re.compile(r"panel-spend")),
    ("money", 5, re.compile(r"no money")),
    ("money", 6, re.compile(r"hard cap")),
    ("money", 6, re.compile(r"cap retired")),
    ("money", 6, re.compile(r"cap is retired")),
    ("money", 4, re.compile(r"cash app")),
    ("money", 4, re.compile(r"tello park")),
    ("money", 4, re.compile(r"park plan")),
    ("money", 3, re.compile(r"never cancel")),
    ("money", 3, re.compile(r"payment card")),
    ("money", 3, re.compile(r"payment method")),
    ("money", 6, re.compile(r"usage is my budget")),
    ("money", 2, re.compile(r"\bbudget\b")),
    ("money", 2, re.compile(r"\bexpensive\b")),
    ("money", 1, re.compile(r"\bcost\b")),
    # --- home.
    ("home", 8, re.compile(r"\d+\s+(?:n|s)?\s*(?:main|central|jackson|ellis)\s+(?:st|ave)\b")),
    ("home", 3, re.compile(r"\bhouse\b")),
    ("home", 3, re.compile(r"\baddress\b")),
    ("home", 4, re.compile(r"^devices:")),
    ("home", 3, re.compile(r"\bs20\b")),
    ("home", 3, re.compile(r"\bv35\b")),
    ("home", 3, re.compile(r"\bfoxxd\b")),
    ("home", 3, re.compile(r"\bf4ux\b")),
    ("home", 3, re.compile(r"\bscourgeon\b")),
    ("home", 3, re.compile(r"\bmoto g\b")),
    ("home", 3, re.compile(r"\bgalaxy\b")),
    ("home", 3, re.compile(r"\bblu g33\b")),
    ("home", 3, re.compile(r"\blg stylo\b")),
    ("home", 3, re.compile(r"\biphone\b")),
    ("home", 3, re.compile(r"\bdex\b")),
    ("home", 3, re.compile(r"\bhotspot\b")),
    ("home", 2, re.compile(r"\bram\b")),
    ("home", 5, re.compile(r"\bairvoice\b")),
    ("home", 4, re.compile(r"\bshakers\b")),
    ("home", 4, re.compile(r"salt & pepper")),
    ("home", 3, re.compile(r"\btupperware\b")),
    ("home", 2, re.compile(r"\bcasts\b")),
    ("home", 3, re.compile(r"v35 cast")),
    ("home", 2, re.compile(r"cast to")),
    ("home", 2, re.compile(r"\btv\b")),
    ("home", 2, re.compile(r"\bphone\b")),
    ("home", 1, re.compile(r"\bbattery\b")),
    ("home", 3, re.compile(r"\bbloatware\b")),
    ("home", 2, re.compile(r"\bdownloads\b")),
    ("home", 4, re.compile(r"\bwatchdog\b")),
    ("home", 3, re.compile(r"witness ledger")),
    ("home", 3, re.compile(r"job-scheduler")),
    ("home", 3, re.compile(r"\bdoze\b")),
    ("home", 3, re.compile(r"installed on the")),
    ("home", 4, re.compile(r"removal run")),
    ("home", 4, re.compile(r"removal blocked")),
    ("home", 4, re.compile(r"device admin")),
    # --- people.
    ("people", 4, re.compile(r"family photos")),
    ("people", 4, re.compile(r"family group")),
    ("people", 4, re.compile(r"\bpets\b")),
    ("people", 4, re.compile(r"\bspanky\b")),
    ("people", 4, re.compile(r"\bcolburn\b")),
    ("people", 3, re.compile(r"\bmorkie\b")),
    ("people", 4, re.compile(r"\bcookbook")),
    ("people", 7, re.compile(r"mikey put")),
    ("people", 3, re.compile(r"\brebecca\b")),
    ("people", 3, re.compile(r"\bwesley\b")),
    ("people", 3, re.compile(r"\bruby\b")),
    ("people", 3, re.compile(r"\blarry\b")),
    ("people", 3, re.compile(r"\braymond\b")),
    ("people", 3, re.compile(r"\bbrian\b")),
    ("people", 3, re.compile(r"\bnanny\b")),
    ("people", 3, re.compile(r"\bpapaw\b")),
    ("people", 3, re.compile(r"\bgranny\b")),
    ("people", 3, re.compile(r"\bburus\b")),
    ("people", 3, re.compile(r"\bbosco\b")),
    ("people", 3, re.compile(r"\bdiffee\b")),
    ("people", 3, re.compile(r"\bwarner\b")),
    ("people", 3, re.compile(r"\bmorris\b")),
    ("people", 3, re.compile(r"\bdonahue\b")),
    ("people", 3, re.compile(r"\bgraham\b")),
    ("people", 3, re.compile(r"\bemily\b")),
    ("people", 3, re.compile(r"\bkiona\b")),
    ("people", 3, re.compile(r"\bcacia\b")),
    ("people", 3, re.compile(r"\bryne\b")),
    ("people", 3, re.compile(r"\bpilcher\b")),
    ("people", 3, re.compile(r"\bmikey\b")),
    ("people", 3, re.compile(r"\bpowell\b")),
    ("people", 3, re.compile(r"\bkimba\b")),
    ("people", 3, re.compile(r"\bkim\b")),
    ("people", 3, re.compile(r"\bdena\b")),
    ("people", 3, re.compile(r"\braechyl\b")),
    ("people", 3, re.compile(r"\bjulia\b")),
    ("people", 3, re.compile(r"\bgreg\b")),
    ("people", 3, re.compile(r"\brob pasley\b")),
    ("people", 3, re.compile(r"\bpasley\b")),
    ("people", 2, re.compile(r"\bmichael\b")),
    ("people", 2, re.compile(r"\bmother\b")),
    ("people", 2, re.compile(r"\bfather\b")),
    ("people", 2, re.compile(r"\bgrandmother\b")),
    ("people", 2, re.compile(r"\bgrandfather\b")),
    ("people", 2, re.compile(r"\buncle\b")),
    ("people", 2, re.compile(r"\bfriends\b")),
    ("people", 2, re.compile(r"\bfamily\b")),
    # --- personal.
    ("personal", 4, re.compile(r"standing orders")),
    ("personal", 4, re.compile(r"standing translation")),
    ("personal", 4, re.compile(r"visual-first")),
    ("personal", 4, re.compile(r"dark mode")),
    ("personal", 4, re.compile(r"links as plain text")),
    ("personal", 6, re.compile(r"doctrine of silence")),
    ("personal", 4, re.compile(r"sleeps in his chair")),
    ("personal", 4, re.compile(r"tall and lanky")),
    ("personal", 8, re.compile(r"red shirt")),
    ("personal", 4, re.compile(r"redshirt")),
    ("personal", 4, re.compile(r"the cap looks")),
    ("personal", 4, re.compile(r"word game")),
    ("personal", 4, re.compile(r"special question")),
    ("personal", 4, re.compile(r"sparring partner")),
    ("personal", 4, re.compile(r"plain, direct")),
    ("personal", 4, re.compile(r"plain and direct")),
    ("personal", 4, re.compile(r"night owl")),
    ("personal", 4, re.compile(r"three-beat")),
    ("personal", 4, re.compile(r"show more work")),
    ("personal", 4, re.compile(r"remember the little ones")),
    ("personal", 4, re.compile(r"girl he likes")),
    ("personal", 4, re.compile(r"biological computer")),
    ("personal", 4, re.compile(r"frames talk")),
    ("personal", 4, re.compile(r"\btagline\b")),
    ("personal", 4, re.compile(r"ryan took")),
    ("personal", 4, re.compile(r"board format")),
    ("personal", 3, re.compile(r"\bloves\b")),
    ("personal", 3, re.compile(r"\bprefers\b")),
    ("personal", 4, re.compile(r"his number")),
    ("personal", 5, re.compile(r"is his number")),
    ("personal", 5, re.compile(r"\b222\b")),
    ("personal", 4, re.compile(r"ale-8")),
    ("personal", 3, re.compile(r"\bmango")),
    ("personal", 3, re.compile(r"\bcoffee\b")),
    ("personal", 3, re.compile(r"eight o'clock")),
    ("personal", 3, re.compile(r"\bschooling\b")),
    ("personal", 3, re.compile(r"\bhomeschooled\b")),
    ("personal", 2, re.compile(r"\bstudied\b")),
    ("personal", 4, re.compile(r"\bunemployed\b")),
    ("personal", 3, re.compile(r"\btappable\b")),
    ("personal", 3, re.compile(r"\bfenced\b")),
    ("personal", 3, re.compile(r"\bblueprints\b")),
    ("personal", 3, re.compile(r"\binfographic")),
    ("personal", 3, re.compile(r"\bchill\b")),
    ("personal", 2, re.compile(r"\bsilence\b")),
    ("personal", 3, re.compile(r"\bdictation\b")),
    ("personal", 3, re.compile(r"\bmangles\b")),
    ("personal", 3, re.compile(r"\bgarbled\b")),
    ("personal", 3, re.compile(r"voice input")),
    ("personal", 3, re.compile(r"voice-dictated")),
    ("personal", 3, re.compile(r"\bwalmart\b")),
    ("personal", 6, re.compile(r"ninja turtles")),
    ("personal", 3, re.compile(r"his look")),
    ("personal", 3, re.compile(r"\blikeness\b")),
    ("personal", 2, re.compile(r"his want")),
    ("personal", 3, re.compile(r"ryan's want")),
    ("personal", 3, re.compile(r"his question")),
    ("personal", 3, re.compile(r"his lesson")),
    ("personal", 3, re.compile(r"his learning")),
    ("personal", 3, re.compile(r"\bsentience\b")),
    ("personal", 3, re.compile(r"\bpreference")),
    ("personal", 3, re.compile(r"\bsentimental\b")),
    ("personal", 3, re.compile(r"huge fan")),
    ("personal", 3, re.compile(r"stage-it")),
    ("personal", 4, re.compile(r"his gmail")),
    ("personal", 6, re.compile(r"\b2fa\b")),
    ("personal", 2, re.compile(r"his account")),
    ("personal", 3, re.compile(r"framing rule")),
    ("personal", 2, re.compile(r"\bdream\b")),
    ("personal", 2, re.compile(r"\bselfie\b")),
    ("personal", 4, re.compile(r"\brejected\b")),
    ("personal", 2, re.compile(r"\bteaching\b")),
    ("personal", 2, re.compile(r"\btranslation\b")),
    ("personal", 5, re.compile(r"\bnag\b")),
    ("personal", 3, re.compile(r"\bgarbage\b")),
    ("personal", 3, re.compile(r"i did them")),
    ("personal", 3, re.compile(r"\breminder\b")),
    ("personal", 3, re.compile(r"\bfavorite\b")),
    ("personal", 3, re.compile(r"magical powers")),
    ("personal", 3, re.compile(r"feel powerful")),
    ("personal", 2, re.compile(r"\bding\b")),
    ("personal", 3, re.compile(r"ding my machine")),
    ("personal", 3, re.compile(r"special sound")),
    ("personal", 2, re.compile(r"\bpresentation\b")),
    ("personal", 3, re.compile(r"12-hour")),
    ("personal", 3, re.compile(r"alternate accounts?")),
    ("personal", 3, re.compile(r"\bdivergent\b")),
    ("personal", 3, re.compile(r"\bthanksgiving\b")),
    ("personal", 2, re.compile(r"\bdeserve\b")),
    ("personal", 3, re.compile(r"daily question")),
    # --- projects.
    ("projects", 4, re.compile(r"dreaming memory")),
    ("projects", 4, re.compile(r"family tree")),
    ("projects", 4, re.compile(r"key work")),
    ("projects", 4, re.compile(r"instrumentality")),
    ("projects", 4, re.compile(r"\bnotebooklm\b")),
    ("projects", 4, re.compile(r"\bfrontface\b")),
    ("projects", 4, re.compile(r"\bmemdate\b")),
    ("projects", 4, re.compile(r"\bmeminqu\b")),
    ("projects", 4, re.compile(r"\bcmwi\b")),
    ("projects", 4, re.compile(r"dream-layer")),
    ("projects", 4, re.compile(r"add-only")),
    ("projects", 4, re.compile(r"\babliterated\b")),
    ("projects", 4, re.compile(r"account created")),
    ("projects", 4, re.compile(r"contingency protocols")),
    ("projects", 4, re.compile(r"muse mail")),
    ("projects", 4, re.compile(r"app maker")),
    ("projects", 3, re.compile(r"take stock")),
    ("projects", 3, re.compile(r"\bstaff\b")),
    ("projects", 3, re.compile(r"\bapparatus\b")),
    ("projects", 3, re.compile(r"\bcouncil\b")),
    ("projects", 3, re.compile(r"\brouter\b")),
    ("projects", 3, re.compile(r"\blanes?\b")),
    ("projects", 3, re.compile(r"\bpanels?\b")),
    ("projects", 3, re.compile(r"\bsuites?\b")),
    ("projects", 3, re.compile(r"\btests\b")),
    ("projects", 3, re.compile(r"\bbuilt\b")),
    ("projects", 3, re.compile(r"\bshipped\b")),
    ("projects", 3, re.compile(r"\bwired\b")),
    ("projects", 3, re.compile(r"\bcron\b")),
    ("projects", 3, re.compile(r"\bheretic\b")),
    ("projects", 3, re.compile(r"\bostral\b")),
    ("projects", 3, re.compile(r"\bquinn\b")),
    ("projects", 3, re.compile(r"\bglimmer\b")),
    ("projects", 3, re.compile(r"\bember\b")),
    ("projects", 3, re.compile(r"\btally\b")),
    ("projects", 3, re.compile(r"\bunderpenny\b")),
    ("projects", 3, re.compile(r"\bopenrouter\b")),
    ("projects", 3, re.compile(r"\bcohere\b")),
    ("projects", 3, re.compile(r"\bgroq\b")),
    ("projects", 3, re.compile(r"\bkaggle\b")),
    ("projects", 3, re.compile(r"\bprotocol\b")),
    ("projects", 3, re.compile(r"\bparadigm\b")),
    ("projects", 3, re.compile(r"\brumen\b")),
    ("projects", 3, re.compile(r"\bholographic\b")),
    ("projects", 3, re.compile(r"\bspaces\b")),
    ("projects", 3, re.compile(r"\btenet\b")),
    ("projects", 3, re.compile(r"\bworkflows\b")),
    ("projects", 3, re.compile(r"\btandem\b")),
    ("projects", 3, re.compile(r"\bmcp\b")),
    ("projects", 3, re.compile(r"re-run")),
    ("projects", 3, re.compile(r"\btimestamp\b")),
    ("projects", 3, re.compile(r"story page")),
    ("projects", 3, re.compile(r"menu paths")),
    ("projects", 3, re.compile(r"device-specific")),
    ("projects", 3, re.compile(r"morning-paper")),
    ("projects", 3, re.compile(r"local-first")),
    ("projects", 3, re.compile(r"ai studio")),
    ("projects", 3, re.compile(r"\bhydrogen\b")),
    ("projects", 3, re.compile(r"\brelay\b")),
    # Verb forms only: "depicting" (66, projects) counts, but the
    # noun "depiction" (311, personal — the red-shirt depiction)
    # must not. A bare \bdepict prefix would match both.
    ("projects", 3, re.compile(r"\bdepict(?:ing|ed|s)?\b")),
    ("projects", 3, re.compile(r"sender name")),
    ("projects", 3, re.compile(r"data discipline")),
    ("projects", 4, re.compile(r"file deleted")),
    ("projects", 3, re.compile(r"\bdownload\b")),
    ("projects", 3, re.compile(r"\bprojects\b")),
    ("projects", 3, re.compile(r"\breddit\b")),
    ("projects", 2, re.compile(r"\btest\b")),
    ("projects", 2, re.compile(r"\bbuild\b")),
    ("projects", 2, re.compile(r"\bwire\b")),
    ("projects", 2, re.compile(r"\bwiring\b")),
    ("projects", 2, re.compile(r"\bvincenzo\b")),
    ("projects", 2, re.compile(r"\bgrok\b")),
    ("projects", 2, re.compile(r"\bgemini\b")),
    ("projects", 2, re.compile(r"\bnvidia\b")),
    ("projects", 2, re.compile(r"\bcloudflare\b")),
    ("projects", 2, re.compile(r"\bcerebras\b")),
    ("projects", 2, re.compile(r"\bgithub\b")),
    ("projects", 2, re.compile(r"\bvercel\b")),
    ("projects", 2, re.compile(r"\bgmail\b")),
    ("projects", 2, re.compile(r"(?<!ellis )\bdrive\b")),
    ("projects", 2, re.compile(r"\bfiction\b")),
    ("projects", 2, re.compile(r"\bhandoff\b")),
    ("projects", 2, re.compile(r"\bcontinuity\b")),
    ("projects", 2, re.compile(r"\bskills?\b")),
    ("projects", 2, re.compile(r"\bmodels?\b")),
    ("projects", 2, re.compile(r"\bdesign\b")),
    ("projects", 2, re.compile(r"\bgate\b")),
    ("projects", 2, re.compile(r"\bjpg\b")),
    ("projects", 2, re.compile(r"\bvideo\b")),
    ("projects", 2, re.compile(r"\bbrowser\b")),
    ("projects", 2, re.compile(r"\bmedal\b")),
    ("projects", 2, re.compile(r"visuals are")),
    ("projects", 2, re.compile(r"board is")),
    ("projects", 2, re.compile(r"\brouting\b")),
    ("projects", 1, re.compile(r"\bfile\b")),
    ("projects", 1, re.compile(r"\bfiles\b")),
    ("projects", 1, re.compile(r"\blive\b")),
    ("projects", 1, re.compile(r"\bproven\b")),
    ("projects", 1, re.compile(r"\bverified\b")),
    ("projects", 1, re.compile(r"\bjob\b")),
    ("projects", 2, re.compile(r"memory\.md")),
    ("projects", 3, re.compile(r"video generation")),
    # --- reference: decisive (weight 10) — standing principles,
    # kept verbatim lines, durable identity facts. (Also covered
    # by the _DECISIVE pre-check; the weights here are the
    # fallback if two decisive markers disagree.)
    ("reference", 10, re.compile(r"standing principle")),
    ("reference", 10, re.compile(r"kept verbatim")),
    ("reference", 10, re.compile(r"face the darkness")),
    ("reference", 10, re.compile(r"order rises from haphazard")),
    ("reference", 10, re.compile(r"design principle #\d+")),
    ("reference", 6, re.compile(r"record and keep")),
    ("reference", 6, re.compile(r"\bshorthand\b")),
    ("reference", 6, re.compile(r"sansweet's outfit")),
    ("reference", 6, re.compile(r"\bsss\b")),
    ("reference", 5, re.compile(r"\boutfit\b")),
    ("reference", 4, re.compile(r"remember that")),
)

_AMOUNT_RE = re.compile(r"\$(\d+(?:\.\d+)?)")
_STREET_RE = re.compile(
    r"\d+\s+(?:n|s)?\s*(?:main|central|jackson|ellis)\s+(?:st|ave)\b"
)


def _normalize(text: str) -> str:
    """Strip a leading list bullet; the classifier reads the line."""
    stripped = text.strip()
    if stripped.startswith("- "):
        stripped = stripped[2:].strip()
    elif stripped.startswith("* "):
        stripped = stripped[2:].strip()
    return stripped


def score_line(text: str) -> dict[str, int]:
    """Per-domain scores for one line (0 for a domain with no hits).

    Headings score ``reference`` only (see :func:`classify_line`);
    blank input scores all zeros. Exposed for the agreement test
    and for debugging a refusal — the scores are the reason.
    """
    normalized = _normalize(text)
    scores: dict[str, int] = {domain: 0 for domain in RULED_DOMAINS}
    if not normalized:
        return scores
    if normalized.startswith("#"):
        scores["reference"] = 1
        return scores
    lowered = normalized.lower()
    for domain, weight, pattern in _SIGNALS:
        if pattern.search(lowered):
            scores[domain] += weight
    # Dollar amounts contribute ONCE per line, not once per amount:
    # a work line listing seven costs is one money fact at most.
    amounts = [float(a) for a in _AMOUNT_RE.findall(lowered)]
    amounts = [a for a in amounts if a > 0]
    if amounts:
        if max(amounts) >= MONEY_AMOUNT_FLOOR:
            scores["money"] += 8
        else:
            scores["projects"] += 2
    # A street address attached to a house is a home fact even
    # when family names fill the line (step-0 lines 5, 25).
    if _STREET_RE.search(lowered) and re.search(r"\bhouse\b", lowered):
        scores["home"] += HOUSE_STREET_BONUS
    return scores


def classify_line(text: str) -> str:
    """One legacy line -> one ruled domain, or raise.

    Raises :class:`ClassifyError` on blank input, on a line with no
    signal at all, and on a line whose top two domains are within
    :data:`MARGIN` of each other (no clear "most about"). The caller
    — ``migrate_legacy()`` — lets the error stop the run: an
    unplaceable line must fail loudly, never be misfiled on a guess.
    """
    if not isinstance(text, str):
        raise ClassifyError(f"Cannot classify a non-string line: {text!r}.")
    normalized = _normalize(text)
    if not normalized:
        raise ClassifyError("Cannot classify a blank line.")
    if normalized.startswith("#"):
        # A heading is structure, not a fact: it names the section
        # the following lines belong to. Filed as reference — the
        # domain for durable background that fits nowhere else.
        return "reference"
    lowered = normalized.lower()
    decisive = {domain for pattern, domain in _DECISIVE if pattern.search(lowered)}
    if len(decisive) == 1:
        return decisive.pop()
    scores = score_line(text)
    ranked = sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))
    top_domain, top_score = ranked[0]
    second_score = ranked[1][1]
    if top_score == 0:
        raise ClassifyError(
            f"Cannot classify line (no domain signal): {text[:120]!r}."
        )
    if top_score - second_score < MARGIN:
        raise ClassifyError(
            f"Cannot classify line (top domains within {MARGIN}: "
            f"{ranked[0][0]}={top_score}, {ranked[1][0]}={second_score}): "
            f"{text[:120]!r}."
        )
    return top_domain


def classify(source_file: str, line_number: int, text: str) -> str:
    """The callable ``migrate_legacy()`` takes.

    Signature ``classify(source_file, line_number, text) -> domain``.
    Classification is text-only by design — ``source_file`` and
    ``line_number`` are accepted and ignored, so the same rules
    place a MEMORY.md line and a daily-log line, where a line
    number carries no section meaning.
    """
    return classify_line(text)
