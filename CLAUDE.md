# AGENTS.md: rules for coding agents

Read this file and `PLAN.md` fully before changing anything. `PLAN.md` is the source of truth for
architecture, contracts and who owns which files. (If you are Claude Code, this file is also copied
to `CLAUDE.md`.)

## Who you're working for

Aaron is a CS student building this as a portfolio project for internship interviews. He knows Java
and Git well, is newer to Python, and is new to FastAPI, PostGIS, Docker and AWS. He has to be able
to explain every file, so clarity beats cleverness.

## Workflow

1. You are assigned one workstream ID from `PLAN.md` §14 (for example `W1-R`). Work only on that.
2. Work on your own branch (`ws/<id>-<short-name>`, e.g. `ws/w1-r-routing-core`).
3. **Only edit files your workstream owns.** If you need a change elsewhere (a schema field, a
   fixture, a shared config), don't make it. List it under "Needs from other workstreams" in your PR.
4. **Contract files** (`app/api/schemas.py`, `frontend/src/api/types.ts`, `backend/migrations/`,
   `tests/fixtures/`, the dataclasses in `app/routing/graph.py` and `geo.py`) change only in the
   workstream that owns them. Everyone else codes against them as they are.
5. Make small, focused commits with clear messages ("Add haversine with tests").
6. Before opening a PR, run every quality gate in `PLAN.md` §12 that applies to your files, and fix
   failures. Don't disable rules, skip tests or lower coverage thresholds to get green.
7. Open one PR per workstream (or a few small ones for large workstreams).

## Code rules

- Python: type hints on every function, and `mypy` clean. Dataclasses (`frozen=True`) for value
  types. No ORM: hand-written SQL with psycopg, parameters always passed separately (never string
  formatting into SQL).
- `app/routing/` imports only the standard library and itself.
- Write tests with the code, not after. Prefer small pure functions that are easy to test.
- Docstrings on every module and public function: what it does and why, in plain language.
- Add a short comment wherever the reasoning isn't obvious (for example, why the A* heuristic is
  admissible, or why lon comes before lat in SQL).
- Don't add a dependency that isn't in `PLAN.md` §2 without explaining why in the PR.
- Don't add features that aren't in `PLAN.md`. Note ideas in the PR description instead.
- Never commit secrets, `.env`, `data/`, `.venv/` or `node_modules/`.
- No network calls in tests. LLM tests use a fake client; Overpass tests use small inline JSON.

## PR description template

```
## What this does
<2–4 sentences>

## How this works (for Aaron)
<Plain-language walkthrough of the main files and the key ideas, written so a student who knows
Java but is new to this stack could explain it in an interview. Mention the Python or framework
features used and the Java equivalent where helpful.>

## How to try it
<commands to run, what you should see>

## Tests
<what's covered; paste the summary line from pytest / npm test>

## Deviations from PLAN.md
<anything you changed and why, or "none">

## Needs from other workstreams
<or "none">
```

## When you're unsure

If `PLAN.md` is ambiguous, pick the simplest option that satisfies it, note the choice under
"Deviations", and keep going. Stop and ask only if continuing would mean editing files you don't
own or breaking a contract in `PLAN.md` §9.
