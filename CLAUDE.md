# TimberCutOpt

Vocabulary: `GLOSSARY.md`. Why things are the way they are: `docs/DECISIONS.md`.

## Rules

- Never run `benchmarks/run.py` unless asked (~15 min).
- Before finishing, run what CI runs: `uv run ruff check .` and `uv run pytest`.
- `src/cutopt/` must never import Django or anything from `api/` (decision 13).
- All lengths and the kerf are whole millimetres as `int` (decision 1).
- Use glossary terms in code, tests, issues and commits; avoid the synonyms it lists.

## Agent skills

- Issue tracker: GitHub Issues via `gh`. See `docs/agents/issue-tracker.md`.
- Triage labels: the five defaults. See `docs/agents/triage-labels.md`.
- Domain docs: single-context. See `docs/agents/domain.md`.