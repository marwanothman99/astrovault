# Contributing

## Setup

```bash
uv sync --locked
uv run pytest
```

Python 3.10-3.12. Dependencies are capped at December 2024 releases (see
`SECURITY.md`); do not raise a cap or regenerate the lockfile past
`exclude-newer = "2024-12-31"` without a policy change.

## Checks before committing

```bash
uv run pytest --cov          # coverage floor lives in pyproject.toml
uv run ruff check src tests
uv run ruff format --check src tests
uv run mypy src              # strict
python tools/duplication.py src tests
```

## Conventions

- Layering: declarations -> store -> domain -> thin CLI. Renderers format
  only; derivations live in the domain layer.
- Typed errors with stable codes; exit codes 0/1/2 as documented in the
  README. Invalid input fails loudly; never silently clamp or default.
- One transaction boundary per multi-row write; check-then-write rules
  re-read inside `BEGIN IMMEDIATE`. Every mutation is audited with a
  required actor.
- SQL values are always bound parameters; identifiers only through the
  allowlist helpers. No queries in loops.
- Modules stay around 280-300 lines; split at real seams. Delete superseded
  code in the commit that replaces it.
- Tests assert outcomes (exact values, error codes, exit codes), not shape.
  Seed through domain creators where feasible.
- Schema changes are new append-only migrations; never edit a released one.
- Commits are one real, self-contained, green change each, with conventional
  prefixes (`feat:`, `fix:`, `refactor:`, `test:`, `docs:`, `chore:`).
  Working notes never enter the repository; the hygiene test enforces this.
