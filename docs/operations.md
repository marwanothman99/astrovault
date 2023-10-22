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

`health` verifies the database — `integrity_check`, `foreign_key_check`,
schema currency, and journal mode — and reports headline record counts. It
exits 0 when every check passes and 1 with status `degraded` (report still
printed) when one fails, which makes it suitable as a container
healthcheck.

## Permissions

The database is kept at `0600`: opening a restored or copied file with
looser permissions tightens it and its WAL/journal sidecars on open. Run
Astrovault as a dedicated user, keep the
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
  --ends-on 2027-07-31 --min-reviews 1 --max-requested-hours 100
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
--entity-id prop-1` reconstructs one proposal's whole history. Hours are
decimal text parsed exactly into minutes (`--hours 1.5`); fractional
minutes are refused. Awards report `estimated_cost` priced from the
telescope's `--hourly-rate` (0 = not charged).

## Observing runs

```bash
astrovault target create m31 --name "Andromeda Galaxy" --object-type galaxy \
  --ra 00:42:44.3 --dec=+41:16:09 --catalogue Messier
astrovault run create run-1 --allocation 1 --telescope tel-1 \
  --instrument cam-1 --observer pi-1 \
  --starts-at 2027-03-01T20:00:00Z --ends-at 2027-03-01T23:00:00Z
astrovault run add-target run-1 --target m31 --sequence 1 --planned-minutes 90
astrovault run schedule --site cerro-alto --date 2027-03-01
astrovault run start run-1
astrovault run mark-target run-1 --target m31 observed
astrovault run complete run-1 --actual-minutes 150
```

Booking refuses overlaps for the telescope, instrument, or observer
(adjacency is fine), an instrument not mounted on the telescope, and any
run that would overrun the allocation's minutes. `cancel` frees both the
slot and the time; `weather-lost` frees the time but keeps the slot
blocked. Completed runs consume their actual minutes against the
allocation. The schedule report attributes runs to the UTC date they
start on.

## Calibration, exposures, and the archive

```bash
astrovault calibration-plan create flat-nightly --instrument cam-1 \
  --kind flat --cadence nightly --required-count 10 --exposure-seconds 2.5
astrovault calibration-frame record --plan flat-nightly --run run-1 \
  --captured-at 2027-03-01T19:00:00Z --file cal/flat-1.fits \
  --checksum <64-hex-sha256>
astrovault calibration-frame accept 1
astrovault calibration-plan coverage --from 2027-03-01 --to 2027-03-01
# exit 1 while any plan is short of its required accepted frames
astrovault exposure create --run run-1 --target m31 --instrument cam-1 \
  --started-at 2027-03-01T20:05:00Z --duration-seconds 600 --filter V \
  --seeing-arcsec 1.25 --airmass 1.4
astrovault run start run-1
astrovault exposure capture 1
astrovault product create raw-1 --type raw --pipeline ingest \
  --pipeline-version 1.0 --file data/raw-1.fits --size-bytes 1000000 \
  --checksum <64-hex-sha256> --exposure 1 --proprietary-until 2027-12-31
astrovault product validate raw-1
astrovault archive location-create tape-1 --name "Tape Library" \
  --medium tape --capacity-bytes 1000000000000
astrovault archive add raw-1 --location tape-1
astrovault archive search --target m31 --status archived
astrovault archive embargo --on 2027-06-01
astrovault product access raw-1 --on 2027-06-01   # exit 1 while embargoed
astrovault archive verify                        # exit 1 on any mismatch
```

Coverage, access, and verify are partial-answer commands: they always
print the full report and use exit 1 for "deficit / embargoed / problems
found", so cron and monitoring can alert on the exit code and read the
report. Withdrawing an archived product (`product withdraw`) frees its
bytes at the location immediately; the product row keeps the last
location as history. Run `archive verify` after any manual database
surgery — it reconciles capacity accounting, checksum format, lineage,
and provenance, and names every mismatch.

## Maintenance, interlocks, incidents, and conditions

```bash
astrovault maintenance create mirror-wash --scope-type telescope \
  --scope-code tel-1 --kind preventive \
  --starts-at 2027-03-10T08:00:00Z --ends-at 2027-03-10T16:00:00Z
# exit 1 listing affected runs if a blocking window covers booked runs;
# the window is still created and the runs are not cancelled
astrovault maintenance status mirror-wash active
astrovault maintenance status mirror-wash completed
astrovault maintenance due            # exit 1 while any asset is overdue
astrovault maintenance set-interval --scope-type telescope --scope-code tel-1 --days 90
astrovault interlock engage wind-stop --scope-type site --scope-code cerro-alto \
  --type wind-limit --reason "gusts above limit"
astrovault run start run-1            # refused while the interlock is engaged
astrovault --actor night-ops interlock release wind-stop --reason "wind dropped"
# release must come from a different actor than the engager
astrovault incident create inc-1 --scope-type telescope --scope-code tel-1 \
  --severity critical --title "Drive fault" --run run-1
astrovault incident escalate inc-1 --interlock inc-1-hold --window inc-1-emergency \
  --window-starts-at 2027-03-05T08:00:00Z --window-ends-at 2027-03-06T08:00:00Z
astrovault incident status inc-1 resolved --resolution "Encoder replaced"
astrovault conditions add --site cerro-alto --recorded-at 2027-03-01T19:00:00Z \
  --temperature-c 8.5 --humidity 40 --wind-speed-ms 6.2 \
  --wind-direction 270 --pressure-hpa 780.4
astrovault conditions evaluate --site cerro-alto   # exit 1 unless safe
astrovault conditions set-thresholds --site cerro-alto --max-wind-ms 12.5 \
  --max-humidity 70 --min-temperature-c -5 --max-temperature-c 25
astrovault run start run-1 --override-conditions "crew present, gusts easing"
# only needed on a fresh threshold breach; reason and actor are audited
```

Scope is `--scope-type site|telescope|instrument --scope-code CODE`
everywhere; a site scope covers all its telescopes. Blocking windows
refuse run creation and starts; completing or cancelling frees the asset.
Engaging an interlock mid-run flags the run and suggests an incident —
file one explicitly if warranted. Unknown conditions (no reading, or
older than the site freshness limit, default 180 minutes) warn in the
run-start audit entry but do not block; watch for repeated
`conditions_reason: stale_reading` in `audit list` as a weather-station
health signal. `metrics` and `health` carry a `safety` summary for
dashboards: open incidents, engaged interlocks, active/planned windows.

## Logging and metrics

Pass `--log-json` or set `ASTROVAULT_LOG_JSON=1` for one JSON object per
command start/finish on stderr (command, exit code, duration in
milliseconds). Actor identities, database paths, and record contents are
never logged. `astrovault metrics` prints counts by status for the main
entities plus review and audit totals, suitable for scraping into a
dashboard, including exact archive used/capacity bytes; `astrovault health`
remains the lightweight liveness probe.
