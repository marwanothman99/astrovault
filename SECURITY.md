# Security

## Actor attribution, not authentication

Every mutation requires a non-blank actor (`--actor` or `ASTROVAULT_ACTOR`) and
records it in the audit trail inside the same transaction as the change.
This is attribution for operational accountability. Astrovault does not
authenticate actors: anyone who can run the CLI against the database can
claim any actor name. Protect the database file and the host account
accordingly, and treat the audit trail as a record of claimed actors.

## Safety model

Interlocks, maintenance windows, and condition thresholds are operational
safety controls, and their rules are enforced in the domain layer inside
the write transaction — not by CLI convention. Release of an interlock is
segregated: the engaging actor cannot release it, for every type
including manual-hold. That segregation is only as strong as actor
attribution (above): it stops one claimed identity doing both steps, it
does not authenticate anyone. Starting a run despite unsafe conditions
requires an explicit `--override-conditions` reason, recorded with the
overriding actor in the audit trail; there is no silent override and no
override for an engaged interlock or a blocking maintenance window.
Unknown conditions warn rather than block, by design, and the warning is
audited. A critical incident never changes asset status automatically;
escalation is an explicit operator action. Treat anyone with database
write access as able to defeat all of this — protect the file and host
account accordingly.

## Database and backups

The SQLite database is kept at `0600` permissions: opening a pre-existing
file with looser permissions (for example a restored backup) tightens it
and its WAL/journal sidecars to `0600` rather than using it as found. Astrovault has no
built-in backup command yet (it is on the roadmap); copy the database file
yourself and keep copies on encrypted storage with the same restriction —
they contain the full operational record, including investigator contact
details.

## Input handling

All SQL values are bound parameters. Identifiers (table and column names in
list queries) come only from closed allowlists in the code. LIKE search text
is escaped so wildcards match literally. Money is integer USD cents parsed
exactly with `Decimal`; fractional cents are refused, as are decimal hours
that are not a whole number of minutes (time is stored as integer
minutes). Unknown fields,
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
`pip-audit --strict` (no non-failing fallback). The runtime itself has zero
third-party dependencies, so the shipped attack surface is the Python
standard library and SQLite. The cap means some later upstream fixes are
deliberately not taken; that trade-off is policy, reviewed when the cap is
moved. As of v0.2.0 the strict audit reports known vulnerabilities in the
frozen dev-only dependency set whose fix versions all postdate the cap, so
the CI audit step is expected red until the freeze is revisited — that is
the honest signal, recorded rather than silenced.
