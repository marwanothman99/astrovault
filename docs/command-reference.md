# Command reference

Generated from the CLI parser by `tools/command_reference.py`; do not
edit by hand. Regenerate after changing any command declaration:

```bash
python tools/command_reference.py
```

Global flags come before the command group. Exit codes: 0 answered,
1 negative or partial answer, 2 unusable input or environment.
Mutations require an actor (`--actor` or `ASTROVAULT_ACTOR`); reads do not.

## Global flags

- `--db` DB — SQLite database path
- `--actor` ACTOR — actor recorded in the audit trail
- `--json` — emit JSON instead of text
- `--log-json` — log command start/finish as JSON lines on stderr (or ASTROVAULT_LOG_JSON=1)
- `--log-level` LOG_LEVEL — one of: `debug`, `info`, `warning`, `error`; enable logging at this level (or ASTROVAULT_LOG_LEVEL); text format unless --log-json
- `--log-file` LOG_FILE — also append log records to this file (created 0600)
- `--correlation-id` CORRELATION_ID — correlation id for this invocation's logs and error events (default: a fresh uuid4 hex)
- `--debug` — print a traceback for unexpected internal errors
- `--strict-actors` — require a registered active actor with the command's permission group for mutations (or ASTROVAULT_STRICT_ACTORS=1)
- `--version` — show program's version number and exit

## top level

| Command | Arguments | Description |
| --- | --- | --- |
| `astrovault health` | — | Report version and record counts. Partial answer: exits 1 when a database check fails (degraded). |
## site

| Command | Arguments | Description |
| --- | --- | --- |
| `astrovault site create` | `code` — required; `--name` NAME — required; `--latitude` LATITUDE_DEG — required; `--longitude` LONGITUDE_DEG — required; `--elevation-m` ELEVATION_M — required; `--country` COUNTRY; `--timezone` TIMEZONE — default `UTC`; `--notes` NOTES | Register a site. |
| `astrovault site show` | `code` — required | Show one site. |
| `astrovault site brief` | `code` — required; `--date` ON_DATE | One site's operating picture (exit 1 if it needs attention). Partial answer: exits 1 while the site needs attention. |
| `astrovault site list` | `--limit` LIMIT — default `100`; `--offset` OFFSET; `--search` SEARCH; `--status` STATUS | List sites. |
| `astrovault site status` | `code` — required; `status` — required; one of: `active`, `maintenance`, `decommissioned` | Change a site status. |
## telescope

| Command | Arguments | Description |
| --- | --- | --- |
| `astrovault telescope create` | `code` — required; `--site` SITE_CODE — required; `--name` NAME — required; `--aperture-m` APERTURE_M — required; `--focal-ratio` FOCAL_RATIO — required; `--mount` MOUNT_TYPE — required; one of: `equatorial`, `alt-azimuth`, `fork`, `german-equatorial`, `transit`; `--commissioned-on` COMMISSIONED_ON; `--hourly-rate` HOURLY_RATE; `--notes` NOTES | Register a telescope. |
| `astrovault telescope show` | `code` — required | Show one telescope. |
| `astrovault telescope list` | `--limit` LIMIT — default `100`; `--offset` OFFSET; `--search` SEARCH; `--status` STATUS; `--site` SITE_CODE | List telescopes. |
| `astrovault telescope status` | `code` — required; `status` — required; one of: `operational`, `maintenance`, `offline`, `decommissioned` | Change a telescope status. |
## instrument

| Command | Arguments | Description |
| --- | --- | --- |
| `astrovault instrument create` | `code` — required; `--name` NAME — required; `--kind` KIND — required; one of: `imager`, `spectrograph`, `photometer`, `polarimeter`, `coronagraph`, `interferometer`, `radio-receiver`, `lidar`; `--detector` DETECTOR; `--pixel-scale` PIXEL_SCALE_ARCSEC; `--notes` NOTES | Register an instrument. |
| `astrovault instrument show` | `code` — required | Show one instrument. |
| `astrovault instrument list` | `--limit` LIMIT — default `100`; `--offset` OFFSET; `--search` SEARCH; `--status` STATUS; `--telescope` TELESCOPE_CODE | List instruments. |
| `astrovault instrument mount` | `code` — required; `--telescope` TELESCOPE_CODE — required | Mount an instrument on a telescope. |
| `astrovault instrument status` | `code` — required; `status` — required; one of: `available`, `mounted`, `maintenance`, `retired` | Change a instrument status. |
| `astrovault instrument unmount` | `code` — required | Unmount an instrument. |
| `astrovault instrument maintenance` | `code` — required; `--on` | Toggle maintenance state. |
## institution

| Command | Arguments | Description |
| --- | --- | --- |
| `astrovault institution create` | `code` — required; `--name` NAME — required; `--country` COUNTRY; `--contact-email` CONTACT_EMAIL | Register an institution. |
| `astrovault institution show` | `code` — required | Show one institution. |
| `astrovault institution list` | `--limit` LIMIT — default `100`; `--offset` OFFSET; `--search` SEARCH; `--status` STATUS | List institutions. |
| `astrovault institution status` | `code` — required; `status` — required; one of: `active`, `suspended`, `closed` | Change a institution status. |
## investigator

| Command | Arguments | Description |
| --- | --- | --- |
| `astrovault investigator create` | `code` — required; `--institution` INSTITUTION_CODE — required; `--name` FULL_NAME — required; `--email` EMAIL — required; `--role` ROLE — one of: `principal-investigator`, `co-investigator`, `observer`, `student`; default `co-investigator` | Register an investigator. |
| `astrovault investigator show` | `code` — required | Show one investigator. |
| `astrovault investigator list` | `--limit` LIMIT — default `100`; `--offset` OFFSET; `--search` SEARCH; `--status` STATUS; `--institution` INSTITUTION_CODE | List investigators. |
| `astrovault investigator status` | `code` — required; `status` — required; one of: `active`, `suspended`, `departed` | Change a investigator status. |
## actor

| Command | Arguments | Description |
| --- | --- | --- |
| `astrovault actor create` | `code` — required; `--name` NAME — required; `--role` ROLE — one of: `admin`, `operator`, `observer`, `billing`, `safety-officer`; default `operator` | Register an actor (first actor bootstraps without authorisation). |
| `astrovault actor show` | `code` — required | Show one actor. |
| `astrovault actor list` | `--limit` LIMIT — default `100`; `--offset` OFFSET; `--search` SEARCH; `--status` STATUS; `--role` ROLE — one of: `admin`, `operator`, `observer`, `billing`, `safety-officer` | List actors. |
| `astrovault actor status` | `code` — required; `status` — required; one of: `active`, `disabled` | Change a actor status. |
| `astrovault actor role` | `code` — required; `role` — required; one of: `admin`, `operator`, `observer`, `billing`, `safety-officer` | Change an actor role. |
## audit

| Command | Arguments | Description |
| --- | --- | --- |
| `astrovault audit list` | `--actor-filter` ACTOR_FILTER; `--entity` ENTITY; `--entity-id` ENTITY_ID; `--since` SINCE — only entries at/after this ISO datetime; `--until` UNTIL — only entries at/before this ISO datetime; `--limit` LIMIT — default `100`; `--offset` OFFSET | List audit entries, newest first. |
## cycle

| Command | Arguments | Description |
| --- | --- | --- |
| `astrovault cycle create` | `code` — required; `--name` NAME — required; `--starts-on` STARTS_ON — required; `--ends-on` ENDS_ON — required; `--min-reviews` MIN_REVIEWS — default `2`; `--max-requested-hours` MAX_REQUESTED_HOURS — required; `--proprietary-months` PROPRIETARY_MONTHS — default `12` | Register an observing cycle. |
| `astrovault cycle show` | `code` — required | Show one cycle. |
| `astrovault cycle list` | `--limit` LIMIT — default `100`; `--offset` OFFSET; `--search` SEARCH; `--status` STATUS | List cycles. |
| `astrovault cycle status` | `code` — required; `status` — required; one of: `draft`, `open`, `review`, `closed` | Change a cycle status. |
## proposal

| Command | Arguments | Description |
| --- | --- | --- |
| `astrovault proposal create` | `code` — required; `--cycle` CYCLE_CODE — required; `--pi` PI_CODE — required; `--title` TITLE — required; `--abstract` ABSTRACT; `--science-category` SCIENCE_CATEGORY — required; one of: `exoplanets`, `stellar`, `galactic`, `extragalactic`, `cosmology`, `solar-system`, `transients`, `gravitational-waves`; `--requested-hours` REQUESTED_HOURS — required; `--program` PROGRAM_CODE; `--min-altitude-deg` MIN_ALTITUDE_DEG; `--max-airmass` MAX_AIRMASS; `--max-moon-illumination-percent` MAX_MOON_ILLUMINATION_PERCENT; `--min-moon-separation-deg` MIN_MOON_SEPARATION_DEG; `--twilight-level` TWILIGHT_LEVEL — one of: `civil`, `nautical`, `astronomical` | Draft a proposal. |
| `astrovault proposal show` | `code` — required | Show one proposal. |
| `astrovault proposal list` | `--limit` LIMIT — default `100`; `--offset` OFFSET; `--search` SEARCH; `--status` STATUS; `--cycle` CYCLE_CODE; `--pi` PI_CODE | List proposals. |
| `astrovault proposal submit` | `code` — required | Submit a draft proposal. |
| `astrovault proposal withdraw` | `code` — required | Withdraw a proposal. |
| `astrovault proposal decide` | `code` — required; `decision` — required; one of: `accepted`, `rejected`; `--panel` PANEL_CODE | Accept or reject a reviewed proposal. |
| `astrovault proposal link-program` | `code` — required; `--program` PROGRAM_CODE | Link a live proposal to a long-term program (or --clear). |
| `astrovault proposal add-co-investigator` | `code` — required; `--investigator` INVESTIGATOR_CODE — required | Add a co-investigator to a draft. |
| `astrovault proposal constraints` | `code` — required | Show a proposal's observing constraint profile. |
| `astrovault proposal set-constraints` | `code` — required; `--min-altitude-deg` MIN_ALTITUDE_DEG; `--max-airmass` MAX_AIRMASS; `--max-moon-illumination-percent` MAX_MOON_ILLUMINATION_PERCENT; `--min-moon-separation-deg` MIN_MOON_SEPARATION_DEG; `--twilight-level` TWILIGHT_LEVEL — one of: `civil`, `nautical`, `astronomical` | Revise part of a live proposal's constraint profile. |
| `astrovault proposal list-co-investigators` | `code` — required | List a proposal's co-investigators. |
## review

| Command | Arguments | Description |
| --- | --- | --- |
| `astrovault review add` | `--proposal` PROPOSAL_CODE — required; `--reviewer` REVIEWER_CODE — required; `--score` SCORE — required; `--recommendation` RECOMMENDATION — required; one of: `accept`, `accept-with-conditions`, `revise`, `reject`; `--comment` COMMENT | Review a submitted proposal. |
| `astrovault review list` | `--proposal` PROPOSAL_CODE — required; `--limit` LIMIT — default `100`; `--offset` OFFSET | List reviews for a proposal. |
## allocation

| Command | Arguments | Description |
| --- | --- | --- |
| `astrovault allocation award` | `--proposal` PROPOSAL_CODE — required; `--telescope` TELESCOPE_CODE — required; `--hours` ALLOCATED_HOURS — required; `--charge-credits` — debit the PI institution's credit account; `--allow-unfunded` — award recorded unfunded when credits are short | Award telescope hours to an accepted proposal. |
| `astrovault allocation list` | `--proposal` PROPOSAL_CODE; `--telescope` TELESCOPE_CODE; `--status` STATUS — one of: `awarded`, `declined`, `expired`; `--limit` LIMIT — default `100`; `--offset` OFFSET | List allocations. |
| `astrovault allocation decline` | `allocation_id` — required | Decline an awarded allocation. |
| `astrovault allocation expire` | `allocation_id` — required | Expire an awarded allocation. |
## target

| Command | Arguments | Description |
| --- | --- | --- |
| `astrovault target create` | `code` — required; `--name` NAME — required; `--object-type` OBJECT_TYPE — required; one of: `star`, `galaxy`, `nebula`, `cluster`, `planet`, `asteroid`, `comet`, `supernova`, `other`; `--ra-deg` RA_DEG; `--dec-deg` DEC_DEG; `--ra` RA_SEXAGESIMAL — right ascension HH:MM:SS.ss; `--dec` DEC_SEXAGESIMAL — declination [+-]DD:MM:SS.s; `--magnitude` MAGNITUDE; `--catalogue` CATALOGUE; `--notes` NOTES | Register a target. |
| `astrovault target show` | `code` — required | Show one target. |
| `astrovault target list` | `--limit` LIMIT — default `100`; `--offset` OFFSET; `--search` SEARCH; `--status` STATUS; `--object-type` OBJECT_TYPE — one of: `star`, `galaxy`, `nebula`, `cluster`, `planet`, `asteroid`, `comet`, `supernova`, `other` | List targets. |
| `astrovault target status` | `code` — required; `status` — required; one of: `active`, `retired` | Change a target status. |
## run

| Command | Arguments | Description |
| --- | --- | --- |
| `astrovault run create` | `code` — required; `--allocation` ALLOCATION_ID — required; `--telescope` TELESCOPE_CODE — required; `--instrument` INSTRUMENT_CODE; `--observer` OBSERVER_CODE — required; `--starts-at` STARTS_AT — required; `--ends-at` ENDS_AT — required; `--notes` NOTES; `--duty-operator` DUTY_OPERATOR_CODE; `--enforce-visibility` — refuse windows violating twilight/Moon constraints | Schedule an observing run against an allocation. |
| `astrovault run show` | `code` — required | Show one run. |
| `astrovault run list` | `--status` STATUS — one of: `scheduled`, `in_progress`, `completed`, `cancelled`, `weather_lost`, `interrupted`; `--telescope` TELESCOPE_CODE; `--observer` OBSERVER_CODE; `--allocation` ALLOCATION_ID; `--duty-operator` DUTY_OPERATOR_CODE; `--search` SEARCH; `--limit` LIMIT — default `100`; `--offset` OFFSET | List observing runs. |
| `astrovault run start` | `code` — required; `--override-conditions` OVERRIDE_CONDITIONS — reason to start despite unsafe conditions (audited) | Start a scheduled run (safety-gated). |
| `astrovault run complete` | `code` — required; `--actual-minutes` ACTUAL_MINUTES | Complete an in-progress run. |
| `astrovault run cancel` | `code` — required | Cancel a run. |
| `astrovault run weather-lost` | `code` — required | Mark a run lost to weather. |
| `astrovault run add-target` | `code` — required; `--target` TARGET_CODE — required; `--sequence` SEQUENCE — required; `--planned-minutes` PLANNED_MINUTES — required; `--priority` PRIORITY — one of: `critical`, `high`, `normal`, `low`; default `normal`; `--duty-operator` DUTY_OPERATOR_CODE; `--enforce-visibility` — refuse targets violating the constraint profile | Plan a target on a scheduled run. |
| `astrovault run remove-target` | `code` — required; `--target` TARGET_CODE — required | Remove a target from a scheduled run's plan. |
| `astrovault run list-targets` | `code` — required | List a run's target plan in sequence order. |
| `astrovault run reorder-targets` | `code` — required; `--order` ORDER — required; comma-separated target codes | Reorder a scheduled run's target plan. |
| `astrovault run mark-target` | `code` — required; `--target` TARGET_CODE — required; `status` — required; one of: `planned`, `observed`, `skipped` | Mark a planned target observed or skipped. |
| `astrovault run check-visibility` | `code` — required | Check planned targets against the proposal constraints. Partial answer: exits 1 while any planned target violates constraints. |
| `astrovault run schedule` | `--site` SITE_CODE — required; `--date` ON_DATE — required | Night schedule for a site on a UTC date. |
## astro

| Command | Arguments | Description |
| --- | --- | --- |
| `astrovault astro lst` | `--site` SITE_CODE; `--longitude` LONGITUDE_DEG; `--at` AT — UTC instant (default: now) | GMST and local sidereal time at an instant. |
| `astrovault astro altaz` | `--site` SITE_CODE — required; `--target` TARGET_CODE; `--ra-deg` RA_DEG; `--dec-deg` DEC_DEG; `--at` AT — UTC instant (default: now) | Altitude/azimuth of a target or coordinates from a site. |
| `astrovault astro separation` | `target_a` — required; `target_b` — required | Angular separation between two targets. |
| `astrovault astro twilight` | `--site` SITE_CODE — required; `--date` ON_DATE — required | Sunset and civil/nautical/astronomical twilight for a night. |
| `astrovault astro moon` | `--at` AT — UTC instant (default: now); `--target` TARGET_CODE | Moon age, illumination, phase, and position. |
## visibility

| Command | Arguments | Description |
| --- | --- | --- |
| `astrovault visibility target` | `target_code` — required; `--site` SITE_CODE — required; `--date` ON_DATE — required; `--min-altitude` MIN_ALTITUDE_DEG | Transit, rise/set, and dark visible minutes for one night. |
## schedule

| Command | Arguments | Description |
| --- | --- | --- |
| `astrovault schedule suggest` | `--telescope` TELESCOPE_CODE — required; `--date` ON_DATE — required; `--allocation` ALLOCATION_ID; `--candidate` CODE:MINUTES[:PRIORITY] — candidate target; repeatable (default: derive from planned targets) | Propose an ordered block plan for one night (no writes). Partial answer: exits 1 while any candidate is unscheduled. |
| `astrovault schedule apply` | `run_code` — required; `--telescope` TELESCOPE_CODE — required; `--date` ON_DATE — required; `--allocation` ALLOCATION_ID — required; `--observer` OBSERVER_CODE — required; `--instrument` INSTRUMENT_CODE; `--candidate` CODE:MINUTES[:PRIORITY] — candidate target; repeatable (default: derive from planned targets) | Book the suggested plan as a run with its target plan. |
## calibration-plan

| Command | Arguments | Description |
| --- | --- | --- |
| `astrovault calibration-plan create` | `code` — required; `--instrument` INSTRUMENT_CODE — required; `--kind` KIND — required; one of: `bias`, `dark`, `flat`, `arc`, `standard-star`, `twilight-flat`; `--cadence` CADENCE — required; one of: `nightly`, `weekly`, `per-run`, `on-demand`; `--required-count` REQUIRED_COUNT — required; `--exposure-seconds` EXPOSURE_SECONDS — required; exact decimal seconds, stored as integer milliseconds; `--valid-from` VALID_FROM; `--valid-until` VALID_UNTIL; `--notes` NOTES | Declare a calibration plan for an instrument. |
| `astrovault calibration-plan show` | `code` — required | Show one calibration plan. |
| `astrovault calibration-plan list` | `--limit` LIMIT — default `100`; `--offset` OFFSET; `--search` SEARCH; `--status` STATUS; `--instrument` INSTRUMENT_CODE; `--kind` KIND — one of: `bias`, `dark`, `flat`, `arc`, `standard-star`, `twilight-flat` | List calibration plans. |
| `astrovault calibration-plan status` | `code` — required; `status` — required; one of: `active`, `retired` | Change a calibration plan status. |
| `astrovault calibration-plan coverage` | `--from` FROM_DATE — required; `--to` TO_DATE — required; `--instrument` INSTRUMENT_CODE; `--kind` KIND — one of: `bias`, `dark`, `flat`, `arc`, `standard-star`, `twilight-flat` | Accepted frames vs required per plan (exit 1 on any deficit). Partial answer: exits 1 while any plan is in deficit. |
## calibration-frame

| Command | Arguments | Description |
| --- | --- | --- |
| `astrovault calibration-frame record` | `--plan` PLAN_CODE — required; `--run` RUN_CODE; `--captured-at` CAPTURED_AT — required; `--file` FILE_PATH — required; `--checksum` CHECKSUM_SHA256 — required; `--quality-notes` QUALITY_NOTES | Record a captured calibration frame. |
| `astrovault calibration-frame show` | `id` — required | Show one calibration frame. |
| `astrovault calibration-frame list` | `--plan` PLAN_CODE; `--run` RUN_CODE; `--status` STATUS — one of: `captured`, `accepted`, `rejected`; `--limit` LIMIT — default `100`; `--offset` OFFSET | List calibration frames. |
| `astrovault calibration-frame accept` | `id` — required; `--quality-notes` QUALITY_NOTES | Accept a captured calibration frame. |
| `astrovault calibration-frame reject` | `id` — required; `--reason` REASON — required; `--quality-notes` QUALITY_NOTES | Reject a calibration frame (reason required). |
## exposure

| Command | Arguments | Description |
| --- | --- | --- |
| `astrovault exposure create` | `--run` RUN_CODE — required; `--target` TARGET_CODE — required; `--instrument` INSTRUMENT_CODE — required; `--started-at` STARTED_AT — required; `--duration-seconds` DURATION_SECONDS; `--filter` FILTER_NAME — one of: `clear`, `U`, `B`, `V`, `R`, `I`, `g`, `r`, `i`, `z`, `H-alpha`, `OIII`, `SII`; `--readout-mode` READOUT_MODE — one of: `slow`, `fast`, `windowed`, `binned-2x2`, `binned-3x3`; `--config` CONFIG_CODE; `--seeing-arcsec` SEEING_ARCSEC; `--airmass` AIRMASS; `--notes` NOTES | Plan an exposure inside a run window. |
| `astrovault exposure show` | `id` — required | Show one exposure. |
| `astrovault exposure list` | `--run` RUN_CODE; `--target` TARGET_CODE; `--instrument` INSTRUMENT_CODE; `--status` STATUS — one of: `planned`, `captured`, `failed`; `--config` CONFIG_CODE; `--limit` LIMIT — default `100`; `--offset` OFFSET | List exposures. |
| `astrovault exposure capture` | `id` — required; `--seeing-arcsec` SEEING_ARCSEC; `--airmass` AIRMASS; `--notes` NOTES | Mark an exposure captured. |
| `astrovault exposure fail` | `id` — required; `--reason` REASON | Mark an exposure failed. |
## product

| Command | Arguments | Description |
| --- | --- | --- |
| `astrovault product create` | `code` — required; `--type` PRODUCT_TYPE — required; one of: `raw`, `reduced`, `calibrated`, `stack`, `spectrum`, `lightcurve`, `catalogue`; `--pipeline` PIPELINE_NAME — required; `--pipeline-version` PIPELINE_VERSION — required; `--file` FILE_PATH — required; `--size-bytes` SIZE_BYTES — required; `--checksum` CHECKSUM_SHA256 — required; `--exposure` EXPOSURE_ID; `--run` RUN_CODE; `--proprietary-until` PROPRIETARY_UNTIL; `--derived-from` DERIVED_FROM_CODE; `--notes` NOTES | Register a data product. |
| `astrovault product show` | `code` — required | Show one product. |
| `astrovault product list` | `--limit` LIMIT — default `100`; `--offset` OFFSET; `--search` SEARCH; `--status` STATUS; `--type` PRODUCT_TYPE — one of: `raw`, `reduced`, `calibrated`, `stack`, `spectrum`, `lightcurve`, `catalogue`; `--run` RUN_CODE | List products. |
| `astrovault product validate` | `code` — required | Mark a product validated. |
| `astrovault product withdraw` | `code` — required; `--reason` REASON | Withdraw a product (frees archive capacity). |
| `astrovault product lineage` | `code` — required | Show a product and its ancestor chain. |
| `astrovault product access` | `code` — required; `--on` ON_DATE | Public or embargoed on a date (exit 1 while embargoed/withdrawn). Partial answer: exits 1 while the product is embargoed. |
## archive

| Command | Arguments | Description |
| --- | --- | --- |
| `astrovault archive location-create` | `code` — required; `--name` NAME — required; `--medium` MEDIUM — required; one of: `disk`, `tape`, `cloud`, `object-storage`; `--capacity-bytes` CAPACITY_BYTES — required; `--notes` NOTES | Register an archive location. |
| `astrovault archive location-show` | `code` — required | Show one archive location. |
| `astrovault archive location-list` | `--limit` LIMIT — default `100`; `--offset` OFFSET; `--search` SEARCH; `--status` STATUS; `--medium` MEDIUM — one of: `disk`, `tape`, `cloud`, `object-storage` | List archive locations. |
| `astrovault archive location-status` | `code` — required; `status` — required; one of: `active`, `full`, `retired` | Change an archive location status. |
| `astrovault archive add` | `code` — required; `--location` LOCATION_CODE — required | Archive a validated product at a location. |
| `astrovault archive search` | `--target` TARGET_CODE; `--run` RUN_CODE; `--type` PRODUCT_TYPE — one of: `raw`, `reduced`, `calibrated`, `stack`, `spectrum`, `lightcurve`, `catalogue`; `--status` STATUS; `--location` LOCATION_CODE; `--from` FROM_DATE; `--to` TO_DATE; `--limit` LIMIT — default `100`; `--offset` OFFSET | Search archived and unarchived products. |
| `astrovault archive embargo` | `--on` ON_DATE | Public vs embargoed product counts and bytes. |
| `astrovault archive verify` | — | Reconcile checksums, lineage, and capacity (exit 1 on problems). Partial answer: exits 1 on any reconciliation problem. |
## maintenance

| Command | Arguments | Description |
| --- | --- | --- |
| `astrovault maintenance create` | `code` — required; `--scope-type` SCOPE_TYPE — required; one of: `site`, `telescope`, `instrument`; `--scope-code` SCOPE_CODE — required; `--kind` KIND — required; one of: `preventive`, `corrective`, `upgrade`, `inspection`, `emergency`; `--starts-at` STARTS_AT — required; `--ends-at` ENDS_AT — required; `--description` DESCRIPTION; `--assigned-to` ASSIGNED_TO; `--no-blocks-scheduling` — default `True`; window does not refuse overlapping run creation | Plan a maintenance window (exit 1 if booked runs are affected). Partial answer: exits 1 when booked runs are affected. |
| `astrovault maintenance show` | `code` — required | Show one maintenance window. |
| `astrovault maintenance list` | `--limit` LIMIT — default `100`; `--offset` OFFSET; `--search` SEARCH; `--status` STATUS; `--kind` KIND — one of: `preventive`, `corrective`, `upgrade`, `inspection`, `emergency`; `--scope-type` SCOPE_TYPE — one of: `site`, `telescope`, `instrument`; `--scope-code` SCOPE_CODE; `--assigned-to` ASSIGNED_TO | List maintenance windows. |
| `astrovault maintenance status` | `code` — required; `status` — required; one of: `planned`, `active`, `completed`, `cancelled` | Change a maintenance window status. |
| `astrovault maintenance due` | `--as-of` AS_OF; `--interval-days` INTERVAL_DAYS | Preventive-maintenance overdue report (exit 1 if any overdue). Partial answer: exits 1 while anything is overdue. |
| `astrovault maintenance set-interval` | `--scope-type` SCOPE_TYPE — required; one of: `site`, `telescope`, `instrument`; `--scope-code` SCOPE_CODE — required; `--days` INTERVAL_DAYS — required | Set one asset's preventive-maintenance interval in days. |
## interlock

| Command | Arguments | Description |
| --- | --- | --- |
| `astrovault interlock engage` | `code` — required; `--scope-type` SCOPE_TYPE — required; one of: `site`, `telescope`, `instrument`; `--scope-code` SCOPE_CODE — required; `--type` INTERLOCK_TYPE — required; one of: `wind-limit`, `humidity-limit`, `dome-fault`, `drive-fault`, `power`, `cooling`, `fire`, `manual-hold`; `--reason` REASON — required | Engage a safety interlock (reason required). |
| `astrovault interlock release` | `code` — required; `--reason` REASON | Release an interlock (a different actor than the engager). |
| `astrovault interlock show` | `code` — required | Show one safety interlock. |
| `astrovault interlock list` | `--limit` LIMIT — default `100`; `--offset` OFFSET; `--search` SEARCH; `--status` STATUS; `--type` INTERLOCK_TYPE — one of: `wind-limit`, `humidity-limit`, `dome-fault`, `drive-fault`, `power`, `cooling`, `fire`, `manual-hold`; `--scope-type` SCOPE_TYPE — one of: `site`, `telescope`, `instrument`; `--scope-code` SCOPE_CODE | List safety interlocks. |
## incident

| Command | Arguments | Description |
| --- | --- | --- |
| `astrovault incident create` | `code` — required; `--scope-type` SCOPE_TYPE — required; one of: `site`, `telescope`, `instrument`; `--scope-code` SCOPE_CODE — required; `--severity` SEVERITY — required; one of: `minor`, `major`, `critical`; `--title` TITLE — required; `--description` DESCRIPTION; `--occurred-at` OCCURRED_AT; `--maintenance-window` MAINTENANCE_WINDOW_CODE; `--run` RUN_CODE; `--assigned-staff` ASSIGNED_STAFF_CODE | Report an incident. |
| `astrovault incident show` | `code` — required | Show one incident. |
| `astrovault incident list` | `--limit` LIMIT — default `100`; `--offset` OFFSET; `--search` SEARCH; `--status` STATUS; `--severity` SEVERITY — one of: `minor`, `major`, `critical`; `--scope-type` SCOPE_TYPE — one of: `site`, `telescope`, `instrument`; `--scope-code` SCOPE_CODE; `--assigned-staff` ASSIGNED_STAFF_CODE | List incidents. |
| `astrovault incident assign` | `code` — required; `--staff` STAFF_CODE; `--clear` | Assign an open incident to a staff member (or --clear). |
| `astrovault incident status` | `code` — required; `status` — required; one of: `open`, `investigating`, `resolved`, `closed`; `--resolution` RESOLUTION | Change an incident status (resolving requires --resolution). |
| `astrovault incident escalate` | `code` — required; `--interlock` INTERLOCK_CODE — required; `--window` WINDOW_CODE — required; `--window-starts-at` WINDOW_STARTS_AT — required; `--window-ends-at` WINDOW_ENDS_AT — required; `--reason` REASON | Engage a manual hold and open emergency maintenance atomically. |
## conditions

| Command | Arguments | Description |
| --- | --- | --- |
| `astrovault conditions add` | `--site` SITE_CODE — required; `--recorded-at` RECORDED_AT — required; `--temperature-c` TEMPERATURE_C — required; `--humidity` HUMIDITY_PERCENT — required; `--wind-speed-ms` WIND_SPEED_MS — required; `--wind-direction` WIND_DIRECTION_DEG — required; `--pressure-hpa` PRESSURE_HPA — required; `--seeing-arcsec` SEEING_ARCSEC; `--cloud-cover` CLOUD_COVER_PERCENT | Record an environmental reading (exact tenths). |
| `astrovault conditions list` | `--site` SITE_CODE; `--limit` LIMIT — default `100`; `--offset` OFFSET | List environmental readings, newest first. |
| `astrovault conditions latest` | — | Latest reading per site. |
| `astrovault conditions thresholds` | `--site` SITE_CODE — required | Show a site's safety thresholds (defaults if unconfigured). |
| `astrovault conditions set-thresholds` | `--site` SITE_CODE — required; `--max-wind-ms` MAX_WIND_MS — required; `--max-humidity` MAX_HUMIDITY_PERCENT — required; `--min-temperature-c` MIN_TEMPERATURE_C — required; `--max-temperature-c` MAX_TEMPERATURE_C — required; `--max-reading-age-minutes` MAX_READING_AGE_MINUTES — default `180` | Configure a site's safety thresholds. |
| `astrovault conditions evaluate` | `--site` SITE_CODE — required; `--at` AT | Evaluate site conditions (exit 1 unless safe). Partial answer: exits 1 unless conditions are safe. |
## program

| Command | Arguments | Description |
| --- | --- | --- |
| `astrovault program create` | `code` — required; `--site` SITE_CODE — required; `--name` NAME — required; `--kind` KIND — required; one of: `public-night`, `school-visit`, `open-day`, `lecture`, `workshop`, `guided-tour`; `--starts-at` STARTS_AT — required; `--ends-at` ENDS_AT — required; `--capacity` CAPACITY — required; `--ticket-price` TICKET_PRICE — default `0`; decimal USD, exact cents (default free); `--guide` GUIDE_CODE; `--description` DESCRIPTION | Create a draft visitor program. |
| `astrovault program show` | `code` — required | Show one visitor program. |
| `astrovault program list` | `--limit` LIMIT — default `100`; `--offset` OFFSET; `--search` SEARCH; `--status` STATUS; `--site` SITE_CODE; `--kind` KIND — one of: `public-night`, `school-visit`, `open-day`, `lecture`, `workshop`, `guided-tour`; `--guide` GUIDE_CODE | List visitor programs. |
| `astrovault program status` | `code` — required; `status` — required; one of: `draft`, `open`, `full`, `completed`, `cancelled`; `--at` AT — evaluation instant for completion; `--override-reason` OVERRIDE_REASON — complete before the program ends, audited | Open, complete, or cancel a program (full is system-maintained). |
| `astrovault program report` | `code` — required | Capacity, booking totals, revenue, and refunds for one program. |
## booking

| Command | Arguments | Description |
| --- | --- | --- |
| `astrovault booking create` | `code` — required; `--program` PROGRAM_CODE — required; `--visitor-name` VISITOR_NAME — required; `--visitor-email` VISITOR_EMAIL — required; `--party-size` PARTY_SIZE — required; `--waitlist` — join the waitlist when the party does not fit | Book a party onto an open program. |
| `astrovault booking show` | `code` — required | Show one booking. |
| `astrovault booking list` | `--limit` LIMIT — default `100`; `--offset` OFFSET; `--search` SEARCH; `--status` STATUS; `--program` PROGRAM_CODE | List bookings. |
| `astrovault booking cancel` | `code` — required | Cancel a booking, refund it, and promote the waitlist. |
| `astrovault booking check-in` | `code` — required; `--at` AT | Check in a confirmed booking (from 2h before the program starts). |
| `astrovault booking no-show` | `code` — required; `--at` AT | Mark a confirmed booking no-show after the program ends. |
## credits

| Command | Arguments | Description |
| --- | --- | --- |
| `astrovault credits open` | `--institution` INSTITUTION_CODE — required | Open a credit account for an institution. |
| `astrovault credits show` | `--institution` INSTITUTION_CODE — required | Show one institution's credit balance. |
| `astrovault credits list` | `--limit` LIMIT — default `100`; `--offset` OFFSET | List credit accounts. |
| `astrovault credits transact` | `--institution` INSTITUTION_CODE — required; `--delta-minutes` DELTA_MINUTES — required; `--kind` KIND — required; one of: `grant`, `purchase`, `adjustment`, `expiry`; `--reference` REFERENCE; `--reason` REASON — required for adjustments | Post a grant, purchase, adjustment, or expiry to the ledger. |
| `astrovault credits ledger` | `--institution` INSTITUTION_CODE; `--kind` KIND — one of: `grant`, `purchase`, `allocation-charge`, `refund`, `adjustment`, `expiry`; `--limit` LIMIT — default `100`; `--offset` OFFSET | List credit ledger entries, newest first. |
| `astrovault credits verify` | — | Reconcile balances against the ledger (exit 1 on mismatch). Partial answer: exits 1 on any balance mismatch. |
## invoice

| Command | Arguments | Description |
| --- | --- | --- |
| `astrovault invoice create` | `code` — required; `--institution` INSTITUTION_CODE — required; `--tax-rate-basis-points` TAX_RATE_BASIS_POINTS; `--notes` NOTES | Create a draft invoice. |
| `astrovault invoice show` | `code` — required | Show one invoice. |
| `astrovault invoice list` | `--limit` LIMIT — default `100`; `--offset` OFFSET; `--search` SEARCH; `--status` STATUS; `--institution` INSTITUTION_CODE | List invoices. |
| `astrovault invoice add-line` | `invoice_code` — required; `--description` DESCRIPTION — required; `--kind` LINE_KIND — one of: `quantity`, `minutes`; default `quantity`; `--quantity` QUANTITY; `--quantity-minutes` QUANTITY_MINUTES; `--unit-price` UNIT_PRICE — required; decimal USD; per unit, or per hour for minutes lines; `--source-allocation` SOURCE_ALLOCATION_ID; `--source-run` SOURCE_RUN_CODE; `--source-program` SOURCE_PROGRAM_CODE | Add a quantity or minutes line to a draft invoice. |
| `astrovault invoice lines` | `invoice_code` — required; `--limit` LIMIT — default `100`; `--offset` OFFSET | List an invoice's lines. |
| `astrovault invoice issue` | `code` — required; `--issued-on` ISSUED_ON — required; `--due-on` DUE_ON — required | Issue a draft invoice with a due date. |
| `astrovault invoice void` | `code` — required | Void an unpaid draft or issued invoice. |
| `astrovault invoice pay` | `invoice_code` — required; `--amount` AMOUNT — required; decimal USD, exact cents; `--paid-on` PAID_ON — required; `--method` METHOD — required; one of: `bank-transfer`, `card`, `cash`, `credit`; `--reference` REFERENCE | Record a payment against an issued invoice. |
| `astrovault invoice payments` | `invoice_code` — required; `--limit` LIMIT — default `100`; `--offset` OFFSET | List an invoice's payments. |
| `astrovault invoice overdue` | `--as-of` AS_OF | Issued invoices past due with money outstanding (exit 1 if any). Partial answer: exits 1 while anything is overdue. |
| `astrovault invoice verify` | — | Reconcile totals, tax, and payments (exit 1 on problems). Partial answer: exits 1 on any reconciliation problem. |
## top level

| Command | Arguments | Description |
| --- | --- | --- |
| `astrovault export` | `--format` OUTPUT_FORMAT — one of: `json`, `csv`; default `json`; `--entities` ENTITIES — comma-separated filter; entities: actors, sites, institutions, telescopes, instruments, investigators, staff_members, cycles, targets, archive_locations, calibration_plans, proposals, visitor_programs; `--entity` ENTITY — single entity for CSV export; `--output` OUTPUT — output file (default: stdout) | Export a JSON bundle (or one entity as CSV) to a file or stdout. |
| `astrovault import` | `path` — required; input file, or - for stdin; `--format` INPUT_FORMAT — one of: `json`, `csv`; default `json`; `--entity` ENTITY — entity for CSV import; `--skip-invalid`; `--update-existing`; `--dry-run` | Import a JSON bundle or per-entity CSV (all-or-nothing by default). Partial answer: exits 1 when any row fails or a status downgrades. |
## backup

| Command | Arguments | Description |
| --- | --- | --- |
| `astrovault backup create` | `output` — required; `--force` — overwrite an existing backup | Create a backup file plus .meta.json sidecar (0600). |
| `astrovault backup list` | `directory` — required | List backups in a directory by their sidecars. |
| `astrovault backup info` | `path` — required | Show backup metadata and verify size/checksum. Partial answer: exits 1 when verification fails. |
| `astrovault backup restore` | `backup` — required; `--target` TARGET — target database (default: --db path); `--force`; `--yes` — confirm overwriting the target | Restore a backup (checksum-verified, atomic rename). |
## report

| Command | Arguments | Description |
| --- | --- | --- |
| `astrovault report utilisation` | `--site` SITE_CODE; `--telescope` TELESCOPE_CODE; `--cycle` CYCLE_CODE; `--from` FROM_DATE — inclusive UTC start date YYYY-MM-DD; `--to` TO_DATE — inclusive UTC end date YYYY-MM-DD; `--limit` LIMIT — default `100`; `--offset` OFFSET | Allocated vs run minutes per telescope, site, and cycle. |
| `astrovault report proposals` | `--cycle` CYCLE_CODE; `--from` FROM_DATE — inclusive UTC start date YYYY-MM-DD; `--to` TO_DATE — inclusive UTC end date YYYY-MM-DD; `--limit` LIMIT — default `100`; `--offset` OFFSET | Proposal decisions, demand vs award, and review scores. |
| `astrovault report archive` | `--from` FROM_DATE — inclusive UTC start date YYYY-MM-DD; `--to` TO_DATE — inclusive UTC end date YYYY-MM-DD; `--as-of` AS_OF — judgement date YYYY-MM-DD (default today); `--limit` LIMIT — default `100`; `--offset` OFFSET | Product holdings, embargo state, and growth by month. |
| `astrovault report billing` | `--institution` INSTITUTION_CODE; `--site` SITE_CODE; `--from` FROM_DATE — inclusive UTC start date YYYY-MM-DD; `--to` TO_DATE — inclusive UTC end date YYYY-MM-DD; `--as-of` AS_OF — judgement date YYYY-MM-DD (default today); `--limit` LIMIT — default `100`; `--offset` OFFSET | Invoice, credit, and visitor-program money. |
| `astrovault report safety` | `--site` SITE_CODE; `--from` FROM_DATE — inclusive UTC start date YYYY-MM-DD; `--to` TO_DATE — inclusive UTC end date YYYY-MM-DD; `--as-of` AS_OF — open-interlock judgement datetime (default now); `--limit` LIMIT — default `100`; `--offset` OFFSET | Incidents, interlocks, maintenance, and condition breaches. |
| `astrovault report observers` | `--institution` INSTITUTION_CODE; `--from` FROM_DATE — inclusive UTC start date YYYY-MM-DD; `--to` TO_DATE — inclusive UTC end date YYYY-MM-DD; `--limit` LIMIT — default `100`; `--offset` OFFSET | Runs, targets, proposals, and reviews per investigator. |
| `astrovault report catalogue` | — | List the available reports and their filters. |
## staff

| Command | Arguments | Description |
| --- | --- | --- |
| `astrovault staff create` | `code` — required; `--name` FULL_NAME — required; `--email` EMAIL — required; `--role` STAFF_ROLE — required; one of: `operator`, `engineer`, `astronomer-on-duty`, `safety-officer`, `manager`, `technician`; `--home-site` HOME_SITE_CODE; `--max-shift-minutes` MAX_SHIFT_MINUTES — default `720`; `--min-rest-minutes` MIN_REST_MINUTES — default `480` | Register a staff member. |
| `astrovault staff show` | `code` — required | Show one staff member. |
| `astrovault staff list` | `--limit` LIMIT — default `100`; `--offset` OFFSET; `--search` SEARCH; `--status` STATUS; `--role` STAFF_ROLE — one of: `operator`, `engineer`, `astronomer-on-duty`, `safety-officer`, `manager`, `technician`; `--home-site` HOME_SITE_CODE | List staff members. |
| `astrovault staff status` | `code` — required; `status` — required; one of: `active`, `on-leave`, `departed` | Change a staff member status. |
| `astrovault staff certify` | `--staff` STAFF_CODE — required; `--certification` CERTIFICATION — required; one of: `dome-operations`, `laser-safety`, `cryogenics`, `electrical`, `high-altitude`, `first-aid`, `instrument-specialist`; `--issued-on` ISSUED_ON — required; `--expires-on` EXPIRES_ON — required | Record a dated certification for a staff member. |
| `astrovault staff expiring` | `--as-of` AS_OF; `--within-days` WITHIN_DAYS — default `30`; `--limit` LIMIT — default `100`; `--offset` OFFSET | Certifications expired or expiring soon (exit 1 if any expired). Partial answer: exits 1 while any certification is expired. |
| `astrovault staff matrix` | `--as-of` AS_OF; `--role` STAFF_ROLE — one of: `operator`, `engineer`, `astronomer-on-duty`, `safety-officer`, `manager`, `technician`; `--limit` LIMIT — default `100`; `--offset` OFFSET | Latest certification status per member, pivoted by kind. |
| `astrovault staff certifications` | `--staff` STAFF_CODE — required; `--as-of` AS_OF; `--limit` LIMIT — default `100`; `--offset` OFFSET | List a staff member's certifications with derived status. |
## shift

| Command | Arguments | Description |
| --- | --- | --- |
| `astrovault shift create` | `code` — required; `--site` SITE_CODE — required; `--staff` STAFF_CODE — required; `--kind` SHIFT_KIND — required; one of: `night`, `day`, `maintenance`, `on-call`, `visitor-program`; `--starts-at` STARTS_AT — required; `--ends-at` ENDS_AT — required; `--required-certification` REQUIRED_CERTIFICATION — one of: `dome-operations`, `laser-safety`, `cryogenics`, `electrical`, `high-altitude`, `first-aid`, `instrument-specialist`; `--notes` NOTES | Roster a shift (overlap, rest, length, certification checked). |
| `astrovault shift show` | `code` — required | Show one shift. |
| `astrovault shift list` | `--limit` LIMIT — default `100`; `--offset` OFFSET; `--search` SEARCH; `--status` STATUS; `--site` SITE_CODE; `--staff` STAFF_CODE; `--kind` SHIFT_KIND — one of: `night`, `day`, `maintenance`, `on-call`, `visitor-program` | List shifts. |
| `astrovault shift status` | `code` — required; `status` — required; one of: `scheduled`, `active`, `completed`, `cancelled`, `no-show` | Change a shift status. |
| `astrovault shift set-requirement` | `--site` SITE_CODE — required; `--kind` SHIFT_KIND — required; one of: `night`, `day`, `maintenance`, `on-call`, `visitor-program`; `--min-staff` MIN_STAFF — required | Set a site's minimum roster for a shift kind. |
| `astrovault shift requirements` | `--site` SITE_CODE; `--limit` LIMIT — default `100`; `--offset` OFFSET | List site staffing requirements. |
| `astrovault shift check` | `--site` SITE_CODE — required; `--staff` STAFF_CODE — required; `--kind` SHIFT_KIND — required; one of: `night`, `day`, `maintenance`, `on-call`, `visitor-program`; `--starts-at` STARTS_AT — required; `--ends-at` ENDS_AT — required; `--required-certification` REQUIRED_CERTIFICATION — one of: `dome-operations`, `laser-safety`, `cryogenics`, `electrical`, `high-altitude`, `first-aid`, `instrument-specialist` | Dry-run a proposed shift (exit 1 if it would be refused). Partial answer: exits 1 when the proposed shift would be refused. |
| `astrovault shift available` | `--site` SITE_CODE — required; `--kind` SHIFT_KIND — required; one of: `night`, `day`, `maintenance`, `on-call`, `visitor-program`; `--starts-at` STARTS_AT — required; `--ends-at` ENDS_AT — required; `--required-certification` REQUIRED_CERTIFICATION — one of: `dome-operations`, `laser-safety`, `cryogenics`, `electrical`, `high-altitude`, `first-aid`, `instrument-specialist`; `--role` STAFF_ROLE — one of: `operator`, `engineer`, `astronomer-on-duty`, `safety-officer`, `manager`, `technician` | Who could take a proposed shift (exit 1 if nobody can). Partial answer: exits 1 when nobody can take the proposed shift. |
| `astrovault shift workload` | `--from` FROM_DATE — required; `--to` TO_DATE — required; `--site` SITE_CODE; `--limit` LIMIT — default `100`; `--offset` OFFSET | Rostered minutes and outcomes per staff member over a range. |
| `astrovault shift coverage` | `--site` SITE_CODE — required; `--date` ON_DATE — required; `--kind` SHIFT_KIND — one of: `night`, `day`, `maintenance`, `on-call`, `visitor-program` | Rostered vs minimum staff per kind (exit 1 if understaffed). Partial answer: exits 1 while any shift kind is understaffed. |
| `astrovault shift coverage-range` | `--site` SITE_CODE — required; `--from` FROM_DATE — required; `--to` TO_DATE — required; `--kind` SHIFT_KIND — one of: `night`, `day`, `maintenance`, `on-call`, `visitor-program` | Coverage per date over a range (exit 1 if any day understaffed). Partial answer: exits 1 while any date in the range is understaffed. |
| `astrovault shift plan` | `--site` SITE_CODE — required; `--from` FROM_DATE — required; `--to` TO_DATE — required; `--kind` SHIFT_KIND — required; one of: `night`, `day`, `maintenance`, `on-call`, `visitor-program`; `--required-certification` REQUIRED_CERTIFICATION — one of: `dome-operations`, `laser-safety`, `cryogenics`, `electrical`, `high-altitude`, `first-aid`, `instrument-specialist`; `--role` STAFF_ROLE — one of: `operator`, `engineer`, `astronomer-on-duty`, `safety-officer`, `manager`, `technician`; `--start-hour` START_HOUR; `--duration-minutes` DURATION_MINUTES | Propose assignments filling a staffing shortfall (exit 1 if unfilled). Partial answer: exits 1 while any date cannot be fully staffed. |
| `astrovault shift apply-plan` | `--site` SITE_CODE — required; `--from` FROM_DATE — required; `--to` TO_DATE — required; `--kind` SHIFT_KIND — required; one of: `night`, `day`, `maintenance`, `on-call`, `visitor-program`; `--required-certification` REQUIRED_CERTIFICATION — one of: `dome-operations`, `laser-safety`, `cryogenics`, `electrical`, `high-altitude`, `first-aid`, `instrument-specialist`; `--role` STAFF_ROLE — one of: `operator`, `engineer`, `astronomer-on-duty`, `safety-officer`, `manager`, `technician`; `--start-hour` START_HOUR; `--duration-minutes` DURATION_MINUTES | Roster the planner's proposals (exit 1 if any refused/unfilled). Partial answer: exits 1 while any proposal is refused or unfilled. |
| `astrovault shift calendar` | `--from` FROM_DATE — required; `--to` TO_DATE — required; `--site` SITE_CODE; `--staff` STAFF_CODE; `--kind` SHIFT_KIND — one of: `night`, `day`, `maintenance`, `on-call`, `visitor-program` | The roster as an iCalendar document for a range. |
## swap

| Command | Arguments | Description |
| --- | --- | --- |
| `astrovault swap request` | `code` — required; `--shift` SHIFT_CODE — required; `--requested-by` REQUESTED_BY — required; `--replacement` REPLACEMENT_STAFF_CODE — required; `--reason` REASON | Request handing a scheduled shift to another staff member. |
| `astrovault swap approve` | `code` — required | Approve a swap (actor must differ from requester; rechecked). |
| `astrovault swap reject` | `code` — required; `--reason` REASON — required | Reject a swap with a reason (actor must differ from requester). |
| `astrovault swap cancel` | `code` — required | Cancel your own pending swap request. |
| `astrovault swap show` | `code` — required | Show one swap request. |
| `astrovault swap list` | `--limit` LIMIT — default `100`; `--offset` OFFSET; `--search` SEARCH; `--status` STATUS; `--shift` SHIFT_CODE; `--requested-by` REQUESTED_BY; `--replacement` REPLACEMENT_STAFF_CODE | List swap requests. |
## oncall

| Command | Arguments | Description |
| --- | --- | --- |
| `astrovault oncall at` | `--site` SITE_CODE — required; `--at` AT | Who is on call at a site (exit 1 if nobody). Partial answer: exits 1 when nobody is on call. |
| `astrovault oncall next` | `--site` SITE_CODE — required; `--at` AT | Next on-call shift at a site (exit 1 if none rostered). Partial answer: exits 1 when no on-call shift is rostered. |
| `astrovault oncall gaps` | `--site` SITE_CODE — required; `--from` STARTS_AT — required; `--to` ENDS_AT — required | On-call coverage gaps over a range (exit 1 on any gap). Partial answer: exits 1 while any coverage gap stands. |
## handover

| Command | Arguments | Description |
| --- | --- | --- |
| `astrovault handover create` | `code` — required; `--site` SITE_CODE — required; `--outgoing` OUTGOING_STAFF_CODE — required; `--incoming` INCOMING_STAFF_CODE — required; `--summary` SUMMARY — required; `--outgoing-shift` OUTGOING_SHIFT_CODE; `--incoming-shift` INCOMING_SHIFT_CODE | Open a handover from outgoing to incoming staff. |
| `astrovault handover show` | `code` — required | Show one handover. |
| `astrovault handover list` | `--limit` LIMIT — default `100`; `--offset` OFFSET; `--search` SEARCH; `--status` STATUS; `--site` SITE_CODE; `--outgoing` OUTGOING_STAFF_CODE; `--incoming` INCOMING_STAFF_CODE | List handovers. |
| `astrovault handover digest` | `--site` SITE_CODE | Open handovers per site (exit 1 over unacknowledged critical items). Partial answer: exits 1 while any critical item is unacknowledged. |
| `astrovault handover add-item` | `code` — required; `--text` TEXT — required; `--severity` SEVERITY — one of: `minor`, `major`, `critical`; default `minor`; `--incident` INCIDENT_CODE | Add an open item to a handover. |
| `astrovault handover items` | `code` — required; `--limit` LIMIT — default `100`; `--offset` OFFSET | List a handover's items. |
| `astrovault handover acknowledge` | `item_id` — required; `--by` ACKNOWLEDGED_BY — required | Incoming staff acknowledges a handover item. |
| `astrovault handover resolve` | `item_id` — required | Resolve a handover item (critical must be acknowledged first). |
| `astrovault handover close` | `code` — required | Close a handover (refused over unacknowledged critical items). |
## nightlog

| Command | Arguments | Description |
| --- | --- | --- |
| `astrovault nightlog add` | `--site` SITE_CODE — required; `--author` AUTHOR_STAFF_CODE — required; `--category` CATEGORY — required; one of: `observation`, `weather`, `instrument`, `safety`, `visitor`, `maintenance`, `general`; `--text` TEXT — required; `--date` LOG_DATE; `--corrects` CORRECTS_ENTRY_ID | Append a night log entry (immutable once written). |
| `astrovault nightlog show` | `entry_id` — required | Show one night log entry. |
| `astrovault nightlog list` | `--site` SITE_CODE; `--date` LOG_DATE; `--author` AUTHOR_STAFF_CODE; `--category` CATEGORY — one of: `observation`, `weather`, `instrument`, `safety`, `visitor`, `maintenance`, `general`; `--from` FROM_DATE; `--to` TO_DATE; `--text-query` TEXT_QUERY; `--limit` LIMIT — default `100`; `--offset` OFFSET | List night log entries in log order. |
## config

| Command | Arguments | Description |
| --- | --- | --- |
| `astrovault config create` | `code` — required; `--instrument` INSTRUMENT_CODE — required; `--name` NAME — required; `--kind` KIND — required; one of: `imaging`, `spectroscopy`, `photometry`, `polarimetry`; `--filter` FILTER_NAME — one of: `clear`, `U`, `B`, `V`, `R`, `I`, `g`, `r`, `i`, `z`, `H-alpha`, `OIII`, `SII`; `--grating` GRATING; `--readout-mode` READOUT_MODE — one of: `slow`, `fast`, `windowed`, `binned-2x2`, `binned-3x3`; `--binning-x` BINNING_X; `--binning-y` BINNING_Y; `--gain` GAIN; `--gain-milli` GAIN_MILLI; `--default-exposure-seconds` DEFAULT_EXPOSURE_SECONDS; `--notes` NOTES; `--version` VERSION | Create a draft instrument configuration. |
| `astrovault config show` | `code` — required | Show one config. |
| `astrovault config list` | `--limit` LIMIT — default `100`; `--offset` OFFSET; `--search` SEARCH; `--status` STATUS; `--instrument` INSTRUMENT_CODE; `--kind` KIND — one of: `imaging`, `spectroscopy`, `photometry`, `polarimetry` | List configs. |
| `astrovault config update` | `code` — required; `--filter` FILTER_NAME — one of: `clear`, `U`, `B`, `V`, `R`, `I`, `g`, `r`, `i`, `z`, `H-alpha`, `OIII`, `SII`; `--grating` GRATING; `--readout-mode` READOUT_MODE — one of: `slow`, `fast`, `windowed`, `binned-2x2`, `binned-3x3`; `--binning-x` BINNING_X; `--binning-y` BINNING_Y; `--gain` GAIN; `--gain-milli` GAIN_MILLI; `--default-exposure-seconds` DEFAULT_EXPOSURE_SECONDS; `--notes` NOTES | Edit a draft configuration. |
| `astrovault config new-version` | `code` — required; `--new-code` NEW_CODE — required; `--filter` FILTER_NAME — one of: `clear`, `U`, `B`, `V`, `R`, `I`, `g`, `r`, `i`, `z`, `H-alpha`, `OIII`, `SII`; `--grating` GRATING; `--readout-mode` READOUT_MODE — one of: `slow`, `fast`, `windowed`, `binned-2x2`, `binned-3x3`; `--binning-x` BINNING_X; `--binning-y` BINNING_Y; `--gain` GAIN; `--gain-milli` GAIN_MILLI; `--default-exposure-seconds` DEFAULT_EXPOSURE_SECONDS; `--notes` NOTES | Clone a configuration as the next draft version. |
| `astrovault config activate` | `code` — required | Activate a config, retiring the incumbent for instrument+kind. |
| `astrovault config retire` | `code` — required | Retire a configuration. |
| `astrovault config active` | `--instrument` INSTRUMENT_CODE — required; `--kind` KIND — required; one of: `imaging`, `spectroscopy`, `photometry`, `polarimetry` | Show the active config for an instrument and kind. |
| `astrovault config check` | `code` — required; `--run` RUN_CODE — required | Check config compatibility with a run (exit 1 if incompatible). Partial answer: exits 1 while the config is incompatible with the run. |
## job

| Command | Arguments | Description |
| --- | --- | --- |
| `astrovault job create` | `code` — required; `--pipeline` PIPELINE_NAME — required; `--pipeline-version` PIPELINE_VERSION — required; `--product` PRODUCT_CODE; `--exposure` EXPOSURE_ID; `--run` RUN_CODE; `--priority` PRIORITY — one of: `critical`, `high`, `normal`, `low`; default `normal`; `--max-attempts` MAX_ATTEMPTS — default `3`; `--queued-at` QUEUED_AT; `--depends-on` DEPENDS_ON_LIST — default `[]`; job code this job waits for (repeatable); `--notes` NOTES | Queue a pipeline job over a product, exposure, or run. |
| `astrovault job show` | `code` — required | Show one job. |
| `astrovault job list` | `--status` STATUS — one of: `queued`, `running`, `succeeded`, `failed`, `cancelled`; `--priority` PRIORITY — one of: `critical`, `high`, `normal`, `low`; `--pipeline` PIPELINE_NAME; `--run` RUN_CODE; `--product` PRODUCT_CODE; `--worker` CLAIMED_BY; `--limit` LIMIT — default `100`; `--offset` OFFSET | List pipeline jobs in queue order. |
| `astrovault job claim` | `code` — required; `--at` AT | Claim a queued job as this worker. |
| `astrovault job claim-next` | `--at` AT | Claim the highest-priority unblocked job (exit 1 if none). Partial answer: exits 1 when no unblocked job is queued. |
| `astrovault job heartbeat` | `code` — required; `--at` AT | Report worker liveness for a running job. |
| `astrovault job succeed` | `code` — required; `--output-product` OUTPUT_PRODUCT_CODE; `--at` AT | Mark a running job succeeded, optionally linking its output. |
| `astrovault job fail` | `code` — required; `--reason` REASON — required; `--at` AT | Mark a running job failed with a reason. |
| `astrovault job cancel` | `code` — required; `--reason` REASON; `--at` AT | Cancel a queued or running job. |
| `astrovault job retry` | `code` — required; `--at` AT | Queue a failed job for its next attempt. |
| `astrovault job depend` | `code` — required; `--on` DEPENDS_ON_CODE — required | Add a dependency: this job waits for another to succeed. |
| `astrovault job undepend` | `code` — required; `--on` DEPENDS_ON_CODE — required | Remove a job dependency. |
| `astrovault job dependencies` | `code` — required | Show a job's prerequisites, dependents, and blockers. |
| `astrovault job graph` | `--root` ROOT_CODE; `--limit` LIMIT — default `500` | Dependency graph report (exit 1 if truncated). Partial answer: exits 1 when the graph is truncated. |
| `astrovault job stale` | `--as-of` AS_OF; `--older-than-minutes` OLDER_THAN_MINUTES — default `30`; `--limit` LIMIT — default `100` | Running jobs with no recent heartbeat (exit 1 if any). Partial answer: exits 1 while any running job has gone quiet. |
## notify

| Command | Arguments | Description |
| --- | --- | --- |
| `astrovault notify enqueue` | `--kind` KIND — required; one of: `proposal-decided`, `allocation-awarded`, `run-reminder`, `incident-critical`, `invoice-issued`, `invoice-overdue`, `booking-confirmed`, `maintenance-scheduled`, `run-interrupted`; `--to` RECIPIENT_EMAIL — required; `--dedupe-key` DEDUPE_KEY — required; `--value` VALUES_LIST — default `[]`; template placeholder key=value (repeatable) | Enqueue a templated notification. |
| `astrovault notify show` | `id` — required | Show one notification. |
| `astrovault notify list` | `--status` STATUS — one of: `pending`, `sent`, `failed`, `suppressed`; `--kind` KIND — one of: `proposal-decided`, `allocation-awarded`, `run-reminder`, `incident-critical`, `invoice-issued`, `invoice-overdue`, `booking-confirmed`, `maintenance-scheduled`, `run-interrupted`; `--to` RECIPIENT_EMAIL; `--limit` LIMIT — default `100`; `--offset` OFFSET | List notifications. |
| `astrovault notify dispatch` | `--dry-run`; `--mark-sent`; `--output` OUTPUT_PATH; `--limit` LIMIT — default `500` | Render pending mail for the external mailer (dry run unless --mark-sent). |
| `astrovault notify fail` | `id` — required; `--reason` REASON — required | Record the mailer's failure report for one notification. |
| `astrovault notify requeue` | `id` — required | Return a failed or suppressed notification to pending. |
| `astrovault notify suppress` | `email` — required; `--reason` REASON | Suppress an email address. |
| `astrovault notify unsuppress` | `email` — required | Remove an email address from suppression. |
| `astrovault notify suppressed` | `--limit` LIMIT — default `100`; `--offset` OFFSET | List suppressed email addresses. |
| `astrovault notify templates` | — | List notification kinds, placeholders, and templates. |
| `astrovault notify scan-overdue` | `--as-of` AS_OF | Enqueue overdue-invoice notices (idempotent). |
| `astrovault notify scan-run-reminders` | `--as-of` AS_OF; `--within-hours` WITHIN_HOURS — default `24` | Enqueue reminders for runs starting soon (idempotent). |
## panel

| Command | Arguments | Description |
| --- | --- | --- |
| `astrovault panel create` | `code` — required; `--cycle` CYCLE_CODE — required; `--name` NAME — required; `--chair` CHAIR_CODE — required; `--science-category` SCIENCE_CATEGORY — one of: `exoplanets`, `stellar`, `galactic`, `extragalactic`, `cosmology`, `solar-system`, `transients`, `gravitational-waves`; `--notes` NOTES | Form a TAC panel for a cycle (chair becomes chair member). |
| `astrovault panel show` | `code` — required | Show one panel. |
| `astrovault panel list` | `--limit` LIMIT — default `100`; `--offset` OFFSET; `--search` SEARCH; `--status` STATUS; `--cycle` CYCLE_CODE; `--science-category` SCIENCE_CATEGORY — one of: `exoplanets`, `stellar`, `galactic`, `extragalactic`, `cosmology`, `solar-system`, `transients`, `gravitational-waves`; `--chair` CHAIR_CODE | List panels. |
| `astrovault panel status` | `code` — required; `status` — required; one of: `forming`, `active`, `dissolved` | Change a panel status. |
| `astrovault panel add-member` | `code` — required; `--investigator` INVESTIGATOR_CODE — required | Add an investigator to a panel. |
| `astrovault panel remove-member` | `code` — required; `--investigator` INVESTIGATOR_CODE — required | Remove a member (not the chair, not with live assignments). |
| `astrovault panel members` | `code` — required | List panel members. |
| `astrovault panel declare-conflict` | `code` — required; `--investigator` INVESTIGATOR_CODE — required; `--institution` INSTITUTION_CODE; `--proposal` PROPOSAL_CODE; `--reason` REASON — required | Declare a member conflict with an institution or proposal. |
| `astrovault panel conflicts` | `code` — required; `--limit` LIMIT — default `100`; `--offset` OFFSET | List declared panel conflicts. |
| `astrovault panel remove-conflict` | `conflict_id` — required | Remove a declared conflict by id. |
| `astrovault panel recommend` | `code` — required; `--proposal` PROPOSAL_CODE — required; `--recommended-minutes` RECOMMENDED_MINUTES — required; `--rank` RANK — required; `--rationale` RATIONALE — required | Record a draft ranked recommendation for a proposal. |
| `astrovault panel update-recommendation` | `recommendation_id` — required; `--recommended-minutes` RECOMMENDED_MINUTES; `--rank` RANK; `--rationale` RATIONALE | Revise a draft recommendation. |
| `astrovault panel finalise-recommendation` | `recommendation_id` — required | Finalise a recommendation (needs a reviewing quorum). |
| `astrovault panel recommendation` | `recommendation_id` — required | Show one recommendation. |
| `astrovault panel recommendations` | `--panel` PANEL_CODE; `--proposal` PROPOSAL_CODE; `--status` STATUS — one of: `draft`, `final`; `--limit` LIMIT — default `100`; `--offset` OFFSET | List recommendations by panel, proposal, or status. |
## assignment

| Command | Arguments | Description |
| --- | --- | --- |
| `astrovault assignment assign` | `--panel` PANEL_CODE — required; `--proposal` PROPOSAL_CODE — required; `--reviewer` REVIEWER_CODE — required; `--due-on` DUE_ON — required | Assign a panel member to review a proposal. |
| `astrovault assignment auto-assign` | `--panel` PANEL_CODE — required; `--due-on` DUE_ON — required; `--buffer` BUFFER | Balance assignments across a panel (exit 1 if any proposal is short). Partial answer: exits 1 while any proposal cannot reach its target. |
| `astrovault assignment show` | `assignment_id` — required; `--as-of` AS_OF | Show one assignment (overdue is derived). |
| `astrovault assignment list` | `--panel` PANEL_CODE; `--proposal` PROPOSAL_CODE; `--reviewer` REVIEWER_CODE; `--status` STATUS — one of: `assigned`, `completed`, `declined`, `overdue`; `--as-of` AS_OF; `--limit` LIMIT — default `100`; `--offset` OFFSET | List assignments by panel, proposal, reviewer, or status. |
| `astrovault assignment complete` | `assignment_id` — required | Complete an assignment (requires the review on record). |
| `astrovault assignment decline` | `assignment_id` — required; `--reason` REASON — required | Decline an assignment with a reason, freeing reassignment. |
## ltp

| Command | Arguments | Description |
| --- | --- | --- |
| `astrovault ltp create` | `code` — required; `--pi` PI_CODE — required; `--title` TITLE — required; `--cycles-span` CYCLES_SPAN — required; `--total-requested-hours` TOTAL_REQUESTED_HOURS — required; `--notes` NOTES | Create a long-term research program. |
| `astrovault ltp show` | `code` — required | Show one long-term program. |
| `astrovault ltp list` | `--limit` LIMIT — default `100`; `--offset` OFFSET; `--search` SEARCH; `--status` STATUS; `--pi` PI_CODE | List long-term programs. |
| `astrovault ltp status` | `code` — required; `status` — required; one of: `active`, `completed`, `terminated` | Change a long-term program status. |
| `astrovault ltp progress` | `code` — required | Allocated/used minutes and completion across cycles. |
## rights

| Command | Arguments | Description |
| --- | --- | --- |
| `astrovault rights set-policy` | `--cycle` CYCLE_CODE — required; `--proprietary-months` PROPRIETARY_MONTHS — required | Set a cycle's default proprietary period in months. |
| `astrovault rights request-extension` | `--product` PRODUCT_CODE — required; `--months` EXTENSION_MONTHS — required; `--reason` REASON — required | Request a proprietary-period extension for a product. |
| `astrovault rights approve-extension` | `extension_id` — required; `--reason` REASON | Approve an extension (segregated from the requester). |
| `astrovault rights reject-extension` | `extension_id` — required; `--reason` REASON — required | Reject an extension with a reason (segregated). |
| `astrovault rights extension` | `extension_id` — required | Show one extension request. |
| `astrovault rights extensions` | `--product` PRODUCT_CODE; `--status` STATUS — one of: `pending`, `approved`, `rejected`; `--limit` LIMIT — default `100`; `--offset` OFFSET | List extension requests by product or status. |
| `astrovault rights releases` | `--as-of` AS_OF — required; `--within-days` WITHIN_DAYS — default `90`; `--limit` LIMIT — default `100`; `--offset` OFFSET | Upcoming embargo expiries and public-release dates. |
## telemetry

| Command | Arguments | Description |
| --- | --- | --- |
| `astrovault telemetry create` | `code` — required; `--scope-type` SCOPE_TYPE — required; one of: `site`, `telescope`, `instrument`; `--scope-code` SCOPE_CODE — required; `--name` NAME — required; `--unit` UNIT — required; one of: `celsius`, `kelvin`, `percent`, `volts`, `amps`, `watts`, `pascals`, `hectopascals`, `metres-per-second`, `arcseconds`, `millimetres`, `counts`, `dimensionless`; `--min-value` MIN_VALUE — required; `--max-value` MAX_VALUE — required; `--warn-low` WARN_LOW; `--warn-high` WARN_HIGH; `--crit-low` CRIT_LOW; `--crit-high` CRIT_HIGH; `--sampling-seconds` SAMPLING_SECONDS — default `60`; `--notes` NOTES | Create a telemetry channel on a site, telescope, or instrument. |
| `astrovault telemetry show` | `code` — required | Show one telemetry channel. |
| `astrovault telemetry list` | `--limit` LIMIT — default `100`; `--offset` OFFSET; `--search` SEARCH; `--status` STATUS; `--scope-type` SCOPE_TYPE — one of: `site`, `telescope`, `instrument`; `--scope-code` SCOPE_CODE; `--unit` UNIT — one of: `celsius`, `kelvin`, `percent`, `volts`, `amps`, `watts`, `pascals`, `hectopascals`, `metres-per-second`, `arcseconds`, `millimetres`, `counts`, `dimensionless` | List telemetry channels. |
| `astrovault telemetry status` | `code` — required; `status` — required; one of: `active`, `retired` | Change a telemetry channel status. |
| `astrovault telemetry record` | `--channel` CHANNEL_CODE — required; `--recorded-at` RECORDED_AT — required; `--value` VALUE; `--quality` QUALITY — one of: `good`, `suspect`, `bad`; `--value-milli` VALUE_MILLI | Record one reading (breaches open/update an alert). |
| `astrovault telemetry ingest` | `path` — required; `--format` INPUT_FORMAT — one of: `csv`, `jsonl`; `--skip-invalid`; `--dry-run` | Bulk-ingest readings from a CSV/JSON-lines file (exit 1 on row failures). Partial answer: exits 1 when any row fails. |
| `astrovault telemetry readings` | `--channel` CHANNEL_CODE; `--quality` QUALITY — one of: `good`, `suspect`, `bad`; `--breach-level` BREACH_LEVEL — one of: `none`, `warn`, `crit`; `--limit` LIMIT — default `100`; `--offset` OFFSET | List readings, newest first. |
| `astrovault telemetry latest` | `--channel` CHANNEL_CODE | Latest reading per channel. |
| `astrovault telemetry aggregate` | `--channel` CHANNEL_CODE — required; `--from` FROM_DATE; `--to` TO_DATE | Count/min/max/mean and breach counts for a channel. |
| `astrovault telemetry stale` | `--as-of` AS_OF; `--limit` LIMIT — default `100`; `--offset` OFFSET | Active channels with no reading within 3 sampling periods (exit 1 if any). Partial answer: exits 1 while any channel is stale. |
## alert

| Command | Arguments | Description |
| --- | --- | --- |
| `astrovault alert show` | `code` — required | Show one alert. |
| `astrovault alert list` | `--limit` LIMIT — default `100`; `--offset` OFFSET; `--search` SEARCH; `--status` STATUS; `--channel` CHANNEL_CODE; `--severity` SEVERITY — one of: `warn`, `crit` | List alerts. |
| `astrovault alert acknowledge` | `code` — required | Acknowledge an open alert. |
| `astrovault alert resolve` | `code` — required; `--resolution` RESOLUTION — required | Resolve an alert with a stated resolution. |
| `astrovault alert engage-interlock` | `code` — required; `--interlock` INTERLOCK_CODE — required; `--type` INTERLOCK_TYPE — one of: `wind-limit`, `humidity-limit`, `dome-fault`, `drive-fault`, `power`, `cooling`, `fire`, `manual-hold`; `--reason` REASON | Explicitly engage an interlock for a critical alert. |
| `astrovault alert record` | `--stream` STREAM_CODE — required; `--external-id` EXTERNAL_ID — required; `--received-at` RECEIVED_AT — required; `--ra-deg` RA_DEG; `--dec-deg` DEC_DEG; `--ra` RA_SEXAGESIMAL; `--dec` DEC_SEXAGESIMAL; `--ra-microarcsec` RA_MICROARCSEC; `--dec-microarcsec` DEC_MICROARCSEC; `--magnitude` MAGNITUDE; `--magnitude-milli` MAGNITUDE_MILLI; `--classification` CLASSIFICATION; `--score-bps` SCORE_BPS; `--payload` PAYLOAD; `--notes` NOTES | Record one alert packet (dedupe and triage applied). |
| `astrovault alert ingest` | `--stream` STREAM_CODE — required; `path` — required; `--format` INPUT_FORMAT — one of: `csv`, `jsonl`; `--skip-invalid`; `--dry-run` | Bulk-ingest alert packets from a file (exit 1 on row failures). Partial answer: exits 1 when any row fails. |
| `astrovault alert packet-show` | `id` — required | Show one alert packet. |
| `astrovault alert packet-list` | `--stream` STREAM_CODE; `--status` STATUS — one of: `new`, `triaged`, `promoted`, `rejected`, `duplicate`; `--classification` CLASSIFICATION; `--transient` TRANSIENT_CODE; `--limit` LIMIT — default `100`; `--offset` OFFSET | List alert packets, oldest first. |
| `astrovault alert triage` | `id` — required | Apply stream filter rules to one new packet (exit 1 if rejected). Partial answer: exits 1 when the packet is rejected by stream rules. |
| `astrovault alert promote` | `id` — required; `--transient` TRANSIENT_CODE — required | Promote one alert packet to a transient event. |
| `astrovault alert reject` | `id` — required; `--reason` REASON | Reject one alert packet by operator decision. |
## pointing

| Command | Arguments | Description |
| --- | --- | --- |
| `astrovault pointing create` | `code` — required; `--telescope` TELESCOPE_CODE — required; `--version` VERSION; `--azimuth-offset` AZIMUTH_OFFSET; `--altitude-offset` ALTITUDE_OFFSET; `--collimation` COLLIMATION; `--flexure-sin` FLEXURE_SIN; `--flexure-cos` FLEXURE_COS; `--notes` NOTES | Create a draft pointing model version for a telescope. |
| `astrovault pointing show` | `code` — required | Show one pointing model. |
| `astrovault pointing list` | `--limit` LIMIT — default `100`; `--offset` OFFSET; `--search` SEARCH; `--status` STATUS; `--telescope` TELESCOPE_CODE | List pointing models. |
| `astrovault pointing activate` | `code` — required | Activate a model, superseding the telescope's incumbent. |
| `astrovault pointing supersede` | `code` — required | Retire a draft/active model without a replacement. |
| `astrovault pointing active` | `--telescope` TELESCOPE_CODE — required | Show a telescope's active pointing model. |
| `astrovault pointing observe` | `--model` MODEL_CODE — required; `--recorded-at` RECORDED_AT — required; `--commanded-alt` COMMANDED_ALT — required; `--commanded-az` COMMANDED_AZ — required; `--measured-alt` MEASURED_ALT — required; `--measured-az` MEASURED_AZ — required; `--target` TARGET_CODE | Record a commanded vs measured pointing observation. |
| `astrovault pointing observations` | `--model` MODEL_CODE; `--target` TARGET_CODE; `--limit` LIMIT — default `100`; `--offset` OFFSET | List pointing observations. |
| `astrovault pointing report` | `--model` MODEL_CODE — required; `--acceptance-rms-milli-arcsec` ACCEPTANCE_RMS_MILLI_ARCSEC — default `5000` | RMS residual vs acceptance threshold (exit 1 unless accepted). Partial answer: exits 1 unless the model RMS is accepted. |
## focus

| Command | Arguments | Description |
| --- | --- | --- |
| `astrovault focus record` | `--telescope` TELESCOPE_CODE — required; `--instrument` INSTRUMENT_CODE; `--recorded-at` RECORDED_AT — required; `--temperature-c` TEMPERATURE_C — required; `--focus-position` FOCUS_POSITION — required; `--fwhm-arcsec` FWHM_ARCSEC — required; `--filter` FILTER_NAME — one of: `clear`, `U`, `B`, `V`, `R`, `I`, `g`, `r`, `i`, `z`, `H-alpha`, `OIII`, `SII` | Record one focus measurement. |
| `astrovault focus list` | `--telescope` TELESCOPE_CODE; `--instrument` INSTRUMENT_CODE; `--filter` FILTER_NAME — one of: `clear`, `U`, `B`, `V`, `R`, `I`, `g`, `r`, `i`, `z`, `H-alpha`, `OIII`, `SII`; `--limit` LIMIT — default `100`; `--offset` OFFSET | List focus records, newest first. |
| `astrovault focus regression` | `--telescope` TELESCOPE_CODE — required; `--instrument` INSTRUMENT_CODE; `--filter` FILTER_NAME — one of: `clear`, `U`, `B`, `V`, `R`, `I`, `g`, `r`, `i`, `z`, `H-alpha`, `OIII`, `SII`; `--from` FROM_DATE; `--to` TO_DATE; `--predict-temperature-c` PREDICT_TEMPERATURE_C; `--sigma-k` SIGMA_K — default `3` | Focus-temperature regression, outliers, and prediction. |
## detector

| Command | Arguments | Description |
| --- | --- | --- |
| `astrovault detector create` | `code` — required; `--instrument` INSTRUMENT_CODE — required; `--measured-on` MEASURED_ON — required; `--gain` GAIN — required; `--read-noise` READ_NOISE — required; `--dark-current` DARK_CURRENT — required; `--full-well-electrons` FULL_WELL_ELECTRONS — required; `--linearity-deviation-bps` LINEARITY_DEVIATION_BPS — required; `--bad-pixel-count` BAD_PIXEL_COUNT — required; `--total-pixel-count` TOTAL_PIXEL_COUNT; `--notes` NOTES | Record a draft detector characterisation. |
| `astrovault detector show` | `code` — required | Show one detector characterisation. |
| `astrovault detector list` | `--limit` LIMIT — default `100`; `--offset` OFFSET; `--search` SEARCH; `--status` STATUS; `--instrument` INSTRUMENT_CODE | List detector characterisations. |
| `astrovault detector evaluate` | `code` — required; `--max-read-noise-milli` MAX_READ_NOISE_MILLI; `--max-dark-current-micro` MAX_DARK_CURRENT_MICRO; `--max-linearity-bps` MAX_LINEARITY_BPS; `--max-bad-pixel-bps` MAX_BAD_PIXEL_BPS; `--min-full-well-electrons` MIN_FULL_WELL_ELECTRONS | Evaluate acceptance criteria (exit 1 unless passing). Partial answer: exits 1 unless acceptance criteria pass. |
| `astrovault detector accept` | `code` — required; `--max-read-noise-milli` MAX_READ_NOISE_MILLI; `--max-dark-current-micro` MAX_DARK_CURRENT_MICRO; `--max-linearity-bps` MAX_LINEARITY_BPS; `--max-bad-pixel-bps` MAX_BAD_PIXEL_BPS; `--min-full-well-electrons` MIN_FULL_WELL_ELECTRONS | Accept a draft that passes the acceptance criteria. |
| `astrovault detector drift` | `code` — required | Drift vs the previous accepted characterisation (bps). |
| `astrovault detector snr` | `code` — required; `--magnitude` MAGNITUDE — required; `--exposure-seconds` EXPOSURE_SECONDS — required; `--throughput-bps` THROUGHPUT_BPS — default `5000`; `--reference-flux-e-per-s` REFERENCE_FLUX_E_PER_S; `--sky-e-per-s-per-pixel` SKY_E_PER_S_PER_PIXEL — default `0`; `--aperture-pixels` APERTURE_PIXELS — default `1` | Exposure SNR from this detector's noise figures. |
## survey-field

| Command | Arguments | Description |
| --- | --- | --- |
| `astrovault survey-field create` | `code` — required; `--name` NAME — required; `--ra-deg` RA_DEG; `--dec-deg` DEC_DEG; `--ra` RA_SEXAGESIMAL; `--dec` DEC_SEXAGESIMAL; `--ra-microarcsec` RA_MICROARCSEC; `--dec-microarcsec` DEC_MICROARCSEC; `--radius-arcmin` RADIUS_ARCMIN; `--radius-arcmin-tenths` RADIUS_ARCMIN_TENTHS; `--priority` PRIORITY — default `3`; `--notes` NOTES | Create a survey field (exact centre, radius, priority). |
| `astrovault survey-field show` | `code` — required | Show one survey field. |
| `astrovault survey-field list` | `--limit` LIMIT — default `100`; `--offset` OFFSET; `--search` SEARCH; `--status` STATUS | List survey fields. |
| `astrovault survey-field status` | `code` — required; `status` — required; one of: `active`, `paused`, `completed` | Change a survey field status. |
## survey

| Command | Arguments | Description |
| --- | --- | --- |
| `astrovault survey create` | `code` — required; `--field` FIELD_CODE — required; `--telescope` TELESCOPE_CODE — required; `--instrument` INSTRUMENT_CODE; `--config` CONFIG_CODE; `--cadence-hours` CADENCE_HOURS — required; `--visits-planned` VISITS_PLANNED — required; `--visit-minutes` VISIT_MINUTES — default `60`; `--starts-on` STARTS_ON — required; `--ends-on` ENDS_ON — required; `--notes` NOTES | Create a survey cadence program. |
| `astrovault survey show` | `code` — required | Show one survey program. |
| `astrovault survey list` | `--limit` LIMIT — default `100`; `--offset` OFFSET; `--search` SEARCH; `--status` STATUS; `--field` FIELD_CODE; `--telescope` TELESCOPE_CODE; `--instrument` INSTRUMENT_CODE; `--config` CONFIG_CODE | List survey programs. |
| `astrovault survey status` | `code` — required; `status` — required; one of: `draft`, `active`, `paused`, `completed`, `cancelled` | Change a survey program status. |
| `astrovault survey generate-visits` | `code` — required; `--starts-at` STARTS_AT — required; `--count` COUNT | Generate cadence visits from a start instant (exit 1 on conflicts). Partial answer: exits 1 when any slot conflicts. |
| `astrovault survey visits` | `code` — required; `--status` STATUS — one of: `scheduled`, `completed`, `missed`, `weather-lost`, `cancelled`; `--limit` LIMIT — default `100`; `--offset` OFFSET | List a program's visits. |
| `astrovault survey visit-show` | `visit_id` — required | Show one survey visit. |
| `astrovault survey visit-status` | `visit_id` — required; `status` — required; one of: `scheduled`, `completed`, `missed`, `weather-lost`, `cancelled`; `--actual-at` ACTUAL_AT; `--run` RUN_CODE | Change a survey visit status (complete/missed/weather-lost/...). |
| `astrovault survey compliance` | `code` — required; `--from` FROM_DATE; `--to` TO_DATE | Cadence compliance report (exit 1 while non-compliant). Partial answer: exits 1 while the program is non-compliant. |
## transient

| Command | Arguments | Description |
| --- | --- | --- |
| `astrovault transient create` | `code` — required; `--source` SOURCE — required; one of: `gravitational-wave`, `gamma-ray-burst`, `supernova`, `asteroid`, `neutrino`, `manual`, `other`; `--discovered-at` DISCOVERED_AT — required; `--ra-deg` RA_DEG; `--dec-deg` DEC_DEG; `--ra` RA_SEXAGESIMAL; `--dec` DEC_SEXAGESIMAL; `--ra-microarcsec` RA_MICROARCSEC; `--dec-microarcsec` DEC_MICROARCSEC; `--magnitude` MAGNITUDE; `--magnitude-milli` MAGNITUDE_MILLI; `--uncertainty-arcmin` UNCERTAINTY_ARCMIN; `--uncertainty-arcmin-tenths` UNCERTAINTY_ARCMIN_TENTHS; `--classification` CLASSIFICATION — one of: `unclassified`, `supernova`, `kilonova`, `gamma-ray-burst`, `asteroid`, `comet`, `variable-star`, `other`; default `unclassified`; `--notes` NOTES | Record a transient event. |
| `astrovault transient show` | `code` — required; `--as-of` AS_OF | Show one transient event with its priority score. |
| `astrovault transient list` | `--limit` LIMIT — default `100`; `--offset` OFFSET; `--search` SEARCH; `--status` STATUS; `--source` SOURCE — one of: `gravitational-wave`, `gamma-ray-burst`, `supernova`, `asteroid`, `neutrino`, `manual`, `other`; `--classification` CLASSIFICATION — one of: `unclassified`, `supernova`, `kilonova`, `gamma-ray-burst`, `asteroid`, `comet`, `variable-star`, `other`; `--as-of` AS_OF | List transient events. |
| `astrovault transient status` | `code` — required; `status` — required; one of: `new`, `triaged`, `following`, `closed`, `rejected` | Change a transient event status. |
| `astrovault transient classify` | `code` — required; `classification` — required; one of: `unclassified`, `supernova`, `kilonova`, `gamma-ray-burst`, `asteroid`, `comet`, `variable-star`, `other`; `--as-of` AS_OF | Classify a transient event. |
| `astrovault transient score` | `code` — required; `--as-of` AS_OF | Priority score breakdown for one transient event. |
## followup

| Command | Arguments | Description |
| --- | --- | --- |
| `astrovault followup create` | `code` — required; `--event` EVENT_CODE — required; `--telescope` TELESCOPE_CODE — required; `--instrument` INSTRUMENT_CODE; `--proposal` PROPOSAL_CODE; `--allocation` ALLOCATION_ID; `--requested-minutes` REQUESTED_MINUTES — required; `--expires-at` EXPIRES_AT — required; `--notes` NOTES | Request target-of-opportunity follow-up time. |
| `astrovault followup show` | `code` — required; `--as-of` AS_OF | Show one follow-up request (derived expiry flag). |
| `astrovault followup list` | `--limit` LIMIT — default `100`; `--offset` OFFSET; `--search` SEARCH; `--status` STATUS; `--event` EVENT_CODE; `--proposal` PROPOSAL_CODE; `--telescope` TELESCOPE_CODE; `--requested-by` REQUESTED_BY; `--as-of` AS_OF; `--expired-only` | List follow-up requests. |
| `astrovault followup approve` | `code` — required; `--at` AT | Approve a follow-up request (segregated from the requester). |
| `astrovault followup decline` | `code` — required; `--reason` REASON — required; `--at` AT | Decline a follow-up request with a reason (segregated). |
| `astrovault followup expire` | `code` — required; `--at` AT | Expire a requested/approved follow-up past its deadline. |
| `astrovault followup schedule` | `code` — required; `--run` RUN_CODE — required; `--starts-at` STARTS_AT — required; `--observer` OBSERVER_CODE — required; `--allocation` ALLOCATION_ID; `--instrument` INSTRUMENT_CODE | Schedule an approved follow-up as an observing run (atomic). |
| `astrovault followup complete` | `code` — required; `--completed-at` COMPLETED_AT | Complete a scheduled follow-up. |
| `astrovault followup interrupt` | `code` — required; `--run` RUN_CODE — required; `--actual-minutes` ACTUAL_MINUTES — required; `--reason` REASON — required; `--at` AT | Interrupt a run for an approved follow-up (safety permission). |
| `astrovault followup report` | `--as-of` AS_OF; `--limit` LIMIT — default `100`; `--offset` OFFSET | Response-time report (exit 1 while expired requests pend). Partial answer: exits 1 while expired requests pend. |
## funding

| Command | Arguments | Description |
| --- | --- | --- |
| `astrovault funding create` | `code` — required; `--name` NAME — required; `--kind` KIND — required; one of: `government`, `foundation`, `industry`, `internal`, `in-kind`; `--contact-email` CONTACT_EMAIL — required; `--notes` NOTES | Create a funding source. |
| `astrovault funding summary` | — | Every funding source with its grant book. |
| `astrovault funding show` | `code` — required | Show one funding source. |
| `astrovault funding list` | `--limit` LIMIT — default `100`; `--offset` OFFSET; `--search` SEARCH; `--status` STATUS; `--kind` KIND — one of: `government`, `foundation`, `industry`, `internal`, `in-kind` | List funding sources. |
| `astrovault funding status` | `code` — required; `status` — required; one of: `active`, `closed` | Change a funding source status. |
## grant

| Command | Arguments | Description |
| --- | --- | --- |
| `astrovault grant create` | `code` — required; `--source` SOURCE_CODE — required; `--title` TITLE — required; `--pi` PI_CODE — required; `--institution` INSTITUTION_CODE — required; `--total` TOTAL; `--total-cents` TOTAL_CENTS; `--starts-on` STARTS_ON — required; `--ends-on` ENDS_ON — required; `--overhead-bps` OVERHEAD_BPS; `--reporting-cadence-months` REPORTING_CADENCE_MONTHS — default `12`; `--notes` NOTES | Create a grant (draft) from a funding source. |
| `astrovault grant show` | `code` — required | Show one grant with budget totals. |
| `astrovault grant list` | `--limit` LIMIT — default `100`; `--offset` OFFSET; `--search` SEARCH; `--status` STATUS; `--source` SOURCE_CODE; `--pi` PI_CODE; `--institution` INSTITUTION_CODE | List grants. |
| `astrovault grant status` | `code` — required; `status` — required; one of: `draft`, `active`, `completed`, `terminated`; `--override-reason` OVERRIDE_REASON | Change a grant status (completion gated on milestones). |
| `astrovault grant budget-add` | `code` — required; `--category` CATEGORY — required; one of: `personnel`, `equipment`, `travel`, `computing`, `operations`, `overhead`, `other`; `--allocated` ALLOCATED; `--allocated-cents` ALLOCATED_CENTS; `--notes` NOTES | Add a category budget line (sum capped at the award total). |
| `astrovault grant budget-adjust` | `code` — required; `--category` CATEGORY — required; one of: `personnel`, `equipment`, `travel`, `computing`, `operations`, `overhead`, `other`; `--allocated` ALLOCATED; `--allocated-cents` ALLOCATED_CENTS | Adjust a category budget line (not below counted spending). |
| `astrovault grant budget` | `code` — required; `--category` CATEGORY — one of: `personnel`, `equipment`, `travel`, `computing`, `operations`, `overhead`, `other`; `--limit` LIMIT — default `100`; `--offset` OFFSET | List a grant's budget lines. |
| `astrovault grant summary` | `--as-of` AS_OF | Portfolio summary across all grants and sources. |
| `astrovault grant burn-rate` | `code` — required; `--as-of` AS_OF | Burn-rate report per category (exit 1 at over-budget risk). Partial answer: exits 1 while any category is at over-budget risk. |
| `astrovault grant forecast` | `code` — required; `--as-of` AS_OF | Projected final spend per category (exit 1 on forecast overrun). Partial answer: exits 1 when a category forecasts an overrun. |
## expenditure

| Command | Arguments | Description |
| --- | --- | --- |
| `astrovault expenditure create` | `code` — required; `--grant` GRANT_CODE — required; `--category` CATEGORY — required; one of: `personnel`, `equipment`, `travel`, `computing`, `operations`, `overhead`, `other`; `--amount` AMOUNT; `--amount-cents` AMOUNT_CENTS; `--spent-on` SPENT_ON — required; `--payee` PAYEE — required; `--description` DESCRIPTION — required; `--period-override-reason` PERIOD_OVERRIDE_REASON; `--notes` NOTES | Record an expenditure against a grant category. |
| `astrovault expenditure show` | `code` — required | Show one expenditure. |
| `astrovault expenditure list` | `--limit` LIMIT — default `100`; `--offset` OFFSET; `--search` SEARCH; `--status` STATUS; `--grant` GRANT_CODE; `--category` CATEGORY — one of: `personnel`, `equipment`, `travel`, `computing`, `operations`, `overhead`, `other` | List expenditures. |
| `astrovault expenditure approve` | `code` — required | Approve an expenditure (segregated, category cap enforced). |
| `astrovault expenditure reject` | `code` — required; `--reason` REASON — required | Reject an expenditure with a reason (segregated). |
| `astrovault expenditure summary` | `code` — required; `--payee-limit` PAYEE_LIMIT — default `10` | Spending summary by category and payee for one grant. |
| `astrovault expenditure pending` | `--as-of` AS_OF; `--grant` GRANT_CODE; `--older-than-days` OLDER_THAN_DAYS — default `30`; `--limit` LIMIT — default `100`; `--offset` OFFSET | Recorded expenditures awaiting decision (exit 1 while stale). Partial answer: exits 1 while recorded expenditures are stale. |
| `astrovault expenditure reimburse` | `code` — required | Reimburse an approved expenditure. |
## agreement

| Command | Arguments | Description |
| --- | --- | --- |
| `astrovault agreement create` | `code` — required; `--institution` INSTITUTION_CODE — required; `--kind` KIND — required; one of: `mou`, `data-sharing`, `facility-access`, `joint-program`; `--starts-on` STARTS_ON — required; `--ends-on` ENDS_ON — required; `--guaranteed-minutes-per-cycle` GUARANTEED_MINUTES_PER_CYCLE; `--credit-terms` CREDIT_TERMS; `--notes` NOTES | Create a partner agreement (draft). |
| `astrovault agreement show` | `code` — required; `--as-of` AS_OF | Show one agreement (derived expiry). |
| `astrovault agreement list` | `--limit` LIMIT — default `100`; `--offset` OFFSET; `--search` SEARCH; `--status` STATUS; `--institution` INSTITUTION_CODE; `--kind` KIND — one of: `mou`, `data-sharing`, `facility-access`, `joint-program`; `--as-of` AS_OF | List partner agreements. |
| `astrovault agreement status` | `code` — required; `status` — required; one of: `draft`, `active`, `expired`, `terminated` | Change a partner agreement status. |
| `astrovault agreement summary` | `--as-of` AS_OF | All agreements with guarantees, awards, and in-kind totals. |
| `astrovault agreement compliance` | `code` — required; `--cycle` CYCLE_CODE; `--as-of` AS_OF | Guaranteed vs awarded minutes per cycle (exit 1 on shortfall). Partial answer: exits 1 while guaranteed minutes fall short. |
| `astrovault agreement expiring` | `--as-of` AS_OF; `--within-days` WITHIN_DAYS — default `90` | Active agreements ending soon (exit 1 while any in window). Partial answer: exits 1 while an active agreement ends in the window. |
| `astrovault agreement inkind-create` | `code` — required; `--agreement` AGREEMENT_CODE — required; `--description` DESCRIPTION — required; `--valued` VALUED; `--valued-cents` VALUED_CENTS; `--contributed-on` CONTRIBUTED_ON — required; `--notes` NOTES | Pledge an in-kind contribution under an agreement. |
| `astrovault agreement inkind-show` | `code` — required | Show one in-kind contribution. |
| `astrovault agreement inkind-list` | `--limit` LIMIT — default `100`; `--offset` OFFSET; `--search` SEARCH; `--status` STATUS; `--agreement` AGREEMENT_CODE | List in-kind contributions. |
| `astrovault agreement inkind-receive` | `code` — required | Mark a pledged contribution received. |
| `astrovault agreement inkind-verify` | `code` — required | Verify a received contribution (segregated). |
## milestone

| Command | Arguments | Description |
| --- | --- | --- |
| `astrovault milestone create` | `code` — required; `--grant` GRANT_CODE — required; `--title` TITLE — required; `--due-on` DUE_ON — required; `--evidence` EVIDENCE_REFERENCE; `--notes` NOTES | Create a grant milestone. |
| `astrovault milestone show` | `code` — required; `--as-of` AS_OF | Show one milestone (derived overdue). |
| `astrovault milestone list` | `--limit` LIMIT — default `100`; `--offset` OFFSET; `--search` SEARCH; `--status` STATUS; `--grant` GRANT_CODE; `--as-of` AS_OF; `--overdue-only` | List grant milestones. |
| `astrovault milestone submit` | `code` — required; `--evidence` EVIDENCE_REFERENCE | Submit a milestone with an evidence reference. |
| `astrovault milestone accept` | `code` — required | Accept a submitted milestone. |
| `astrovault milestone return` | `code` — required | Return a submitted milestone to pending. |
| `astrovault milestone summary` | `--grant` GRANT_CODE; `--as-of` AS_OF | Milestone counts by status with the next due. |
| `astrovault milestone overdue` | `--as-of` AS_OF; `--grant` GRANT_CODE; `--limit` LIMIT — default `100`; `--offset` OFFSET | Overdue milestones report (exit 1 while any stand). Partial answer: exits 1 while any milestone is overdue. |
## release

| Command | Arguments | Description |
| --- | --- | --- |
| `astrovault release create` | `code` — required; `--name` NAME — required; `--version-label` VERSION_LABEL — required; `--description` DESCRIPTION; `--doi` DOI; `--notes` NOTES | Create a draft data release. |
| `astrovault release show` | `code` — required | Show one release. |
| `astrovault release list` | `--limit` LIMIT — default `100`; `--offset` OFFSET; `--search` SEARCH; `--status` STATUS | List releases. |
| `astrovault release add-item` | `code` — required; `--product` PRODUCT_CODE — required | Add a validated/archived product. |
| `astrovault release remove-item` | `code` — required; `--product` PRODUCT_CODE — required | Remove a product from a draft release. |
| `astrovault release items` | `code` — required; `--limit` LIMIT — default `100`; `--offset` OFFSET | List items sorted by product code. |
| `astrovault release freeze` | `code` — required | Freeze a release, locking its item set. |
| `astrovault release publish` | `code` — required; `--published-on` PUBLISHED_ON | Publish a frozen release (exit 1 listing embargoed items). Partial answer: exits 1 listing embargoed items, publishing nothing. |
| `astrovault release withdraw` | `code` — required; `--reason` REASON | Withdraw a release. |
| `astrovault release manifest` | `code` — required | Deterministic checksum manifest. |
| `astrovault release verify` | `code` — required | Verify the stored manifest checksum (exit 1 on mismatch). Partial answer: exits 1 when the manifest does not match or was never published. |
| `astrovault release summary` | — | Release counts and published totals. |
## classify-project

| Command | Arguments | Description |
| --- | --- | --- |
| `astrovault classify-project create` | `code` — required; `--name` NAME — required; `--source-description` SOURCE_DESCRIPTION — required; `--question` QUESTION — required; `--option` OPTIONS; `--release` RELEASE_CODE; `--retirement-count` RETIREMENT_COUNT — default `5`; `--consensus-threshold-bps` CONSENSUS_THRESHOLD_BPS — default `6667`; `--notes` NOTES | Create a classification project with declared answer options. |
| `astrovault classify-project show` | `code` — required | Show one classification project. |
| `astrovault classify-project list` | `--limit` LIMIT — default `100`; `--offset` OFFSET; `--search` SEARCH; `--status` STATUS; `--release` RELEASE_CODE | List classification projects. |
| `astrovault classify-project status` | `code` — required; `status` — required; one of: `draft`, `active`, `paused`, `completed` | Change a classification project status. |
| `astrovault classify-project add-option` | `code` — required; `--option` OPTION — required; `--label` LABEL | Add an answer option while the project is draft. |
| `astrovault classify-project progress` | `code` — required | Subject and classification progress with exact bps. |
## subject

| Command | Arguments | Description |
| --- | --- | --- |
| `astrovault subject create` | `code` — required; `--project` PROJECT_CODE — required; `--image` IMAGE_REFERENCE — required; `--product` PRODUCT_CODE; `--gold`; `--gold-answer` GOLD_ANSWER; `--notes` NOTES | Create a subject (optionally gold-standard) in a project. |
| `astrovault subject show` | `code` — required | Show one subject. |
| `astrovault subject list` | `--limit` LIMIT — default `100`; `--offset` OFFSET; `--search` SEARCH; `--status` STATUS; `--project` PROJECT_CODE; `--product` PRODUCT_CODE; `--gold`, `--no-gold` | List subjects. |
| `astrovault subject consensus` | `code` — required | Per-option tallies and retirement progress. |
| `astrovault subject expert-queue` | `--project` PROJECT_CODE; `--limit` LIMIT — default `100`; `--offset` OFFSET | Subjects retired without consensus, oldest first. |
| `astrovault subject expert-verdict` | `code` — required; `--answer` ANSWER — required | Resolve a retired subject with an expert answer (segregated). |
## classification

| Command | Arguments | Description |
| --- | --- | --- |
| `astrovault classification record` | `--subject` SUBJECT_CODE — required; `--classifier` CLASSIFIER_ID — required; `--answer` ANSWER — required; `--weight` WEIGHT — default `1` | Record one classifier's answer to a subject. |
| `astrovault classification list` | `--subject` SUBJECT_CODE; `--project` PROJECT_CODE; `--classifier` CLASSIFIER_ID; `--answer` ANSWER_OPTION; `--limit` LIMIT — default `100`; `--offset` OFFSET | List classifications. |
| `astrovault classification import` | `path` — required; `--format` INPUT_FORMAT — one of: `csv`, `jsonl`; `--skip-invalid`; `--dry-run` | Bulk-import classifications from CSV/JSON-lines (exit 1 on row failures). Partial answer: exits 1 when any row fails. |
| `astrovault classification stats` | `classifier_id` — required; `--project` PROJECT_CODE | One classifier's agreement, gold accuracy, suggested weight. |
| `astrovault classification leaderboard` | `--project` PROJECT_CODE; `--limit` LIMIT — default `100`; `--offset` OFFSET | Classifiers ranked by votes. |
| `astrovault classification weight-suggestions` | `--project` PROJECT_CODE; `--limit` LIMIT — default `100`; `--offset` OFFSET | Classifiers ranked by gold accuracy with suggested weights. |
## preservation

| Command | Arguments | Description |
| --- | --- | --- |
| `astrovault preservation create` | `code` — required; `--name` NAME — required; `--fixity-interval-days` FIXITY_INTERVAL_DAYS — required; `--media-refresh-years` MEDIA_REFRESH_YEARS — required; `--copies-required` COPIES_REQUIRED — required; `--notes` NOTES | Create a preservation policy. |
| `astrovault preservation show` | `code` — required | Show one preservation policy. |
| `astrovault preservation list` | `--limit` LIMIT — default `100`; `--offset` OFFSET; `--search` SEARCH; `--status` STATUS | List preservation policies. |
| `astrovault preservation status` | `code` — required; `status` — required; one of: `active`, `retired` | Change a preservation policy status. |
| `astrovault preservation assign` | `--product` PRODUCT_CODE — required; `--policy` POLICY_CODE — required | Assign a product to a preservation policy. |
| `astrovault preservation unassign` | `--product` PRODUCT_CODE — required | Remove a product's preservation policy assignment. |
| `astrovault preservation compliance` | `--policy` POLICY_CODE; `--limit` LIMIT — default `100`; `--offset` OFFSET | Replication compliance (exit 1 while non-compliant). Partial answer: exits 1 while any assigned product is non-compliant. |
| `astrovault preservation refresh-due` | `--policy` POLICY_CODE — required; `--as-of` AS_OF; `--limit` LIMIT — default `100`; `--offset` OFFSET | Locations due for media refresh (exit 1 while holding copies). Partial answer: exits 1 while a due location holds copies. |
## copy

| Command | Arguments | Description |
| --- | --- | --- |
| `astrovault copy register` | `--product` PRODUCT_CODE — required; `--location` LOCATION_CODE — required; `--role` COPY_ROLE — required; one of: `primary`, `replica`, `offsite`; `--notes` NOTES | Register a replica/offsite copy (charges destination capacity). |
| `astrovault copy show` | `--product` PRODUCT_CODE — required; `--location` LOCATION_CODE — required | Show one product copy. |
| `astrovault copy list` | `--product` PRODUCT_CODE; `--location` LOCATION_CODE; `--role` COPY_ROLE — one of: `primary`, `replica`, `offsite`; `--fixity-status` FIXITY_STATUS — one of: `unknown`, `ok`, `mismatch`, `missing`; `--limit` LIMIT — default `100`; `--offset` OFFSET | List product copies. |
| `astrovault copy remove` | `--product` PRODUCT_CODE — required; `--location` LOCATION_CODE — required; `--reason` REASON | Remove a replica/offsite copy (frees its bytes). |
## fixity

| Command | Arguments | Description |
| --- | --- | --- |
| `astrovault fixity audit` | `code` — required; `--policy` POLICY_CODE — required; `--root` ROOT; `--all`; `--at` AT; `--limit` LIMIT — default `100`; `--notes` NOTES | Run a fixity audit (exit 1 on any mismatch/missing). Partial answer: exits 1 on any mismatch or missing copy. |
| `astrovault fixity show` | `code` — required | Show one fixity audit. |
| `astrovault fixity list` | `--limit` LIMIT — default `100`; `--offset` OFFSET; `--search` SEARCH; `--status` STATUS; `--policy` POLICY_CODE | List fixity audits. |
## media-migration

| Command | Arguments | Description |
| --- | --- | --- |
| `astrovault media-migration plan` | `code` — required; `--from` FROM_LOCATION_CODE — required; `--to` TO_LOCATION_CODE — required; `--policy` POLICY_CODE; `--force`; `--notes` NOTES | Plan a media migration from one location to another. |
| `astrovault media-migration execute` | `code` — required; `--batch-size` BATCH_SIZE — default `100` | Execute or resume a media migration (exit 1 if it fails part-way). Partial answer: exits 1 when execution fails part-way (resumable). |
| `astrovault media-migration cancel` | `code` — required; `--reason` REASON | Cancel a planned or failed media migration. |
| `astrovault media-migration show` | `code` — required | Show one media migration. |
| `astrovault media-migration list` | `--limit` LIMIT — default `100`; `--offset` OFFSET; `--search` SEARCH; `--status` STATUS; `--from` FROM_LOCATION_CODE; `--to` TO_LOCATION_CODE; `--policy` POLICY_CODE | List media migrations. |
## enclosure

| Command | Arguments | Description |
| --- | --- | --- |
| `astrovault enclosure create` | `code` — required; `--site` SITE_CODE — required; `--telescope` TELESCOPE_CODE; `--kind` KIND — required; one of: `dome`, `roll-off`, `clamshell`, `open-air`; `--slew-rate-milli-deg-per-sec` SLEW_RATE_MILLI_DEG_PER_SEC — required; `--notes` NOTES | Create an enclosure at a site. |
| `astrovault enclosure show` | `code` — required | Show one enclosure. |
| `astrovault enclosure list` | `--limit` LIMIT — default `100`; `--offset` OFFSET; `--search` SEARCH; `--status` STATUS; `--site` SITE_CODE; `--telescope` TELESCOPE_CODE; `--kind` KIND — one of: `dome`, `roll-off`, `clamshell`, `open-air` | List enclosures. |
| `astrovault enclosure status` | `code` — required; `status` — required; one of: `operational`, `maintenance`, `fault`, `decommissioned` | Change a enclosure status. |
| `astrovault enclosure open` | `code` — required; `--at` AT; `--azimuth-milli-deg` AZIMUTH_MILLI_DEG; `--reason` REASON | Open the shutter (gated on interlocks and conditions). |
| `astrovault enclosure close` | `code` — required; `--at` AT; `--azimuth-milli-deg` AZIMUTH_MILLI_DEG; `--reason` REASON | Close the shutter (never gated). |
| `astrovault enclosure rotate` | `code` — required; `--at` AT; `--azimuth-milli-deg` AZIMUTH_MILLI_DEG — required; `--reason` REASON | Rotate to an azimuth (requires open). |
| `astrovault enclosure fault` | `code` — required; `--at` AT; `--reason` REASON — required | Record an enclosure fault (blocks open until cleared). |
| `astrovault enclosure cleared` | `code` — required; `--at` AT; `--reason` REASON — required | Clear the active enclosure fault. |
| `astrovault enclosure events` | `--enclosure` ENCLOSURE_CODE — required; `--event` EVENT — one of: `open`, `close`, `rotate`, `fault`, `cleared`; `--limit` LIMIT — default `100`; `--offset` OFFSET | List enclosure events, newest first. |
## power

| Command | Arguments | Description |
| --- | --- | --- |
| `astrovault power create` | `code` — required; `--site` SITE_CODE — required; `--kind` KIND — required; one of: `grid`, `generator`, `ups`, `solar`, `battery`; `--capacity-watts` CAPACITY_WATTS — required; `--notes` NOTES | Create a power system at a site. |
| `astrovault power show` | `code` — required | Show one power system. |
| `astrovault power list` | `--limit` LIMIT — default `100`; `--offset` OFFSET; `--search` SEARCH; `--status` STATUS; `--site` SITE_CODE; `--kind` KIND — one of: `grid`, `generator`, `ups`, `solar`, `battery` | List power systems. |
| `astrovault power status` | `code` — required; `status` — required; one of: `operational`, `maintenance`, `fault`, `decommissioned` | Change a power system status. |
| `astrovault power reading` | `--system` POWER_SYSTEM_CODE — required; `--recorded-at` RECORDED_AT — required; `--load-watts` LOAD_WATTS — required; `--voltage-tenths` VOLTAGE_TENTHS — required; `--frequency-milli-hz` FREQUENCY_MILLI_HZ — required; `--notes` NOTES | Record a power reading (overload is recorded, not refused). |
| `astrovault power readings` | `--system` POWER_SYSTEM_CODE — required; `--limit` LIMIT — default `100`; `--offset` OFFSET | List power readings, newest first. |
| `astrovault power load` | `--site` SITE_CODE; `--at` AT; `--limit` LIMIT — default `100`; `--offset` OFFSET | Load vs capacity per system (exit 1 while overloaded). Partial answer: exits 1 while any power system is overloaded. |
| `astrovault power outage-create` | `code` — required; `--site` SITE_CODE — required; `--started-at` STARTED_AT — required; `--ended-at` ENDED_AT; `--cause` CAUSE — required; one of: `grid-failure`, `equipment-fault`, `weather`, `planned-maintenance`, `unknown`, `other`; `--system` POWER_SYSTEM_CODES_LIST — affected power system code (repeatable); `--notes` NOTES | Record a power outage at a site. |
| `astrovault power outage-show` | `code` — required; `--as-of` AS_OF | Show one outage with duration and interrupted runs. |
| `astrovault power outage-list` | `--limit` LIMIT — default `100`; `--offset` OFFSET; `--search` SEARCH; `--status` STATUS; `--site` SITE_CODE; `--cause` CAUSE — one of: `grid-failure`, `equipment-fault`, `weather`, `planned-maintenance`, `unknown`, `other` | List outages. |
| `astrovault power outage-end` | `code` — required; `--ended-at` ENDED_AT; `--cause` CAUSE — one of: `grid-failure`, `equipment-fault`, `weather`, `planned-maintenance`, `unknown`, `other` | End an ongoing outage. |
## cooling

| Command | Arguments | Description |
| --- | --- | --- |
| `astrovault cooling create` | `code` — required; `--site` SITE_CODE; `--instrument` INSTRUMENT_CODE; `--kind` KIND — required; one of: `cryocooler`, `chiller`, `hvac`, `liquid-nitrogen`, `other`; `--setpoint-c` SETPOINT_C — required; `--tolerance-c` TOLERANCE_C; `--notes` NOTES | Create a cooling system for a site or instrument. |
| `astrovault cooling show` | `code` — required | Show one cooling system. |
| `astrovault cooling list` | `--limit` LIMIT — default `100`; `--offset` OFFSET; `--search` SEARCH; `--status` STATUS; `--site` SITE_CODE; `--instrument` INSTRUMENT_CODE; `--kind` KIND — one of: `cryocooler`, `chiller`, `hvac`, `liquid-nitrogen`, `other` | List cooling systems. |
| `astrovault cooling status` | `code` — required; `status` — required; one of: `operational`, `maintenance`, `fault`, `decommissioned` | Change a cooling system status. |
| `astrovault cooling reading` | `--system` COOLING_SYSTEM_CODE — required; `--recorded-at` RECORDED_AT — required; `--temperature-c` TEMPERATURE_C — required; `--notes` NOTES | Record a cooling temperature reading. |
| `astrovault cooling readings` | `--system` COOLING_SYSTEM_CODE — required; `--limit` LIMIT — default `100`; `--offset` OFFSET | List cooling readings, newest first. |
| `astrovault cooling deviation` | `--system` COOLING_SYSTEM_CODE; `--from` FROM_DATE; `--to` TO_DATE; `--limit` LIMIT — default `100`; `--offset` OFFSET | Deviation from setpoint (exit 1 while out of band in range). Partial answer: exits 1 while any reading in range is out of band. |
## network

| Command | Arguments | Description |
| --- | --- | --- |
| `astrovault network create` | `code` — required; `--site` SITE_CODE — required; `--provider` PROVIDER — required; `--bandwidth-mbps` BANDWIDTH_MBPS — required; `--notes` NOTES | Create a network link at a site. |
| `astrovault network show` | `code` — required | Show one network link. |
| `astrovault network list` | `--limit` LIMIT — default `100`; `--offset` OFFSET; `--search` SEARCH; `--status` STATUS; `--site` SITE_CODE | List network links. |
| `astrovault network status` | `code` — required; `status` — required; one of: `operational`, `maintenance`, `fault`, `decommissioned` | Change a network link status. |
| `astrovault network check` | `--link` NETWORK_LINK_CODE — required; `--checked-at` CHECKED_AT — required; `--result` RESULT — required; one of: `ok`, `failed`; `--latency-milli-ms` LATENCY_MILLI_MS — required; `--packet-loss-bps` PACKET_LOSS_BPS — required; `--throughput-mbps` THROUGHPUT_MBPS — required; `--notes` NOTES | Record a link health check. |
| `astrovault network checks` | `--link` NETWORK_LINK_CODE — required; `--limit` LIMIT — default `100`; `--offset` OFFSET | List link checks, newest first. |
| `astrovault network sla` | `--site` SITE_CODE; `--from` FROM_DATE; `--to` TO_DATE; `--target-bps` TARGET_BPS — default `9900`; `--limit` LIMIT — default `100`; `--offset` OFFSET | SLA availability per link (exit 1 below target). Partial answer: exits 1 while any link is below its SLA target or unchecked. |
| `astrovault network transfer` | `--link` NETWORK_LINK_CODE — required; `--bytes` SIZE_BYTES; `--product` PRODUCT_CODE; `--throughput-mbps` THROUGHPUT_MBPS; `--efficiency-bps` EFFICIENCY_BPS — default `9000` | Estimate one transfer over a link (exact ceiling seconds). |
| `astrovault network transfer-queue` | `--link` NETWORK_LINK_CODE — required; `--product` PRODUCT_CODES_LIST — product code to replicate (repeatable); `--throughput-mbps` THROUGHPUT_MBPS; `--efficiency-bps` EFFICIENCY_BPS — default `9000` | Plan a sequential product replication queue over a link. |
## facility

| Command | Arguments | Description |
| --- | --- | --- |
| `astrovault facility readiness` | `--site` SITE_CODE — required; `--at` AT; `--sla-target-bps` SLA_TARGET_BPS — default `9900` | Composite readiness for one site (exit 1 while not ready). Partial answer: exits 1 while the site is not ready. |
| `astrovault facility report` | `--at` AT; `--sla-target-bps` SLA_TARGET_BPS — default `9900` | Readiness for every site (exit 1 while any site is unready). Partial answer: exits 1 while any site is not ready. |
## mirror

| Command | Arguments | Description |
| --- | --- | --- |
| `astrovault mirror create` | `code` — required; `--telescope` TELESCOPE_CODE — required; `--role` ROLE — required; one of: `primary`, `secondary`, `tertiary`, `fold`; `--diameter-m` DIAMETER_M — required; `--substrate` SUBSTRATE — required; one of: `borosilicate`, `zerodur`, `ule`, `fused-silica`, `silicon-carbide`, `beryllium`, `other`; `--coating` COATING — required; one of: `aluminium`, `silver`, `gold`, `protected-silver`, `dielectric`; `--coated-on` COATED_ON — required; `--reflectivity-bps` REFLECTIVITY_BPS — required; `--notes` NOTES | Register a stored mirror for a telescope. |
| `astrovault mirror show` | `code` — required; `--as-of` AS_OF | Show one mirror with predicted reflectivity. |
| `astrovault mirror list` | `--limit` LIMIT — default `100`; `--offset` OFFSET; `--search` SEARCH; `--status` STATUS; `--telescope` TELESCOPE_CODE; `--role` ROLE — one of: `primary`, `secondary`, `tertiary`, `fold`; `--coating` COATING — one of: `aluminium`, `silver`, `gold`, `protected-silver`, `dielectric`; `--substrate` SUBSTRATE — one of: `borosilicate`, `zerodur`, `ule`, `fused-silica`, `silicon-carbide`, `beryllium`, `other` | List mirrors. |
| `astrovault mirror install` | `code` — required; `--at` AT; `--notes` NOTES | Install a stored mirror in its telescope. |
| `astrovault mirror remove` | `code` — required; `--at` AT; `--notes` NOTES | Remove an installed mirror to storage. |
| `astrovault mirror coat` | `code` — required; `--at` AT; `--coating` COATING — one of: `aluminium`, `silver`, `gold`, `protected-silver`, `dielectric`; `--reflectivity-bps` REFLECTIVITY_BPS; `--notes` NOTES | Send to coating, or complete recoating with the result. |
| `astrovault mirror inspect` | `code` — required; `--at` AT; `--reflectivity-bps` REFLECTIVITY_BPS; `--notes` NOTES | Inspect, optionally recording measured reflectivity. |
| `astrovault mirror retire` | `code` — required; `--reason` REASON | Retire a stored or in-coating mirror. |
| `astrovault mirror events` | `--mirror` MIRROR_CODE — required; `--event` EVENT — one of: `install`, `remove`, `coat`, `clean`, `inspect`; `--limit` LIMIT — default `100`; `--offset` OFFSET | List mirror events, newest first. |
| `astrovault mirror clean` | `code` — required; `--cleaned-at` CLEANED_AT — required; `--method` METHOD — required; one of: `co2-snow`, `wet-wash`, `contact`; `--before-bps` REFLECTIVITY_BEFORE_BPS — required; `--after-bps` REFLECTIVITY_AFTER_BPS — required; `--operator` OPERATOR_STAFF_CODE; `--notes` NOTES | Record a cleaning with measured reflectivity either side. |
| `astrovault mirror cleanings` | `--mirror` MIRROR_CODE — required; `--method` METHOD — one of: `co2-snow`, `wet-wash`, `contact`; `--limit` LIMIT — default `100`; `--offset` OFFSET | List a mirror's cleanings, newest first. |
| `astrovault mirror predict` | `code` — required; `--on` ON_DATE; `--threshold-bps` THRESHOLD_BPS — default `8500` | Predicted reflectivity and recoat date on a date. |
| `astrovault mirror train` | `--telescope` TELESCOPE_CODE — required; `--as-of` AS_OF; `--threshold-bps` THRESHOLD_BPS — default `8500` | Installed optic train combined reflectivity (exit 1 if weak). Partial answer: exits 1 while the optic train is weak. |
| `astrovault mirror recoat-due` | `--telescope` TELESCOPE_CODE; `--threshold-bps` THRESHOLD_BPS — default `8500`; `--as-of` AS_OF; `--horizon-days` HORIZON_DAYS; `--limit` LIMIT — default `100`; `--offset` OFFSET | Mirrors due for recoating (exit 1 while any are due). Partial answer: exits 1 while any mirror is due for recoating. |
## cleaning

| Command | Arguments | Description |
| --- | --- | --- |
| `astrovault cleaning record` | `--mirror` MIRROR_CODE — required; `--cleaned-at` CLEANED_AT — required; `--method` METHOD — required; one of: `co2-snow`, `wet-wash`, `contact`; `--before-bps` REFLECTIVITY_BEFORE_BPS — required; `--after-bps` REFLECTIVITY_AFTER_BPS — required; `--operator` OPERATOR_STAFF_CODE; `--notes` NOTES | Record a cleaning with measured reflectivity either side. |
| `astrovault cleaning show` | `id` — required | Show one cleaning with gain and model prediction. |
| `astrovault cleaning effectiveness` | `--mirror` MIRROR_CODE; `--limit` LIMIT — default `100`; `--offset` OFFSET | Cleaning gain history per mirror, worst mean first. |
| `astrovault cleaning list` | `--mirror` MIRROR_CODE; `--method` METHOD — one of: `co2-snow`, `wet-wash`, `contact`; `--operator` OPERATOR_STAFF_CODE; `--limit` LIMIT — default `100`; `--offset` OFFSET | List cleanings, newest first. |
## iq

| Command | Arguments | Description |
| --- | --- | --- |
| `astrovault iq record` | `--site` SITE_CODE — required; `--telescope` TELESCOPE_CODE; `--recorded-at` RECORDED_AT — required; `--source` SOURCE — required; one of: `dimm`, `monitor`, `science-frame`, `manual`; `--seeing` SEEING — required; `--ellipticity` ELLIPTICITY; `--sky-brightness` SKY_BRIGHTNESS; `--extinction` EXTINCTION; `--environmental-reading-id` ENVIRONMENTAL_READING_ID; `--notes` NOTES | Record an image-quality reading at a site. |
| `astrovault iq show` | `id` — required | Show one image-quality reading. |
| `astrovault iq list` | `--site` SITE_CODE; `--telescope` TELESCOPE_CODE; `--source` SOURCE — one of: `dimm`, `monitor`, `science-frame`, `manual`; `--limit` LIMIT — default `100`; `--offset` OFFSET | List image-quality readings, newest first. |
| `astrovault iq nights` | `--site` SITE_CODE — required; `--from` FROM_DATE; `--to` TO_DATE; `--telescope` TELESCOPE_CODE; `--limit` LIMIT — default `100`; `--offset` OFFSET | Per-night seeing medians over a range (exit 1 while empty). Partial answer: exits 1 while the range holds no readings. |
| `astrovault iq summary` | `--site` SITE_CODE — required; `--night` NIGHT; `--telescope` TELESCOPE_CODE; `--threshold-milli` THRESHOLD_MILLI_LIST — seeing threshold in milli-arcsec (repeatable); `--max-median-seeing-milli` MAX_MEDIAN_SEEING_MILLI | Nightly IQ summary (exit 1 while empty or over ceiling). Partial answer: exits 1 while the night is empty or over the seeing ceiling. |
## throughput

| Command | Arguments | Description |
| --- | --- | --- |
| `astrovault throughput record` | `--instrument` INSTRUMENT_CODE — required; `--filter` FILTER_NAME — required; one of: `clear`, `U`, `B`, `V`, `R`, `I`, `g`, `r`, `i`, `z`, `H-alpha`, `OIII`, `SII`; `--measured-on` MEASURED_ON — required; `--throughput-bps` THROUGHPUT_BPS — required; `--zeropoint` ZEROPOINT — required; `--extinction` EXTINCTION; `--notes` NOTES | Record a throughput measurement for an instrument/filter. |
| `astrovault throughput show` | `id` — required | Show one throughput measurement with drift. |
| `astrovault throughput list` | `--instrument` INSTRUMENT_CODE; `--filter` FILTER_NAME — one of: `clear`, `U`, `B`, `V`, `R`, `I`, `g`, `r`, `i`, `z`, `H-alpha`, `OIII`, `SII`; `--limit` LIMIT — default `100`; `--offset` OFFSET | List throughput measurements, newest first. |
| `astrovault throughput trend` | `--instrument` INSTRUMENT_CODE; `--filter` FILTER_NAME — one of: `clear`, `U`, `B`, `V`, `R`, `I`, `g`, `r`, `i`, `z`, `H-alpha`, `OIII`, `SII`; `--max-decline-bps` MAX_DECLINE_BPS — default `500`; `--limit` LIMIT — default `100`; `--offset` OFFSET | Latest-vs-previous drift per pair (exit 1 on decline). Partial answer: exits 1 while any decline exceeds tolerance. |
| `astrovault throughput exposure` | `--instrument` INSTRUMENT_CODE — required; `--filter` FILTER_NAME — required; one of: `clear`, `U`, `B`, `V`, `R`, `I`, `g`, `r`, `i`, `z`, `H-alpha`, `OIII`, `SII`; `--magnitude` MAGNITUDE — required; `--target-snr` TARGET_SNR — required; `--sky-brightness` SKY_BRIGHTNESS — required; `--pixel-scale` PIXEL_SCALE — required; `--detector` DETECTOR_CODE; `--throughput-bps` THROUGHPUT_BPS; `--airmass` AIRMASS; `--extinction` EXTINCTION; `--aperture-pixels` APERTURE_PIXELS — default `1`; `--max-seconds` MAX_SECONDS — default `86400`; `--reference-flux-e-per-s` REFERENCE_FLUX_E_PER_S; `--read-noise-milli-e` READ_NOISE_MILLI_E; `--dark-micro-e-per-s-per-pixel` DARK_MICRO_E_PER_S_PER_PIXEL | Required exposure seconds for a target SNR. |
## publication

| Command | Arguments | Description |
| --- | --- | --- |
| `astrovault publication create` | `code` — required; `--title` TITLE — required; `--kind` KIND — required; one of: `journal-article`, `conference-proceeding`, `preprint`, `thesis`, `book-chapter`, `report`; `--journal` JOURNAL; `--year` YEAR; `--doi` DOI; `--arxiv-id` ARXIV_ID; `--drafted-on` DRAFTED_ON; `--notes` NOTES | Register a draft publication. |
| `astrovault publication show` | `code` — required | Show one publication with counts. |
| `astrovault publication list` | `--limit` LIMIT — default `100`; `--offset` OFFSET; `--search` SEARCH; `--status` STATUS; `--kind` KIND — one of: `journal-article`, `conference-proceeding`, `preprint`, `thesis`, `book-chapter`, `report`; `--year` YEAR | List publications. |
| `astrovault publication update` | `code` — required; `--title` TITLE; `--kind` KIND — one of: `journal-article`, `conference-proceeding`, `preprint`, `thesis`, `book-chapter`, `report`; `--journal` JOURNAL; `--year` YEAR; `--clear-year`; `--doi` DOI; `--arxiv-id` ARXIV_ID; `--notes` NOTES | Correct bibliographic metadata (empty doi/arxiv/journal clears). |
| `astrovault publication status` | `code` — required; `status` — required; one of: `draft`, `submitted`, `in-review`, `accepted`, `published`, `rejected`, `withdrawn`; `--on` ON_DATE; `--reason` REASON | Move a publication through its editorial lifecycle. |
| `astrovault publication add-author` | `code` — required; `--investigator` INVESTIGATOR_CODE; `--external-name` EXTERNAL_NAME; `--order` AUTHOR_ORDER; `--corresponding` — corresponding author; `--institution` INSTITUTION_CODE; `--notes` NOTES | Add an author (investigator or external name). |
| `astrovault publication authors` | `code` — required; `--limit` LIMIT — default `100`; `--offset` OFFSET | List a publication's byline in order. |
| `astrovault publication update-author` | `code` — required; `author_id` — required; `--corresponding` — mark corresponding; `--no-corresponding` — default `True`; unmark corresponding; `--institution` INSTITUTION_CODE; `--clear-institution`; `--notes` NOTES | Change an author's corresponding flag or affiliation. |
| `astrovault publication remove-author` | `code` — required; `author_id` — required | Remove one author by id. |
| `astrovault publication reorder-authors` | `code` — required; `--order` ORDER — required | Rewrite the byline order from author ids (3,1,2). |
| `astrovault publication record-citations` | `code` — required; `--count` CITATION_COUNT — required; `--source` SOURCE — required; one of: `ads`, `scopus`, `web-of-science`, `google-scholar`, `publisher`, `manual`, `other`; `--at` RECORDED_AT; `--correction-reason` CORRECTION_REASON; `--notes` NOTES | Record a citation snapshot from a named source. |
| `astrovault publication citations` | `code` — required; `--limit` LIMIT — default `100`; `--offset` OFFSET | List citation snapshots, newest first. |
| `astrovault publication link-proposal` | `code` — required; `--proposal` PROPOSAL_CODE — required | Link a publication to a proposal. |
| `astrovault publication unlink-proposal` | `code` — required; `--proposal` PROPOSAL_CODE — required | Unlink a publication from a proposal. |
| `astrovault publication link-product` | `code` — required; `--product` PRODUCT_CODE — required | Link a publication to a product. |
| `astrovault publication unlink-product` | `code` — required; `--product` PRODUCT_CODE — required | Unlink a publication from a product. |
| `astrovault publication link-release` | `code` — required; `--release` RELEASE_CODE — required | Link a publication to a release. |
| `astrovault publication unlink-release` | `code` — required; `--release` RELEASE_CODE — required | Unlink a publication from a release. |
| `astrovault publication link-grant` | `code` — required; `--grant` GRANT_CODE — required | Link a publication to a grant. |
| `astrovault publication unlink-grant` | `code` — required; `--grant` GRANT_CODE — required | Unlink a publication from a grant. |
| `astrovault publication links` | `code` — required | List every link of a publication. |
| `astrovault publication acknowledgement` | `code` — required; `--template` TEMPLATE | Generate the acknowledgement text (exit 1 while links missing). Partial answer: exits 1 while proposal/grant/facility links are missing. |
| `astrovault publication impact` | — | Impact counts per cycle, institution, and telescope. |
| `astrovault publication time-to-publication` | `--limit` LIMIT — default `100`; `--offset` OFFSET | Whole months from earliest award to publication. |
| `astrovault publication unpublished` | `--older-than-months` OLDER_THAN_MONTHS — default `36`; `--as-of` AS_OF; `--limit` LIMIT — default `100`; `--offset` OFFSET | Old awarded allocations with no impact publication (exit 1 while any). Partial answer: exits 1 while old allocations lack an impact publication. |
## bibliography

| Command | Arguments | Description |
| --- | --- | --- |
| `astrovault bibliography export` | `--kind` KIND — one of: `journal-article`, `conference-proceeding`, `preprint`, `thesis`, `book-chapter`, `report`; `--year` YEAR; `--status` STATUS — one of: `accepted`, `published` | Export accepted/published publications as BibTeX. |
| `astrovault bibliography import` | `path` — required; input file, or - for stdin; `--status` STATUS — one of: `draft`, `submitted`, `in-review`, `accepted`, `published`, `rejected`, `withdrawn`; default `published`; `--skip-invalid`; `--dry-run` | Import a BibTeX file (exit 1 when any entry fails). Partial answer: exits 1 when any entry fails. |
## top level

| Command | Arguments | Description |
| --- | --- | --- |
| `astrovault metrics` | `--format` FORMAT — one of: `json`, `prometheus`; output format (default: report text, or JSON with --json); `--output` OUTPUT — write the exposition to this file atomically instead of stdout | Record counts by status for the main entities. |
## errors

| Command | Arguments | Description |
| --- | --- | --- |
| `astrovault errors list` | `--limit` LIMIT — default `100`; `--offset` OFFSET; `--error-code` ERROR_CODE | List recorded errors, newest first. |
| `astrovault errors show` | `id` — required | Show one recorded error. |
| `astrovault errors summary` | — | Error totals grouped by code and exit code. |
| `astrovault errors prune` | `--older-than-days` OLDER_THAN_DAYS — required | Delete recorded errors older than a retention horizon. |
## vo

| Command | Arguments | Description |
| --- | --- | --- |
| `astrovault vo tables` | `--as-of` AS_OF | List queryable VO tables with visible row counts. |
| `astrovault vo columns` | `table` — required | List column specs of one VO table. |
| `astrovault vo cone` | `--ra` RA_DEG — required; `--dec` DEC_DEG — required; `--radius-deg` RADIUS_DEG — required; `--limit` LIMIT — default `100`; `--offset` OFFSET; `--as-of` AS_OF; `--format` FORMAT — one of: `votable`, `csv`, `json`; `--output` OUTPUT | Cone search active targets by centre and radius. |
| `astrovault vo query` | `adql` — required; `--as-of` AS_OF; `--max-rows` MAX_ROWS — default `1000`; `--format` FORMAT — one of: `votable`, `csv`, `json`; `--output` OUTPUT | Run one ADQL subset query (exit 1 when truncated). Partial answer: exits 1 when the result is truncated at the row cap. |
| `astrovault vo save-query` | `code` — required; `--name` NAME — required; `--adql` ADQL — required; `--visibility` VISIBILITY — one of: `public`, `private`; default `private`; `--notes` NOTES | Save a validated ADQL query under a code. |
| `astrovault vo list-queries` | `--limit` LIMIT — default `100`; `--offset` OFFSET; `--visibility` VISIBILITY — one of: `public`, `private`; `--owner` OWNER_ACTOR | List saved queries visible to the actor. |
| `astrovault vo show-query` | `code` — required | Show one saved query visible to the actor. |
| `astrovault vo update-query` | `code` — required; `--name` NAME; `--adql` ADQL; `--visibility` VISIBILITY — one of: `public`, `private`; `--notes` NOTES | Update a saved query you own (ADQL revalidated). |
| `astrovault vo delete-query` | `code` — required | Delete a saved query you own. |
| `astrovault vo run-saved` | `code` — required; `--as-of` AS_OF; `--max-rows` MAX_ROWS — default `1000`; `--format` FORMAT — one of: `votable`, `csv`, `json`; `--output` OUTPUT | Run a saved query, recording the run (exit 1 when truncated). Partial answer: exits 1 when the result is truncated at the row cap. |
## candidate

| Command | Arguments | Description |
| --- | --- | --- |
| `astrovault candidate create` | `code` — required; `--target` TARGET_CODE — required; `--name` NAME — required; `--period-days` PERIOD_DAYS; `--period-micro-days` PERIOD_MICRO_DAYS; `--period-uncertainty-micro-days` PERIOD_UNCERTAINTY_MICRO_DAYS; `--epoch-days` EPOCH_DAYS; `--epoch-micro-days` EPOCH_MICRO_DAYS; `--epoch-uncertainty-micro-days` EPOCH_UNCERTAINTY_MICRO_DAYS; `--duration-minutes` DURATION_MINUTES — required; `--depth-ppm` DEPTH_PPM — required; `--discovery-method` DISCOVERY_METHOD — one of: `transit`, `radial-velocity`, `direct-imaging`, `microlensing`, `transit-timing`, `astrometry`, `pulsar-timing`, `other`; default `transit`; `--status` STATUS — one of: `candidate`, `confirmed`, `false-positive`, `retired`; default `candidate`; `--notes` NOTES | Create a planet candidate with its initial ephemeris. |
| `astrovault candidate show` | `code` — required | Show one planet candidate. |
| `astrovault candidate list` | `--limit` LIMIT — default `100`; `--offset` OFFSET; `--search` SEARCH; `--status` STATUS; `--target` TARGET_CODE; `--discovery-method` DISCOVERY_METHOD — one of: `transit`, `radial-velocity`, `direct-imaging`, `microlensing`, `transit-timing`, `astrometry`, `pulsar-timing`, `other` | List planet candidates. |
| `astrovault candidate status` | `code` — required; `status` — required; one of: `candidate`, `confirmed`, `false-positive`, `retired` | Change a planet candidate status. |
| `astrovault candidate update` | `code` — required; `--name` NAME; `--duration-minutes` DURATION_MINUTES; `--depth-ppm` DEPTH_PPM; `--discovery-method` DISCOVERY_METHOD — one of: `transit`, `radial-velocity`, `direct-imaging`, `microlensing`, `transit-timing`, `astrometry`, `pulsar-timing`, `other`; `--notes` NOTES | Correct name/duration/depth/method/notes (not the ephemeris). |
| `astrovault candidate priority` | `--site` SITE_CODE — required; `--instrument` INSTRUMENT_CODE — required; `--filter` FILTER_NAME — one of: `clear`, `U`, `B`, `V`, `R`, `I`, `g`, `r`, `i`, `z`, `H-alpha`, `OIII`, `SII`; default `V`; `--from` FROM_DATE; `--horizon-days` HORIZON_DAYS — default `30`; `--min-altitude-deg` MIN_ALTITUDE_DEG — default `20.0`; `--throughput-bps` THROUGHPUT_BPS; `--sky-brightness` SKY_BRIGHTNESS — default `21.5`; `--pixel-scale` PIXEL_SCALE — default `0.5`; `--aperture-pixels` APERTURE_PIXELS — default `25`; `--limit` LIMIT — default `100`; `--offset` OFFSET | Rank follow-up by next observable transit and depth SNR. Partial answer: exits 1 while a candidate lacks a window or depth SNR. |
## transit

| Command | Arguments | Description |
| --- | --- | --- |
| `astrovault transit predict` | `code` — required; `--from` FROM_DATE — required; `--to` TO_DATE — required; `--limit` LIMIT — default `100`; `--offset` OFFSET | Predict transit windows in a date range (exit 1 when truncated). Partial answer: exits 1 when the page does not reach the last cycle. |
| `astrovault transit observable` | `code` — required; `--site` SITE_CODE — required; `--from` FROM_DATE — required; `--to` TO_DATE — required; `--min-altitude-deg` MIN_ALTITUDE_DEG — default `20.0`; `--min-coverage-bps` MIN_COVERAGE_BPS — default `1`; `--limit` LIMIT — default `100`; `--offset` OFFSET | Rank observable transits at a site by coverage (exit 1 when truncated). Partial answer: exits 1 when the scan cap truncates the range. |
| `astrovault transit record` | `--candidate` CANDIDATE_CODE — required; `--cycle` CYCLE_NUMBER — required; `--observed-centre-days` OBSERVED_CENTRE_DAYS; `--observed-centre-micro-days` OBSERVED_CENTRE_MICRO_DAYS; `--observer` OBSERVER_CODE — required; `--run` RUN_CODE; `--depth-ppm` DEPTH_MEASURED_PPM; `--status` STATUS — one of: `detected`, `not-detected`, `partial`, `inconclusive`; default `detected`; `--notes` NOTES | Record an observed transit centre against a cycle. |
| `astrovault transit show` | `id` — required | Show one transit observation. |
| `astrovault transit list` | `--candidate` CANDIDATE_CODE; `--status` STATUS — one of: `detected`, `not-detected`, `partial`, `inconclusive`; `--limit` LIMIT — default `100`; `--offset` OFFSET | List transit observations by candidate and cycle. |
| `astrovault transit oc` | `code` — required; `--limit` LIMIT — default `100`; `--offset` OFFSET | O-C residuals against the current ephemeris, with refinement. |
| `astrovault transit refine` | `code` — required | Suggest a least-squares ephemeris from observed centres. |
| `astrovault transit apply-refinement` | `code` — required; `--notes` NOTES | Apply the refinement as a new ephemeris version. |
| `astrovault transit ephemeris` | `code` — required; `--limit` LIMIT — default `100`; `--offset` OFFSET | List ephemeris versions, oldest first. |
## rv

| Command | Arguments | Description |
| --- | --- | --- |
| `astrovault rv record` | `--target` TARGET_CODE — required; `--at` OBSERVED_AT — required; `--velocity-m-s` VELOCITY_M_S; `--velocity-milli-m-s` VELOCITY_MILLI_M_S; `--uncertainty-m-s` UNCERTAINTY_M_S; `--uncertainty-milli-m-s` UNCERTAINTY_MILLI_M_S; `--instrument` INSTRUMENT_CODE — required; `--candidate` CANDIDATE_CODE; `--exposure-id` EXPOSURE_ID; `--notes` NOTES | Record a radial velocity from a spectrograph. |
| `astrovault rv show` | `id` — required | Show one radial-velocity observation. |
| `astrovault rv list` | `--target` TARGET_CODE; `--candidate` CANDIDATE_CODE; `--instrument` INSTRUMENT_CODE; `--limit` LIMIT — default `100`; `--offset` OFFSET | List radial velocities in time order. |
| `astrovault rv periodogram` | `--target` TARGET_CODE — required; `--candidate` CANDIDATE_CODE; `--min-period-days` MIN_PERIOD_DAYS; `--min-period-micro-days` MIN_PERIOD_MICRO_DAYS; `--max-period-days` MAX_PERIOD_DAYS; `--max-period-micro-days` MAX_PERIOD_MICRO_DAYS; `--oversample` OVERSAMPLE — default `5`; `--top` TOP — default `5` | Lomb-Scargle top periods for a target's velocities. |
| `astrovault rv phase` | `--target` TARGET_CODE — required; `--candidate` CANDIDATE_CODE; `--period-days` PERIOD_DAYS; `--period-micro-days` PERIOD_MICRO_DAYS; `--epoch-at` EPOCH_AT; `--bins` BINS — default `10` | Phase-fold velocities at a period into exact bins. |
## lamp

| Command | Arguments | Description |
| --- | --- | --- |
| `astrovault lamp create` | `code` — required; `--instrument` INSTRUMENT_CODE — required; `--type` LAMP_TYPE — required; one of: `ThAr`, `Ne`, `Ar`, `Xe`, `HgCd`, `He`; `--lifetime-hours` LIFETIME_HOURS — required; `--status` STATUS — one of: `installed`, `spare`, `failed`, `retired`; default `spare`; `--installed-on` INSTALLED_ON; `--used-minutes` USED_MINUTES; `--notes` NOTES | Register an arc lamp on a spectrograph. |
| `astrovault lamp show` | `code` — required | Show one arc lamp. |
| `astrovault lamp list` | `--limit` LIMIT — default `100`; `--offset` OFFSET; `--search` SEARCH; `--status` STATUS; `--instrument` INSTRUMENT_CODE; `--type` LAMP_TYPE — one of: `ThAr`, `Ne`, `Ar`, `Xe`, `HgCd`, `He` | List arc lamps. |
| `astrovault lamp status` | `code` — required; `status` — required; one of: `installed`, `spare`, `failed`, `retired` | Change a arc lamp status. |
| `astrovault lamp update` | `code` — required; `--lifetime-hours` LIFETIME_HOURS; `--installed-on` INSTALLED_ON; `--notes` NOTES | Correct lifetime rating, installation date, or notes. |
| `astrovault lamp usage-record` | `code` — required; `--at` USED_AT — required; `--minutes` MINUTES — required; `--exposure-id` EXPOSURE_ID; `--notes` NOTES | Log arc minutes against an installed lamp. |
| `astrovault lamp usage-list` | `code` — required; `--limit` LIMIT — default `100`; `--offset` OFFSET | List a lamp's usage log, oldest first. |
| `astrovault lamp line-add` | `--type` LAMP_TYPE — required; one of: `ThAr`, `Ne`, `Ar`, `Xe`, `HgCd`, `He`; `--wavelength-angstrom` WAVELENGTH_ANGSTROM; `--wavelength-milli-angstrom` WAVELENGTH_MILLI_ANGSTROM; `--intensity` RELATIVE_INTENSITY — default `1000`; `--species` SPECIES — required; `--notes` NOTES | Add a custom catalogue line. |
| `astrovault lamp line-show` | `id` — required | Show one catalogue line. |
| `astrovault lamp line-list` | `--type` LAMP_TYPE — one of: `ThAr`, `Ne`, `Ar`, `Xe`, `HgCd`, `He`; `--source` SOURCE — one of: `reference`, `custom`; `--species` SPECIES; `--min-wavelength-milli-angstrom` MIN_WAVELENGTH_MILLI_ANGSTROM; `--max-wavelength-milli-angstrom` MAX_WAVELENGTH_MILLI_ANGSTROM; `--limit` LIMIT — default `100`; `--offset` OFFSET | List catalogue lines in wavelength order. |
| `astrovault lamp line-update` | `id` — required; `--wavelength-angstrom` WAVELENGTH_ANGSTROM; `--wavelength-milli-angstrom` WAVELENGTH_MILLI_ANGSTROM; `--intensity` RELATIVE_INTENSITY; `--species` SPECIES; `--notes` NOTES | Correct a custom catalogue line. |
| `astrovault lamp line-delete` | `id` — required | Delete a custom catalogue line no fit cites. |
| `astrovault lamp seed-lines` | `--type` LAMP_TYPE — one of: `ThAr`, `Ne`, `Ar`, `Xe`, `HgCd`, `He` | Seed declared reference lines (idempotent). |
| `astrovault lamp catalogue` | `--type` LAMP_TYPE — one of: `ThAr`, `Ne`, `Ar`, `Xe`, `HgCd`, `He` | Show the declared reference line catalogue. |
## wavesol

| Command | Arguments | Description |
| --- | --- | --- |
| `astrovault wavesol create` | `code` — required; `--instrument` INSTRUMENT_CODE — required; `--config` CONFIG_CODE; `--lamp` LAMP_CODE; `--degree` DEGREE — required; `--coeff0-nano` COEFF0_NANO — required; `--coeff1-nano` COEFF1_NANO; `--coeff2-nano` COEFF2_NANO; `--coeff3-nano` COEFF3_NANO; `--pixel-min-milli` PIXEL_MIN_MILLI — required; `--pixel-max-milli` PIXEL_MAX_MILLI — required; `--rms-milli-angstrom` RMS_MILLI_ANGSTROM; `--max-residual-milli-angstrom` MAX_RESIDUAL_MILLI_ANGSTROM; `--line-count` LINE_COUNT; `--notes` NOTES | Record an imported wavelength solution as a draft. |
| `astrovault wavesol fit` | `code` — required; `--instrument` INSTRUMENT_CODE — required; `--config` CONFIG_CODE; `--lamp` LAMP_CODE; `--degree` DEGREE — default `2`; `--match` MATCHES — required; `--notes` NOTES | Fit a draft solution from pixel/wavelength matches. |
| `astrovault wavesol show` | `code` — required | Show one wavelength solution. |
| `astrovault wavesol list` | `--limit` LIMIT — default `100`; `--offset` OFFSET; `--search` SEARCH; `--status` STATUS; `--instrument` INSTRUMENT_CODE; `--config` CONFIG_CODE | List wavelength solutions. |
| `astrovault wavesol status` | `code` — required; `status` — required; one of: `draft`, `active`, `superseded` | Change a wavelength solution status. |
| `astrovault wavesol update` | `code` — required; `--notes` NOTES | Amend solution notes (coefficients are immutable). |
| `astrovault wavesol activate` | `code` — required | Activate a solution, superseding the incumbent. |
| `astrovault wavesol active` | `--instrument` INSTRUMENT_CODE — required; `--config` CONFIG_CODE | Show the active solution for an instrument/configuration. |
| `astrovault wavesol apply` | `code` — required; `--pixel` PIXEL; `--pixel-milli` PIXEL_MILLI; `--allow-extrapolation` | Wavelength at a pixel position. |
| `astrovault wavesol inverse` | `code` — required; `--wavelength-angstrom` WAVELENGTH_ANGSTROM; `--wavelength-milli-angstrom` WAVELENGTH_MILLI_ANGSTROM | Pixel position of a wavelength. |
| `astrovault wavesol matches` | `code` — required; `--limit` LIMIT — default `100`; `--offset` OFFSET | List a solution's fit matches with residuals. |
| `astrovault wavesol drift` | `code` — required; `--against` AGAINST_CODE; `--pixel-milli` REFERENCE_PIXELS_MILLI; `--tolerance-milli-angstrom` TOLERANCE_MILLI_ANGSTROM — default `100` | Shift against the active solution (exit 1 beyond tolerance). Partial answer: exits 1 while the shift exceeds tolerance. |
## feature

| Command | Arguments | Description |
| --- | --- | --- |
| `astrovault feature record` | `--target` TARGET_CODE; `--product` PRODUCT_CODE; `--instrument` INSTRUMENT_CODE; `--at` OBSERVED_AT; `--wavelength-angstrom` WAVELENGTH_ANGSTROM; `--wavelength-milli-angstrom` WAVELENGTH_MILLI_ANGSTROM; `--rest-wavelength-angstrom` REST_WAVELENGTH_ANGSTROM; `--rest-wavelength-milli-angstrom` REST_WAVELENGTH_MILLI_ANGSTROM; `--kind` KIND — required; one of: `emission`, `absorption`; `--element` ELEMENT; `--equivalent-width-angstrom` EQUIVALENT_WIDTH_ANGSTROM; `--equivalent-width-milli-angstrom` EQUIVALENT_WIDTH_MILLI_ANGSTROM; `--fwhm-angstrom` FWHM_ANGSTROM; `--fwhm-milli-angstrom` FWHM_MILLI_ANGSTROM; `--snr` SNR; `--snr-milli` SNR_MILLI; `--notes` NOTES | Record a measured spectral feature. |
| `astrovault feature show` | `id` — required | Show one spectral feature. |
| `astrovault feature list` | `--target` TARGET_CODE; `--product` PRODUCT_CODE; `--instrument` INSTRUMENT_CODE; `--kind` KIND — one of: `emission`, `absorption`; `--element` ELEMENT; `--min-wavelength-milli-angstrom` MIN_WAVELENGTH_MILLI_ANGSTROM; `--max-wavelength-milli-angstrom` MAX_WAVELENGTH_MILLI_ANGSTROM; `--limit` LIMIT — default `100`; `--offset` OFFSET | List spectral features in wavelength order. |
| `astrovault feature update` | `id` — required; `--wavelength-angstrom` WAVELENGTH_ANGSTROM; `--wavelength-milli-angstrom` WAVELENGTH_MILLI_ANGSTROM; `--rest-wavelength-angstrom` REST_WAVELENGTH_ANGSTROM; `--rest-wavelength-milli-angstrom` REST_WAVELENGTH_MILLI_ANGSTROM; `--clear-rest-wavelength`; `--kind` KIND — one of: `emission`, `absorption`; `--element` ELEMENT; `--equivalent-width-angstrom` EQUIVALENT_WIDTH_ANGSTROM; `--equivalent-width-milli-angstrom` EQUIVALENT_WIDTH_MILLI_ANGSTROM; `--fwhm-angstrom` FWHM_ANGSTROM; `--fwhm-milli-angstrom` FWHM_MILLI_ANGSTROM; `--snr` SNR; `--snr-milli` SNR_MILLI; `--notes` NOTES | Correct a feature measurement (provenance is fixed). |
| `astrovault feature delete` | `id` — required | Delete a feature recorded in error. |
| `astrovault feature identify` | `--feature-id` FEATURE_ID; `--wavelength-angstrom` WAVELENGTH_ANGSTROM; `--wavelength-milli-angstrom` WAVELENGTH_MILLI_ANGSTROM; `--tolerance-milli-angstrom` TOLERANCE_MILLI_ANGSTROM — default `2000`; `--type` LAMP_TYPE — one of: `ThAr`, `Ne`, `Ar`, `Xe`, `HgCd`, `He`; `--assumed-redshift-micro` ASSUMED_REDSHIFT_MICRO; `--limit` LIMIT — default `20` | Rank catalogue candidates for an observed wavelength. Partial answer: exits 1 when the candidate list is truncated. |
| `astrovault feature redshift` | `--feature-id` FEATURE_IDS; `--target` TARGET_CODE; `--product` PRODUCT_CODE; `--tolerance-micro` TOLERANCE_MICRO — default `1000` | Median redshift of a feature group (exit 1 on outliers). Partial answer: exits 1 while any feature is a redshift outlier. |
| `astrovault feature doppler` | `id` — required; `--rest-wavelength-angstrom` REST_WAVELENGTH_ANGSTROM; `--rest-wavelength-milli-angstrom` REST_WAVELENGTH_MILLI_ANGSTROM | Doppler velocity of a feature against its rest wavelength. |
| `astrovault feature record-rv` | `id` — required; `--uncertainty-m-s` UNCERTAINTY_M_S; `--uncertainty-milli-m-s` UNCERTAINTY_MILLI_M_S; `--at` OBSERVED_AT; `--instrument` INSTRUMENT_CODE; `--candidate` CANDIDATE_CODE; `--exposure-id` EXPOSURE_ID; `--notes` NOTES | Record a feature's Doppler velocity into the RV series. |
## photometry

| Command | Arguments | Description |
| --- | --- | --- |
| `astrovault photometry record` | `--target` TARGET_CODE — required; `--at` OBSERVED_AT — required; `--filter` FILTER_NAME — required; one of: `U`, `B`, `V`, `R`, `I`, `g`, `r`, `i`, `z`, `clear`; `--magnitude` MAGNITUDE; `--magnitude-milli` MAGNITUDE_MILLI; `--uncertainty` UNCERTAINTY; `--uncertainty-milli` UNCERTAINTY_MILLI; `--instrument` INSTRUMENT_CODE — required; `--exposure-id` EXPOSURE_ID; `--quality` QUALITY — one of: `good`, `suspect`, `rejected`; default `good`; `--airmass` AIRMASS; `--airmass-milli` AIRMASS_MILLI; `--notes` NOTES | Record one photometry point (milli-magnitudes stored exact). |
| `astrovault photometry show` | `id` — required | Show one photometry point. |
| `astrovault photometry list` | `--target` TARGET_CODE; `--instrument` INSTRUMENT_CODE; `--filter` FILTER_NAME — one of: `U`, `B`, `V`, `R`, `I`, `g`, `r`, `i`, `z`, `clear`; `--quality` QUALITY — one of: `good`, `suspect`, `rejected`; `--limit` LIMIT — default `100`; `--offset` OFFSET | List photometry points, oldest first. |
| `astrovault photometry update` | `id` — required; `--quality` QUALITY — one of: `good`, `suspect`, `rejected`; `--notes` NOTES | Correct a point's quality flag or notes (measurement is fixed). |
| `astrovault photometry ingest` | `path` — required; `--format` INPUT_FORMAT — one of: `csv`, `jsonl`; `--skip-invalid`; `--dry-run` | Bulk-ingest points from a CSV/JSON-lines file (exit 1 on row failures). Partial answer: exits 1 when any row fails. |
| `astrovault photometry comp-add` | `--target` TARGET_CODE — required; `--comp` COMP_TARGET_CODE — required; `--filter` FILTER_NAME — required; one of: `U`, `B`, `V`, `R`, `I`, `g`, `r`, `i`, `z`, `clear`; `--known-magnitude` KNOWN_MAGNITUDE; `--known-magnitude-milli` KNOWN_MAGNITUDE_MILLI; `--notes` NOTES | Declare a comparison star for a target and filter. |
| `astrovault photometry comp-list` | `--target` TARGET_CODE; `--filter` FILTER_NAME — one of: `U`, `B`, `V`, `R`, `I`, `g`, `r`, `i`, `z`, `clear`; `--limit` LIMIT — default `100`; `--offset` OFFSET | List comparison-star declarations. |
| `astrovault photometry comp-update` | `id` — required; `--known-magnitude` KNOWN_MAGNITUDE; `--known-magnitude-milli` KNOWN_MAGNITUDE_MILLI; `--notes` NOTES | Correct a comparison star's known magnitude or notes. |
| `astrovault photometry comp-delete` | `id` — required | Remove a comparison-star declaration. |
| `astrovault photometry calibrate` | `--target` TARGET_CODE — required; `--filter` FILTER_NAME — required; one of: `U`, `B`, `V`, `R`, `I`, `g`, `r`, `i`, `z`, `clear`; `--instrument` INSTRUMENT_CODE — required; `--night` NIGHT — required | Differentially calibrate one night (exit 1 if no comp measured). Partial answer: exits 1 when no comparison star was measured that night. |
## lightcurve

| Command | Arguments | Description |
| --- | --- | --- |
| `astrovault lightcurve stats` | `--target` TARGET_CODE — required; `--filter` FILTER_NAME — required; one of: `U`, `B`, `V`, `R`, `I`, `g`, `r`, `i`, `z`, `clear`; `--instrument` INSTRUMENT_CODE; `--include-suspect` | Exact variability statistics (chi-square, amplitude, Stetson-like). |
| `astrovault lightcurve period` | `--target` TARGET_CODE — required; `--filter` FILTER_NAME — required; one of: `U`, `B`, `V`, `R`, `I`, `g`, `r`, `i`, `z`, `clear`; `--instrument` INSTRUMENT_CODE; `--include-suspect`; `--min-period-days` MIN_PERIOD_DAYS; `--min-period-micro-days` MIN_PERIOD_MICRO_DAYS; `--max-period-days` MAX_PERIOD_DAYS; `--max-period-micro-days` MAX_PERIOD_MICRO_DAYS; `--oversample` OVERSAMPLE — default `5`; `--top` TOP — default `5` | Lomb-Scargle period search over the light curve. |
| `astrovault lightcurve phase` | `--target` TARGET_CODE — required; `--filter` FILTER_NAME — required; one of: `U`, `B`, `V`, `R`, `I`, `g`, `r`, `i`, `z`, `clear`; `--instrument` INSTRUMENT_CODE; `--include-suspect`; `--period-days` PERIOD_DAYS; `--period-micro-days` PERIOD_MICRO_DAYS; `--epoch-at` EPOCH_AT; `--bins` BINS — default `10` | Exact binned phase fold at one period. |
| `astrovault lightcurve classify` | `--target` TARGET_CODE — required; `--filter` FILTER_NAME — required; one of: `U`, `B`, `V`, `R`, `I`, `g`, `r`, `i`, `z`, `clear`; `--instrument` INSTRUMENT_CODE; `--include-suspect`; `--min-period-days` MIN_PERIOD_DAYS — default `0.05`; `--max-period-days` MAX_PERIOD_DAYS — default `100` | Classification suggestion with reason codes (heuristic). |
| `astrovault lightcurve eclipse-record` | `--target` TARGET_CODE — required; `--at` OBSERVED_AT — required; `--kind` KIND — one of: `primary`, `secondary`; default `primary`; `--uncertainty-seconds` UNCERTAINTY_SECONDS; `--depth` DEPTH; `--depth-milli` DEPTH_MILLI; `--instrument` INSTRUMENT_CODE; `--notes` NOTES | Record one timed eclipse minimum. |
| `astrovault lightcurve eclipse-list` | `--target` TARGET_CODE; `--kind` KIND — one of: `primary`, `secondary`; `--limit` LIMIT — default `100`; `--offset` OFFSET | List timed eclipse minima, oldest first. |
| `astrovault lightcurve eclipse-oc` | `--target` TARGET_CODE — required; `--kind` KIND — one of: `primary`, `secondary`; default `primary`; `--period-days` PERIOD_DAYS; `--period-micro-days` PERIOD_MICRO_DAYS; `--epoch-at` EPOCH_AT — required | O-C residuals against a stated ephemeris. |
| `astrovault lightcurve eclipse-refine` | `--target` TARGET_CODE — required; `--kind` KIND — one of: `primary`, `secondary`; default `primary`; `--period-days` PERIOD_DAYS; `--period-micro-days` PERIOD_MICRO_DAYS; `--epoch-at` EPOCH_AT — required | Suggest a refined ephemeris from timed minima (not applied). |
## standard-star

| Command | Arguments | Description |
| --- | --- | --- |
| `astrovault standard-star create` | `code` — required; `--target` TARGET_CODE — required; `--status` STATUS — one of: `candidate`, `active`, `retired`; default `candidate`; `--notes` NOTES | Register a standard star against a target. |
| `astrovault standard-star show` | `code` — required | Show one standard star. |
| `astrovault standard-star list` | `--limit` LIMIT — default `100`; `--offset` OFFSET; `--search` SEARCH; `--status` STATUS; `--target` TARGET_CODE | List standard stars. |
| `astrovault standard-star status` | `code` — required; `status` — required; one of: `candidate`, `active`, `retired` | Change a standard star status. |
| `astrovault standard-star update` | `code` — required; `--notes` NOTES | Correct a standard star's notes. |
| `astrovault standard-star magnitude-add` | `--standard` STANDARD_CODE — required; `--filter` FILTER_NAME — required; one of: `U`, `B`, `V`, `R`, `I`, `g`, `r`, `i`, `z`, `clear`; `--magnitude` MAGNITUDE; `--magnitude-milli` MAGNITUDE_MILLI; `--uncertainty` UNCERTAINTY; `--uncertainty-milli` UNCERTAINTY_MILLI; `--notes` NOTES | Add one catalogue magnitude to a standard star. |
| `astrovault standard-star magnitude-list` | `--standard` STANDARD_CODE; `--filter` FILTER_NAME — one of: `U`, `B`, `V`, `R`, `I`, `g`, `r`, `i`, `z`, `clear`; `--limit` LIMIT — default `100`; `--offset` OFFSET | List catalogue magnitudes. |
| `astrovault standard-star magnitude-update` | `id` — required; `--magnitude` MAGNITUDE; `--magnitude-milli` MAGNITUDE_MILLI; `--uncertainty` UNCERTAINTY; `--uncertainty-milli` UNCERTAINTY_MILLI; `--notes` NOTES | Revise one catalogue magnitude. |
| `astrovault standard-star magnitude-delete` | `id` — required | Remove one catalogue magnitude. |
| `astrovault standard-star zero-point` | `--filter` FILTER_NAME — required; one of: `U`, `B`, `V`, `R`, `I`, `g`, `r`, `i`, `z`, `clear`; `--instrument` INSTRUMENT_CODE — required; `--night` NIGHT — required | Median standard offset one night (exit 1 if none measured). Partial answer: exits 1 when no active standard was measured that night. |
| `astrovault standard-star extinction` | `--filter` FILTER_NAME — required; one of: `U`, `B`, `V`, `R`, `I`, `g`, `r`, `i`, `z`, `clear`; `--instrument` INSTRUMENT_CODE — required; `--night` NIGHT — required | Exact extinction-coefficient fit for one night. |
## astrometry

| Command | Arguments | Description |
| --- | --- | --- |
| `astrovault astrometry create` | `code` — required; `--reference-catalogue` REFERENCE_CATALOGUE — required; `--centre-ra-deg` CENTRE_RA_DEG; `--centre-dec-deg` CENTRE_DEC_DEG; `--centre-ra` CENTRE_RA_SEXAGESIMAL; `--centre-dec` CENTRE_DEC_SEXAGESIMAL; `--centre-ra-microarcsec` CENTRE_RA_MICROARCSEC; `--centre-dec-microarcsec` CENTRE_DEC_MICROARCSEC; `--reference-pixel-x` REFERENCE_PIXEL_X; `--reference-pixel-x-milli` REFERENCE_PIXEL_X_MILLI; `--reference-pixel-y` REFERENCE_PIXEL_Y; `--reference-pixel-y-milli` REFERENCE_PIXEL_Y_MILLI; `--plate-scale` PLATE_SCALE; `--plate-scale-milli-arcsec` PLATE_SCALE_MILLI_ARCSEC_PER_PIXEL; `--rotation` ROTATION; `--rotation-milli-deg` ROTATION_MILLI_DEG; `--rms` RMS; `--rms-milli-arcsec` RMS_MILLI_ARCSEC; `--matched-stars` MATCHED_STARS — required; `--image-width` IMAGE_WIDTH_PIXELS — required; `--image-height` IMAGE_HEIGHT_PIXELS — required; `--exposure-id` EXPOSURE_ID; `--product` PRODUCT_CODE; `--epoch` EPOCH; `--epoch-micro-year` EPOCH_MICRO_YEAR; `--status` STATUS — one of: `draft`, `active`; default `draft`; `--notes` NOTES | Record an astrometric solution (draft unless --status active). |
| `astrovault astrometry show` | `code` — required | Show one astrometric solution. |
| `astrovault astrometry list` | `--limit` LIMIT — default `100`; `--offset` OFFSET; `--search` SEARCH; `--status` STATUS; `--exposure-id` EXPOSURE_ID; `--product` PRODUCT_CODE | List astrometric solutions. |
| `astrovault astrometry update` | `code` — required; `--reference-catalogue` REFERENCE_CATALOGUE; `--matched-stars` MATCHED_STARS; `--rms` RMS; `--rms-milli-arcsec` RMS_MILLI_ARCSEC; `--notes` NOTES | Correct a draft solution's evidence, or any solution's notes. |
| `astrovault astrometry activate` | `code` — required | Activate a solution, superseding the incumbent atomically. |
| `astrovault astrometry supersede` | `code` — required | Retire an active solution or abandon a draft. |
| `astrovault astrometry active` | `--exposure-id` EXPOSURE_ID; `--product` PRODUCT_CODE | Show the active solution for an exposure or product. |
| `astrovault astrometry pixel-to-sky` | `code` — required; `--x` X; `--x-milli` X_MILLI; `--y` Y; `--y-milli` Y_MILLI | Sky position of one pixel through a solution. |
| `astrovault astrometry sky-to-pixel` | `code` — required; `--ra-deg` RA_DEG; `--dec-deg` DEC_DEG; `--ra` RA_SEXAGESIMAL; `--dec` DEC_SEXAGESIMAL; `--ra-microarcsec` RA_MICROARCSEC; `--dec-microarcsec` DEC_MICROARCSEC | Pixel of one sky position through a solution. |
| `astrovault astrometry footprint` | `code` — required | Field footprint corners, centre, and area. |
| `astrovault astrometry convert` | `--from` FROM_FRAME — required; one of: `equatorial`, `galactic`, `ecliptic`; `--to` TO_FRAME — required; one of: `equatorial`, `galactic`, `ecliptic`; `--lon-deg` LONGITUDE_DEG; `--lat-deg` LATITUDE_DEG; `--lon-microarcsec` LONGITUDE_MICROARCSEC; `--lat-microarcsec` LATITUDE_MICROARCSEC; `--ra` RA_SEXAGESIMAL; `--dec` DEC_SEXAGESIMAL; `--epoch` EPOCH; `--epoch-micro-year` EPOCH_MICRO_YEAR | Convert a position between equatorial/galactic/ecliptic frames. |
| `astrovault astrometry precess` | `--ra-deg` RA_DEG; `--dec-deg` DEC_DEG; `--ra` RA_SEXAGESIMAL; `--dec` DEC_SEXAGESIMAL; `--ra-microarcsec` RA_MICROARCSEC; `--dec-microarcsec` DEC_MICROARCSEC; `--from-epoch` FROM_EPOCH; `--from-epoch-micro-year` FROM_EPOCH_MICRO_YEAR; `--to-epoch` TO_EPOCH; `--to-epoch-micro-year` TO_EPOCH_MICRO_YEAR | Precess a mean equatorial position between epochs. |
## position

| Command | Arguments | Description |
| --- | --- | --- |
| `astrovault position record` | `--target` TARGET_CODE — required; `--epoch` EPOCH; `--epoch-micro-year` EPOCH_MICRO_YEAR; `--ra-deg` RA_DEG; `--dec-deg` DEC_DEG; `--ra` RA_SEXAGESIMAL; `--dec` DEC_SEXAGESIMAL; `--ra-microarcsec` RA_MICROARCSEC; `--dec-microarcsec` DEC_MICROARCSEC; `--ra-offset` RA_OFFSET; `--ra-offset-microarcsec` RA_OFFSET_MICROARCSEC; `--dec-offset` DEC_OFFSET; `--dec-offset-microarcsec` DEC_OFFSET_MICROARCSEC; `--uncertainty` UNCERTAINTY; `--uncertainty-milli-arcsec` UNCERTAINTY_MILLI_ARCSEC; `--instrument` INSTRUMENT_CODE; `--method` METHOD — required; one of: `centroid`, `psf-fit`, `cross-correlation`, `manual`, `catalogue`, `differential`; `--quality` QUALITY — one of: `good`, `suspect`, `rejected`; default `good`; `--solution` SOLUTION_CODE; `--notes` NOTES | Record one position measurement (absolute or offsets). |
| `astrovault position show` | `id` — required | Show one position measurement. |
| `astrovault position list` | `--target` TARGET_CODE; `--instrument` INSTRUMENT_CODE; `--method` METHOD — one of: `centroid`, `psf-fit`, `cross-correlation`, `manual`, `catalogue`, `differential`; `--quality` QUALITY — one of: `good`, `suspect`, `rejected`; `--limit` LIMIT — default `100`; `--offset` OFFSET | List position measurements, epoch order. |
| `astrovault position update` | `id` — required; `--quality` QUALITY — one of: `good`, `suspect`, `rejected`; `--notes` NOTES | Correct a measurement's quality flag or notes. |
| `astrovault position pm-fit` | `--target` TARGET_CODE — required; `--reference-epoch` REFERENCE_EPOCH; `--reference-epoch-micro-year` REFERENCE_EPOCH_MICRO_YEAR; `--include-suspect`; `--method` METHOD — one of: `centroid`, `psf-fit`, `cross-correlation`, `manual`, `catalogue`, `differential`; `--instrument` INSTRUMENT_CODE | Proper-motion fit (exit 1 while outliers stand). Partial answer: exits 1 while proper-motion outliers stand. |
| `astrovault position predict` | `--target` TARGET_CODE — required; `--epoch` EPOCH; `--epoch-micro-year` EPOCH_MICRO_YEAR; `--include-suspect`; `--method` METHOD — one of: `centroid`, `psf-fit`, `cross-correlation`, `manual`, `catalogue`, `differential`; `--instrument` INSTRUMENT_CODE | Predicted position at an epoch from the proper-motion fit. |
| `astrovault position parallax-fit` | `--target` TARGET_CODE — required; `--reference-epoch` REFERENCE_EPOCH; `--reference-epoch-micro-year` REFERENCE_EPOCH_MICRO_YEAR; `--include-suspect`; `--method` METHOD — one of: `centroid`, `psf-fit`, `cross-correlation`, `manual`, `catalogue`, `differential`; `--instrument` INSTRUMENT_CODE | Joint proper-motion + parallax fit (exit 1 if not ok). Partial answer: exits 1 while outliers stand or parallax is non-positive. |
| `astrovault position distance` | `--parallax` PARALLAX; `--parallax-milli-arcsec` PARALLAX_MILLI_ARCSEC; `--apparent-magnitude` APPARENT_MAGNITUDE; `--apparent-magnitude-milli` APPARENT_MAGNITUDE_MILLI | Distance and modulus from a stated parallax. |
## crossmatch

| Command | Arguments | Description |
| --- | --- | --- |
| `astrovault crossmatch targets` | `--left-targets` LEFT_TARGETS; `--left-catalogue` LEFT_CATALOGUE; `--right-targets` RIGHT_TARGETS; `--right-catalogue` RIGHT_CATALOGUE; `--radius` RADIUS; `--radius-milli-arcsec` RADIUS_MILLI_ARCSEC | Cross-match two lists/catalogues (exit 1 while ambiguous). Partial answer: exits 1 while ambiguous counterparts stand. |
| `astrovault crossmatch nearest` | `--target` TARGET_CODE — required; `--right-targets` RIGHT_TARGETS; `--right-catalogue` RIGHT_CATALOGUE; `--radius` RADIUS; `--radius-milli-arcsec` RADIUS_MILLI_ARCSEC | Nearest counterpart of one target (exit 1 if none in radius). Partial answer: exits 1 when no counterpart lies inside the radius. |
## minor-planet

| Command | Arguments | Description |
| --- | --- | --- |
| `astrovault minor-planet create` | `code` — required; `--designation` DESIGNATION — required; `--name` NAME; `--status` STATUS — one of: `numbered`, `unnumbered`, `lost`; default `unnumbered`; `--semi-major-axis` SEMI_MAJOR_AXIS; `--a-milli-au` A_MILLI_AU; `--eccentricity` ECCENTRICITY; `--e-micro` E_MICRO; `--inclination` INCLINATION; `--i-milli-deg` I_MILLI_DEG; `--node` NODE; `--node-milli-deg` NODE_MILLI_DEG; `--perihelion` PERIHELION; `--peri-milli-deg` PERI_MILLI_DEG; `--mean-anomaly` MEAN_ANOMALY; `--mean-anomaly-milli-deg` MEAN_ANOMALY_MILLI_DEG; `--epoch` EPOCH; `--epoch-micro-year` EPOCH_MICRO_YEAR; `--h-magnitude` H_MAGNITUDE; `--h-milli` H_MILLI; `--notes` NOTES | Record a minor planet with orbital elements. |
| `astrovault minor-planet show` | `code` — required | Show one minor planet. |
| `astrovault minor-planet list` | `--limit` LIMIT — default `100`; `--offset` OFFSET; `--search` SEARCH; `--status` STATUS | List minor planets. |
| `astrovault minor-planet status` | `code` — required; `status` — required; one of: `numbered`, `unnumbered`, `lost` | Change a minor planet status. |
| `astrovault minor-planet update` | `code` — required; `--designation` DESIGNATION; `--name` NAME; `--semi-major-axis` SEMI_MAJOR_AXIS; `--a-milli-au` A_MILLI_AU; `--eccentricity` ECCENTRICITY; `--e-micro` E_MICRO; `--inclination` INCLINATION; `--i-milli-deg` I_MILLI_DEG; `--node` NODE; `--node-milli-deg` NODE_MILLI_DEG; `--perihelion` PERIHELION; `--peri-milli-deg` PERI_MILLI_DEG; `--mean-anomaly` MEAN_ANOMALY; `--mean-anomaly-milli-deg` MEAN_ANOMALY_MILLI_DEG; `--epoch` EPOCH; `--epoch-micro-year` EPOCH_MICRO_YEAR; `--h-magnitude` H_MAGNITUDE; `--h-milli` H_MILLI; `--notes` NOTES | Correct elements (as a set) or identity fields. |
| `astrovault minor-planet position` | `code` — required; `--at` AT — required; `--site` SITE_CODE | Geocentric position at an instant (exit 1 if lost). Partial answer: exits 1 for a lost object. |
| `astrovault minor-planet ephemeris` | `code` — required; `--from-date` FROM_DATE — required; `--to-date` TO_DATE — required; `--step-days` STEP_DAYS; `--site` SITE_CODE; `--min-altitude-deg` MIN_ALTITUDE_DEG | Positions over a date range (exit 1 if lost/unobservable). Partial answer: exits 1 for a lost object or no observable row. |
## occultation

| Command | Arguments | Description |
| --- | --- | --- |
| `astrovault occultation create` | `code` — required; `--minor-planet` MINOR_PLANET_CODE — required; `--target` TARGET_CODE — required; `--predicted-at` PREDICTED_AT — required; `--shadow-width-km` SHADOW_WIDTH_KM — required; `--shadow-velocity` SHADOW_VELOCITY; `--shadow-velocity-milli-km-s` SHADOW_VELOCITY_MILLI_KM_S; `--probability` PROBABILITY; `--probability-bps` PROBABILITY_BPS; `--notes` NOTES | Record a predicted occultation event. |
| `astrovault occultation show` | `code` — required | Show one occultation event. |
| `astrovault occultation list` | `--limit` LIMIT — default `100`; `--offset` OFFSET; `--search` SEARCH; `--status` STATUS; `--minor-planet` MINOR_PLANET_CODE; `--target` TARGET_CODE | List occultation events. |
| `astrovault occultation status` | `code` — required; `status` — required; one of: `predicted`, `observed`, `missed`, `cancelled` | Change a occultation event status. |
| `astrovault occultation update` | `code` — required; `--predicted-at` PREDICTED_AT; `--shadow-width-km` SHADOW_WIDTH_KM; `--shadow-velocity` SHADOW_VELOCITY; `--shadow-velocity-milli-km-s` SHADOW_VELOCITY_MILLI_KM_S; `--probability` PROBABILITY; `--probability-bps` PROBABILITY_BPS; `--notes` NOTES | Correct a prediction while predicted, or notes. |
| `astrovault occultation report` | `--event` EVENT_CODE — required; `--site` SITE_CODE — required; `--observer` OBSERVER — required; `--outcome` OUTCOME — required; one of: `positive`, `negative`; `--cross-track-offset-km` CROSS_TRACK_OFFSET_KM — required; `--station` STATION; `--disappearance-at` DISAPPEARANCE_AT; `--reappearance-at` REAPPEARANCE_AT; `--notes` NOTES | Record one station's positive/negative report. |
| `astrovault occultation report-show` | `id` — required | Show one occultation report. |
| `astrovault occultation reports` | `--event` EVENT_CODE — required; `--outcome` OUTCOME — one of: `positive`, `negative`; `--limit` LIMIT — default `100`; `--offset` OFFSET | List reports for one occultation event. |
| `astrovault occultation report-update` | `id` — required; `--notes` NOTES | Correct a report's notes. |
| `astrovault occultation chord-fit` | `code` — required | Circle fit to positive chords (exit 1 if not ok). Partial answer: exits 1 while no circle can be stated or negatives conflict. |
## alert-stream

| Command | Arguments | Description |
| --- | --- | --- |
| `astrovault alert-stream create` | `code` — required; `--name` NAME — required; `--source` SOURCE — required; one of: `survey`, `broker`, `manual`, `satellite`; `--format` STREAM_FORMAT — required; one of: `json-lines`, `csv`; `--dedupe-window-hours` DEDUPE_WINDOW_HOURS — default `24`; `--dedupe-radius-arcsec` DEDUPE_RADIUS_ARCSEC — default `120`; `--auto-promote`; `--min-score-bps` MIN_SCORE_BPS; `--magnitude-min` MAGNITUDE_MIN; `--magnitude-min-milli` MAGNITUDE_MIN_MILLI; `--magnitude-max` MAGNITUDE_MAX; `--magnitude-max-milli` MAGNITUDE_MAX_MILLI; `--galactic-latitude-min-deg` GALACTIC_LATITUDE_MIN_DEG; `--galactic-latitude-min-milli-deg` GALACTIC_LATITUDE_MIN_MILLI_DEG; `--dec-min-deg` DEC_MIN_DEG; `--dec-min-microarcsec` DEC_MIN_MICROARCSEC; `--dec-max-deg` DEC_MAX_DEG; `--dec-max-microarcsec` DEC_MAX_MICROARCSEC; `--notes` NOTES | Declare an alert stream with dedupe and filter rules. |
| `astrovault alert-stream show` | `code` — required | Show one alert stream. |
| `astrovault alert-stream list` | `--limit` LIMIT — default `100`; `--offset` OFFSET; `--search` SEARCH; `--status` STATUS; `--source` SOURCE — one of: `survey`, `broker`, `manual`, `satellite`; `--format` FORMAT — one of: `json-lines`, `csv` | List alert streams. |
| `astrovault alert-stream status` | `code` — required; `status` — required; one of: `active`, `paused`, `retired` | Change a alert stream status. |
| `astrovault alert-stream update` | `code` — required; `--name` NAME; `--dedupe-window-hours` DEDUPE_WINDOW_HOURS; `--dedupe-radius-arcsec` DEDUPE_RADIUS_ARCSEC; `--auto-promote`; `--no-auto-promote` — default `True`; `--clear-rules`; `--min-score-bps` MIN_SCORE_BPS; `--magnitude-min` MAGNITUDE_MIN; `--magnitude-min-milli` MAGNITUDE_MIN_MILLI; `--magnitude-max` MAGNITUDE_MAX; `--magnitude-max-milli` MAGNITUDE_MAX_MILLI; `--galactic-latitude-min-deg` GALACTIC_LATITUDE_MIN_DEG; `--galactic-latitude-min-milli-deg` GALACTIC_LATITUDE_MIN_MILLI_DEG; `--dec-min-deg` DEC_MIN_DEG; `--dec-min-microarcsec` DEC_MIN_MICROARCSEC; `--dec-max-deg` DEC_MAX_DEG; `--dec-max-microarcsec` DEC_MAX_MICROARCSEC; `--notes` NOTES | Correct dedupe settings or replace the filter rule set. |
## microlensing

| Command | Arguments | Description |
| --- | --- | --- |
| `astrovault microlensing create` | `code` — required; `--ra-deg` RA_DEG; `--dec-deg` DEC_DEG; `--ra` RA_SEXAGESIMAL; `--dec` DEC_SEXAGESIMAL; `--ra-microarcsec` RA_MICROARCSEC; `--dec-microarcsec` DEC_MICROARCSEC; `--target` TARGET_CODE; `--transient` TRANSIENT_CODE; `--alert-packet` ALERT_PACKET_ID; `--status` STATUS — one of: `ongoing`, `peak-passed`, `completed`, `false-alarm`; default `ongoing`; `--t0` T0; `--t0-micro-day` T0_MICRO_DAY; `--t0-at` T0_AT; `--u0` U0; `--u0-micro` U0_MICRO; `--te-days` TE_DAYS; `--te-milli-days` TE_MILLI_DAYS; `--source-magnitude` SOURCE_MAGNITUDE; `--source-magnitude-milli` SOURCE_MAGNITUDE_MILLI; `--blend` BLEND; `--blend-bps` BLEND_BPS; `--notes` NOTES | Record a microlensing event with PSPL parameters. |
| `astrovault microlensing show` | `code` — required | Show one microlensing event. |
| `astrovault microlensing list` | `--limit` LIMIT — default `100`; `--offset` OFFSET; `--search` SEARCH; `--status` STATUS; `--target` TARGET_CODE; `--transient` TRANSIENT_CODE | List microlensing events. |
| `astrovault microlensing status` | `code` — required; `status` — required; one of: `ongoing`, `peak-passed`, `completed`, `false-alarm` | Change a microlensing event status. |
| `astrovault microlensing update` | `code` — required; `--ra-deg` RA_DEG; `--dec-deg` DEC_DEG; `--ra` RA_SEXAGESIMAL; `--dec` DEC_SEXAGESIMAL; `--ra-microarcsec` RA_MICROARCSEC; `--dec-microarcsec` DEC_MICROARCSEC; `--target` TARGET_CODE; `--clear-target`; `--transient` TRANSIENT_CODE; `--clear-transient`; `--t0` T0; `--t0-micro-day` T0_MICRO_DAY; `--t0-at` T0_AT; `--u0` U0; `--u0-micro` U0_MICRO; `--te-days` TE_DAYS; `--te-milli-days` TE_MILLI_DAYS; `--source-magnitude` SOURCE_MAGNITUDE; `--source-magnitude-milli` SOURCE_MAGNITUDE_MILLI; `--blend` BLEND; `--blend-bps` BLEND_BPS; `--notes` NOTES | Correct parameters, position, or links. |
| `astrovault microlensing predict` | `code` — required; `--at` AT; `--mjd` MJD | Predicted magnification/magnitude at an instant (exit 1 if false-alarm). Partial answer: exits 1 for a false-alarm event. |
| `astrovault microlensing threshold` | `code` — required; `--threshold-magnitude` THRESHOLD_MAGNITUDE; `--threshold-magnitude-milli` THRESHOLD_MAGNITUDE_MILLI | Threshold magnitude crossing times (exit 1 if never/always). Partial answer: exits 1 when the threshold is never or always crossed. |
| `astrovault microlensing observe` | `code` — required; `--point` PHOTOMETRY_POINT_ID — required; `--notes` NOTES | Link one photometry point into the light curve. |
| `astrovault microlensing observations` | `code` — required; `--limit` LIMIT — default `100`; `--offset` OFFSET | List linked photometry points, oldest first. |
| `astrovault microlensing unlink` | `id` — required | Remove one observation link (the point itself stays). |
| `astrovault microlensing residuals` | `code` — required; `--include-suspect` | Model residuals and chi-square (exit 1 on anomalies). Partial answer: exits 1 while anomalous points stand or none are usable. |
| `astrovault microlensing refit` | `code` — required; `--include-suspect`; `--apply` | Refit t0/u0/tE against linked points (exit 1 if it cannot run). Partial answer: exits 1 when the refit cannot run. |
| `astrovault microlensing priority` | `--as-of` AS_OF; `--limit` LIMIT — default `100`; `--offset` OFFSET | Rank live events for follow-up by documented priority score. |
| `astrovault microlensing followup` | `code` — required; `--followup-code` FOLLOWUP_CODE — required; `--telescope` TELESCOPE_CODE — required; `--requested-minutes` REQUESTED_MINUTES — required; `--expires-at` EXPIRES_AT — required; `--transient` TRANSIENT_CODE; `--instrument` INSTRUMENT_CODE; `--proposal` PROPOSAL_CODE; `--allocation` ALLOCATION_ID; `--at` AT; `--notes` NOTES | Promote a live event to a ToO follow-up request. |
## antenna

| Command | Arguments | Description |
| --- | --- | --- |
| `astrovault antenna create` | `code` — required; `--site` SITE_CODE — required; `--name` NAME — required; `--mount` MOUNT — required; one of: `alt-az`, `equatorial`, `transit`, `fixed`; `--diameter-m` DIAMETER_M; `--diameter-milli-m` DIAMETER_MILLI_M; `--east-m` EAST_M; `--east-milli-m` EAST_MILLI_M; `--north-m` NORTH_M; `--north-milli-m` NORTH_MILLI_M; `--up-m` UP_M; `--up-milli-m` UP_MILLI_M; `--status` STATUS — one of: `operational`, `maintenance`, `offline`; default `operational`; `--notes` NOTES | Declare an antenna at a site with its ENU position. |
| `astrovault antenna show` | `code` — required | Show one antenna. |
| `astrovault antenna list` | `--limit` LIMIT — default `100`; `--offset` OFFSET; `--search` SEARCH; `--status` STATUS; `--site` SITE_CODE; `--mount` MOUNT — one of: `alt-az`, `equatorial`, `transit`, `fixed` | List antennas. |
| `astrovault antenna status` | `code` — required; `status` — required; one of: `operational`, `maintenance`, `offline` | Change a antenna status. |
| `astrovault antenna update` | `code` — required; `--name` NAME; `--mount` MOUNT — one of: `alt-az`, `equatorial`, `transit`, `fixed`; `--diameter-m` DIAMETER_M; `--diameter-milli-m` DIAMETER_MILLI_M; `--east-m` EAST_M; `--east-milli-m` EAST_MILLI_M; `--north-m` NORTH_M; `--north-milli-m` NORTH_MILLI_M; `--up-m` UP_M; `--up-milli-m` UP_MILLI_M; `--notes` NOTES | Correct name, mount, diameter, or surveyed position. |
## array

| Command | Arguments | Description |
| --- | --- | --- |
| `astrovault array create` | `code` — required; `--name` NAME — required; `--status` STATUS — one of: `operational`, `maintenance`, `offline`; default `operational`; `--notes` NOTES | Declare an antenna array. |
| `astrovault array show` | `code` — required | Show one antenna array. |
| `astrovault array list` | `--limit` LIMIT — default `100`; `--offset` OFFSET; `--search` SEARCH; `--status` STATUS | List antenna arrays. |
| `astrovault array status` | `code` — required; `status` — required; one of: `operational`, `maintenance`, `offline` | Change a antenna array status. |
| `astrovault array update` | `code` — required; `--name` NAME; `--notes` NOTES | Correct the array name or notes. |
| `astrovault array add-antenna` | `code` — required; `--antenna` ANTENNA_CODE — required; `--notes` NOTES | Add an antenna to the array membership. |
| `astrovault array remove-antenna` | `code` — required; `--antenna` ANTENNA_CODE — required | Remove an antenna from the array membership. |
| `astrovault array members` | `code` — required; `--limit` LIMIT — default `100`; `--offset` OFFSET | List array membership rows. |
| `astrovault array baselines` | `code` — required; `--limit` LIMIT — default `100`; `--offset` OFFSET | Every pair baseline with exact ENU differences and lengths. |
| `astrovault array uv-coverage` | `code` — required; `--declination-deg` DECLINATION_DEG; `--declination-milli-deg` DECLINATION_MILLI_DEG; `--frequency-mhz` FREQUENCY_MHZ; `--frequency-milli-mhz` FREQUENCY_MILLI_MHZ; `--latitude-deg` LATITUDE_DEG; `--latitude-milli-deg` LATITUDE_MILLI_DEG; `--ha-start-hours` HA_START_HOURS; `--ha-start-milli-hours` HA_START_MILLI_HOURS; `--ha-end-hours` HA_END_HOURS; `--ha-end-milli-hours` HA_END_MILLI_HOURS; `--ha-step-hours` HA_STEP_HOURS; `--ha-step-milli-hours` HA_STEP_MILLI_HOURS; `--grid-size` GRID_SIZE — default `64` | Uv coverage metrics (exit 1 without two operational antennas). Partial answer: exits 1 without two operational antennas or a nonzero uv radius. |
## radio

| Command | Arguments | Description |
| --- | --- | --- |
| `astrovault radio create` | `code` — required; `--array` ARRAY_CODE — required; `--target` TARGET_CODE — required; `--run` RUN_CODE; `--frequency-mhz` FREQUENCY_MHZ; `--frequency-milli-mhz` FREQUENCY_MILLI_MHZ; `--bandwidth-mhz` BANDWIDTH_MHZ; `--bandwidth-milli-mhz` BANDWIDTH_MILLI_MHZ; `--sefd-jy` SEFD_JY; `--sefd-milli-jy` SEFD_MILLI_JY; `--integration-minutes` INTEGRATION_MINUTES — required; `--starts-at` STARTS_AT — required; `--ends-at` ENDS_AT — required; `--polarisations` POLARISATIONS — default `2`; `--status` STATUS — one of: `scheduled`, `observing`, `completed`, `failed`, `cancelled`; default `scheduled`; `--notes` NOTES | Declare a radio observation on an array. |
| `astrovault radio show` | `code` — required | Show one radio observation. |
| `astrovault radio list` | `--limit` LIMIT — default `100`; `--offset` OFFSET; `--search` SEARCH; `--status` STATUS; `--array` ARRAY_CODE; `--target` TARGET_CODE; `--run` RUN_CODE | List radio observations. |
| `astrovault radio status` | `code` — required; `status` — required; one of: `scheduled`, `observing`, `completed`, `failed`, `cancelled` | Change a radio observation status. |
| `astrovault radio update` | `code` — required; `--frequency-mhz` FREQUENCY_MHZ; `--frequency-milli-mhz` FREQUENCY_MILLI_MHZ; `--bandwidth-mhz` BANDWIDTH_MHZ; `--bandwidth-milli-mhz` BANDWIDTH_MILLI_MHZ; `--sefd-jy` SEFD_JY; `--sefd-milli-jy` SEFD_MILLI_JY; `--clear-sefd`; `--integration-minutes` INTEGRATION_MINUTES; `--starts-at` STARTS_AT; `--ends-at` ENDS_AT; `--run` RUN_CODE; `--clear-run`; `--polarisations` POLARISATIONS; `--notes` NOTES | Correct band, window, integration, or links. |
| `astrovault radio sensitivity` | `--sefd-jy` SEFD_JY; `--sefd-milli-jy` SEFD_MILLI_JY; `--bandwidth-mhz` BANDWIDTH_MHZ; `--bandwidth-milli-mhz` BANDWIDTH_MILLI_MHZ; `--integration-minutes` INTEGRATION_MINUTES; `--polarisations` POLARISATIONS — default `2`; `--target-rms-micro-jy` TARGET_RMS_MICRO_JY | Radiometer rms and required integration for a target rms. |
| `astrovault radio line` | `--rest-frequency-mhz` REST_FREQUENCY_MHZ; `--rest-frequency-milli-mhz` REST_FREQUENCY_MILLI_MHZ; `--observed-frequency-mhz` OBSERVED_FREQUENCY_MHZ; `--observed-frequency-milli-mhz` OBSERVED_FREQUENCY_MILLI_MHZ; `--channel-width-mhz` CHANNEL_WIDTH_MHZ; `--channel-width-milli-mhz` CHANNEL_WIDTH_MILLI_MHZ | Spectral-line redshift, radio velocity, and resolution. |
| `astrovault radio rfi-record` | `--site` SITE_CODE; `--array` ARRAY_CODE; `--starts-at` STARTS_AT — required; `--ends-at` ENDS_AT — required; `--frequency-min-mhz` FREQUENCY_MIN_MHZ; `--frequency-min-milli-mhz` FREQUENCY_MIN_MILLI_MHZ; `--frequency-max-mhz` FREQUENCY_MAX_MHZ; `--frequency-max-milli-mhz` FREQUENCY_MAX_MILLI_MHZ; `--strength-db` STRENGTH_DB; `--strength-db-tenths` STRENGTH_DB_TENTHS; `--source` SOURCE — one of: `satellite`, `radar`, `mobile`, `power-line`, `vehicle`, `local-equipment`, `unknown`; default `unknown`; `--notes` NOTES | Record an RFI event against a site and/or array. |
| `astrovault radio rfi-show` | `id` — required | Show one RFI event. |
| `astrovault radio rfi-list` | `--site` SITE_CODE; `--array` ARRAY_CODE; `--status` STATUS — one of: `open`, `mitigated`; `--source` SOURCE — one of: `satellite`, `radar`, `mobile`, `power-line`, `vehicle`, `local-equipment`, `unknown`; `--limit` LIMIT — default `100`; `--offset` OFFSET | List RFI events, oldest first. |
| `astrovault radio rfi-mitigate` | `id` — required | Mark an RFI event mitigated. |
| `astrovault radio rfi-reopen` | `id` — required | Reopen a mitigated RFI event. |
| `astrovault radio rfi-check` | `--observation` OBSERVATION_CODE; `--array` ARRAY_CODE; `--include-mitigated`; `--limit` LIMIT — default `100`; `--offset` OFFSET | Flag observations overlapping RFI (exit 1 while any flagged). Partial answer: exits 1 while any observation overlaps RFI. |
## ao

| Command | Arguments | Description |
| --- | --- | --- |
| `astrovault ao create` | `code` — required; `--telescope` TELESCOPE_CODE — required; `--instrument` INSTRUMENT_CODE; `--name` NAME — required; `--actuators` ACTUATORS — required; `--wfs-kind` WFS_KIND — required; one of: `shack-hartmann`, `pyramid`, `curvature`; `--loop-rate-hz` LOOP_RATE_HZ — required; `--status` STATUS — one of: `operational`, `maintenance`, `offline`; default `operational`; `--notes` NOTES | Declare an adaptive-optics system on a telescope. |
| `astrovault ao show` | `code` — required | Show one ao system. |
| `astrovault ao list` | `--limit` LIMIT — default `100`; `--offset` OFFSET; `--search` SEARCH; `--status` STATUS; `--telescope` TELESCOPE_CODE; `--instrument` INSTRUMENT_CODE; `--wfs-kind` WFS_KIND — one of: `shack-hartmann`, `pyramid`, `curvature` | List ao systems. |
| `astrovault ao status` | `code` — required; `status` — required; one of: `operational`, `maintenance`, `offline` | Change a ao system status. |
| `astrovault ao update` | `code` — required; `--name` NAME; `--actuators` ACTUATORS; `--wfs-kind` WFS_KIND — one of: `shack-hartmann`, `pyramid`, `curvature`; `--loop-rate-hz` LOOP_RATE_HZ; `--instrument` INSTRUMENT_CODE; `--clear-instrument`; `--notes` NOTES | Correct name, hardware figures, or instrument link. |
| `astrovault ao summary` | `code` — required | One AO system's site, performance aggregate, and child counts. |
| `astrovault ao performance-record` | `--system` AO_SYSTEM_CODE — required; `--recorded-at` RECORDED_AT — required; `--strehl-percent` STREHL_PERCENT; `--strehl-bps` STREHL_BPS; `--residual-rms-nm` RESIDUAL_RMS_NM — required; `--seeing-arcsec` SEEING_ARCSEC; `--seeing-milli-arcsec` SEEING_MILLI_ARCSEC; `--guide-star-magnitude` GUIDE_STAR_MAGNITUDE; `--guide-star-magnitude-milli` GUIDE_STAR_MAGNITUDE_MILLI; `--loop-closed`; `--wavelength-nm` WAVELENGTH_NM; `--notes` NOTES | Record one measured AO performance row. |
| `astrovault ao performance-show` | `id` — required | Show one AO performance row. |
| `astrovault ao performance-list` | `--system` AO_SYSTEM_CODE; `--limit` LIMIT — default `100`; `--offset` OFFSET | List AO performance rows, newest first. |
| `astrovault ao session-create` | `code` — required; `--system` AO_SYSTEM_CODE — required; `--starts-at` STARTS_AT — required; `--ends-at` ENDS_AT; `--run` RUN_CODE; `--guide-star` GUIDE_STAR_CODE; `--guide-star-kind` GUIDE_STAR_KIND — one of: `natural`, `laser`, `none`; default `none`; `--notes` NOTES | Open an AO session or declare a completed one. |
| `astrovault ao session-show` | `code` — required | Show one AO session with its performance aggregate. |
| `astrovault ao session-list` | `--limit` LIMIT — default `100`; `--offset` OFFSET; `--search` SEARCH; `--status` STATUS; `--system` AO_SYSTEM_CODE; `--run` RUN_CODE; `--guide-star` GUIDE_STAR_CODE; `--guide-star-kind` GUIDE_STAR_KIND — one of: `natural`, `laser`, `none` | List ao sessions. |
| `astrovault ao session-end` | `code` — required; `--ends-at` ENDS_AT — required | Complete an open AO session at a stated minute. |
| `astrovault ao session-cancel` | `code` — required | Withdraw an open AO session. |
| `astrovault ao budget-create` | `code` — required; `--system` AO_SYSTEM_CODE — required; `--name` NAME — required; `--fitting-nm` FITTING_NM — required; `--temporal-nm` TEMPORAL_NM — required; `--measurement-nm` MEASUREMENT_NM — required; `--aliasing-nm` ALIASING_NM — required; `--anisoplanatism-nm` ANISOPLANATISM_NM — required; `--notes` NOTES | Declare an AO error budget in nanometres. |
| `astrovault ao budget-show` | `code` — required | Show one AO error budget. |
| `astrovault ao budget-list` | `--limit` LIMIT — default `100`; `--offset` OFFSET; `--search` SEARCH; `--status` STATUS; `--system` AO_SYSTEM_CODE | List ao error budgets. |
| `astrovault ao budget-status` | `code` — required; `status` — required; one of: `active`, `superseded` | Change an AO error budget status. |
| `astrovault ao budget-update` | `code` — required; `--name` NAME; `--fitting-nm` FITTING_NM; `--temporal-nm` TEMPORAL_NM; `--measurement-nm` MEASUREMENT_NM; `--aliasing-nm` ALIASING_NM; `--anisoplanatism-nm` ANISOPLANATISM_NM; `--notes` NOTES | Correct an AO error budget name or terms. |
| `astrovault ao budget-compare` | `code` — required; `--measured-nm` MEASURED_NM; `--wavelength-nm` WAVELENGTH_NM | Compare a budget total to measured residual (exit 1 while over). Partial answer: exits 1 while measured residual is over budget or unmeasured. |
| `astrovault ao predict` | `--residual-rms-nm` RESIDUAL_RMS_NM; `--wavelength-nm` WAVELENGTH_NM | Predicted Strehl for a residual rms and wavelength. |
| `astrovault ao required-residual` | `--wavelength-nm` WAVELENGTH_NM; `--target-strehl-percent` TARGET_STREHL_PERCENT; `--target-strehl-bps` TARGET_STREHL_BPS | Largest residual rms reaching a target Strehl. |
| `astrovault ao fitting` | `--reference-fitting-nm` REFERENCE_FITTING_NM; `--reference-actuators` REFERENCE_ACTUATORS; `--actuators` ACTUATORS; `--wavelength-nm` WAVELENGTH_NM | Fitting error scaled between actuator counts. |
## guide-star

| Command | Arguments | Description |
| --- | --- | --- |
| `astrovault guide-star create` | `code` — required; `--kind` KIND — required; one of: `natural`, `laser`; `--name` NAME — required; `--target` TARGET_CODE; `--system` AO_SYSTEM_CODE; `--magnitude` MAGNITUDE; `--magnitude-milli` MAGNITUDE_MILLI; `--power-w` POWER_W; `--power-tenths-w` POWER_TENTHS_W; `--wavelength-nm` WAVELENGTH_NM; `--status` STATUS — one of: `operational`, `maintenance`, `offline`; default `operational`; `--notes` NOTES | Declare a natural or laser guide star. |
| `astrovault guide-star show` | `code` — required | Show one guide star with derived shutter and propagation log. |
| `astrovault guide-star list` | `--limit` LIMIT — default `100`; `--offset` OFFSET; `--search` SEARCH; `--status` STATUS; `--kind` KIND — one of: `natural`, `laser`; `--target` TARGET_CODE; `--system` AO_SYSTEM_CODE | List guide stars. |
| `astrovault guide-star status` | `code` — required; `status` — required; one of: `operational`, `maintenance`, `offline` | Change a guide star status. |
| `astrovault guide-star update` | `code` — required; `--name` NAME; `--magnitude` MAGNITUDE; `--magnitude-milli` MAGNITUDE_MILLI; `--power-w` POWER_W; `--power-tenths-w` POWER_TENTHS_W; `--wavelength-nm` WAVELENGTH_NM; `--notes` NOTES | Correct name, magnitude, laser power or wavelength. |
## laser

| Command | Arguments | Description |
| --- | --- | --- |
| `astrovault laser shutter-open` | `--guide-star` GUIDE_STAR_CODE — required; `--at` AT; `--reason` REASON; `--notes` NOTES | Record a laser shutter opening. |
| `astrovault laser shutter-close` | `--guide-star` GUIDE_STAR_CODE — required; `--at` AT; `--reason` REASON; `--notes` NOTES | Record a laser shutter closing. |
| `astrovault laser shutter-events` | `--guide-star` GUIDE_STAR_CODE; `--event` EVENT — one of: `opened`, `closed`; `--limit` LIMIT — default `100`; `--offset` OFFSET | List laser shutter events, newest first. |
| `astrovault laser avoidance-create` | `--site` SITE_CODE — required; `--starts-at` STARTS_AT — required; `--ends-at` ENDS_AT — required; `--reason` REASON — required; `--notes` NOTES | Declare an aircraft avoidance window at a site. |
| `astrovault laser avoidance-show` | `id` — required | Show one aircraft avoidance window. |
| `astrovault laser avoidance-list` | `--site` SITE_CODE; `--status` STATUS — one of: `active`, `cancelled`; `--limit` LIMIT — default `100`; `--offset` OFFSET | List aircraft avoidance windows, oldest first. |
| `astrovault laser avoidance-cancel` | `id` — required | Cancel an active aircraft avoidance window. |
| `astrovault laser propagation-create` | `--guide-star` GUIDE_STAR_CODE — required; `--starts-at` STARTS_AT — required; `--ends-at` ENDS_AT — required; `--notes` NOTES | Request a laser propagation session. |
| `astrovault laser propagation-show` | `id` — required | Show one laser propagation session. |
| `astrovault laser propagation-list` | `--guide-star` GUIDE_STAR_CODE; `--status` STATUS — one of: `planned`, `approved`, `completed`, `cancelled`; `--limit` LIMIT — default `100`; `--offset` OFFSET | List laser propagation sessions, oldest first. |
| `astrovault laser propagation-approve` | `id` — required | Approve a planned propagation session (segregated). |
| `astrovault laser propagate` | `id` — required | Complete an approved propagation if every safety gate passes. |
| `astrovault laser propagation-cancel` | `id` — required | Cancel a planned or approved propagation session. |
| `astrovault laser check` | `--guide-star` GUIDE_STAR_CODE — required; `--starts-at` STARTS_AT — required; `--ends-at` ENDS_AT — required | Laser propagation safety gate report (exit 1 while blocked). Partial answer: exits 1 while any propagation safety blocker stands. |
| `astrovault laser log` | `--guide-star` GUIDE_STAR_CODE; `--system` AO_SYSTEM_CODE; `--site` SITE_CODE | Completed laser propagation minutes per laser. |
## gw

| Command | Arguments | Description |
| --- | --- | --- |
| `astrovault gw create` | `code` — required; `--external-id` EXTERNAL_ID — required; `--detected-at` DETECTED_AT — required; `--false-alarm-rate-per-year` FALSE_ALARM_RATE_PER_YEAR; `--false-alarm-rate-micro-per-year` FALSE_ALARM_RATE_MICRO_PER_YEAR; `--network-snr` NETWORK_SNR; `--network-snr-milli` NETWORK_SNR_MILLI; `--distance-mpc` DISTANCE_MPC; `--distance-mpc-milli` DISTANCE_MPC_MILLI; `--distance-uncertainty-mpc` DISTANCE_UNCERTAINTY_MPC; `--distance-uncertainty-mpc-milli` DISTANCE_UNCERTAINTY_MPC_MILLI; `--prob-bbh-percent` PROB_BBH_PERCENT; `--prob-bbh-bps` PROB_BBH_BPS; `--prob-bns-percent` PROB_BNS_PERCENT; `--prob-bns-bps` PROB_BNS_BPS; `--prob-nsbh-percent` PROB_NSBH_PERCENT; `--prob-nsbh-bps` PROB_NSBH_BPS; `--prob-terrestrial-percent` PROB_TERRESTRIAL_PERCENT; `--prob-terrestrial-bps` PROB_TERRESTRIAL_BPS; `--has-remnant-percent` HAS_REMNANT_PERCENT; `--has-remnant-bps` HAS_REMNANT_BPS; `--localisation-area-sq-deg` LOCALISATION_AREA_SQ_DEG; `--localisation-area-sq-deg-tenths` LOCALISATION_AREA_SQ_DEG_TENTHS; `--status` STATUS — one of: `candidate`, `confirmed`, `retracted`; default `candidate`; `--notes` NOTES | Declare a gravitational-wave event. |
| `astrovault gw show` | `code` — required | Show one gw event. |
| `astrovault gw list` | `--limit` LIMIT — default `100`; `--offset` OFFSET; `--search` SEARCH; `--status` STATUS | List gw events. |
| `astrovault gw status` | `code` — required; `status` — required; one of: `candidate`, `confirmed`, `retracted` | Change a gw event status. |
| `astrovault gw update` | `code` — required; `--external-id` EXTERNAL_ID; `--detected-at` DETECTED_AT; `--false-alarm-rate-per-year` FALSE_ALARM_RATE_PER_YEAR; `--false-alarm-rate-micro-per-year` FALSE_ALARM_RATE_MICRO_PER_YEAR; `--network-snr` NETWORK_SNR; `--network-snr-milli` NETWORK_SNR_MILLI; `--distance-mpc` DISTANCE_MPC; `--distance-mpc-milli` DISTANCE_MPC_MILLI; `--distance-uncertainty-mpc` DISTANCE_UNCERTAINTY_MPC; `--distance-uncertainty-mpc-milli` DISTANCE_UNCERTAINTY_MPC_MILLI; `--prob-bbh-percent` PROB_BBH_PERCENT; `--prob-bbh-bps` PROB_BBH_BPS; `--prob-bns-percent` PROB_BNS_PERCENT; `--prob-bns-bps` PROB_BNS_BPS; `--prob-nsbh-percent` PROB_NSBH_PERCENT; `--prob-nsbh-bps` PROB_NSBH_BPS; `--prob-terrestrial-percent` PROB_TERRESTRIAL_PERCENT; `--prob-terrestrial-bps` PROB_TERRESTRIAL_BPS; `--has-remnant-percent` HAS_REMNANT_PERCENT; `--has-remnant-bps` HAS_REMNANT_BPS; `--localisation-area-sq-deg` LOCALISATION_AREA_SQ_DEG; `--localisation-area-sq-deg-tenths` LOCALISATION_AREA_SQ_DEG_TENTHS; `--notes` NOTES | Correct an event identifier, detection instant, or quantities. |
| `astrovault gw summary` | `code` — required | One event with tile, candidate, and campaign counts. |
| `astrovault gw campaign-create` | `code` — required; `--event` GW_EVENT_CODE — required; `--name` NAME — required; `--target-probability-percent` TARGET_PROBABILITY_PERCENT; `--target-probability-bps` TARGET_PROBABILITY_BPS; `--starts-at` STARTS_AT; `--ends-at` ENDS_AT; `--status` STATUS — one of: `planned`, `active`, `completed`, `cancelled`; default `planned`; `--notes` NOTES | Declare a follow-up campaign for an event. |
| `astrovault gw campaign-show` | `code` — required | Show one follow-up campaign. |
| `astrovault gw campaign-list` | `--limit` LIMIT — default `100`; `--offset` OFFSET; `--search` SEARCH; `--status` STATUS; `--event` GW_EVENT_CODE | List gw campaigns. |
| `astrovault gw campaign-status` | `code` — required; `status` — required; one of: `planned`, `active`, `completed`, `cancelled` | Change a follow-up campaign status. |
| `astrovault gw campaign-update` | `code` — required; `--name` NAME; `--target-probability-percent` TARGET_PROBABILITY_PERCENT; `--target-probability-bps` TARGET_PROBABILITY_BPS; `--starts-at` STARTS_AT; `--ends-at` ENDS_AT; `--clear-window`; `--notes` NOTES | Correct a campaign name, target, or window. |
| `astrovault gw campaign-assign` | `code` — required; `--telescope` TELESCOPE_CODE — required | Assign a telescope to a campaign. |
| `astrovault gw campaign-unassign` | `code` — required; `--telescope` TELESCOPE_CODE — required | Remove a telescope assignment with no linked runs. |
| `astrovault gw campaign-telescopes` | `code` — required; `--limit` LIMIT — default `100`; `--offset` OFFSET | List telescopes assigned to a campaign. |
| `astrovault gw campaign-link-run` | `code` — required; `--run` RUN_CODE — required; `--tile` TILE_CODE; `--followup` FOLLOWUP_CODE; `--notes` NOTES | Link an observing run into a campaign. |
| `astrovault gw campaign-runs` | `code` — required; `--limit` LIMIT — default `100`; `--offset` OFFSET | List runs linked into a campaign. |
| `astrovault gw campaign-coverage` | `code` — required | Covered probability and latency (exit 1 below target). Partial answer: exits 1 while covered probability is below the campaign target. |
## skymap

| Command | Arguments | Description |
| --- | --- | --- |
| `astrovault skymap create` | `code` — required; `--event` GW_EVENT_CODE — required; `--ra-deg` RA_DEG; `--dec-deg` DEC_DEG; `--ra` RA_SEXAGESIMAL; `--dec` DEC_SEXAGESIMAL; `--ra-microarcsec` RA_MICROARCSEC; `--dec-microarcsec` DEC_MICROARCSEC; `--radius-deg` RADIUS_DEG; `--radius-deg-tenths` RADIUS_DEG_TENTHS; `--probability-percent` PROBABILITY_PERCENT; `--probability-bps` PROBABILITY_BPS; `--status` STATUS — one of: `active`, `superseded`; default `active`; `--notes` NOTES | Declare a sky-map tile for an event. |
| `astrovault skymap show` | `code` — required | Show one skymap tile. |
| `astrovault skymap list` | `--limit` LIMIT — default `100`; `--offset` OFFSET; `--search` SEARCH; `--status` STATUS; `--event` GW_EVENT_CODE | List skymap tiles. |
| `astrovault skymap status` | `code` — required; `status` — required; one of: `active`, `superseded` | Change a skymap tile status. |
| `astrovault skymap update` | `code` — required; `--ra-deg` RA_DEG; `--dec-deg` DEC_DEG; `--ra` RA_SEXAGESIMAL; `--dec` DEC_SEXAGESIMAL; `--ra-microarcsec` RA_MICROARCSEC; `--dec-microarcsec` DEC_MICROARCSEC; `--radius-deg` RADIUS_DEG; `--radius-deg-tenths` RADIUS_DEG_TENTHS; `--probability-percent` PROBABILITY_PERCENT; `--probability-bps` PROBABILITY_BPS; `--notes` NOTES | Correct a tile centre, radius, or probability. |
| `astrovault skymap coverage` | `--event` GW_EVENT_CODE — required; `--limit` LIMIT — default `100`; `--offset` OFFSET | Cumulative coverage and credible regions (exit 1 below 90 percent). Partial answer: exits 1 while the 90 percent credible region cannot be stated. |
| `astrovault skymap plan` | `--event` GW_EVENT_CODE — required; `--telescope` TELESCOPE_CODE — required; `--at` AT — required; `--fov-radius-deg` FOV_RADIUS_DEG; `--fov-radius-deg-tenths` FOV_RADIUS_DEG_TENTHS; `--block-minutes` BLOCK_MINUTES — default `30`; `--max-blocks` MAX_BLOCKS — default `100`; `--target-probability-percent` TARGET_PROBABILITY_PERCENT; `--target-probability-bps` TARGET_PROBABILITY_BPS; `--min-altitude-deg` MIN_ALTITUDE_DEG; `--min-altitude-deg-tenths` MIN_ALTITUDE_DEG_TENTHS; `--twilight-level` TWILIGHT_LEVEL — one of: `civil`, `nautical`, `astronomical`; default `astronomical` | Greedy tiling plan for a telescope field (exit 1 below target). Partial answer: exits 1 while covered probability is below the plan target. |
## counterpart

| Command | Arguments | Description |
| --- | --- | --- |
| `astrovault counterpart create` | `code` — required; `--event` GW_EVENT_CODE — required; `--target` TARGET_CODE; `--transient` TRANSIENT_CODE; `--detected-at` DETECTED_AT — required; `--offset-arcmin` OFFSET_ARCMIN; `--offset-arcmin-tenths` OFFSET_ARCMIN_TENTHS; `--magnitude` MAGNITUDE; `--magnitude-milli` MAGNITUDE_MILLI; `--host-galaxy` HOST_GALAXY; `--host-distance-mpc` HOST_DISTANCE_MPC; `--host-distance-mpc-milli` HOST_DISTANCE_MPC_MILLI; `--distance-tolerance-bps` DISTANCE_TOLERANCE_BPS — default `3000`; `--fading-mag-per-day` FADING_MAG_PER_DAY; `--fading-milli-per-day` FADING_MILLI_PER_DAY; `--status` STATUS — one of: `candidate`, `confirmed`, `rejected`; default `candidate`; `--notes` NOTES | Declare a counterpart candidate for an event. |
| `astrovault counterpart show` | `code` — required | Show one counterpart candidate. |
| `astrovault counterpart list` | `--limit` LIMIT — default `100`; `--offset` OFFSET; `--search` SEARCH; `--status` STATUS; `--event` GW_EVENT_CODE; `--target` TARGET_CODE; `--transient` TRANSIENT_CODE | List counterpart candidates. |
| `astrovault counterpart status` | `code` — required; `status` — required; one of: `candidate`, `confirmed`, `rejected` | Change a counterpart candidate status. |
| `astrovault counterpart update` | `code` — required; `--detected-at` DETECTED_AT; `--offset-arcmin` OFFSET_ARCMIN; `--offset-arcmin-tenths` OFFSET_ARCMIN_TENTHS; `--magnitude` MAGNITUDE; `--magnitude-milli` MAGNITUDE_MILLI; `--host-galaxy` HOST_GALAXY; `--host-distance-mpc` HOST_DISTANCE_MPC; `--host-distance-mpc-milli` HOST_DISTANCE_MPC_MILLI; `--distance-tolerance-bps` DISTANCE_TOLERANCE_BPS; `--fading-mag-per-day` FADING_MAG_PER_DAY; `--fading-milli-per-day` FADING_MILLI_PER_DAY; `--notes` NOTES | Correct a candidate's vetting inputs. |
| `astrovault counterpart vet` | `code` — required | Vetting checklist and score (exit 1 while weak or rejected). Partial answer: exits 1 while the candidate is rejected or scores below 500. |
