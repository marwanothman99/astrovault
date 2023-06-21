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

## Proposal rounds

A round is driven entirely through the CLI, in this order:

```bash
astrovault cycle create cycle-2027a --name 2027A --starts-on 2027-02-01 \
  --ends-on 2027-07-31 --min-reviews 2 --max-requested-hours 100
astrovault cycle status cycle-2027a open        # proposals may submit
astrovault proposal submit prop-1
astrovault cycle status cycle-2027a review      # reviews and decisions
astrovault review add --proposal prop-1 --reviewer rev-1 --score 9 \
  --recommendation accept
astrovault proposal decide prop-1 accepted      # needs the review quorum
astrovault allocation award --proposal prop-1 --telescope tel-1 --hours 30
astrovault cycle status cycle-2027a closed
```

Every step is audited; `astrovault audit list --entity proposal
--entity-id prop-1` reconstructs one proposal's whole history.

## Logging and metrics

Pass `--log-json` or set `ASTROVAULT_LOG_JSON=1` for one JSON object per
command start/finish on stderr (command, exit code, duration in
milliseconds). Actor identities, database paths, and record contents are
never logged. `astrovault metrics` prints counts by status for the main
entities plus review and audit totals, suitable for scraping into a
dashboard; `astrovault health` remains the lightweight liveness probe.
