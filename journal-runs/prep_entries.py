#!/usr/bin/env python3
"""Split the Collected Notes canon into per-entry files for the frontface run.

Input:  rebuild-collected-notes-2026-11-24.md (49 entries, 58 "## " lines)
Output: entries/<nn>-<slug>.md (one file per entry, heading included)
        manifest.json (title, domain, words, redrafted flag)
Domain rule (settled 2026-11-26):
  - "Journal — *"            -> journals
  - "Dream — *"              -> creative (cron slot rule: a dream takes
                                the creative item's slot for that run)
  - the 4 structural titles -> reference
  - everything else          -> creative
Entry text is verbatim from the canon file — this script never edits it.
The TITLES list and split_entries are imported from the rebuild assembly
script, not copied, so the split cannot drift from the verified canon.
"""
import importlib.util
import json
import os
import re
import sys

BASE = os.path.expanduser(
    "~/workspace/goals/notebooklm-working-backwards-notebook/hidden_files")
CANON = os.path.join(BASE, "rebuild-collected-notes-2026-11-24.md")
OUT = os.path.expanduser("~/workspace/frontface/journal-runs/entries")
RUN_DIR = os.path.expanduser("~/workspace/frontface/journal-runs")

STRUCTURAL = {
    "First page — how I work",
    "First entry — tonight, in practice",
    "Inspiration, in my own terms",
    "NotebookLM Channel Standard",
}


def load_assembly():
    spec = importlib.util.spec_from_file_location(
        "rebuild_assemble",
        os.path.join(BASE, "rebuild-assemble-2026-11-24.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def domain_of(title):
    if title.startswith("Journal — "):
        return "journals"
    if title.startswith("Dream — "):
        return "creative"
    if title in STRUCTURAL:
        return "reference"
    return "creative"


def slug(title):
    s = title.lower().replace("—", "-").replace(" ", "-")
    s = re.sub(r"[^a-z0-9\-]+", "", s)
    return re.sub(r"-+", "-", s).strip("-") or "entry"


def main():
    mod = load_assembly()
    with open(CANON, encoding="utf-8") as f:
        text = f.read()
    # Strip the header block (everything before the first entry heading).
    first = text.index("## Journal — 2026-11-22")
    entries_text = text[first:].rstrip("\n") + "\n"
    entries = mod.split_entries(entries_text)
    assert [t for t, _ in entries] == mod.TITLES, "title order mismatch"
    assert len(entries) == 49, len(entries)

    os.makedirs(OUT, exist_ok=True)
    manifest = []
    for i, (title, body) in enumerate(entries, 1):
        domain = domain_of(title)
        fname = f"{i:02d}-{slug(title)}.md"
        with open(os.path.join(OUT, fname), "w", encoding="utf-8") as f:
            f.write(body + "\n")
        manifest.append({
            "n": i,
            "title": title,
            "domain": domain,
            "file": fname,
            "words": len(body.split()),
            "chars": len(body),
            "redrafted": "Re-drafted 2026-11-" in body,
        })

    counts = {}
    for m in manifest:
        counts[m["domain"]] = counts.get(m["domain"], 0) + 1
    assert counts == {"journals": 26, "creative": 19, "reference": 4}, counts
    assert sum(1 for m in manifest if m["redrafted"]) == 38, "marker count"

    with open(os.path.join(RUN_DIR, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump({"entries": manifest, "domains": counts}, f, indent=2)

    print(f"OK: 49 entries split, domains {counts}")
    print(f"OK: re-drafted entries = 38")
    print(f"OK: files in {OUT}, manifest in {RUN_DIR}/manifest.json")


if __name__ == "__main__":
    main()
