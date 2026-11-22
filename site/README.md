# Frontface browser demos

The five Pyodide demos, copied verbatim into the repo on 2026-11-10 so the
repo and the demo stop living in different places; fairit, postmo, and
metacog added 2026-11-22 (build step 7):

- `index.html` — pressit: interrogate a claim in the browser. Canned
  pre-scan needs no key; the full interrogation needs the visitor's own
  OpenRouter key and model id. Prior-artifact upload (session 2+),
  save/download, envelope viewer.
- `proofit/index.html` — proofit: lint a runbook in the browser. Needs
  no key; nothing leaves the page. Template bundled into the page (no
  runtime fetch); ledger view.
- `fairit/index.html` — fairit: audit a memo against supplied ground.
  Pure local code, no key.
- `postmo/index.html` — postmo: scan an audit draft against the five
  disciplines. Pure local code, no key.
- `metacog/index.html` — metacog: pressure-test a conclusion. Stub
  backend is canned; a real backend needs the visitor's own OpenRouter
  key and model id.

All run fully client-side via Pyodide and install the pinned package
from PyPI in the browser (all pinned `1.2.1` as of 2026-11-22:
`pressit`, `frontface-proofit`, `frontface-fairit`,
`frontface-postmo`, `frontface-metacog`).

## Live hosts

- https://frontface-five.vercel.app/ (pressit; proofit at `/proofit/`)
- https://ohpersonperson.github.io/frontface/ (mirror; proofit at `/proofit/`)

Both returned 200 on 2026-11-10.

## Deployment

Deployment config is still Ryan's step: there is no Vercel config or
GitHub Pages workflow in this repo yet, and nothing in this directory
has been deployed by copying it here. The live hosts above are served
from the copies that predate this move; pointing them at this directory
is a separate decision for Ryan.
