# Operations runbook

## Running

Astrovault is a CLI over a single SQLite file. Point it at the database with
`--db` or `ASTROVAULT_DB`, and set `ASTROVAULT_ACTOR` for the operator identity
recorded in the audit trail:

```bash
export ASTROVAULT_DB=/srv/astrovault/observatory.db
export ASTROVAULT_ACTOR=ops-lead
astrovault health
```

`health` reports the product version, schema version, and headline record
counts; it exits 0 only when the database opens and migrates cleanly, which
makes it suitable as a container healthcheck.

## Permissions

The database is created `0600`. Run Astrovault as a dedicated user, keep the
database directory private, and remember the actor is attribution, not
authentication (see `SECURITY.md`).

## Auditing

```bash
astrovault audit list --limit 50
astrovault audit list --entity telescope --entity-id tel-1
astrovault --json audit list --actor-filter ops-lead
```

Entries are newest first and include the structured detail recorded with
each mutation.

## Upgrades

Schema migrations apply automatically and atomically on first open after an
upgrade. Take a file copy of the database before upgrading across a major
version; migrations are append-only and are not rolled back automatically.
