# TimberCutOpt

1D cutting stock optimizer for timber: greedy + CP-SAT core, Django REST API, static frontend.
Product overview and usage: `README.md`. Vocabulary: `GLOSSARY.md`. Why things are the way they are: `docs/DECISIONS.md`.

## Commands

- Install: `uv sync`
- Lint (CI runs this): `uv run ruff check .`
- Test (CI runs this): `uv run pytest`
- Skip slow tests: `uv run pytest -m "not slow"`
- Run the CLI: `uv run cutopt solve examples/shed.csv`
- Benchmark (~15 min, don't run unless asked): `uv run python benchmarks/run.py`

## Rules

- `src/cutopt/` must never import Django or anything from `api/` (decision 13).
- All lengths and the kerf are whole millimetres as `int` (decision 1).
- `Piece`, `StockLength` and `Problem` are frozen dataclasses holding tuples; never mutate solver input (decision 3).
- CP-SAT must never return a worse plan than greedy (decision 21).
- Frontend JS selects elements by id, `data-` attributes or templates, never by CSS class (decision 30).
- Use glossary terms in code, tests, issues and commits; avoid the synonyms it lists.

## Decisions

Append new decisions to the bottom of `docs/DECISIONS.md` as the next numbered `## N. Title`,
with Context / Decision / Alternatives / Trade-off. When a decision changes an older one, add a
`*Changed by decision N: ...*` line under the old entry.

## Agent skills

### Issue tracker

Issues are tracked in GitHub Issues on DRencsok/TimberCutOpt, using the `gh` CLI. See `docs/agents/issue-tracker.md`.

### Triage labels

Uses the five default labels: needs-triage, needs-info, ready-for-agent, ready-for-human, wontfix. See `docs/agents/triage-labels.md`.

### Domain docs

Single-context: `GLOSSARY.md` at the repo root, with decisions logged in `docs/DECISIONS.md`. See `docs/agents/domain.md`.
