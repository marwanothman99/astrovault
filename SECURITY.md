# Security

## Actor attribution, not authentication

Every mutation requires a non-blank actor (`--actor` or `ASTROVAULT_ACTOR`) and
records it in the audit trail inside the same transaction as the change.
This is attribution for operational accountability. Astrovault does not
authenticate actors: anyone who can run the CLI against the database can
claim any actor name. Protect the database file and the host account
accordingly, and treat the audit trail as a record of claimed actors.

## Database and backups

The SQLite database is created with `0600` permissions. Backups produced by
Astrovault are written with the same restriction. Keep backups on encrypted
storage; they contain the full operational record, including investigator
contact details.

## Input handling

All SQL values are bound parameters. Identifiers (table and column names in
list queries) come only from closed allowlists in the code. LIKE search text
is escaped so wildcards match literally. Money is integer USD cents parsed
exactly with `Decimal`; fractional cents are refused. Unknown fields,
invalid statuses, and unparseable dates fail with typed errors rather than
being silently corrected.

## Secrets

Astrovault needs no secrets and accepts none. Configuration comes from the
environment (`ASTROVAULT_DB`, `ASTROVAULT_ACTOR`) or flags; see `.env.example`,
which contains no secret values. Never commit a real `.env` file; the
repository hygiene test fails if one is tracked.

## Dependency date cap

Every library, direct and transitive, must be released December 2024 or
earlier. Ranges are capped at the last pre-2025 release line,
`[tool.uv] exclude-newer = "2024-12-31"` is enforced, the lockfile is
committed, and CI installs with `uv sync --locked` and audits with
pip-audit. The runtime itself has zero third-party dependencies, so the
shipped attack surface is the Python standard library and SQLite. The cap
means some later upstream fixes are deliberately not taken; that trade-off
is policy, reviewed when the cap is moved.
