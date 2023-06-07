# Changelog

All notable changes to Astrovault are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project
uses [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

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
