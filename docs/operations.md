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
schema currency, and journal mode — and reports headline record counts
plus an `observability` block: error events in the last 24 hours and in
total, pending notifications, queued jobs, open alerts, and the resolved
log configuration. Recorded errors are informational; they do not
degrade database health. It exits 0 when every check passes and 1 with
status `degraded` (report still printed) when one fails, which makes it
suitable as a container healthcheck.

## Permissions

The database is kept at `0600`: opening a restored or copied file with
looser permissions tightens it and its WAL/journal sidecars on open. Run
Astrovault as a dedicated user and keep the database directory private.

Register actors and turn on strict mode for shared deployments:

```bash
astrovault actor create root --name "Root Operator" --role admin   # bootstrap
astrovault --actor root actor create night-ops --name "Night Ops" --role operator
astrovault --actor root actor create safety-1 --name "Safety" --role safety-officer
export ASTROVAULT_STRICT_ACTORS=1
```

In strict mode a mutation needs a registered, active actor holding the
command's permission group (operator: registry/scheduling/import; billing:
billing; safety-officer: safety; observer: read-only; admin: everything,
including backup and actor management). It is still not authentication —
see `SECURITY.md`.

## Auditing

```bash
astrovault audit list --limit 50
astrovault audit list --entity telescope --entity-id tel-1
astrovault audit list --since 2027-03-01T00:00:00Z --until 2027-03-02T00:00:00Z
astrovault --json audit list --actor-filter ops-lead
```

Entries are newest first and include the structured detail recorded with
each mutation.

## Upgrades

Schema migrations apply automatically and atomically on first open after an
upgrade. Take a backup before upgrading across a major version; migrations
are append-only and are not rolled back automatically.

## Proposal rounds

Drive a round in cycle order — create, `open` for submissions, `review`
for reviews and decisions, award allocations, then `closed` (the README
quick start walks one end to end). Every step is audited;
`astrovault audit list --entity proposal --entity-id prop-1` reconstructs
one proposal's whole history. Hours are decimal text parsed exactly into
minutes (`--hours 1.5`); fractional minutes are refused. Awards report
`estimated_cost` priced from the telescope's `--hourly-rate`
(0 = not charged).

## Observing runs

Book runs against awarded allocations (`run create`, `run add-target`,
`run schedule --site … --date …`, then `start` / `mark-target` /
`complete --actual-minutes …`). Booking refuses overlaps for the
telescope, instrument, or observer (adjacency is fine), an instrument not
mounted on the telescope, and any run that would overrun the
allocation's minutes. `cancel` frees both the slot and the time;
`weather-lost` frees the time but keeps the slot blocked. Completed runs
consume their actual minutes against the allocation. The schedule report
attributes runs to the UTC date they start on.

## Astronomy, visibility, and queue scheduling

```bash
astrovault astro lst --site cerro-alto --at 2027-03-02T04:43:00Z
astrovault astro altaz --site cerro-alto --target m31
astrovault astro twilight --site cerro-alto --date 2027-03-01
astrovault astro moon --target m31
astrovault visibility target south-1 --site cerro-alto --date 2027-03-01
astrovault proposal set-constraints prop-1 --max-airmass 1.8 \
  --max-moon-illumination-percent 60 --twilight-level nautical
astrovault run check-visibility run-1   # exit 1 while violations stand
astrovault schedule suggest --telescope tel-1 --date 2027-03-01 \
  --allocation 1 --candidate south-1:60:high --candidate m31:45
# exit 1 while any candidate is unscheduled; reasons are in the payload
astrovault schedule apply queue-1 --telescope tel-1 --date 2027-03-01 \
  --allocation 1 --observer pi-1 --instrument cam-1 \
  --candidate south-1:60:high
```

A `--date` names the night centred on local apparent midnight at the
site, which may span two UTC dates. Positions are planning-grade
(Sun about 0.01 degrees, Moon about 0.1-0.3 degrees, no precession or
refraction): use them to plan and to check constraints, not to point.
`schedule suggest` writes nothing and ignores existing bookings;
`schedule apply` rechecks telescope/instrument/observer overlap,
maintenance windows, and allocation minutes, refusing the whole plan
on any clash. Without `--candidate`, suggest derives candidates from
planned-but-unobserved run targets on awarded allocations. Enforce
constraints at booking time with `run create --enforce-visibility`
(window twilight/Moon) and `run add-target --enforce-visibility`
(full profile per target), or check after the fact with
`run check-visibility`.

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

## Logging, metrics, and errors

Logging is opt-in and silent by default. Enable it per invocation with
`--log-json` (JSON lines), `--log-level debug|info|warning|error` (text
lines unless `--log-json` is also given), or `--log-file PATH` (also
append to that file, created/tightened to `0600`); `ASTROVAULT_LOG_JSON=1`
and `ASTROVAULT_LOG_LEVEL` set the defaults. Every invocation gets a
correlation id (uuid4 hex, or a validated `--correlation-id` override —
pass your scheduler's request id to join logs across systems). Records
carry timestamp, level, event, correlation id, command, actor when
known, and the database basename only; mutation events name
entity/action/id, error events the error code and exit code, and finish
events the duration. Payloads, audit detail, secrets, and database
directories are never logged, and rolled-back mutations are not logged
as done. At `debug`, a `command_parsed` record also names the declared
permission group. An unusable log file or an invalid level/correlation
id is a typed refusal (exit 2) before the command runs.

```bash
astrovault --log-level info --log-file /var/log/astrovault.log health
ASTROVAULT_LOG_JSON=1 astrovault --correlation-id cron-20271223-001 metrics
```

`astrovault metrics` prints counts by status for the main entities plus
review and audit totals, including exact archive used/capacity bytes;
`--format json` forces JSON, and `--format prometheus` renders
Prometheus text exposition (entity/summary gauges, audit-action and
error-code counters, deterministic ordering, escaped labels). There is
no HTTP exporter to scrape: run it from cron into a node-exporter
textfile directory, atomically and at `0600`:

```bash
# crontab: refresh the textfile every five minutes
*/5 * * * * astrovault metrics --format prometheus \
  --output /var/lib/node_exporter/textfile/astrovault.prom
```

Failures are recorded in the local error ledger. Inspect and retain:

```bash
astrovault errors summary                 # totals by code and exit code
astrovault errors list --limit 20         # newest first
astrovault errors list --error-code internal_error
astrovault errors show 42
astrovault --actor ops-lead errors prune --older-than-days 90
```

`errors prune` is an audited mutation (actor required; admin group in
strict mode) and reports how many rows it deleted; schedule it with the
same cron that scrapes metrics. Unexpected exceptions surface as
`internal_error` (exit 2) with the correlation id in the message; add
`--debug` to see the traceback. `astrovault health` remains the lightweight
liveness probe, and its `observability.error_events_last_24h` is the
figure to alert on.

## Visitor programs and bookings

Create a program, `open` it, and take bookings (`--waitlist` when full);
`program report` shows capacity, totals, revenue, and refunds. `full` is
maintained by the booking rules, never set by hand. Waitlist promotion
is in booking order and skips parties too large for the seats currently
free. Cancelling a program refunds confirmed bookings in full and
reports how many bookings were cancelled and how much was refunded;
checked-in visitors already attended and are not refunded. Completing a
program before it ends requires `--override-reason`, recorded in the
audit trail.

## Allocation credits

Open an account per institution, grant minutes with `credits transact`,
and award with `--charge-credits` to debit the PI institution;
`credits verify` exits 1 if a balance disagrees with its ledger.
Balances never go negative. A charged award against a short balance is
refused unless `--allow-unfunded` records it unfunded (nothing debited,
nothing to refund). Declining or expiring a charged award refunds the
minutes automatically. Adjustments require `--reason`; grants and
purchases add minutes, expiries remove them.

## Invoicing

```bash
astrovault invoice create inv-1 --institution astro-inst --tax-rate-basis-points 825
astrovault invoice add-line inv-1 --description "Telescope time" --kind minutes \
  --quantity-minutes 600 --unit-price 120.00 --source-allocation 1
astrovault invoice add-line inv-1 --description "Public night tickets" \
  --quantity 40 --unit-price 12.50 --source-program pub-night
astrovault invoice issue inv-1 --issued-on 2027-05-01 --due-on 2027-05-31
astrovault invoice pay inv-1 --amount 500.00 --paid-on 2027-05-10 \
  --method bank-transfer --reference wire-9
astrovault invoice overdue --as-of 2027-06-15   # exit 1 while anything is overdue
astrovault invoice verify                      # exit 1 on any reconciliation problem
```

Currency is fixed USD; amounts are exact cents and fractional cents are
refused. Lines are added only while the invoice is a draft. Partial
payments are fine, overpayment is refused, and the payment that reaches
the total settles the invoice. Only an unpaid invoice can be voided.
`metrics` and `health` carry a `billing` summary (open programs,
outstanding invoice cents, overdue invoices, total credit minutes) for
dashboards and cron alerting.

## Reporting

```bash
astrovault report catalogue
astrovault report utilisation --site cerro-alto --from 2027-03-01 --to 2027-03-31
astrovault report proposals --cycle cycle-2027a
astrovault report archive --as-of 2027-03-31
astrovault --json report billing --institution astro-inst --as-of 2027-06-15
astrovault report safety --site cerro-alto --as-of 2027-03-31T00:00:00Z
astrovault report observers --from 2027-03-01 --to 2027-03-31
```

Reports are read-only and need no actor. `--from`/`--to` are inclusive
UTC dates; each report's README entry names the timestamp the range
bounds (run starts, submission/creation, product creation, invoice
issue/payment, incident/interlock/maintenance/reading times). Sections
page with `--limit`/`--offset` and always carry their full `total`, so
raise `--limit` rather than assuming a section is complete. Rates are
basis points (10000 = 100%); oversubscription above 10000 bps means
demand exceeded the award. `--as-of` fixes the judgement instant for
embargo, overdue, and open-interlock minutes, which makes month-end
reports reproducible; without it, today/now is used. An empty or
out-of-range database reports zeros and exits 0 — alert on the figures,
not the exit code. Pipe `--json` into a dashboard or spreadsheet; the
text tables are for reading.

## Backup, restore, and import/export

```bash
astrovault backup create backups/nightly.db        # + nightly.db.meta.json sidecar
astrovault backup list backups
astrovault backup info backups/nightly.db          # verifies size + SHA-256
astrovault backup restore backups/nightly.db --target restored.db
astrovault backup restore --force --yes backups/nightly.db   # over the live --db

astrovault export --output bundle.json             # registries, versioned envelope
astrovault export --entities sites,telescopes      # filtered, to stdout
astrovault export --format csv --entity sites --output sites.csv
astrovault import bundle.json                      # all-or-nothing
astrovault import --dry-run bundle.json            # validate, write nothing
astrovault import --skip-invalid --update-existing bundle.json
astrovault import --format csv --entity sites sites.csv
```

Backup is the full-fidelity copy (every table, including audit and
operational history); restore verifies the sidecar checksum and the
database integrity before atomically replacing the target, so a bad
backup never destroys the original. A bundle carries only the registries
(actors through visitor programs): use it to seed or synchronise another
deployment, not as a backup. Import reports per-row failures with row
numbers; the default rolls the whole file back, `--skip-invalid` commits
the valid rows, and both exit 1 when anything failed or a status had to
downgrade (decided proposals, full programs). Keep backups and bundles on
encrypted storage: they contain investigator contact details.


## Staff, shifts, and handovers

```bash
astrovault staff create op-1 --name "Olive Operator" --email op-1@example.org \
  --role operator --home-site cerro-alto
astrovault staff certify --staff op-1 --certification dome-operations \
  --issued-on 2027-01-01 --expires-on 2027-12-31
astrovault staff expiring --within-days 30     # exit 1 while any expired
astrovault shift set-requirement --site cerro-alto --kind night --min-staff 2
astrovault shift create shift-1 --site cerro-alto --staff op-1 --kind night \
  --starts-at 2027-03-01T20:00:00Z --ends-at 2027-03-02T04:00:00Z
astrovault shift coverage --site cerro-alto --date 2027-03-01  # exit 1 if short
astrovault shift plan --site cerro-alto --from 2027-03-01 --to 2027-03-07 --kind night
astrovault shift apply-plan --site cerro-alto --from 2027-03-01 --to 2027-03-07 --kind night
astrovault oncall at --site cerro-alto         # exit 1 if nobody covers now
astrovault oncall gaps --site cerro-alto --from 2027-03-01T00:00:00Z --to 2027-03-08T00:00:00Z
astrovault swap request swap-1 --shift shift-1 --requested-by op-1 --replacement op-2
astrovault --actor mgr-1 swap approve swap-1   # actor must differ from requester
astrovault handover create ho-1 --site cerro-alto --outgoing op-1 --incoming op-2 \
  --summary "Shutter stiff; flats done"
astrovault handover add-item ho-1 --text "Shutter fault" --severity critical
astrovault handover digest                     # exit 1 over unseen critical items
astrovault nightlog add --site cerro-alto --author op-1 --category weather \
  --text "Seeing 0.8 arcsec" --date 2027-03-01
astrovault site brief cerro-alto --date 2027-03-01  # exit 1 if attention needed
```

Rostering refusals name the clash: the overlapping shift, the actual
rest gap against the member's minimum, the over-length window, or the
missing/expired certification. A member cannot move to on-leave or
departed while holding scheduled or active shifts. Plan before
applying: `shift plan` writes nothing and exits 1 while any date
cannot be filled; `apply-plan` rosters through the same checked
creator, so a roster that moved since planning yields reported
refusals, not forced assignments. Night-log entries cannot be edited
or deleted — append a correction with `--corrects ENTRY_ID` instead.


## Instrument configs, pipeline jobs, and notifications

```bash
astrovault config create cfg-deep --instrument cam-1 --name deep \
  --kind imaging --filter V --binning-x 2 --binning-y 2 --gain 1.25 \
  --default-exposure-seconds 600
astrovault config activate cfg-deep        # retires the incumbent imaging config
astrovault config check cfg-deep --run run-1   # exit 1 if incompatible
astrovault exposure create --run run-1 --target m31 --instrument cam-1 \
  --started-at 2027-03-01T20:05:00Z --config cfg-deep
astrovault job create job-reduce --pipeline reduce --pipeline-version 2.0 --run run-1
astrovault job create job-stack --pipeline stack --pipeline-version 1.0 \
  --run run-1 --depends-on job-reduce
astrovault --actor worker-1 job claim-next     # exit 1 when nothing is unblocked
astrovault --actor worker-1 job heartbeat job-reduce
astrovault --actor worker-1 job succeed job-reduce --output-product red-1
astrovault job graph
astrovault job stale --older-than-minutes 30   # exit 1 while a worker is quiet
astrovault notify list --status pending
astrovault notify dispatch --dry-run --output handoff/mail.txt
astrovault notify dispatch --mark-sent --output handoff/mail-2.txt
astrovault notify scan-overdue --as-of 2027-06-15
astrovault notify scan-run-reminders --within-hours 24
astrovault notify suppress bounced@example.org --reason "hard bounce"
```

Workers are actors: run each worker process with its own `--actor`
(or `ASTROVAULT_ACTOR`) so claims, heartbeats, and failures attribute
correctly; only the claiming worker can heartbeat or finish a job.
A failed job retries with `job retry` until its attempts run out;
raise `--max-attempts` at creation for flaky pipelines. Dispatch is a
handoff, not sending: render with `--dry-run` to inspect, then render
again with `--mark-sent` (a fresh `--output` path each time — handoff
files are never overwritten) and give the file to your mailer. If the
mailer reports a failure, record it with `notify fail ID --reason`
and `notify requeue ID` when the address is fixed. Suppressed
addresses keep receiving nothing until `notify unsuppress`; old
suppressed messages need an explicit requeue. In strict-actor mode
dispatch and suppression need the `admin` group, job commands the
`scheduling` group, and the scans the group of their domain.


## TAC panels, long-term programs, and data rights

```bash
astrovault panel create panel-exo --cycle cycle-2027a --name Exoplanets \
  --chair chair-1 --science-category exoplanets
astrovault panel add-member panel-exo --investigator rev-1
astrovault panel status panel-exo active
astrovault panel declare-conflict panel-exo --investigator rev-1 \
  --institution astro-inst --reason "same institution as the PI"
astrovault assignment auto-assign --panel panel-exo --due-on 2027-03-01 --buffer 1
# exit 1 while any proposal cannot reach min_reviews + buffer
astrovault assignment list --panel panel-exo --status overdue --as-of 2027-03-02
astrovault assignment complete 3        # requires rev-1's review on record
astrovault assignment decline 4 --reason "too busy"   # frees reassignment
astrovault panel recommend panel-exo --proposal prop-1 \
  --recommended-minutes 1500 --rank 1 --rationale "strong science"
astrovault panel finalise-recommendation 1   # quorum: half the panel reviewed
astrovault proposal decide prop-1 accepted --panel panel-exo
astrovault ltp create ltp-1 --pi pi-1 --title Survey --cycles-span 5 \
  --total-requested-hours 200
astrovault proposal link-program prop-2 --program ltp-1
astrovault ltp progress ltp-1
astrovault rights set-policy --cycle cycle-2027a --proprietary-months 12
astrovault rights request-extension --product raw-1 --months 6 --reason thesis
astrovault --actor tac-chair rights approve-extension 1  # segregated actor
astrovault rights releases --as-of 2027-04-01 --within-days 90
```

Form panels before the cycle leaves review, declare conflicts before
auto-assigning, and re-run `assignment auto-assign` after declines —
it tops proposals back up deterministically and assigns nothing when
targets already stand. A product's embargo is fixed at creation from
the cycle policy unless `--proprietary-until` was explicit; changing
the policy never moves existing embargoes, only an approved extension
does, and the approver must differ from the requester.

## Engineering: telemetry, pointing, focus, detectors

```bash
astrovault telemetry create dome-temp --scope-type telescope --scope-code tel-1 \
  --name "Dome temperature" --unit celsius --min-value -20 --max-value 40 \
  --warn-high 25 --crit-high 30 --sampling-seconds 60
astrovault telemetry record --channel dome-temp \
  --recorded-at 2027-03-01T20:00:00Z --value 31   # crit breach: alert opens
astrovault alert list --status open
astrovault alert acknowledge alert-1-crit
astrovault alert engage-interlock alert-1-crit --interlock dome-hold  # explicit
astrovault telemetry ingest readings.csv --skip-invalid  # exit 1 on bad rows
astrovault telemetry stale --as-of 2027-03-01T21:00:00Z  # exit 1 if any stale
astrovault pointing create pm-2 --telescope tel-1 --azimuth-offset 0.001
astrovault pointing observe --model pm-2 --recorded-at 2027-03-01T20:00:00Z \
  --commanded-alt 45 --commanded-az 180 --measured-alt 45.001 --measured-az 180
astrovault pointing report --model pm-2   # exit 1 unless RMS within threshold
astrovault pointing activate pm-2         # supersedes the incumbent atomically
astrovault focus regression --telescope tel-1 --predict-temperature-c 8.5
astrovault detector evaluate det-1        # exit 1 unless criteria pass
astrovault detector accept det-1
astrovault detector drift det-1           # bps vs previous accepted record
astrovault detector snr det-1 --magnitude 15 --exposure-seconds 600
```

A reading outside a channel's valid range is refused and never
stored; a threshold breach is stored `suspect` and dedupes onto the
one unresolved alert per channel and severity, so a flapping sensor
raises its breach count instead of flooding the alert list. Critical
alerts never engage interlocks by themselves — that is always an
explicit operator command. Schedule `telemetry stale` and
`alert list --status open` in monitoring; both are safe to poll, and
`metrics`/`health` carry the same counts in their `engineering`
summary. Pointing drafts are tested with observations before
activation; superseded models take no new observations but can be
re-activated to roll back.

## Surveys, transients, and target-of-opportunity follow-up

```bash
astrovault survey-field create field-1 --name "Deep Field" --ra 12:00:00 \
  --dec=-30:00:00 --radius-arcmin 30.5 --priority 2
astrovault survey create survey-1 --field field-1 --telescope tel-1 \
  --instrument cam-1 --cadence-hours 24 --visits-planned 30 \
  --starts-on 2027-03-01 --ends-on 2027-04-15
astrovault survey status survey-1 active
astrovault survey generate-visits survey-1 --starts-at 2027-03-01T20:00:00Z
# exit 1 listing any maintenance/window conflicts; re-running is a no-op
astrovault survey compliance survey-1   # exit 1 while non-compliant
astrovault transient create evt-1 --source gamma-ray-burst \
  --discovered-at 2027-03-01T20:00:00Z --ra 06:00:00 --dec=+10:00:00 \
  --magnitude 15 --uncertainty-arcmin 5.0
astrovault transient score evt-1
astrovault followup create fu-1 --event evt-1 --telescope tel-1 \
  --allocation 1 --requested-minutes 60 --expires-at 2027-03-05T00:00:00Z
astrovault --actor approver followup approve fu-1   # segregated approver
astrovault followup schedule fu-1 --run run-fu \
  --starts-at 2027-03-02T20:00:00Z --observer pi-1
astrovault followup report   # exit 1 while expired requests pend
```

Generation is deterministic on the program's anchor grid: extend a
schedule by generating from a later grid instant, never by editing
visits. Maintenance conflicts are reported, not silently skipped —
resolve the window or accept the gap, then re-run generation to fill
the slot. Follow-up scheduling always charges an allocation (there is
no uncharged ToO pool). Interrupting a run for an approved follow-up
(`followup interrupt fu-1 --run run-1 --actual-minutes 30 --reason ...`)
requires the safety permission group in strict mode; the interrupted
run consumes only its actual minutes, its PI is notified, and the
follow-up can then schedule into the freed window. Poll
`followup list --expired-only` and `metrics` (the `surveys` summary)
for stale ToO requests.

## Grants, budgets, and partner agreements

```bash
astrovault funding create nsf-like --name Foundation --kind foundation \
  --contact-email grants@example.org
astrovault grant create grant-1 --source nsf-like --title Survey \
  --pi pi-1 --institution astro-inst --total 12000.00 \
  --starts-on 2027-01-01 --ends-on 2027-12-31 --overhead-bps 1000
astrovault grant budget-add grant-1 --category personnel --allocated 6000.00
astrovault grant budget-add grant-1 --category overhead --allocated 1200.00
astrovault grant status grant-1 active
astrovault expenditure create exp-1 --grant grant-1 --category personnel \
  --amount 3000.00 --spent-on 2027-06-15 --payee Payroll \
  --description Salary
astrovault --actor finance-lead expenditure approve exp-1  # segregated
astrovault grant burn-rate grant-1 --as-of 2027-07-01  # exit 1 at risk
astrovault milestone create ms-1 --grant grant-1 --title Release \
  --due-on 2027-06-30
astrovault milestone overdue --as-of 2027-07-01  # exit 1 while any stand
astrovault agreement create agree-1 --institution astro-inst \
  --kind facility-access --starts-on 2027-01-01 --ends-on 2027-12-31 \
  --guaranteed-minutes-per-cycle 900
astrovault agreement status agree-1 active
astrovault agreement compliance agree-1  # exit 1 on guaranteed shortfall
```

Budget lines sum to at most the award; the overhead line must equal
the overhead rate applied to the total. Only approved/reimbursed
expenditures count against a category — recorded ones are pending —
and approval (by someone other than the recorder) is where the cap
bites, so queue competing claims and decide them in order. Spending
outside the grant period needs `--period-override-reason` and is
audited. Poll `grant burn-rate`, `grant forecast`, `milestone
overdue`, `agreement compliance`, `agreement expiring`, and
`expenditure pending` in monitoring: each exits 1 while its
condition stands (over-budget risk, forecast overrun, overdue
milestones, guaranteed shortfall, an agreement ending in the window,
stale undecided spending) and prints the full report. The summary
commands (`funding summary`, `grant summary`, `expenditure summary`,
`agreement summary`, `milestone summary`) are the read-only portfolio
glance for finance reviews. Completing a grant over
unaccepted milestones needs `--override-reason`, which is stored and
audited. In strict mode these mutations need the `billing` role.

## Data releases and citizen science

```bash
astrovault release create dr1 --name "Data Release One" --version-label DR1 \
  --doi 10.12345/astrovault.dr1
astrovault release add-item dr1 --product prod-a   # validated/archived only
astrovault release freeze dr1                      # item set locked
astrovault release publish dr1 --published-on 2027-02-01
# exit 1 listing embargoed items while any embargo runs past the date
astrovault release manifest dr1
astrovault release verify dr1                      # exit 1 on tampering
astrovault classify-project create galaxies --name "Galaxy Zoo" \
  --source-description "DR1 cutouts" --question "What shape?" \
  --option spiral=Spiral --option elliptical --option irregular \
  --retirement-count 3 --consensus-threshold-bps 6667
astrovault classify-project status galaxies active
astrovault subject create subj-1 --project galaxies --image images/subj-1.png
astrovault subject create gold-1 --project galaxies --image images/gold-1.png \
  --gold --gold-answer spiral
astrovault classification record --subject subj-1 --classifier vol-1 --answer spiral
astrovault classification import votes.csv --skip-invalid  # exit 1 on row failures
astrovault subject expert-queue                    # retired without consensus
astrovault --actor expert-1 subject expert-verdict subj-1 --answer spiral
astrovault classify-project progress galaxies
astrovault classification leaderboard
astrovault classification weight-suggestions       # report only, never automatic
```

Publish on or after the day every item's embargo has passed; the
refusal names each embargoed product and its `proprietary_until`, so
re-run with a later `--published-on` or wait. Verify published
releases in monitoring: `release verify` exits 1 if a product
checksum or size changed after publication. Classifier identifiers
are public handles (they appear in leaderboards) — never use email
addresses. Weight suggestions follow the documented gold-accuracy
rule; apply one by recording that classifier's future votes with
`--weight`, past votes keep theirs. In strict mode these mutations
need `registry-write` (bulk import needs `import`).

## Preservation, fixity, and media migration

```bash
astrovault preservation create pol-1 --name Standard \
  --fixity-interval-days 30 --media-refresh-years 5 --copies-required 3
astrovault preservation assign --product raw-1 --policy pol-1
astrovault copy register --product raw-1 --location disk-1 --role replica
astrovault copy register --product raw-1 --location off-1 --role offsite
astrovault preservation compliance            # exit 1 while non-compliant
astrovault fixity audit audit-2027-01 --policy pol-1
astrovault fixity audit audit-files --policy pol-1 --root /srv/archive
# exit 1 on any mismatch/missing; --all checks copies not yet due
astrovault preservation refresh-due --policy pol-1
# exit 1 while a due location still holds copies
astrovault --actor planner media-migration plan mig-1 \
  --from tape-1 --to disk-2 --policy pol-1
astrovault --actor executor media-migration execute mig-1
# segregated from the planner; exit 1 if it fails part-way, re-run to resume
```

Copies beyond the primary consume real capacity at their location;
registering one refuses when the destination cannot hold it, and
withdrawing a product removes every copy and frees every location.
Run `preservation compliance` and a metadata `fixity audit` from cron
and alert on exit 1; run file-mode audits (`--root`) on the host that
holds the files, where each product's `file_path` resolves under the
root. A failed media migration keeps its progress: fix the cause
(free or expand destination capacity, remove a clashing copy) and
re-run `execute` — already-moved copies are never moved twice. In
strict mode these mutations need `registry-write`.

## Facilities: enclosures, power, cooling, network, readiness

```bash
astrovault enclosure create dome-1 --site cerro-alto --telescope tel-1 \
  --kind dome --slew-rate-milli-deg-per-sec 1000
astrovault enclosure close dome-1 --at 2027-03-01T19:30:00Z
astrovault enclosure open dome-1 --at 2027-03-01T20:00:00Z \
  --azimuth-milli-deg 180000   # refused while an interlock is engaged
                               # or conditions are unsafe; close never is
astrovault enclosure rotate dome-1 --at 2027-03-01T20:05:00Z \
  --azimuth-milli-deg 190000
astrovault power create grid-1 --site cerro-alto --kind grid --capacity-watts 3000
astrovault power reading --system grid-1 --recorded-at 2027-03-01T20:00:00Z \
  --load-watts 2000 --voltage-tenths 2300 --frequency-milli-hz 50000
astrovault power load             # exit 1 while any system is overloaded
astrovault power outage-create out-1 --site cerro-alto \
  --started-at 2027-03-01T21:00:00Z --cause grid-failure --system grid-1
astrovault power outage-end out-1 --ended-at 2027-03-01T22:30:00Z
astrovault cooling create hvac-1 --site cerro-alto --kind hvac --setpoint-c 18.0
astrovault cooling reading --system hvac-1 \
  --recorded-at 2027-03-01T20:00:00Z --temperature-c 18.5
astrovault cooling deviation      # exit 1 while out of band in range
astrovault network create link-1 --site cerro-alto --provider AndesNet \
  --bandwidth-mbps 1000
astrovault network check --link link-1 --checked-at 2027-03-01T20:00:00Z \
  --result ok --latency-milli-ms 12000 --packet-loss-bps 0 \
  --throughput-mbps 900
astrovault network sla            # exit 1 below target or with no checks
astrovault network transfer-queue --link link-1 --product raw-1 --product raw-2
astrovault facility readiness --site cerro-alto   # exit 1 while not ready
astrovault facility report                        # every site, same contract
```

Record readings and checks from your monitoring cron; Astrovault stores
and judges them, it does not poll hardware. Run `facility report`
before the night and alert on exit 1 — the reasons name the blocking
system (`power_overloaded:grid-1`, `conditions_unknown`, …), while
warnings (a redundant system in maintenance, cooling or network not
configured) do not block. Unknown conditions block readiness even
though they do not block a run start: a go/no-go answer must not
guess. In strict mode enclosure mutations need `safety`, the rest
`registry-write`.

## Optics: mirrors, cleanings, image quality, throughput

```bash
astrovault mirror create m1-primary --telescope tel-1 --role primary \
  --diameter-m 2.2 --substrate zerodur --coating aluminium \
  --coated-on 2027-01-15 --reflectivity-bps 9200
astrovault mirror install m1-primary --at 2027-02-01T10:00:00Z
astrovault mirror clean m1-primary --cleaned-at 2027-03-01T18:00:00Z \
  --method co2-snow --before-bps 9000 --after-bps 9125
astrovault mirror inspect m1-primary --at 2027-03-02T10:00:00Z \
  --reflectivity-bps 9100        # variance vs the model rides along
astrovault mirror predict m1-primary --on 2027-09-01
astrovault mirror recoat-due --horizon-days 90   # exit 1 while any due
astrovault mirror train --telescope tel-1        # exit 1 while weak
astrovault cleaning effectiveness                # worst mean gain first
astrovault mirror remove m1-primary --at 2027-09-05T10:00:00Z
astrovault mirror coat m1-primary --at 2027-09-06T10:00:00Z   # to coating
astrovault mirror coat m1-primary --at 2027-09-20T10:00:00Z \
  --coating protected-silver --reflectivity-bps 9600       # completed
astrovault iq record --site cerro-alto --recorded-at 2027-03-01T20:00:00Z \
  --source dimm --seeing 0.8 --sky-brightness 21.5 --extinction 0.15
astrovault iq summary --site cerro-alto --night 2027-03-01
astrovault iq nights --site cerro-alto --from 2027-03-01 --to 2027-03-31
astrovault throughput record --instrument cam-1 --filter V \
  --measured-on 2027-02-15 --throughput-bps 5000 --zeropoint 19.25 \
  --extinction 0.15
astrovault throughput trend         # exit 1 while a decline bites
astrovault throughput exposure --instrument cam-1 --filter V \
  --magnitude 20 --target-snr 10 --sky-brightness 21.5 \
  --pixel-scale 0.5 --airmass 1.2
```

Run `mirror recoat-due --horizon-days 90` in the quarterly planning
cron and alert on exit 1: the records are the due mirrors, worst
predicted reflectivity first, each with its exact due date. Record a
cleaning with both measurements every time — the gain and the
before-variance against the degradation model are how a coating that
is aging faster than its declared rate shows up; `cleaning
effectiveness` ranks mirrors by mean gain so a method or coating
that has stopped helping is visible before the recoat decision,
and `mirror train` names the weakest installed mirror, whose
recoat buys back the most combined reflectivity. Feed `iq record`
from the DIMM/monitor cron at the same instants as environmental
readings so the nightly seeing/wind correlation has pairs to judge.
Throughput measurements belong on the photometric-night checklist;
`throughput trend` exit 1 means an instrument/filter pair lost more
than the tolerance since its previous measurement. In strict mode
optics mutations need `registry-write`.

## Publications, acknowledgements, and impact

```bash
astrovault publication create pub-1 --title "Exoplanet transits" \
  --kind journal-article --journal "Journal of Examples" \
  --doi 10.12345/example.1 --drafted-on 2027-01-10
astrovault publication add-author pub-1 --investigator pi-1 --corresponding
astrovault publication add-author pub-1 --external-name "Doe, Jane"
astrovault publication status pub-1 submitted --on 2027-02-01
astrovault publication status pub-1 accepted --on 2027-05-01
astrovault publication status pub-1 published --on 2027-08-01
astrovault publication record-citations pub-1 --count 25 --source ads \
  --at 2027-09-01T00:00:00Z
astrovault publication link-proposal pub-1 --proposal prop-1
astrovault publication link-grant pub-1 --grant grant-1
astrovault publication acknowledgement pub-1   # exit 1 while links missing
astrovault publication impact
astrovault publication time-to-publication
astrovault publication unpublished --older-than-months 36  # exit 1 while any
astrovault bibliography export > bibliography.bib
astrovault bibliography import refs.bib --dry-run
astrovault bibliography import refs.bib --skip-invalid  # exit 1 on failures
```

Register the publication when drafting starts, not when it appears:
the stage dates are the time-to-publication evidence, and a paper
registered at publication has no honest submitted date. Link the
proposal and grant before submission so the generated acknowledgement
is the one that goes into the manuscript; exit 1 from
`acknowledgement` names the missing link kind. Refresh citation
snapshots from one declared source per paper where possible — a
falling count needs its correction reason, which is the audit trail
for index merges. Run `publication unpublished` in the quarterly
reporting cron and chase the oldest allocations first; a draft linked
to the proposal does not clear it, only an accepted or published
paper does. Export the bibliography for the annual report rather than
maintaining a parallel .bib file, and import external bibliographies
with `--dry-run` first so duplicate DOIs surface before anything
commits. In strict mode publication mutations need `registry-write`
and bibliography import needs `import`.

## Virtual Observatory data access

```bash
astrovault vo tables
astrovault vo columns products
astrovault vo cone --ra 10.68 --dec 41.27 --radius-deg 2 --format votable
astrovault vo query "SELECT code, magnitude FROM targets \
  WHERE magnitude < 10 ORDER BY magnitude" --format csv
astrovault vo query "SELECT code FROM products" --as-of 2028-01-01
astrovault vo save-query bright --name Bright \
  --adql "SELECT code FROM targets WHERE magnitude < 5" \
  --visibility public
astrovault vo list-queries
astrovault vo run-saved bright --output bright.vot --format votable
```

The VO views are the public face of the archive: a product appears
only once validated or archived and past its proprietary embargo,
so check `vo tables` visible counts after an embargo horizon
passes rather than assuming a release went out. Use `--as-of` to
preview what becomes public on a future date before announcing it.
A query that exits 1 was truncated at `--max-rows` — narrow it or
raise the cap deliberately (maximum 10000); the export file itself
records truncation in a VOTable `INFO` element. Saved queries are
private by default; share with `--visibility public` only when the
query text itself is fit for every actor to read, and remember
`run-saved` needs an actor because it records the run. There is no
TAP server to monitor: schedule `vo query --output` from cron when
a downstream catalogue needs a periodic VOTable drop. In strict
mode saved-query mutations need `registry-write`.

## Exoplanet follow-up

```bash
astrovault candidate create hd1-b --target hd1 --name "HD 1 b" \
  --period-days 2.5 --epoch-days 2461465.666667 \
  --duration-minutes 180 --depth-ppm 10000
astrovault transit predict hd1-b --from 2027-03-01 --to 2027-03-31
astrovault transit observable hd1-b --site cerro-alto \
  --from 2027-03-01 --to 2027-03-31 --min-coverage-bps 5000
astrovault candidate priority --site cerro-alto --instrument cam-1
astrovault transit record --candidate hd1-b --cycle 12 \
  --observed-centre-days 2461495.669167 --observer pi-1
astrovault transit oc hd1-b
astrovault transit refine hd1-b
astrovault transit apply-refinement hd1-b --notes "March centres"
astrovault rv record --target hd1 --at 2027-03-01T04:00:00Z \
  --velocity-m-s -12.5 --uncertainty-m-s 0.8 --instrument spec-1
astrovault rv periodogram --target hd1 --min-period-days 1 --max-period-days 100
astrovault rv phase --target hd1 --period-days 2.5
```

Plan follow-up from `candidate priority`: it ranks by the next
observable transit at the site, coverage, and a depth-SNR
estimate from the latest throughput measurement, and exits 1
while any candidate has no window in the horizon or no SNR
estimate (unmeasured throughput, unknown target magnitude) — the
reasons ride in the payload. Predicted centres are on a BJD-like
day count treated as UTC with no barycentric correction, so pad
real observing windows by the reported uncertainty padding and
allow minutes for the time-scale difference on real targets.
Record every attempted window, including `not-detected` and
`inconclusive` ones; only detected/partial centres enter the
O-C refinement. Apply a refinement only after reading
`transit refine` and the O-C RMS — the fit does no outlier
rejection, so one bad centre pulls the ephemeris, and the
version history (`transit ephemeris`) is how you show what
changed. Periodogram false-alarm figures are approximate
orderings, not calibrated probabilities; confirm a peak by
phase-folding it and by checking aliases against the sampling.
In strict mode candidate mutations need `registry-write` and
transit/RV recording needs `scheduling`.

## Spectroscopy calibration

```bash
astrovault lamp create thar-1 --instrument spec-1 --type ThAr \
  --lifetime-hours 100 --status installed --installed-on 2027-01-15
astrovault lamp seed-lines --type ThAr
astrovault lamp usage-record thar-1 --at 2027-03-01T19:00:00Z --minutes 30
astrovault wavesol fit ws-2027-03-01 --instrument spec-1 --lamp thar-1 \
  --degree 2 --match 512000@41 --match 1024000@57 --match 2048000@73
astrovault wavesol drift ws-2027-03-01 --tolerance-milli-angstrom 100
astrovault wavesol activate ws-2027-03-01
astrovault wavesol apply ws-2027-03-01 --pixel 1234.5
astrovault feature record --target hd1 --instrument spec-1 \
  --at 2027-03-01T21:00:00Z --wavelength-angstrom 5001 \
  --rest-wavelength-angstrom 5000 --kind emission --element '[O III]'
astrovault feature identify --wavelength-angstrom 7219.101 \
  --assumed-redshift-micro 100000
astrovault feature redshift --target hd1
astrovault feature record-rv 1 --uncertainty-m-s 25
```

Log lamp usage as you strike arcs; the near-lifetime flag (90%
of rating) in `lamp show` and the `spectroscopy` metrics block
is the ordering signal, and a lamp may run past its rating —
the record reports it instead of refusing the log. Seed only
the lamp types you run; reference wavelengths are standard air
values with approximate intensities, so check a fit's residuals
(`wavesol matches`) against your lamp atlas before trusting a
solution for publication, and add atlas lines as custom lines
where the declared catalogue is thin (the thorium blue forest
is deliberately not catalogued). Fit matches state milli-pixels
so centroids keep their fraction; cite catalogue lines with
`PIXEL_MILLI@LINE_ID` when you can, because the citation is
snapshotted and the lamp-type check catches the classic
neon-against-argon misidentification. Read `wavesol drift`
before activating: exit 1 means the candidate moved beyond
tolerance from the solution the night's science used, which is
either a real flexure/temperature shift to investigate or a
misidentified line pulling the fit (the fit does no outlier
rejection; the residuals show it). Rollback is re-activating
the superseded solution. Feature redshifts group by exact
median; an outlier flag is a misidentification to fix, not a
point to delete quietly. Doppler velocities are
non-relativistic and say so; at galaxy redshifts use the
redshift, not the velocity. In strict mode lamp registry work
needs `registry-write`, and usage logging, wavesol, and
feature mutations need `scheduling`.

## Photometry and light curves

```bash
astrovault photometry comp-add --target var-1 --comp comp-1 --filter V \
  --known-magnitude 10.000
astrovault photometry ingest points-2027-03-01.csv
astrovault photometry calibrate --target var-1 --filter V \
  --instrument cam-1 --night 2027-03-01
astrovault standard-star create std-a --target std-1 --status active
astrovault standard-star magnitude-add --standard std-a --filter V \
  --magnitude 9.000
astrovault standard-star zero-point --filter V --instrument cam-1 \
  --night 2027-03-01
astrovault standard-star extinction --filter V --instrument cam-1 \
  --night 2027-03-01
astrovault lightcurve stats --target var-1 --filter V
astrovault lightcurve period --target var-1 --filter V \
  --min-period-days 0.5 --max-period-days 10
astrovault lightcurve classify --target var-1 --filter V
astrovault lightcurve eclipse-oc --target var-1 --period-days 2.5 \
  --epoch-at 2027-03-01T00:00:00Z
```

Record airmass on standard-star points or the extinction fit
cannot use them; the payload counts points excluded for missing
airmass. Calibrate differentially only on nights the comparison
stars were actually measured -- exit 1 with uncalibrated points
is the tool refusing to invent an offset, and the fix is
observing the comparisons, not overriding. Retire a standard
the moment it is suspected variable: retired standards anchor
nothing, and re-vetting re-enters through `candidate`. The
classification suggestion is triage, not a catalogue entry;
read its reason codes and fold the candidate period before
believing `eclipsing`. Eclipse refinement suggests, never
applies: adopt a new ephemeris deliberately, and keep primary
and secondary minima in separate fits. In strict mode
photometry and eclipse recording need `scheduling`;
standard-star catalogue work needs `registry-write`.

## Astrometry and positions

```bash
astrovault astrometry create sol-2027-03-01 --reference-catalogue Gaia-DR3 \
  --centre-ra-deg 150 --centre-dec-deg -30 \
  --reference-pixel-x 2048.5 --reference-pixel-y 2048.5 \
  --plate-scale 0.25 --rotation 0 --rms 0.05 --matched-stars 120 \
  --image-width 4096 --image-height 4096 --exposure-id 42
astrovault astrometry footprint sol-2027-03-01
astrovault astrometry activate sol-2027-03-01
astrovault position record --target pm-1 --epoch 2027.2 \
  --ra-offset 0.31 --dec-offset -0.14 --uncertainty 0.01 \
  --instrument cam-1 --method centroid --solution sol-2027-03-01
astrovault position pm-fit --target pm-1
astrovault position parallax-fit --target pm-1
astrovault position predict --target pm-1 --epoch 2030
astrovault crossmatch targets --left-catalogue field-a \
  --right-catalogue field-b --radius 5
astrovault astrometry convert --from equatorial --to galactic \
  --lon-deg 266.405 --lat-deg -28.936
astrovault astrometry precess --ra-deg 150 --dec-deg -30 --to-epoch 2050
```

Inspect a draft's footprint and RMS before activating: activation
supersedes the incumbent for that exposure immediately, and
rollback is re-activating the superseded solution, so a bad
activation is recoverable but never invisible. Record positions
against the solution they were measured through, even after it
is superseded -- the citation is provenance. A proper-motion fit
exiting 1 has outliers beyond three times their stated
uncertainty: investigate or condemn the point with
`position update --quality rejected`; the fit itself rejects
nothing. Parallax needs epochs spread across seasons -- the same
month every year cannot separate parallax from proper motion and
the fit will say so -- and its Earth is a circular orbit opposite
the approximate Sun, so treat milli-arcsecond results as triage,
not catalogue values. Cross-match ambiguity exits 1 with every
candidate and separation listed; resolve it by narrowing the
radius or by science judgement, never by expecting a silent
tie-break. In strict mode astrometry and position mutations need
`scheduling`.

## Minor planets and occultations

```bash
astrovault minor-planet create eros --designation "433 Eros" --name Eros \
  --status numbered --semi-major-axis 1.458 --eccentricity 0.223 \
  --inclination 10.83 --node 304.3 --perihelion 178.9 \
  --mean-anomaly 20 --epoch 2027 --h-magnitude 11.16
astrovault minor-planet position eros --at 2027-03-01T00:00:00Z --site cerro-alto
astrovault minor-planet ephemeris eros --from-date 2027-01-01 \
  --to-date 2027-12-31 --step-days 7 --site cerro-alto
astrovault occultation create occ-2027-03-01 --minor-planet eros \
  --target star-1 --predicted-at 2027-03-01T00:00:00Z \
  --shadow-width-km 100 --shadow-velocity 10 --probability 75
astrovault occultation report --event occ-2027-03-01 --site cerro-alto \
  --observer Ana --outcome positive --cross-track-offset-km 0 \
  --disappearance-at 2027-02-28T23:59:55Z \
  --reappearance-at 2027-03-01T00:00:05Z
astrovault occultation report --event occ-2027-03-01 --site cerro-alto \
  --observer Cid --outcome negative --cross-track-offset-km 80
astrovault occultation chord-fit occ-2027-03-01
```

Positions are planning-grade: Keplerian elements as stored,
a circular 1 AU Earth opposite the approximate Sun, no
perturbations, light-time, or aberration, and magnitude
`H + 5*log10(r*delta)` with no phase function -- good for
finding charts and recovery searches, not for shadow-path
prediction, which is why occultation events record external
predictions instead of deriving them. A lost object's
position and ephemeris still compute but exit 1, as does an
ephemeris with no observable row from the named site.
Correct elements as a complete set when a better orbit
solution lands; the audit trail keeps the previous solution
visible. Report timings to exact seconds -- sub-second
input is refused, never truncated -- and state each
station's cross-track offset from the predicted centreline,
because the chord fit believes it. One positive report
marks the event observed; declare `missed` yourself when
the campaign as a whole saw nothing, since a single negative
station proves only its own sky. `chord-fit` exits 1 while
fewer than two positive chords stand or a negative station
falls inside the fitted circle; read the residual RMS
beside the diameter before quoting either. In strict mode
minor-planet catalogue work needs `registry-write`;
occultation events and reports need `scheduling`.

## Alert streams and microlensing

```bash
astrovault alert-stream create ogle-feed --name OGLE --source survey \
  --format json-lines --min-score-bps 5000 \
  --galactic-latitude-min-deg 5 --auto-promote
astrovault alert ingest --stream ogle-feed feed.jsonl
astrovault alert packet-list --stream ogle-feed --status new
astrovault alert triage 42
astrovault alert promote 42 --transient tr-42
astrovault microlensing create ml-1 --ra-deg 266.405 --dec-deg -28.936 \
  --t0 61000 --u0 0.2 --te-days 20 --source-magnitude 18 --blend 10
astrovault microlensing predict ml-1 --mjd 61000
astrovault microlensing threshold ml-1 --threshold-magnitude 17.5
astrovault microlensing observe ml-1 --point 123
astrovault microlensing residuals ml-1
astrovault microlensing refit ml-1 --apply
astrovault microlensing priority
astrovault microlensing followup ml-1 --followup-code fu-1 \
  --telescope tel-1 --requested-minutes 120 \
  --expires-at 2027-03-05T00:00:00Z
```

Declare a stream before ingesting from it: the declaration is
the filter policy, and packets arriving on a paused or retired
stream are refused. Duplicates are stored and counted, never
dropped -- a rising duplicate count is feed behaviour to take
up with the provider, and `packet-list --status duplicate`
shows what each copy duplicated. With `--auto-promote` a
passing packet becomes a transient immediately and a failing
one is rejected with reason codes on the row; without it,
packets wait as `new` for `alert triage`. Changing rules does
not re-judge stored packets: triage and promotion evaluate
against the current declaration when you run them. Ingest
exits 1 on row failures (the shared contract); duplicates do
not fail a file.

Microlensing parameters are a stated fit, not a measurement
the system derives: record the survey's t0/u0/tE, link your
photometry points with `observe`, and read `residuals` before
believing the peak -- five-sigma anomalies exit 1 and are
often the interesting part (a planet or binary source), so
investigate before condemning points. `refit` without
`--apply` only reports; the search is local to the stated
solution, so a badly wrong starting t0 needs a corrected
statement, not a wider search. `priority` ranks live events
for tonight; `followup` creates the ordinary ToO request
(segregated approval still applies) and links a transient
when the event has none. In strict mode stream declaration
needs `registry-write`, packet record/ingest `import`, and
triage, promotion, and microlensing actions `scheduling`.

## Radio interferometry

```bash
astrovault antenna create ant-a --site cerro-alto --name A \
  --mount alt-az --diameter-m 25
astrovault antenna create ant-b --site cerro-alto --name B \
  --mount alt-az --diameter-m 25 --east-m 300
astrovault array create array-1 --name Compact
astrovault array add-antenna array-1 --antenna ant-a
astrovault array add-antenna array-1 --antenna ant-b
astrovault array baselines array-1
astrovault array uv-coverage array-1 --declination-deg -30.2 \
  --frequency-mhz 1420.406 --ha-start-hours -2 \
  --ha-end-hours 2 --ha-step-hours 0.5
astrovault radio create obs-1 --array array-1 --target m31 \
  --frequency-mhz 1420.406 --bandwidth-mhz 100 --sefd-jy 100 \
  --integration-minutes 60 --starts-at 2027-03-01T20:00:00Z \
  --ends-at 2027-03-01T22:00:00Z
astrovault radio sensitivity --sefd-jy 100 --bandwidth-mhz 100 \
  --integration-minutes 60 --target-rms-micro-jy 100
astrovault radio line --rest-frequency-mhz 1420.406 \
  --observed-frequency-mhz 1418.984 --channel-width-mhz 0.1
astrovault radio rfi-record --site cerro-alto \
  --starts-at 2027-03-01T21:00:00Z \
  --ends-at 2027-03-01T21:30:00Z --frequency-min-mhz 1400 \
  --frequency-max-mhz 1450 --strength-db 12.5 --source satellite
astrovault radio rfi-check
astrovault radio rfi-mitigate 1
```

Survey positions before believing baselines: an antenna stated
at the frame origin contributes zero-length baselines to other
origin dishes, and the reports show exactly that rather than
inventing an offset. Keep every member's position in the one
common frame the array surveyed in, especially when dishes
stand at different sites, and state `--latitude-deg` for
multi-site uv coverage. A snapshot (one hour angle) and a
synthesis (a range) are named in the payload; compare filling
factors only at the same grid size, and read the beam as the
longest-baseline diffraction scale, not an imaging guarantee.
Run `radio rfi-check` before scheduling a block: it exits 1
while any observation overlaps open interference in time and
frequency, naming the events, and mitigated events stop
flagging until reopened. In strict mode antenna and array
declaration needs `registry-write`; radio observing and RFI
handling need `scheduling`.

## Adaptive optics and laser guide stars

```bash
astrovault ao create ao-1 --telescope tel-1 --instrument cam-1 \
  --name "AO One" --actuators 1000 --wfs-kind shack-hartmann \
  --loop-rate-hz 500
astrovault guide-star create lgs-1 --kind laser --name "Sodium Laser" \
  --system ao-1 --power-w 22.5
astrovault guide-star create ngs-1 --kind natural --name "Guide One" \
  --target m31 --magnitude 8.25
astrovault ao performance-record --system ao-1 \
  --recorded-at 2027-03-01T21:00:00Z --strehl-percent 60 \
  --residual-rms-nm 150 --seeing-arcsec 0.8 \
  --guide-star-magnitude 12.5 --loop-closed --wavelength-nm 1650
astrovault ao predict --residual-rms-nm 150 --wavelength-nm 1650
astrovault ao required-residual --target-strehl-percent 50 \
  --wavelength-nm 1650
astrovault ao fitting --reference-fitting-nm 200 \
  --reference-actuators 100 --actuators 400 --wavelength-nm 1650
astrovault ao budget-create budget-1 --system ao-1 \
  --name "Design budget" --fitting-nm 30 --temporal-nm 40 \
  --measurement-nm 0 --aliasing-nm 0 --anisoplanatism-nm 0
astrovault ao budget-compare budget-1 --wavelength-nm 1650
# exit 1 while the latest measured residual is over budget
astrovault ao session-create sess-1 --system ao-1 \
  --starts-at 2027-03-01T20:30:00Z \
  --ends-at 2027-03-01T23:30:00Z \
  --guide-star lgs-1 --guide-star-kind laser
astrovault laser shutter-open --guide-star lgs-1 \
  --at 2027-03-01T20:55:00Z --reason "night start"
astrovault laser avoidance-create --site cerro-alto \
  --starts-at 2027-03-01T21:30:00Z \
  --ends-at 2027-03-01T22:00:00Z --reason "scheduled overflight"
astrovault laser propagation-create --guide-star lgs-1 \
  --starts-at 2027-03-01T21:00:00Z \
  --ends-at 2027-03-01T22:30:00Z
astrovault laser check --guide-star lgs-1 \
  --starts-at 2027-03-01T21:00:00Z \
  --ends-at 2027-03-01T22:30:00Z
# exit 1 listing every blocker; here the avoidance window blocks
astrovault laser propagation-approve 1
# approver must differ from the requester
astrovault laser propagate 1
# refused until every blocker clears; then minutes accumulate
astrovault laser log --guide-star lgs-1
astrovault ao summary ao-1
```

Declare the instrument link only while the instrument is
mounted on the system's telescope; mount first, declare
second. Record seeing and guide-star magnitude on every
performance row -- they are the context that makes Strehl
comparable between nights and targets -- and state the
wavelength when the row has one, so the Maréchal prediction
and delta ride beside the measurement. Read the reliability
flag before quoting a predicted Strehl: beyond a fifth of the
wavelength the approximation is a planning figure, not a
measurement. Run `laser check` during planning, not at the
moment of propagation: it reports every blocker together --
shutter, avoidance, interlocks, conditions, statuses -- so
fixes proceed in parallel. Unknown conditions warn without
blocking; unsafe conditions block. In strict mode AO and
guide-star declaration needs `registry-write`, performance
and sessions need `scheduling`, and every laser command needs
`safety`.

## Multi-messenger gravitational-wave follow-up

```bash
astrovault gw create gw-1 --external-id S270301a \
  --detected-at 2027-03-01T19:00:00Z \
  --false-alarm-rate-per-year 0.01 --network-snr 12.5 \
  --distance-mpc 40 --distance-uncertainty-mpc 8 \
  --prob-bns-percent 90 --prob-terrestrial-percent 5 \
  --has-remnant-percent 80 --localisation-area-sq-deg 120.5
astrovault skymap create tile-a --event gw-1 --ra-deg 180 \
  --dec-deg=-20 --radius-deg 1 --probability-percent 30
astrovault skymap coverage --event gw-1
# exit 1 while the 90 percent credible region cannot be stated
astrovault skymap plan --event gw-1 --telescope tel-1 \
  --at 2027-03-02T05:00:00Z --fov-radius-deg 3
# exit 1 while covered probability is below the plan target
astrovault counterpart create cp-1 --event gw-1 --transient tr-1 \
  --detected-at 2027-03-01T21:00:00Z --offset-arcmin 20 \
  --host-galaxy NGC4993 --host-distance-mpc 42 \
  --fading-mag-per-day 0.6
astrovault counterpart vet cp-1
# exit 1 while the candidate is rejected or scores below 500
astrovault gw campaign-create camp-1 --event gw-1 --name Response
astrovault gw campaign-assign camp-1 --telescope tel-1
astrovault gw campaign-link-run camp-1 --run run-1 --tile tile-a
astrovault gw campaign-coverage camp-1
# exit 1 while covered probability is below the campaign target
astrovault gw summary gw-1
```

Declare tiles as the tiling program states them; supersede the
old map's tiles when a revised localisation arrives instead of
editing history. Read the unmapped residual beside every
credible region -- a map claiming 60 percent is a different
follow-up problem than one claiming 99. Re-plan as the sky
turns: observability is judged at the plan instant. Name the
tile on linked runs whenever the pointing is known; the
run-target inference is the fallback, not the record. In
strict mode event, tile, candidate, and campaign declaration
needs `registry-write`; assignment and run linking need
`scheduling`.
