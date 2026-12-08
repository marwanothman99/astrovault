# Architecture

Astrovault is layered so each rule has exactly one home:

1. **Declarations** (`vocab_registry.py`,
   `vocab_operations.py`, `vocab_coordination.py`,
   `vocab_engineering.py`, `vocab_funding_releases.py`) —
   closed vocabularies split at subsystem seams: statuses,
   kinds, mount types, and allowed state transitions. Domain validation and
   CLI choices both read these tuples, so they cannot drift.
2. **Store** (`store.py`, `schema.py`, `schema_migrations_*.py`) — SQLite
   connection, append-only migrations (data split into one module per era
   so no file grows without bound), transactions, and the audit write. The database file is kept
   at `0600` (a pre-existing file with looser permissions is tightened on
   open, sidecars included); foreign keys are on; WAL mode with a busy
   timeout.
3. **Domain** (`sites.py`, `telescopes.py`, `instruments.py`, `people.py`,
   `cycles.py`, `proposals.py`, `reviews.py`, `allocations.py`,
   `targets.py`, `coordinates.py`, `runs.py`, `run_lifecycle.py`,
   `run_targets.py`, `schedule.py`, `calibration_plans.py`,
   `calibration_frames.py`, `exposures.py`, `products.py`, `archive.py`,
   `archive_reports.py`, `safety_common.py`, `maintenance.py`,
   `maintenance_reports.py`, `interlocks.py`, `incidents.py`,
   `conditions.py`, `site_thresholds.py`, `visitor_programs.py`,
   `bookings.py`, `credits.py`, `invoices.py`, `invoice_lines.py`,
   `invoice_payments.py`, `actors.py`, `portability_specs.py`,
   `portability_export.py`, `portability_rows.py`, `portability_status.py`,
   `portability_import.py`, `backup.py`, `astro.py`, `astro_bodies.py`,
   `visibility.py`, `constraints.py`, `run_visibility.py`,
   `queue_candidates.py`, `queue_schedule.py`, `astro_queries.py`,
   `staff.py`, `shifts.py`, `staffing.py`, `shift_swaps.py`,
   `oncall.py`, `handovers.py`, `handover_items.py`, `nightlog.py`,
   `roster_reports.py`, `roster_planner.py`, `operations_brief.py`,
   `registry_shapes.py`, `instrument_configs.py`, `config_activation.py`,
   `pipeline_jobs.py`, `job_dependencies.py`, `job_lifecycle.py`,
   `notifications.py`, `notification_templates.py`,
   `notification_events.py`, `notification_dispatch.py`,
   `tac_panels.py`, `review_assignments.py`,
   `panel_recommendations.py`, `research_programs.py`,
   `data_rights.py`, `telemetry.py`, `telemetry_reports.py`,
   `telemetry_ingest.py`, `alerts.py`, `pointing.py`,
   `pointing_observations.py`, `pointing_reports.py`, `focus.py`,
   `detector.py`, `detector_reports.py`, `detector_snr.py`,
   `survey_fields.py`, `survey_programs.py`, `survey_generation.py`,
   `survey_visits.py`, `transients.py`, `followups.py`,
   `followup_schedule.py`, `preservation.py`, `copies.py`,
   `fixity.py`, `media_migrations.py`, `enclosures.py`,
   `enclosure_events.py`, `power.py`, `outages.py`, `cooling.py`,
   `network.py`, `network_transfer.py`, `facility.py`,
   `facility_common.py`) —
   validation, cross-entity rules, conflict detection, and state
   transitions. Domain functions take the store and a required actor for
   mutations, and return plain row dictionaries. Status changes all flow
   through one `registry_status.set_status` helper driven by the declared
   transition tables, with guard callbacks for cross-entity vetoes
   (decommissioning a site that still hosts telescopes, and so on).
   Domain modules import shared helpers and vocabularies by name when
   the import fits one line, and through a short module alias
   (`vt`/`vn`/`vd`, `vr`/`vo`/`vc`/`ve`/`vf`/`vfac`) when the list would
   explode; creators insert through `registry_write.insert_row`
   (allowlisted table and columns, bound values, timestamp stamping)
   with named column dicts, and set-based lists share
   `registry_list.paged_rows` / `paged_table` / `list_child_rows` /
   `list_entities`; single-row writes share `registry_write.update_row`
   (allowlisted table, key inferred, `updated_at` stamped), the
   write-side twin of `insert_row`. There are no re-export facades:
   the v0.27 round deleted `registry_common` and `cli_common`, and
   callers import the seam module that owns the helper.
4. **CLI** (`cli.py`, `cli_*.py`) — parse, call, format. Handlers contain no
   business rules. Commands are declared as `cli_command.Command` specs
   (name, help, arguments, domain function, field mapping) and the handler
   plumbing is generated once in `cli_command.py`, with argument
   constructors in `cli_args.py` and group/permission declaration in
   `cli_groups.py`; per-entity modules hold
   declarations only. A handler returns `(payload, kind)` and may add an
   exit code for a negative-but-answered result (degraded health); a
   `Command` may also declare `exit_code=` derived from the payload for
   partial-answer reports (calibration coverage deficits, embargoed
   product access, failed archive verification), which print in full and
   exit 1.
   `render.py` formats rows as text or JSON and derives nothing: lists
   and report payloads share one aligned table renderer, and structured
   report-like commands declare kind `report` so text mode lays their
   sections out as tables while `--json` emits the payload unchanged.
5. **Reporting** (`reports_common.py`, `reports_utilisation.py`,
   `reports_proposals.py`, `reports_archive.py`, `reports_billing.py`,
   `reports_safety.py`, `reports_observers.py`, `reports_catalogue.py`) —
   read-only analytics. Each report is a handful of set-based aggregate
   queries (conditional sums, `LEFT JOIN` zero-fill, window functions for
   cumulative growth) assembled into one envelope: `report`, `filters`,
   `totals`, and named sections, each section paged with its full
   `total`. The shared `ReportWindow` carries the inclusive `--from`/
   `--to` dates and paging; `validation_dates.DateRange` (also used by archive
   search and calibration coverage) turns dates into bound timestamp/date
   predicates, so boundary semantics exist once. Rates are basis points
   and review means exact tenths, both round-half-even integer
   arithmetic in `reports_common`; a zero denominator reads 0 bps.
   Unknown filter codes are typed not-found errors; an empty database
   reports zeros. The catalogue is declared in
   `vocab_operations.REPORT_CATALOGUE` and a guard test compares its filters
   with the parser, as another compares the generated
   `docs/command-reference.md` with every leaf command and flag.
6. **Observability** (`structured_log.py`, `metrics.py`,
   `metrics_prometheus.py`, `error_events.py`, `health.py`) — opt-in
   stdlib logging (levels, text or JSON lines, per-invocation
   correlation id, stderr plus an optional `0600` append file),
   set-based counts by status, Prometheus text exposition, a local
   error ledger (migration 20), and a health report that runs
   `integrity_check` and `foreign_key_check`, confirms schema
   currency, and reports the journal mode plus an observability block
   (recent/total error events, pending notifications, queued jobs,
   open alerts, resolved log configuration). Log records carry an
   allowlisted field set only — actor when known and the database
   basename, never its directory, payloads, or audit detail — and
   mutation events are buffered inside the write transaction and
   flushed only on commit, so rolled-back work is never logged as
   done. The CLI records typed errors and unexpected exceptions
   (`internal_error`, exit 2, traceback only with `--debug`) into
   `error_events` best-effort: a recording failure notes itself on
   stderr and never masks the original error. There is no HTTP
   server or exporter; Prometheus exposition is a file for cron /
   textfile-collector scraping.

## Transactions

`Store.transaction()` issues `BEGIN IMMEDIATE`; nested calls join the outer
transaction and only the outermost commits. Check-then-write rules therefore
re-read state inside the write lock, and the audit entry commits or rolls
back together with the mutation it describes. A crash mid-operation leaves
neither half behind; failure-injection tests pin this behaviour.

## Migrations

`schema.py` holds an append-only tuple of `(version, statements)`. The
store checks that applied versions are contiguous from 1 and applies all
pending migrations in one transaction — the upgrade is all-or-nothing, so
a failure leaves the database at its previous version — recording each in
`schema_migrations`. Released
migrations are never edited; new structure is a new entry. Migrations that
rebuild a table (migration 3 retyping float hours to integer minutes) run
with foreign keys disabled around the transaction and a
`foreign_key_check` before commit — the documented SQLite procedure.

## Exact time and money

Durations and requested/allocated time are integer minutes in the schema
and in every comparison; there is no float arithmetic and no epsilon.
Decimal hours enter as text and are parsed with `Decimal`
(`parse_hours_to_minutes`), refusing anything that is not a whole number of
minutes. Money is integer cents (`parse_money_cents` refuses fractional
cents); a telescope's `hourly_rate_cents` (0 = not charged) prices
allocations and runs with round-half-even cent arithmetic
(`estimated_cost_cents`). Migration 3 backfilled legacy float hours with
`CAST(hours * 60 + 0.5 AS INTEGER)` (round-half-up on the stored positive
float) and dropped the float columns.

## Errors

`errors.py` defines typed errors with stable codes and the exit status each
maps to: validation and environment problems exit 2; not-found, conflict,
invalid-state, and permission failures exit 1. The CLI prints
`error [code]: message` (or JSON) to stderr, records the failure in the
`error_events` ledger under the invocation's correlation id, and returns
that status. Unexpected exceptions become `internal_error` (exit 2).

## Queries

List endpoints are set-based: nullable bound filter parameters, escaped
LIKE search, and a separate `COUNT(*)` for the total, with validated
limit/offset paging. The one extra list filter is a typed
`(column, value)` equality pair checked against a static column allowlist
with the value always bound — callers cannot pass raw SQL fragments, and
table/column identifiers only ever come from the allowlist frozensets.
Generic fetch/exists/count queries are closed mappings of literal SQL
(`sql_literals.py`, key sets guard-tested against the allowlists), and
report families that need totals plus several groupings use one
literal dimension-union statement per family instead of assembling
SQL from fragments. No query runs inside a loop over rows, and
aggregates (allocation sums, review counts, metrics, and every report
figure) are computed by SQL rather than by loading tables into
Python; where one dimension-union query returns totals and sections
together, only the grouped rows are sorted and paged in Python.

## Proposal round rules

Segregation of duties and the allocation cap are rules that must hold
under concurrency, so they re-read inside `BEGIN IMMEDIATE`: a review
checks the reviewer against the PI and co-investigator list, and an award
re-sums awarded minutes before inserting. The database backs them up with
a unique `(proposal, reviewer)` constraint and CHECK constraints on
minutes and scores. Two-writer race tests pin both the award cap and the
run slot.

## Observing run rules

Run creation re-reads, inside the write transaction: the allocation (must
be awarded, must be for this telescope), the instrument (must currently be
mounted on this telescope), overlap against non-cancelled runs for the
telescope, instrument, and observer (adjacency allowed; weather-lost runs
still block their slot), and allocation accounting — scheduled/in-progress
runs consume planned duration, completed runs actual minutes, cancelled
and weather-lost runs nothing. Completing a run re-checks the cap with the
actual figure. Target plans change only while a run is scheduled; outcomes
are marked while it is in progress. The night schedule aggregates one
site's UTC date set-based in SQL.

## Calibration, exposure, product, and archive rules

Calibration exposure seconds parse exactly into integer milliseconds
(`parse_seconds_to_milliseconds`); seeing and airmass into integer
thousandths (`parse_decimal_milli`); sizes and capacities are integer
bytes. Checksums are 64-hex SHA-256, normalised to lowercase at record
time so verification can flag any stored value that is not.

Frames record only against active plans, inside the plan validity window,
with a run instrument matching the plan; duplicate checksums under one
plan conflict. Coverage is one set-based `LEFT JOIN` over active plans
whose validity overlaps the range, counting accepted frames captured in
range against `required_count`.

Exposures re-read the run inside the write transaction: window strictly
inside the run window, target on the run plan, instrument equal to the
run's booked instrument, and no overlap with non-failed exposures on that
instrument (epoch-second arithmetic in SQL, adjacency allowed).
Capture/fail requires the run in progress or completed.

Products enforce provenance agreement (exposure's run vs stated run),
lineage rules (no self-reference, no raw parents, no withdrawn parents,
depth-bounded cycle-checked ancestor walk), and embargo access by date.
Archiving re-reads location capacity inside `BEGIN IMMEDIATE` and refuses
`used + size > capacity` with exact byte counts; a two-writer race test
pins that concurrent archiving cannot jointly overrun. Withdrawing an
archived product frees its bytes in the same transaction. Archive
verification reconciles checksum format, status/location consistency,
provenance agreement, lineage missing parents and cycles, and each
location's `used_bytes` against archived primary bytes plus
non-primary copy bytes, and the copy ledger itself (primary present
at the product's location, snapshots agreeing, no copies for
unarchived products).

## Maintenance, interlock, incident, and conditions rules

Maintenance windows, interlocks, and incidents share one asset scope —
site, telescope, or instrument — modelled as `safety_common.AssetScope`
and validated against the matching registry table in exactly one place.
Scope is polymorphic, so the schema carries `scope_type`/`scope_code`
with a CHECK on the type and the domain enforces existence inside the
write transaction. Run-matching SQL also lives in `safety_common`: a site
scope covers runs through their telescope's site, so every subsystem
agrees on which runs a site-wide window, interlock, or incident affects.

Window overlap, run-creation blocking, and run-start gating all re-read
inside `BEGIN IMMEDIATE`. Creation of a blocking window over booked runs
is a partial answer (payload lists affected runs, CLI exits 1), never a
silent cancellation; the same window later refuses those runs' starts
until completed or cancelled. Interlock engagement is unconditional and
flags in-progress runs; release is segregated by actor for every type.
Incident escalation composes the shared `insert_interlock` and
`insert_maintenance_window` helpers inside one transaction, so the
manual hold, emergency window, incident link, and audit entries commit
or roll back together — failure-injection tests pin both an overlap
conflict and a raised error mid-escalation.

Environmental quantities are integer tenths (temperature, wind, pressure)
or thousandths (seeing), parsed with `Decimal` and refusing fractions of
the stored unit, so threshold evaluation is exact integer comparison.
Evaluation distinguishes safe, unsafe (fresh breach), and unknown
(no/stale reading): starts refuse only unsafe, with an audited operator
override; unknown warns. The maintenance-due report is one set-based
query over live assets with per-asset interval config over the 180-day
default. Metrics and health share one entity registry (`metrics.ENTITIES`)
and one `safety_counts` query.

## Visitor program, credit, and invoice rules

Program `full` is stored but system-maintained: `sync_program_fullness`
moves open/full to match seated party sizes inside the booking
transaction, and the manual transition table never offers `full`.
Booking re-reads seated seats under `BEGIN IMMEDIATE` (a two-writer race
test pins the last seats); waitlist promotion on cancellation scans in
creation order, promotes every party that fits, and skips oversized
parties, which keep their place — each promotion is audited. Program
cancellation and completion rewrite their bookings set-based in the same
transaction (refunds for confirmed, no-shows on completion). The program
report is one conditional-aggregate query.

Credits keep the balance and the ledger in one transaction: every entry
appends to `credit_transactions` and moves `balance_minutes`, refusing
any debit that would go negative. Allocation charging composes inside
the award transaction (debit the PI's institution, or record the award
unfunded with `--allow-unfunded` and debit nothing); decline/expire
refunds a charged award exactly once, guarded by `credit_refunded`.
`credits verify` is a grouped `LEFT JOIN` of accounts against ledger sums.

Invoices store subtotal/tax/total, recomputed from the line sum in the
transaction that adds a line; tax and minutes-line amounts share the one
`round_half_even_div` rule with allocation pricing. Payments re-read the
paid sum inside the write transaction (a two-writer race test pins
overpayment) and settle the invoice at the total. `overdue` is derived
from due date and outstanding amount in every query that names it, never
stored. `invoice verify` reconciles line sums, tax, payment sums, and
status in one set-based query. Metrics and health share `billing_counts`
beside `safety_counts`.

## Portability and permissions

Import/export reads one declared entity registry
(`portability_specs.ENTITIES`): table, export columns in exact stored
units, field rules, the domain creator, and the status lifecycle. Export
is a deterministic read plus an audit entry. Import runs one transaction
for the file with a savepoint per row (`Store.savepoint`); new rows are
created through the domain creators, updates through a validated audited
path sharing the same field rules, and statuses replay afterwards in
reverse dependency order through the declared transitions (shortest path).
Envelope errors exit 2 before any row; row failures are reported by row
number and code. Backup uses SQLite's online backup API plus a JSON
sidecar (size, SHA-256, schema version); restore verifies the checksum,
integrity-checks a temporary file, and atomically renames it over the
target, so the original survives any failure.

Actors and the role-to-permission matrix are declarations
(`vocab_operations.ROLE_PERMISSIONS`); every `Command` spec declares its
permission group, and a guard test walks the whole parser asserting none
is missing. Strict-mode enforcement lives in the CLI layer
(`actors.authorize` before the handler, with the empty-actors bootstrap
exception for the first `actor create`); the domain layer is unchanged,
so default attribution-only behaviour is byte-for-byte the old contract.

## Astronomy, constraints, and queue scheduling

`astro.py` is pure spherical astronomy (Julian date, GMST/LST, hour
angle, alt-az via horizontal unit-vector components so zenith altitude
stays accurate, capped secant airmass refused below the horizon,
parallactic angle, stable atan2 separation). `astro_bodies.py` adds
the honestly-labelled approximations: truncated-series Sun (about
0.01 degrees) and Moon (about 0.1-0.3 degrees) positions, Moon
age/illumination/phase, and twilight by scanning plus bisection on
solar altitude over the night window — the 24 hours centred on local
apparent midnight, so one window always holds exactly one local night
and polar day/night surface as `always_light`/`always_dark`/`partial`
dark-interval summaries instead of dusk/dawn pairs that do not exist.
`visibility.py` intersects the above-altitude-limit span (closed-form
hour-angle limit, sidereal-day neighbours included) with astronomical
darkness and evaluates a constraint profile instant by instant,
returning stable violation codes with measured/required values.

Constraint profiles are stored on proposals (migration 8) in exact
integer units — tenths of a degree, tenths of airmass, whole percent —
with network defaults backfilled for existing proposals, and travel in
import/export bundles (older bundles omitting them take the defaults
through the declared field default). `run_visibility.py` samples each
planned target at run start/midpoint/end; enforcement hooks live in
`constraints.py` so run creation (window twilight/Moon) and target
planning (full profile) share one implementation without import
cycles. The queue scheduler (`queue_candidates.py`,
`queue_schedule.py`) is a deterministic time-stepping greedy over
five-minute cursor steps: feasible blocks are scored on priority,
midpoint altitude, and Moon, ties break by target code, and
unscheduled candidates are classified by re-scanning the night
(never visible, Moon-blocked, displaced, longer than the darkness, or
other constraint codes). Applying composes `create_run` and
`add_run_target` inside one transaction, so overlap, maintenance, and
allocation accounting are rechecked by the domain rules themselves.
Registry entities declare their getter/status-setter/lister shapes and
creator tail once in `registry_shapes.py`: `lister` for code-keyed
entities, `child_lister` for id-keyed child tables, and `query_lister`
for joined/computed lists (declared filter vocabularies, parent checks,
substring/range/derived-status extras, enrichment). Audit detail is
stated as keyword fields (or one mapping for reserved keys); the CLI
likewise declares commands through `cli_command`, where `fields` states
only renames over the identity argument mapping and `omit` drops
arguments a handler does not take.


## Staff operations rules

Migration 9 adds staff members, dated certifications, shifts, per-site
staffing requirements, swap requests, handovers with items, and the
night log, plus nullable `observing_runs.duty_operator_code` and
`incidents.assigned_staff_code`. Certification status is derived from
dates on every read (valid through the expiry date inclusive), never
stored. Shift eligibility — active member, live site, maximum length,
required certification covering both shift dates, no overlap, and the
minimum rest gap against both neighbours — is one function
(`shifts.check_shift_eligibility`) shared by creation, swap approval,
the dry-run check, the available-staff finder, and the roster planner,
so no path can promise what another refuses. Cancelled and no-show
shifts are excluded from overlap, rest, coverage, on-call, workload,
and calendar alike. Coverage counts distinct staff per kind on every
UTC date a shift overlaps; the range report generates its calendar in
SQL so unrostered days appear as deficits rather than vanishing.

Swap approval is the authoritative recheck: requesting does not
precheck the replacement, approval revalidates everything inside the
transaction and reassigns atomically, and the deciding audit actor must
differ from the requesting staff code. On-call is derived from
`on-call` shifts only — there is no separate rota table to drift.
Handover item counts (open, unacknowledged critical, distinct open
linked incidents) are derived set-based on read; closing is refused
over unacknowledged critical items. Night-log immutability is enforced
in depth: no domain or CLI mutation path exists, and database triggers
refuse UPDATE/DELETE, so corrections are new entries referencing the
original. The roster planner is a deterministic greedy (least rostered
minutes in range first, home site, then code) that also applies
overlap/rest against its own proposals; applying rechecks through
`create_shift` per assignment and reports refusals without rolling
back successes. Metrics and health share one `staffing_counts` query.
Staff members are a portable registry entity; operational staff
history deliberately is not in bundles.


## Instrument configurations, pipeline jobs, and the outbox

Migration 10 adds `instrument_configs` (plus nullable
`exposures.config_code`), `pipeline_jobs`, `job_dependencies`,
`notifications`, and `suppressed_emails`. Configuration versions are
unique per instrument and name (`UNIQUE(instrument_code, name,
version)`) and assigned as max-plus-one inside the write transaction;
an explicit version must exceed the current maximum. At most one
active configuration per instrument and kind is enforced twice:
activation retires the incumbent in the same transaction, and a
partial unique index (`WHERE status = 'active'`) backstops it under
any writer. Exposure creation resolves config defaults (duration,
filter, readout) only after validating the config is active and
belongs to the exposure's instrument, inside the same transaction.

Job claiming re-reads the job and its blockers inside
`BEGIN IMMEDIATE` and finishes with a conditional
`UPDATE ... WHERE status = 'queued' AND claimed_by IS NULL`, so two
workers on separate connections produce exactly one claim and one
`job_already_claimed` conflict. `claim-next` selects the
highest-priority queued job with no unfinished dependency in one
set-based query (`NOT EXISTS` over the dependency join). Dependency
edges are added only while the job is queued; cycle prevention walks
the proposed prerequisite's transitive closure inside the transaction.
`attempt_count` is the current attempt number: 1 at creation,
incremented by retry, which is refused once it reaches `max_attempts`.

Notifications are rendered at enqueue time from declared templates
(`notification_templates.py`: unknown placeholders and missing values
are typed errors, values are never re-scanned) and inserted by
`enqueue_in_transaction` inside the triggering mutation's transaction,
so a rollback leaves no message and a commit cannot lose one. The
unique `dedupe_key` makes enqueue idempotent; suppression is consulted
at enqueue and stored as the message status. Dispatch selects pending
rows and, only with `mark_sent`, marks exactly that page sent in the
same transaction (a bounded subquery update); the handoff file is
created exclusively at 0600 and never overwritten. There is no SMTP
client and no mail credential anywhere: delivery is the external
mailer's job, at-least-once, deduplicated on the rendered keys.
Metrics and health share one `pipeline_counts` query.


## TAC panels, long-term programs, and data rights

Migration 11 adds `tac_panels`, `panel_members` (one chair per panel,
partial unique index), `member_conflicts` (exactly one of institution
or proposal, partial unique indexes per target kind),
`review_assignments`, `panel_recommendations` (unique
`(panel, proposal)` and `(panel, rank)`), `research_programs`,
`data_rights_extensions`, plus `proposals.program_code` and
`observing_cycles.proprietary_months` (default 12). Eligibility has
one definition: `tac_panels.reviewer_blockers` combines the shared
PI/co-investigator segregation (`segregation_blockers`, also used by
`reviews.add_review`) with declared conflicts matching the proposal
or the institution of the PI or any co-investigator. A partial unique
index keeps at most one live (assigned/completed) assignment per
proposal/reviewer across panels; declined rows remain as history and
free the pair. Auto-assignment is a deterministic greedy inside one
transaction: proposals in code order, each topped up to
`min_reviews + buffer` distinct covering reviewers (reviews plus live
assignments), every slot to the least-loaded eligible member with a
code tie-break; shortfalls are reported, not hidden, and the CLI
exits 1. Recommendation finalisation counts distinct current members
with a review of the proposal against a quorum of half the panel
rounded up. Long-term program progress is set-based exact minutes
(awarded allocations; completed runs' actual minutes) with basis-point
completion capped at 10000. Data-rights embargoes are computed at
product creation (explicit date, then cycle policy from the
observation date, then none for a zero policy) with calendar month
addition clamping to the target month's last day; extension approval
re-reads the product embargo inside the transaction, refuses a stale
request whose recorded embargo has moved, and updates product and
extension atomically under segregated actors (also a CHECK
constraint). Panels, assignments, recommendations, programs, and
extensions are operational history and do not travel in
import/export bundles (the cycle proprietary policy does);
backup/restore is the full-fidelity path. Metrics and health share
one `tac_counts` query.

## Grants, budgets, partner agreements, and milestones

Migration 14 adds `funding_sources`, `grants`, `grant_budget_lines`
(unique `(grant_code, category)`), `expenditures`,
`partner_agreements`, `inkind_contributions`, and `grant_milestones`.
Money is exact integer cents with positivity CHECKs as the backstop;
decimal text and exact-cents spellings resolve through the shared
`parse_exact_bounded`, so fractional cents and ambiguous double
spellings refuse like every other exact quantity. The budget-sum cap
(lines sum to at most the award total) and the category expenditure
cap are transactional domain rules re-read under `BEGIN IMMEDIATE`,
not CHECKs, because both span rows: budget add/adjust re-sums the
lines, expenditure approval re-sums approved/reimbursed spending for
the category, and each refusal names the remaining cents. The
overhead line is checked against
`round_half_even(total_amount_cents * overhead_bps / 10000)` on every
budget write. Segregation (expenditure approval/rejection, in-kind
verification) shares `validation_text.require_segregated` with follow-up
approval and data-rights extensions; date windows share
`validation_dates.parse_date_window` with cycles and survey programs.
Derived state follows the invoice-overdue pattern: agreement expiry
and milestone overdue are computed against an `as_of` date in reads
(`effective_status`), never stored or swept, and the overdue list is
a set-based query, not a page filter. Compliance is one grouped join
(awarded allocations → proposals → PI institution, by cycle); the
burn-rate report is one grouped left join per grant plus exact
calendar arithmetic (whole months complete on the start
day-of-month; the projection and the forecast extrapolation are
integer ceil division, documented in `grant_reports`), and carries
the cadence reporting schedule. Portfolio, funding, expenditure,
agreement, and milestone summaries are grouped aggregates — source
totals aggregate grants and expenditures separately before joining,
so a grant with many expenditures is never double-counted — and
budget-line lists enrich the page with one grouped spend query.
Grant list enrichment is one grouped budget-totals query for the
page. These records are operational/financial history
and do not travel in import/export bundles; backup/restore is the
full-fidelity path. Metrics and health share one `funding_counts`
query. All grant/agreement mutations declare the `billing`
permission group.

## Data releases and citizen-science classification

Migration 15 adds `data_releases`, `release_items` (composite primary
key `(release_code, product_code)`), `classification_projects`,
`classification_options` (unique `(project_code, option_code)`),
`classification_subjects`, and `classifications` (unique
`(subject_code, classifier_id)`). Composite foreign keys tie a
subject's gold, consensus, and expert answers — and every
classification's answer — to its own project's option rows, so an
answer from another project's vocabulary cannot be stored even by
direct SQL. Release items change only in draft; freeze and publish
re-read the item set under `BEGIN IMMEDIATE`, publish refuses as a
partial answer (embargoed items listed, exit 1, nothing written)
while any `proprietary_until >= published_on`, and the manifest is
canonical JSON whose SHA-256 is stored at publication and recomputed
by `release verify` from current product rows. The DOI is
shape-validated only, never registered. Consensus is derived in
`consensus.recompute_subject` inside the recording transaction:
retirement at the project's count, unique top answer, weighted share
in floored basis points (`validation_numbers.share_bps`, shared with grant
and milestone shares) meeting the threshold. Subject status, count,
and consensus fields are stored for set-based progress/metrics;
classifier agreement (consensus subjects only) and gold accuracy are
grouped aggregates, and the weight suggestion is a pure report.
Bulk classification import and telemetry ingest share
`ingest_common.run_ingest` (savepoint per row, rollback/skip-invalid/
dry-run, envelope vs row errors); each caller declares its header,
row shape, and single-record apply path. These records are
operational history and do not travel in import/export bundles;
backup/restore is the full-fidelity path. Metrics and health share
one `release_counts` query. Release/classification mutations declare
`registry-write`; bulk import declares `import`.

## Preservation, fixity, and media migration rules

Migration 16 adds preservation policies, the `product_copies` ledger,
fixity audits, media migrations, and a per-product policy assignment.
Archiving writes the primary copy in the same transaction and charges
its bytes once; replica/offsite registration charges the destination
again through the one `archive.adjust_used_bytes` accounting write,
which also owns the `full`/`active` edge. Withdrawing deletes every
copy and frees every charged location. Each copy snapshots size and
checksum at registration. Compliance is one set-based tally over
archived, assigned products (`preservation._TALLY`, shared with the
metrics counts): under-replicated means fewer copies than required,
offsite-less is judged only when at least two copies are required,
and unassigned archived products are reported, never judged. Media
age is location age since creation, refresh due at calendar years
(day clamped). A fixity audit writes its `running` row before reading
anything, checks due copies (never checked, or older than the policy
interval; `--all` overrides), and stamps each verdict: metadata mode
compares the snapshot with the product row and checksum format, file
mode hashes real files under `--root` against the snapshot (missing
is `missing`, an escaping path is a mismatch and is never followed).
Media migration plans snapshot the source, refuse a second open
migration per source, and execute segregated in per-batch
transactions that charge the destination, free the source, repoint
copies (and primary products), and persist progress; failure leaves
a `failed` migration that re-execution resumes. These records are
operational history and do not travel in import/export bundles.
Preservation mutations declare `registry-write`.

## Facilities rules

Migration 17 adds enclosures and their event log, power systems and
readings, outages with an affected-systems join table, cooling systems
(exactly one of site/instrument, CHECK-enforced) and readings, and
network links and checks. Shutter state and active fault are derived
from the event log in one shared SQL select (`enclosures.ENCLOSURE_SELECT`)
so get, list, readiness, and metrics cannot disagree; events must be
recorded in time order per enclosure. Opening re-reads interlocks and
evaluates conditions at the event instant inside the write
transaction; closing bypasses every gate except the already-closed and
open-air checks. Readings share one recorder shape
(`facility_common.record_reading`): parent re-read in the transaction,
decommissioned refused, duplicate instant refused. Load and SLA shares
are floored basis points; transfer seconds are exact ceilings;
out-of-band minutes are the documented sampling-interval estimate
computed with a `LEAD` window in exact epoch-second arithmetic.
Readiness composes the same latest-reading rows the load/deviation/SLA
reports judge, so a site cannot be ready while a report disagrees.
These records are operational history and do not travel in
import/export bundles. Enclosure mutations declare `safety`; power,
cooling, and network mutations declare `registry-write`.

## Optics and image-quality rules

Migration 18 adds mirrors and their event/cleaning children,
image-quality readings, and throughput measurements. Mirror status is
stored but moves only through `mirror_events` transitions (and
`retire`), each re-read inside the write transaction; the one
installed mirror per telescope/role rule is both a domain conflict
naming the holder and a partial unique index, so no writer can seat
two primaries. The degradation model is pure date arithmetic in
`mirror_model`: declared basis points per calendar month per coating
type, pro-rated by the exact fraction of the current monthly interval
(a `Fraction`, loss floored), and the recoat due date is a binary
search over the prediction itself. Fresh-coating caps bound measured
fresh, recoating, inspection, and cleaning-result reflectivity alike.
A cleaning writes its measured row and the matching `clean` event in
one transaction; the effectiveness report aggregates measured gains
per mirror set-based, worst mean first. The optic-train report
multiplies installed predictions exactly (floored) and requires an
installed primary. Image-quality nights are noon-to-noon UTC;
percentiles are nearest-rank order statistics over the night's
samples, threshold fractions are floored basis points, and the
seeing/wind correlation pairs readings at the same site and instant
with exact integer Pearson sums (only the final root is floating
point); the per-night trend medians nightly medians so one dense
night cannot dominate a season. The exposure calculator inverts the `detector_snr` model in
closed form, quantising the sky rate to milli-electrons so the SNR
function reproduces its arithmetic exactly, and refuses targets that
exceed the declared maximum exposure or saturate the full well.
These records are operational history and do not travel in
import/export bundles. Optics mutations declare `registry-write`.

## Publication and impact rules

Migration 19 adds publications with their citation-snapshot and
author children and four many-to-many link tables (proposals,
products, releases, grants). Editorial status is stored with a date
column per stage; transitions re-read inside the write transaction,
refuse out-of-order stage dates, and reset later stage dates on
resubmission or return to draft, while CHECKs restate the main
chain's ordering and partial unique indexes make DOI/arXiv
uniqueness and author-order uniqueness database invariants. Citation
counts move only through snapshots in the same transaction as the
stored count. Acknowledgement generation is a pure rendering over
set-based link queries (facilities and telescopes reached through
linked proposals' allocations), sorted for determinism. Impact
counts are distinct publications per group from a deduplicating
subquery, so a paper linked twice into one cycle counts once;
medians are doubled integers and shares floored basis points.
Time-to-publication and unpublished age use whole calendar months
with clamped anniversaries (`validation_dates`, shared with mirror
degradation). The BibTeX parser (`bibtex`) is pure and never raises
on text: malformed entries become entry errors and the scanner
resynchronises; `latex_text` cleans imported values and escapes
exported ones as exact inverses for the subset. Import runs the
shared bulk contract (savepoint per entry, rollback by default).
These records do not travel in import/export bundles. Publication
mutations declare `registry-write`; bibliography import declares
`import`.

## Virtual Observatory data access rules

Migration 21 adds only `saved_queries`; the catalogue itself is
declared data (`vocab_vo`): per table a VO name, source table,
description, access rule in words, the access predicate as literal
SQL with the as-of date as its only bound value, and column specs
(name, VOTable datatype, unit, UCD-like tag, description).
`vo_catalogue` builds typed specs from the declaration and answers
the tables/columns listings with visible row counts. The ADQL front
end is pure: `vo_adql` tokenizes (comments, quoted identifiers,
string escapes; length/token bounds) and defines the AST,
`vo_adql_parse` is a recursive-descent parser for the documented
subset (depth-bounded, AND/OR chains folded into balanced trees so
no input exhausts the stack) refusing outside constructs by name
with character positions. `vo_query` compiles the AST to one
parameterised statement — identifiers only from the spec, literals
type-checked against column datatypes and always bound, the access
predicate always ANDed in, deterministic ordering with the first
column as tie-break — and executes under `PRAGMA query_only`,
fetching one row past the effective cap so truncation is detected.
`CONTAINS` compiles to a haversine separation in SQL and needs
SQLite math functions, probed with a typed environment error when
absent. `vo_cone` is the two-stage cone search (SQL declination
band and RA interval, wrap- and pole-aware; exact separation
post-filter). `vo_export` renders the shared result shape as
VOTable subset XML, CSV, or JSON deterministically. Saved queries
validate (parse plus compile) at save time; visibility is enforced
in `vo_saved` for show/list/run, updates and deletes are
owner-only, and runs increment bookkeeping in an audited
transaction after successful execution. Saved-query mutations
declare `registry-write`; catalogue, cone, and ad-hoc query reads
declare `read`. These records do not travel in import/export
bundles.

## Exoplanet transit and radial-velocity rules

Migration 22 adds `planet_candidates`, `ephemeris_versions`,
`transit_observations`, and `rv_observations`; declarations and
bounds live in `vocab_exoplanets`. The candidate row mirrors the
latest ephemeris version's period/epoch in integer micro-days;
creation writes version 1 in the same transaction, and the only
later writer is `transit_refinement.apply_refinement`, which
appends a version and updates the candidate atomically under
audit. `transit_ephemeris` is pure integer arithmetic: centres
`epoch + cycle*period`, ingress/egress half the duration either
side, padding the exact ceiling of
`sqrt(epoch_sigma^2 + (cycle*period_sigma)^2)` micro-days, and
instants exact to the microsecond (one micro-day is 86400
microseconds) on a BJD-like Julian scale treated as UTC.
`transit_observability` intersects windows with astronomical
darkness (`astro_bodies`, with a proof-bounded fast path for
windows far from twilight) and the above-altitude spans of
`visibility`, reporting floored coverage basis points; scan caps
make over-wide ranges partial answers. Observations store the
observed centre and its offset under the ephemeris at record
time; the O-C report recomputes against the current ephemeris.
Refinement is unweighted least squares over detected/partial
centres in exact `Fraction` arithmetic, rounded half-even to
micro-days, with residual-based uncertainties and no outlier
rejection. `rv_observations` enforces spectrograph kind and
target/candidate/exposure consistency; `rv_periodogram` is the
generalised Lomb-Scargle evaluated directly in
O(observations * frequencies) under declared caps, with
approximate false-alarm figures, and phase folding assigns bins
by exact integer arithmetic. `exoplanet_priority` scores the
next observable window (coverage, depth SNR via the
throughput/exposure model, status) with declared weights and
reported components. Candidate mutations declare
`registry-write`; transit/RV recording declares `scheduling`.
These records do not travel in import/export bundles.

## Spectroscopy rules

Migration 23 adds `arc_lamps`, `lamp_usage_log`, `lamp_lines`,
`wavelength_solutions`, `wave_solution_matches`, and
`spectral_features`; declarations and bounds live in
`vocab_spectroscopy`, the declared line data in
`lamp_reference`. Wavelengths are integer milli-angstrom,
pixels integer milli-pixels, and polynomial coefficients
integer nano-units of a milli-angstrom, so storage is exact at
every seam. `wave_fit` is the pure arithmetic: unweighted
least squares by exact `Fraction` normal equations (degree at
most 3, capped matches), residuals/RMS computed from the
rounded stored coefficients, monotonicity decided from the
derivative's endpoints and vertex, and inversion by exact
bisection. `wavelength_solutions` owns the registry and the
atomic activation swap (partial unique index on instrument
plus coalesced configuration as backstop); `wavesol_fit`
resolves match specs and catalogue citations, snapshotting
wavelength/species into match rows; `wavesol_apply` and
`wavesol_drift` are the read-side conversions and comparison.
Lamp usage accumulates only from the manual log, in the same
transaction as the log row. Reference lines seed explicitly
and idempotently, never by migration, and are immutable once
seeded; custom lines are editable unless a fit match cites
them. `spectral_features` derives redshift/velocity at record
time; `feature_analysis` identifies against lamp lines plus
declared astrophysical rest lines, groups by exact median
redshift, and bridges Doppler velocities into `rv_observations`
under its existing rules. Lamp registry mutations declare
`registry-write` (usage logging `scheduling`); wavesol and
feature mutations declare `scheduling`. These records do not
travel in import/export bundles.

## Photometry rules

Migration 24 adds `photometry_points`, `comp_stars`,
`standard_stars`, `standard_star_magnitudes`, and
`eclipse_events`; declarations and bounds live in
`vocab_photometry`. Magnitudes and uncertainties are integer
milli-magnitudes, airmass integer milli-units, so storage is
exact at every seam. Points attach only to imagers and
photometers that are not retired (`photometry_common`, the
photometry twin of the spectrograph rule), and a linked
exposure must agree on target, instrument, and filter.
Analysis reads `good` points in one filter through
`series_points` (`suspect` on request, `rejected` never), so
every light-curve surface excludes the same rows.
Differential calibration and zero-points are exact medians
(Fraction, half-even at the reporting boundary); the extinction
fit and eclipse refinement share the `exact_fit` rational line
with transit ephemeris refinement, and period search and phase
folding share the `periodogram` module with radial velocities
-- one Lomb-Scargle, two payload vocabularies. Classification
thresholds are declared in `vocab_photometry` and the payload
carries reason codes plus a heuristic note. Photometry and
lightcurve mutations declare `scheduling`; standard-star
catalogue mutations declare `registry-write`. These records do
not travel in import/export bundles.

## Astrometry rules

Migration 25 adds `astrometric_solutions` and
`position_measurements`; declarations and bounds live in
`vocab_astrometry`, exact-unit parsing and nominal-offset
conversion in `astrometry_common`, and the pure gnomonic
projection in `wcs`. Solutions are draft/active/superseded
with at most one active per exposure and per product, enforced
by partial unique indexes and by activation superseding the
incumbent inside one transaction; evidence fields freeze
outside draft. The transform convention (rotation zero is
pixel +x east, +y north; FITS-like pixel centres) is stated in
`wcs` and nowhere else. Measurements store absolute
micro-arcsecond positions at micro-year epochs however they
arrived, with given offsets preserved; analysis reads good
measurements through one series function shared by the
proper-motion and parallax fits, suspect only on request.
Proper motion reuses the `exact_fit` rational line; parallax
uses its multi-parameter sibling over quantised annual factors
derived from the approximate Sun position and a circular-orbit
Earth, three parameters per coordinate, both coordinates'
parallaxes reported beside their mean. Frame conversion and
precession live in `reference_frames` with cited constants
(Hipparcos galactic matrix, mean obliquity, Lieske angles);
the Sun/Moon ecliptic rotation now shares that module instead
of restating it. Cross-matching is quadratic by design at the
declared cap, great-circle exact, and ambiguity is a reported
partial answer. Astrometry, position, and crossmatch mutations
declare `scheduling`. These records do not travel in
import/export bundles.

## Minor planet and occultation rules

Migration 26 adds `minor_planets`, `occultation_events`, and
`occultation_reports`; bounds and lifecycles live in
`vocab_minor_planets`. Elements are exact integers (milli-AU,
micro eccentricity capped below the solver's 0.9 bound,
milli-degree angles, micro-year epoch, milli-magnitude H)
parsed through one declared field set shared by create and
update, so the two spellings of every element cannot drift;
corrections replace the set or nothing. The pure mathematics
in `minor_planet_orbits` (Newton Kepler solver with an
iteration bound that raises rather than returning an
unconverged anomaly, heliocentric rotation, circular-Earth
geocentric place, `H + 5*log10(r*delta)` magnitude, centred
finite-difference motion, daily-sampled alignment search) is
planning-grade and says so in every payload: no
perturbations, light-time, aberration, or phase function.
Occultation predictions are recorded, never derived from
that ephemeris. Reports derive duration and chord in exact
integer arithmetic, refuse sub-second timings and chords
longer than the shadow by more than a tenth, and flip a
predicted event to observed in the recording transaction;
the chord fit is the algebraic Kasa circle through the
shared exact-rational least-squares solver, with negative
stations inside the fitted circle flagged, not judged.
Minor-planet catalogue mutations declare `registry-write`;
occultation mutations declare `scheduling`. Health and
metrics entity counts come from the single declared
registry in `entity_registry.py` -- literal count SQL per
entity, every schema table either counted or excluded with
a stated reason, guarded by test -- which both the health
report and the metrics status counts read. These records
do not travel in import/export bundles.

## Alert stream and microlensing rules

Migration 27 adds `alert_streams`, `alert_packets`,
`microlensing_events`, and `microlensing_observations`;
bounds and lifecycles live in `vocab_microlensing`. A stream
declares its dedupe window/radius and triage filter rules on
the row, so triage replays deterministically from stored
state; source and format are identity and do not update.
Packets are stored every time: external-id dedupe within a
stream runs before position-plus-time dedupe across streams,
a duplicate points at the earliest live packet it duplicates,
and rejected packets do not block position dedupe. The
payload hash covers the full raw text while storage keeps a
truncated excerpt. Auto-promote applies the triage decision
in the recording transaction (transient creation, packet
link, and audit entries commit together); manual triage and
promotion re-evaluate against the current rules. Bulk ingest
reuses the shared ingest contract, with duplicates counted
rather than failed, and refuses a file whose format does not
match the stream declaration before any row is judged.
Packet commands join the existing `alert` CLI group beside
telemetry alerts; stream declaration declares
`registry-write`, packet record/ingest `import`, and
triage/promote/reject `scheduling`.

The microlensing model is point-lens point-source only:
`A(u) = (u^2+2)/(u*sqrt(u^2+4))`, blend as a basis-point
share of baseline flux, parameters in exact integers (t0
micro-days MJD, u0 micro-units, tE milli-days). Threshold
crossings invert the model analytically and state why a
threshold is never or always crossed. Observations link
existing photometry points without copying them; residuals
are exact integer differences with rational chi-square and
five-sigma anomaly flags that point at anomalies without
removing them. Refit is a deterministic bounded grid-plus-
refine search over (t0, u0, tE) with source magnitude and
blend fixed -- a local search around the stated solution,
documented as such -- and applies only on request. Follow-up
promotion reuses the transient/ToO machinery rather than a
parallel scheduling path. These records do not travel in
import/export bundles.

## Radio interferometry rules

Migration 28 adds `antennas`, `antenna_arrays`,
`array_antennas`, `radio_observations`, and `rfi_events`;
bounds and lifecycles live in `vocab_radio`. Antenna positions
are east/north/up milli-metres in one common local frame per
array -- the operator's surveyed declaration, not derived from
the site -- because a baseline is a difference and a difference
needs a shared origin; multi-site arrays state every position
in that frame and state a latitude explicitly for the uv
rotation, while single-site arrays rotate at the site's
declared latitude. Baseline counts and lengths are derived
from membership at read time, never stored. The uv rotation is
the documented ENU-to-sky-plane transform in
`radio_baselines` (u east, v north, w toward the source,
divided by `c/frequency`); it is geometric only, with no
precession, nutation, aberration, or Earth-orientation
correction, and the coverage payload names that approximation
plus the beam's status as a diffraction scale rather than a
fitted point-spread function. Filling factor is unweighted
occupancy of a stated square grid over `[-max_uv, max_uv]`,
floored to basis points. Only operational antennas join
coverage, with exclusions counted; membership and baseline
geometry include every member regardless of status.

Radio observations state frequency and bandwidth in
milli-megahertz with bandwidth narrower than twice the centre
frequency, integration minutes inside their UTC window, and an
optional SEFD; the radiometer rms appears only when an SEFD
was stated. Sensitivity inversion and spectral-line redshift/
velocity are exact rationals rounding at the boundary, with
required integration ceilinged so it never promises noise the
telescope will not reach. RFI overlap is half-open in time and
closed in frequency, compared in doubled milli-megahertz; an
event applies by array name or by any member antenna's site,
and mitigated events flag only on request. Antenna and array
declaration declares `registry-write`; radio observing and RFI
handling declare `scheduling`; the calculators are reads.
These records do not travel in import/export bundles.

## Adaptive optics and laser guide star rules

Migration 29 adds `ao_systems`, `ao_performance`,
`guide_stars`, `laser_shutters`,
`aircraft_avoidance_windows`, `laser_propagations`,
`ao_sessions`, and `ao_error_budgets`; bounds and lifecycles
live in `vocab_ao`. Exact units throughout: Strehl in basis
points, residual and budget terms in nanometres, seeing in
milli-arcseconds, magnitude in milli-magnitudes, laser power
in tenths of a watt, wavelengths in nanometres, loop rate in
whole hertz. Decimal spellings parse exactly and are refused
when stated beside their exact spelling, through the shared
`exact_quantities` plumbing radio also uses. An AO system's
instrument link must be a current mount on its telescope at
declaration and at update; telescope and guide-star kind and
links are identity and never update. The Maréchal model in
`ao_model` predicts Strehl as `exp(-(2*pi*sigma/lambda)^2)`,
flagged reliable while residual is at most a fifth of the
wavelength; required residual inverts it analytically and
floors; fitting error scales as actuators to the -5/12 power
at fixed pupil, Fried parameter, and influence geometry.
Every payload carrying a prediction names the approximation.
Error-budget totals root-sum-square the five declared terms
(assumed independent) with exact integer rounding; the
dominant term reports its variance share, floored. Sessions
aggregate performance rows in their half-open window at read
time -- nothing derived is stored -- with half-even means,
floored loop closure, and null means when empty. Guide stars
share one registry; the kind-shape CHECK and the partial
unique index (one natural star per target) repeat the domain
rules in the schema. Shutter state derives from the latest
event; events alternate and order in time. Propagation
planning is ungated and approval is segregated from the
requester (repeated as a schema CHECK); the gate in
`laser_gate` is consulted once, at propagation, against the
session window, and reports every blocker together: laser or
system not operational, shutter closed, overlapping active
avoidance windows at the site, engaged interlocks covering
site, telescope, or instrument through the same asset
resolution run starts use, and unsafe conditions at session
start. Unknown conditions are reported but do not block,
matching run starts and enclosure opening. AO and guide-star
declaration declare `registry-write`; performance recording
and sessions declare `scheduling`; the laser group declares
`safety`; calculators are reads. These records do not travel
in import/export bundles.

## Multi-messenger gravitational-wave rules

Migration 30 adds `gw_events`, `skymap_tiles`,
`counterpart_candidates`, `gw_campaigns`,
`gw_campaign_telescopes`, and `gw_campaign_observations`;
bounds and lifecycles live in `vocab_gw`. Exact units
throughout: false-alarm rate in micro-events per year, SNR in
milli-units, distance in milli-megaparsecs, probabilities in
basis points, area and radius in tenths of a degree, offset in
tenths of an arcminute, magnitude and fading in milli-units.
Decimal spellings parse exactly through the shared
`exact_quantities` plumbing. The classification-sum rule is a
domain check repeated as a schema CHECK; the active-tile
probability sum spans rows, so it is domain-only, checked on
creation, correction, and reactivation. Credible regions rank
by mass with code tie-break and include the crossing tile
whole; tiling plans rank by exact probability-density fraction
and filter by darkness and altitude through the same astro
geometry visibility uses, judged once at the plan instant.
Vetting tiers live in `gw_vetting` and derive at read time;
nothing scored is stored. Campaign coverage counts distinct
tiles covered by completed runs -- named tile, or the
documented run-target approximation -- and latency measures
from detection to the first started or completed linked run.
Retraction refuses new tiles, candidates, campaigns, and
candidate confirmation while keeping history. Event, tile,
candidate, and campaign declaration declare `registry-write`;
assignment and run linking declare `scheduling`; coverage,
plan, and vetting reports are reads exiting partial. These
records do not travel in import/export bundles.

Module-size discipline is a ratchet, not a hope: the hygiene
suite caps every src module at 400 lines, with schema migration
data modules exempt by name (append-only DDL records) and the
remaining pre-existing modules capped shrink-only until v0.27,
when docstring trimming brought every legacy module under the
400-line ceiling and the capped list emptied. The v0.25 seam
splits (`metrics`, `cli_spectroscopy`, and the registry/CLI
seam modules) are the boundaries themselves: implementations
live at their seams and callers import them directly, with no
re-export facade in between.

Accepted limits, recorded rather than churned: the dependency date
cap and zero-runtime-dependency policy (SECURITY.md), actor
attribution rather than authentication with opt-in strict mode
(SECURITY.md), CLI-shaped observability (structured logs, metrics,
health, Prometheus text exposition, error ledger — no server or
exporter), and the single-file SQLite ceiling
(one writer-serialised database per network; see README).
