# Frontface browser demos

The five Pyodide demos, copied verbatim into the repo on 2026-11-10 so the
repo and the demo stop living in different places; fairit, postmo, and
metacog added 2026-11-22 (build step 7):

- `index.html` — landing page: the client interface linking all five
  demos, plus flashy/memdate/meminqu as install-only. Static, no
  Pyodide. Forwards old root `?field=` links to `pressit/`.
- `pressit/index.html` — pressit: interrogate a claim in the browser. Canned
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
from PyPI in the browser (all pinned `1.2.2` as of 2026-12-08:
`pressit`, `frontface-proofit`, `fairit`,
`postmo`, `frontface-metacog`).

## Live hosts

- https://frontface-five.vercel.app/ (landing; demos at `/pressit/`,
  `/proofit/`, `/fairit/`, `/postmo/`, `/metacog/`)
- https://ohpersonperson.github.io/frontface/ (mirror, same paths)

All five demos verified live (HTTP 200, pins 1.2.2) on both hosts
2026-12-14. The landing page and pressit move were built 2026-12-14;
until they are deployed, the root on both hosts is still pressit.

## Deployment

There is no Vercel config or GitHub Pages workflow in this repo;
both hosts are deployed by hand from this directory, and only from a
committed tree — hand-deploying from a dirty tree is how the hosts
drift from main. GitHub Pages serves the `gh-pages` branch (copy of
the HTML pages plus `.nojekyll`). Vercel project `frontface`, team
`arxl-foundation`, production, deployed from a staging copy of these
pages; Vercel git stays disconnected on purpose (repo-root pushes
auto-deployed and 404'd production twice). After deploying, verify
every route on both hosts plus the fairit -> pressit `?field=` flow.
All links stay relative: Pages serves under `/frontface/`, Vercel at
the domain root.
