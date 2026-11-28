"""Shared helpers for the tiered-decay tests (T3/T4).

The legacy-corpus builder reproduces the measured shape of the real
corpus (step-0 files): 373 content lines across the seven ruled
domains — projects 225, personal 66, home 35, people 23, money 16,
reference 7, health 1 — with the 55 measured facts from
step0-reconfirmation-rate.md captured in their true domains (per the
step0-domain-split.md classification table) and the remainder as
filler lines. Nothing here reads the live memory or the snapshot;
the corpus shape is encoded below from the measurement files.
"""

import hashlib
import os
from datetime import datetime, timezone

from memdate.capture import capture

# (snapshot line, fact date, domain, short fact text) — the 55
# decayable facts from step0-reconfirmation-rate.md, domains from
# step0-domain-split.md's classification table.
MEASURED_FACTS = [
    (8, "2026-11-20", "health", "Antibiotics 4x/day, reminders 05:37/11:37/17:37/23:37"),
    (35, "2026-11-12", "money", "Tello verified: unlimited, 50 GB, next $25+tax 2026-12-11"),
    (37, "2026-10-18", "projects", "Inbox triage LIVE: scans 30 min, briefing 09:30"),
    (72, "2026-11-21", "projects", "Heretic as freelance security tool, no first lane"),
    (127, "2026-11-26", "projects", "Standup moved OFF Cohere, Groq primary"),
    (128, "2026-11-26", "projects", "Design-principles compendium gathered: 160 + 14 + 16"),
    (129, "2026-11-26", "projects", "Build a Nemotron-backed Ember unit — ordered, parked"),
    (130, "2026-11-18", "projects", "Agensi pitch (Joeri Brons): free listings, 70% kept, open"),
    (131, "2026-11-20", "personal", "Save d1v3rg3 Facebook profile before deletion after 2026-12-14"),
    (152, "2026-11-26", "home", "Plan phone control WITHOUT other_tcp direct-TCP"),
    (157, "2026-11-08", "projects", "Seven repeated workflows written as skills"),
    (277, "2026-11-26", "projects", "Free council vetted Tally's 15 open issues: 12 PASS, 3 SPLIT"),
    (278, "2026-11-26", "projects", "Holographic continuity exam of free-council chain FILED, 12 gaps FC1-FC12"),
    (280, "2026-11-26", "projects", "FC1+FC2 parser fix BUILT and PROVEN"),
    (300, "2026-11-24", "projects", "Qwen 27B IS accessible, free (qwen3.8-27b on Groq)"),
    (302, "2026-11-25", "projects", "Visualist named as new hire, nursery bed seeded"),
    (322, "2026-11-25", "money", "OpenAI Platform: credit $0.00, no payment method, org Arxl Foundation"),
    (353, "2026-11-26", "projects", "NEW Gemini API key on tartagonwilliams@gmail.com"),
    (355, "2026-11-26", "projects", "Dark Scarlett v1.0 LIVE on Kaggle, 4.4 tok/s"),
    (357, "2026-11-26", "personal", "Apparatus suite enumeration landed on exactly 222 files"),
    (387, "2026-11-26", "home", "Watchdog v1.1 PROVEN LIVE on the S20 (kill-revival)"),
    (394, "2026-11-27", "projects", "Corpus-failure triage codified + skillified"),
    (406, "2026-11-26", "projects", "Build all 29 remaining H7 plans, A1 first"),
    (449, "2026-11-27", "projects", "Ostral CALLS FOR REAL — first visible answer (tally mark)"),
    (509, "2026-11-27", "projects", "Benchmark the abliterated models + Ostral (same 12 questions)"),
    (514, "2026-11-27", "projects", "Ostral benchmark leg DONE: 6/12"),
    (521, "2026-11-27", "projects", "Build-outline fix LANDED, suite 68/68"),
    (528, "2026-11-27", "home", "rish placed on the f4ux, verified by hash; server still the blocker"),
    (533, "2026-11-27", "home", "Bloatware inventory: 153 packages, safe shortlist"),
    (544, "2026-11-27", "projects", "App Maker APK release-signed with fresh permanent key"),
    (548, "2026-11-27", "projects", "App Maker APK install resolved — installed on S20 via Files"),
    (594, "2026-11-28", "projects", "Geometries + personas council DONE: 0 PASS, 2 SPLIT, 4 FAIL"),
    (599, "2026-11-28", "projects", "Free council diversified: 9 seats on 6 services"),
    (7, "2026-11-11", "personal", "He sleeps in his chair — has done for months"),
    (9, "2026-11-25", "projects", "Reddit blocks cloud browser/direct fetch, loads on his phone"),
    (30, "2026-11-12", "people", "Colburn's progeny: severe hair loss, crusty skin, likely flea allergy dermatitis (unconfirmed)"),
    (33, "2026-11-21", "home", "Found LG Stylo 4 (LM-Q710) wiped + FRP-locked, SIM tray MISSING"),
    (41, "2026-09-19", "money", "No money right now; ONLY payment card is Cash App prepaid"),
    (64, "2026-11-18", "projects", "Spaces Circuit Breaker v1 LIVE in the sidebar"),
    (144, "2026-11-26", "people", "Sansweet joined Ryan's Family Group; members Sansweet, Becky, Tartagon"),
    (171, "2026-11-21", "projects", "NotebookLM opening summary box + note-to-source function (asked 2026-11-21/22)"),
    (275, "2026-11-26", "projects", "Backstops BUILT, handler-verified (graded gate, auto-shrink, queue entry, abort report)"),
    (287, "2026-11-24", "home", "Salt & pepper shakers: replacement lid on file $11.99, NOT yet purchased"),
    (389, "2026-11-26", "home", "Watchdog v1.1 kill-revival PROVEN on V35 and f4ux — all three phones"),
    (397, "2026-11-28", "projects", "Cohesion gate + gradual rumen critic WIRED INTO THE NIGHTLY RUN"),
    (399, "2026-11-28", "projects", "370-module alternating-free rumen run LAUNCHED, 7/370 done"),
    (436, "2026-11-26", "projects", "Dreaming memory system ADOPTED and DESIGNED on memdate; build prepared, not started"),
    (451, "2026-11-27", "projects", "Quinn 14B on Kaggle (not phone); v3 COMPLETE, 1.9 tok/s CPU speed"),
    (455, "2026-11-27", "projects", "FINISH TALLY — DONE, handler-verified"),
    (512, "2026-11-27", "projects", "Ostral BLOCKED, 0/12 — S20 shell-service link dropped"),
    (522, "2026-11-27", "projects", "panel_call.py + verify_panel.py build-outline fix LANDED, suite 49/49"),
    (540, "2026-11-27", "projects", "Removal BLOCKED — Shizuku server down on the f4ux"),
    (565, "2026-11-27", "projects", "Cloudflare wired as the last free rung in the council fallback"),
    (582, "2026-11-27", "projects", "Entevra account CREATED, signed in as Ryan, $0, no card"),
    (585, "2026-11-28", "projects", "Entevra's Abliterated Large has no repo access"),
]

# Per-domain content-line counts from step0-domain-split.md.
DOMAIN_COUNTS = {
    "projects": 225,
    "personal": 66,
    "home": 35,
    "people": 23,
    "money": 16,
    "reference": 7,
    "health": 1,
}


def _at(date_str):
    return datetime.fromisoformat(date_str + "T12:00:00+00:00")


def build_legacy_corpus(cfg, store):
    """Capture the 373-line legacy-shaped corpus (all kind unknown).

    Returns the list of (domain, digest) for every captured fact, in
    capture order — the 55 measured facts first, then fillers.
    """
    from collections import Counter

    captured = []
    counts = Counter()
    for _line, date_str, domain, text in MEASURED_FACTS:
        result = capture(cfg, domain, text, now=_at(date_str),
                         adapter=store)
        captured.append((domain, result.digest))
        counts[domain] += 1
    for domain, target in DOMAIN_COUNTS.items():
        n = target - counts[domain]
        for i in range(n):
            result = capture(
                cfg, domain, f"Legacy filler line {domain} {i}.",
                now=datetime(2026, 11, 28, 12, 0, tzinfo=timezone.utc),
                adapter=store,
            )
            captured.append((domain, result.digest))
    assert len(captured) == 373, len(captured)
    return captured


def tree_digest(root):
    """SHA-256 over a directory tree: (relative path, bytes) per file,
    sorted. Lock sidecars (.lock) are included — they are stable
    across a read-only run, so they do not mask a change."""
    h = hashlib.sha256()
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames.sort()
        for name in sorted(filenames):
            full = os.path.join(dirpath, name)
            rel = os.path.relpath(full, root)
            h.update(rel.encode("utf-8"))
            with open(full, "rb") as f:
                for chunk in iter(lambda: f.read(65536), b""):
                    h.update(chunk)
    return h.hexdigest()
