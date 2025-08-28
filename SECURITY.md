# Security

## Actor attribution, roles, and strict mode — still not authentication

Every mutation requires a non-blank actor (`--actor` or `ASTROVAULT_ACTOR`) and
records it in the audit trail inside the same transaction as the change.
Actors can be registered with a role (`admin`, `operator`, `observer`,
`billing`, `safety-officer`) via `actor create`. Two modes:

- **Default (attribution only):** any non-blank actor string may mutate,
  registered or not. This is the historical behaviour and remains the
  default so existing scripts do not break.
- **Strict (`--strict-actors` or `ASTROVAULT_STRICT_ACTORS=1`):** a mutation's
  actor must be a registered, active actor whose role holds the command's
  declared permission group (admin: all; operator: registry-write,
  scheduling, import; billing: billing; safety-officer: safety; observer:
  read-only). Reads are not gated. The first actor creation bootstraps
  while the actors table is empty; after that, actor management requires
  an admin, so create the first actor as an admin.

Neither mode authenticates anyone: anyone who can run the CLI against the
database can claim any actor code, including an admin's. Strict mode stops
accidents and unregistered scripts, and makes the audit trail's claimed
identities a closed set — it does not stop a determined local user.
Protect the database file and the host account accordingly.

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
audited. Shift-swap segregation follows the same model: the approving or
rejecting audit actor is mapped directly to a staff code and must
differ from the requesting staff member, so one claimed identity cannot
both request and decide a swap — and, as above, that is only as strong
as actor attribution. Data-rights extension decisions follow it too:
the approving or rejecting actor must differ from the requesting actor
(enforced in the domain and by a CHECK constraint), and review
assignment segregation (PI/co-investigator plus declared panel
conflicts) is re-read inside the assignment transaction. The night log is append-only in depth: no CLI or
domain mutation path exists and database triggers refuse UPDATE/DELETE,
so even direct SQL against the file cannot quietly rewrite an entry
without dropping the triggers first (which the audit of schema changes
and file permissions are there to make visible). A critical incident never changes asset status automatically;
escalation is an explicit operator action. Treat anyone with database
write access as able to defeat all of this — protect the file and host
account accordingly.

## Database and backups

The SQLite database is kept at `0600` permissions: opening a pre-existing
file with looser permissions (for example a restored backup) tightens it
and its WAL/journal sidecars to `0600` rather than using it as found.
`backup create` writes a `0600` backup plus a `.meta.json` sidecar with
its SHA-256; `backup restore` verifies the checksum, integrity-checks a
temporary copy, and only then atomically replaces the target (overwriting
needs `--force --yes`). Keep backups and export bundles on encrypted
storage with the same restriction — they contain the full operational
record, including investigator contact details. Export and backup
creation require an actor and are audited; in strict mode they need the
`import` and `backup` permission groups respectively.

## Input handling

All SQL values are bound parameters. Identifiers (table and column names in
list queries) come only from closed allowlists in the code; generic
fetch/exists/count queries are closed mappings of literal SQL per table,
and the remaining string-built queries each carry a suppression naming
their allowlist, ratcheted by a hygiene test. LIKE search text
is escaped so wildcards match literally. Money is integer USD cents parsed
exactly with `Decimal`; fractional cents are refused, as are decimal hours
that are not a whole number of minutes (time is stored as integer
minutes). Unknown fields, invalid statuses, and unparseable dates fail
with typed errors rather than being silently corrected. Import treats
bundles and CSV as untrusted input: unknown fields and entities are
refused, every row is validated and created through the domain rules, and
CSV export guards spreadsheet formula injection (leading `=`, `+`, `-`,
`@` text is single-quote prefixed).

## Logs, metrics, and the error ledger

Logging is opt-in (`--log-json`/`ASTROVAULT_LOG_JSON`, `--log-level`/
`ASTROVAULT_LOG_LEVEL`, or `--log-file`) and silent otherwise. When enabled,
records carry only an allowlisted field set: timestamp, level, event,
correlation id, command, the claimed actor when known, and the database
basename — never its directory, record payloads, audit detail, or
secrets; fields outside the allowlist are dropped at the logging choke
point. Mutation events name entity/action/id only and are emitted only
for committed work (a rolled-back transaction logs no mutation). A
`--log-file` is appended to and created/tightened to `0600`, like the
database; treat it as operational data, since actor codes and entity ids
are visible in it.

The `error_events` ledger (migration 20) stores each recorded failure's
time, correlation id, command, error code, exit code, actor when known,
and the error message truncated to 500 characters. Error messages can
name codes and values an operator supplied, so the ledger inherits the
database's sensitivity: protect the file, and prune with `errors prune`
on a retention schedule if that matters. Recording is best-effort and
never masks the original error.

Prometheus output is a text file, not a server: `metrics --format
prometheus --output PATH` writes atomically at `0600` for a
textfile collector or cron scrape. Astrovault opens no listening socket
and there is still no authentication — see the actor model above.

## Secrets

Astrovault needs no secrets and accepts none. In particular it holds no
mail credential and sends no mail: notifications are rendered into an
outbox and handed to an external mailer as a 0600 file (never
overwritten) or stdout. The handoff contains recipient addresses and
message bodies — treat it like the database, and note dispatch and
suppression require the `admin` permission group in strict-actor
mode. Configuration comes from the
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
