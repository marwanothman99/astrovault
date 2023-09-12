# Changelog

All notable changes to Astrovault are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project
uses [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.4.0] - 2026-12-22

### Added

- Calibration plans and frames with accept/reject quality review and a
  coverage report (accepted vs required per instrument/kind, exit 1 on
  deficit); exposures strictly inside run windows against planned
  targets; data products with provenance, lineage, and proprietary
  embargo access; archive locations with exact byte-capacity accounting,
  archive search, embargo reporting, and integrity verification
  (schema migration 4), with `calibration-plan`, `calibration-frame`,
  `exposure`, `product`, and `archive` CLI groups. Metrics and health
  cover the new entities.

### Changed

- Creators insert through one `insert_row` helper with named column
  dicts (positional values tuples and hand-written INSERTs deleted);
  set-based lists share `paged_rows`; optional filter validation is
  shared (`optional_code`/`optional_choice`/`optional_date`); domain
  modules import `registry_common` as `rc` and `validation` as `v`.
  Exact decimal parsing (money, hours, seconds, milli quantities) shares
  one `Decimal` helper.

## [0.3.0] - 2026-12-22

### Added

- Catalogue targets with decimal-degree or sexagesimal coordinates, and
  observing runs booked against allocations with telescope, instrument,
  and observer conflict detection, ordered target plans, lifecycle
  transitions with actual-minutes accounting, and a night schedule report
  (schema migration 3), with `target` and `run` CLI groups.
- Telescope hourly rates (`--hourly-rate`, exact integer cents);
  allocations and runs report estimated cost priced from the rate.
- Health verification: `integrity_check`, `foreign_key_check`, schema
  currency, and journal mode, with a `degraded` status exiting 1.

### Changed

- Time is exact integer minutes everywhere: decimal hours are parsed with
  `Decimal` and fractional minutes refused; migration 3 rebuilds the
  float-hour columns away (backfill round-half-up) and the epsilon float
  comparison is deleted.
- CLI registration is declarative (`cli_common.Command` specs); the
  repeated lambda plumbing in every command group is deleted.
- Opening a pre-existing database file with loose permissions tightens it
  (and its WAL/journal sidecars) to `0600`.

### Fixed

- Money helpers are wired to real charging instead of sitting unused, and
  health no longer reports `ok` without checking anything.

## [0.2.0] - 2026-12-22

### Added

- Observing cycles, proposals with co-investigators, peer review with
  segregation of duties, and telescope time allocation capped at each
  proposal's requested hours (schema migration 2), with `cycle`, `proposal`,
  `review`, and `allocation` CLI groups.
- Structured JSON logging (`--log-json` / `ASTROVAULT_LOG_JSON`) and a `metrics`
  command reporting counts by status; health counts cover the new entities.

### Changed

- Status changes, list endpoints, and CLI registration are unified behind
  shared helpers (`set_status`, `Page`, `cli_common`) driven by declared
  transition tables; list filters are typed equality pairs, never raw SQL.
- CI dependency audit is strict-only (`pip-audit --strict`); duplication
  ceilings ratcheted down to the new measured level; coverage floor raised
  to the measured 98 percent.

### Fixed

- A failed migration no longer leaves a half-initialised connection cached.
- The duplicate-email insert race surfaces as `email_taken`, not a raw
  database error.

## [0.1.0] - 2026-12-22

### Added

- Core registry for observatory sites, telescopes, instruments, institutions,
  and investigators, with typed errors, an audit trail, and a thin CLI with
  text and JSON output.
