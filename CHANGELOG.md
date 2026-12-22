# Changelog

All notable changes to Astrovault are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project
uses [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.31.0] - 2026-12-22

### Added

- Multi-messenger gravitational-wave follow-up (schema
  migration 30): events with unique external identifier,
  false-alarm rate in micro-events per year, network SNR in
  milli-units, distance and uncertainty in milli-megaparsecs,
  classification and has-remnant probabilities in basis points
  (sum at most 10000, residual stated as unclassified), and
  localisation area in tenths of a square degree.
- Sky-map tiles with exact centres, radius and probability,
  active-probability sum enforcement, exact 50/90 percent
  credible regions, and a greedy probability-density tiling
  plan for a telescope field of view filtered by darkness and
  altitude, exiting partial below target.
- Counterpart candidates linking targets and/or transients,
  with a derived vetting checklist (coincident time, host
  distance consistency within a basis-point tolerance plus
  distance uncertainty, fading) and a deterministic 0..1000
  score.
- Follow-up campaigns assigning telescopes and linking
  observing runs (optionally naming tile and follow-up
  request), with covered-probability and
  detection-to-first-observation latency reports.
- Health, metrics, and Prometheus carry a `gw` summary.

## [0.30.0] - 2026-11-12

### Added

- Adaptive-optics systems (schema migration 29): declared on
  a telescope with an optional instrument that must currently
  be mounted on that telescope, deformable-mirror actuator
  count, wavefront-sensor kind (shack-hartmann/pyramid/
  curvature), loop rate in whole hertz, and the
  operational/maintenance/offline lifecycle. The summary
  derives site, performance aggregate, session and budget
  counts, laser guide stars, and completed propagation
  minutes at read time.
- AO performance rows: Strehl in basis points, residual rms
  in nanometres, seeing in milli-arcseconds, guide-star
  magnitude in milli-magnitudes, loop-closed, and science
  wavelength when stated, unique per system and instant. A
  stated wavelength adds the Maréchal prediction
  `exp(-(2*pi*sigma/lambda)^2)`, measured-minus-predicted
  delta, and a reliability flag (residual at most a fifth of
  the wavelength), named as an approximation in the payload.
  Calculators predict Strehl from residual and wavelength,
  invert it for the largest residual reaching a target
  Strehl (floored), and scale fitting error between actuator
  counts as actuators to the -5/12 power.
- AO sessions linking a system, an optional run on the same
  telescope, and a guide star with explicitly stated kind
  (natural/laser/none); same-system overlap refused,
  adjacency legal, open sessions block later windows.
  Aggregates derive from performance rows in the half-open
  window: exact totals, half-even mean Strehl and residual,
  floored loop-closure basis points, null means when empty.
- AO error budgets: fitting, temporal, measurement, aliasing,
  and anisoplanatism terms in nanometres, root-sum-square
  total rounded by exact integer comparison, dominant term
  with floored variance share, active/superseded lifecycle,
  and comparison against a stated or latest measured residual
  exiting partial while over budget or unmeasured.
- Guide stars in one registry with two kinds: natural stars
  link a catalogue target (one per target) and state
  magnitude; laser stars link an AO system and state power
  in tenths of a watt and wavelength in nanometres (589 nm
  sodium default). Kind-shape constraints repeat in the
  schema; kind and links never update.
- Laser safety: alternating shutter events with derived
  state (default closed), site aircraft avoidance windows
  with required reasons, and propagation sessions with
  segregated approval (requester cannot approve, repeated as
  a schema CHECK). Planning is ungated; propagation is gated
  once against its window and refused with every blocker
  stated -- laser or AO system not operational, shutter
  closed, overlapping active avoidance, engaged safety
  interlocks, unsafe conditions at session start -- while
  unknown conditions warn without blocking. The check report
  exits partial while blocked; completed propagations
  accumulate exact minutes in the log.
- CLI groups `ao` and `guide-star` (declaration
  `registry-write`, performance and sessions `scheduling`,
  calculators read-only) and `laser` (`safety`). Metrics and
  health counts cover AO systems, performance, guide stars,
  shutters, avoidance, propagations, sessions, and budgets
  through the entity registry and an `ao` summary section in
  JSON and Prometheus exposition.

### Changed

- Exact-quantity plumbing (decimal-or-exact spellings,
  unknown-field refusal, decimal echoes) is shared between
  radio and adaptive optics in one `exact_quantities`
  module, replacing the radio-only copy. No behaviour change
  intended for existing commands.

## [0.29.0] - 2026-10-01

### Added

- Antennas and arrays (schema migration 28): dishes declared
  at a site with diameter in milli-metres, mount vocabulary
  (alt-az/equatorial/transit/fixed), an
  operational/maintenance/offline lifecycle, and a surveyed
  east/north/up position in milli-metres in the common local
  frame their arrays use. Arrays hold membership rows;
  member and baseline counts (`n(n-1)/2`), baseline length
  extremes, and the full pair list with exact ENU differences
  and squared lengths are derived at read time, never stored.
- Uv coverage: operational baselines rotated into the sky
  plane at a stated declination, frequency in milli-MHz, and
  hour-angle range/step -- snapshot for one sample, synthesis
  for several -- reporting uv points including conjugates,
  maximum/minimum uv radius in wavelengths, the synthesised
  beam approximation `206265/max_uv` arcseconds, and a
  deterministic grid filling factor in basis points. Latitude
  comes from the single member site or an explicit statement
  for multi-site arrays; approximations (geometric uv, no
  precession or Earth-orientation correction, beam as
  diffraction scale) are named in every payload, and fewer
  than two operational antennas exits partial.
- Radio observations: array, target, centre frequency and
  bandwidth in milli-MHz (bandwidth narrower than twice the
  centre), integration minutes inside a minute-aligned UTC
  window, optional observing-run link and SEFD, exact band
  edges, and radiometer rms when an SEFD is stated. The
  sensitivity calculator inverts the radiometer equation for
  a target rms by exact rational arithmetic with ceilinged
  required integration; the spectral-line calculator gives
  redshift, radio-convention velocity, and channel velocity
  resolution from exact milli-MHz frequencies.
- RFI events against a site and/or array with window,
  frequency range, strength in tenths of a decibel, source
  vocabulary, and open/mitigated lifecycle. The overlap
  report flags observations intersecting open RFI in time
  (half-open) and frequency (closed, exact doubled
  milli-MHz), exiting partial while any flag stands;
  mitigated events flag only on request.
- CLI groups `antenna`, `array`, and `radio` (hardware
  declaration `registry-write`, observing and RFI handling
  `scheduling`, calculators read-only). Metrics and health
  counts cover antennas, arrays, membership, observations,
  and RFI through the entity registry and a `radio` summary
  section in JSON and Prometheus exposition.

### Changed

- Radio quantities share one exact-unit plumbing module
  (decimal-or-milli spellings with stated bounds, decimal
  echoes beside stored integers) instead of per-entity
  copies. No behaviour change intended for existing commands.

## [0.28.0] - 2026-09-22

### Added

- Alert streams (schema migration 27): declared survey,
  broker, manual, or satellite feeds in JSON-lines or CSV,
  each with dedupe window/radius and filter rules (minimum
  score basis points, magnitude window, minimum absolute
  galactic latitude through the frame transform, declination
  window) stated on the row, an active/paused/retired
  lifecycle, and identity fields that refuse to update. Rule
  changes replace the whole set; clearing is explicit.
- Alert packets: every arrival stored with exact position,
  milli-magnitude, score basis points, payload SHA-256 over
  the full text plus a truncated excerpt. Dedupe by stream
  plus external id, then by position-plus-time across streams,
  marks duplicates pointing at the earliest live packet
  instead of dropping them. Deterministic triage collects
  reason codes in declared order; auto-promote applies the
  decision transactionally (passing packets become transients
  linked from the packet, failing packets are rejected with
  reasons), and manual triage/promote/reject re-evaluate
  against current rules. Bulk ingest reuses the shared
  row-error contract with duplicate/promoted/rejected
  counters and refuses a format mismatch before judging rows.
- Microlensing events: stated point-lens point-source
  parameters in exact integers (t0 micro-days MJD, u0 micro,
  tE milli-days, source milli-magnitude, blend basis points),
  optional target/transient/alert-packet links with packet
  transient adoption, and an ongoing/peak-passed/completed/
  false-alarm lifecycle. Magnification `A(u)` with blend flux,
  predicted and peak magnitude, and analytic threshold
  crossing times with stated never/always reasons; the model
  approximation is named in every payload.
- Microlensing observations and follow-up: photometry points
  linked without copying, exact integer residuals with
  rational chi-square and five-sigma anomaly flags that keep
  the point, a deterministic bounded grid-plus-refine refit
  of (t0, u0, tE) applied only on request, a three-component
  priority ranking for live events, and promotion into the
  ordinary transient follow-up/ToO machinery.
- CLI groups `alert-stream` and `microlensing`; packet
  commands join the existing `alert` group beside telemetry
  alerts with per-command permissions (record/ingest
  `import`, triage/promote/reject `scheduling`). Metrics and
  health counts cover streams, packets, events, and
  observation links through the entity registry.

### Changed

- Shared exact-unit helpers (`optional_milli_bounded`,
  `parse_percent_bps`, field-spelling accessors) replace
  per-module copies in image quality, spectral features,
  occultations, and the new modules; bulk-ingest flag pair
  and sky-position argument derivation are declared once in
  `cli_args`; photometry ingest uses the shared row-shape
  helpers. No behaviour change intended.

## [0.27.0] - 2026-07-12

### Added

- Minor planets (schema migration 26): a Keplerian-element
  catalogue in exact integers (semi-major axis milli-AU,
  eccentricity micro capped below 0.9, milli-degree angles,
  micro-year epoch, H milli-magnitude), each element arriving
  as decimal text or exact units through one declared field
  set shared by create and update, corrected as a set or not
  at all, with a numbered/unnumbered/lost lifecycle.
  Position and ephemeris reports propagate the elements with
  a Newton Kepler solver (iteration bound raises rather than
  returning an unconverged anomaly) against a circular 1 AU
  Earth opposite the approximate Sun: geocentric RA/Dec,
  distance, elongation, phase angle, motion, and predicted
  magnitude `H + 5*log10(r*delta)` with no phase function,
  approximations stated in every payload. Ephemerides judge
  site observability by the shared darkness/altitude
  geometry and search for opposition/conjunction; lost
  objects and unobservable ranges exit 1.
- Stellar occultations: externally predicted events (minor
  planet, star target, exact-second predicted instant,
  shadow width/velocity, probability basis points) corrected
  only while predicted; station reports with exact-second
  disappearance/reappearance, duration and chord derived in
  exact integer arithmetic, chords exceeding the shadow by
  more than a tenth refused, negatives carrying no times,
  a positive report observing the event in the same
  transaction, and missed never inferred from negatives.
  Chord fit is an algebraic (Kasa) circle through positive
  chord endpoints in the shadow plane with residual RMS and
  inconsistent-negative flagging, exiting 1 while no circle
  can be stated.
- CLI groups `minor-planet` and `occultation`; minor-planet
  counts in metrics, health, and Prometheus.

### Changed

- Health and metrics entity counts now read one declared
  registry (`entity_registry.py`): literal count SQL per
  entity, every schema table counted or excluded with a
  stated reason, guarded by test; the duplicated hand-written
  health subqueries and metrics entity list are deleted.
- Deleted the `registry_common` and `cli_common` re-export
  facades; callers import the seam modules that own each
  helper. Module docstrings trimmed to decision/invariant
  essentials where they restated the code, bringing every
  legacy module under the 400-line ceiling. Duplication
  filtered ceiling ratcheted to 20.08.

## [0.26.0] - 2026-05-01

### Added

- Astrometry (schema migration 25): `astrometric_solutions`
  state a WCS-like gnomonic transform in exact integers (centre
  micro-arcseconds, reference milli-pixels, plate scale
  milli-arcseconds per pixel, rotation milli-degrees, RMS,
  matched stars, image size) citing an exposure, a product,
  both (which must agree), or neither. Draft/active/superseded
  lifecycle with atomic activation per exposure/product
  (partial unique indexes), a three-matched-star activation
  gate, frozen evidence outside draft, and rollback by
  re-activation. Pixel-to-sky, sky-to-pixel (refused behind
  the tangent plane), and footprint with spherical beside
  planar area; no distortion terms, stated in payloads.
- Position measurements: absolute micro-arcsecond positions at
  exact decimal epochs (micro-years), arriving as absolute
  coordinates or east/north offsets from the target nominal
  (east is delta-alpha cos dec), method vocabulary, uncertainty,
  good/suspect/rejected quality, optional instrument (position-
  measuring kinds only) and solution provenance. Proper motion
  is an unweighted exact-rational line per coordinate with
  significance, outlier flags beyond 3x stated uncertainty
  (partial exit, nothing rejected), and epoch prediction with
  extrapolation flagging. Parallax fits intercept, proper
  motion, and parallax per coordinate exactly over quantised
  annual factors (circular-orbit Earth opposite the approximate
  Sun; no eccentricity, aberration, or light-time), reporting
  both coordinates, their mean and disagreement, exact-rational
  distance and distance modulus; non-positive parallax reports
  distance null with a partial exit.
- Reference frames: equatorial/galactic (J2000 Hipparcos
  matrix)/mean-ecliptic conversion and IAU 1976 mean
  precession between epochs, constants cited, approximations
  stated in payloads. Positional cross-matching of target
  lists/catalogues by great-circle separation (RA-wrap and
  pole safe) with nearest marking, ambiguous multiple matches
  reported as a partial answer, and unmatched lists.
- CLI groups `astrometry`, `position`, and `crossmatch`;
  astrometry counts in metrics, health, and Prometheus.

### Changed

- Split `feature_analysis` at the identification seam into
  `feature_identify` (leaving the legacy module-size caps),
  shared the half-even rounding helper between `coordinates`
  and `validation_numbers`, and the Sun/Moon ecliptic rotation
  now shares `reference_frames` instead of restating the
  obliquity math. Coverage floor raised to 99.87.

## [0.25.0] - 2026-03-19

### Added

- Photometry and variable-star light curves (schema migration 24):
  `photometry_points` with exact integer milli-magnitudes and
  uncertainties, quality flags (good/suspect/rejected, rejection as
  a flag never a deletion), optional exposure provenance that must
  agree with the point, recorded airmass, and bulk ingest through
  the shared row-error contract; differential photometry against
  declared comparison stars per target/filter (`comp_stars`), with
  calibrated magnitude = raw minus the exact median comparison
  offset and a partial answer (exit 1) when no comparison was
  measured that night.
- Light-curve analysis: Lomb-Scargle period search on magnitudes
  reusing the shared periodogram core, exact phase folding with
  binned means, p95-p5 order-statistic amplitude, exact Fraction
  chi-square against a constant, a documented Stetson-like paired
  index, and deterministic classification suggestions
  (eclipsing/periodic/irregular/stable/insufficient-data) with
  reason codes and stated heuristics.
- Eclipsing binaries: timed primary/secondary minima
  (`eclipse_events`) with exact-second O-C residuals against a
  stated ephemeris and exact Fraction ephemeris refinement that
  suggests and never applies.
- Standard-star catalogue (`standard_stars` with candidate/active/
  retired trust lifecycle and per-filter catalogue magnitudes),
  median zero-point per night/instrument/filter, and exact
  Fraction extinction fits (offset vs airmass) with coefficient,
  intercept zero-point, and residual RMS; partial answers when a
  night cannot be calibrated.
- CLI groups `photometry`, `lightcurve`, and `standard-star`;
  photometry counts in metrics, health, and Prometheus exposition.

### Changed

- Split oversized modules at real seams with behaviour unchanged:
  `registry_common` into tables/columns/write/status/list,
  `cli_common` into args/command/groups, `metrics` section counts
  into ops/science/photometry, and `cli_spectroscopy` into
  lamp/wavesol/feature groups; the two former hubs remain as
  documented declared boundaries. A module-size guard test
  ratchets every source module to at most 400 lines (migration
  data modules exempted by name, pre-existing oversized modules
  capped shrink-only).
- Shared period-search/fold report shaping, shared id-row
  update/delete writes, shared instrument-kind and
  exposure-match gates replace duplicated logic across the RV,
  spectroscopy, and photometry surfaces.

## [0.24.0] - 2026-02-03

### Added

- Spectroscopy: wavelength calibration and spectral analysis
  (schema migration 23): `arc_lamps` registry (ThAr/Ne/Ar/Xe/HgCd/He
  vocabulary preserving chemical capitalisation, installed/spare/
  failed/retired lifecycle, lifetime hours with exact used-minutes
  accounting and a manual usage log optionally citing an exposure
  of the same instrument; near-lifetime flag at 90% of rated life,
  overruns reported rather than refused); `lamp_lines` catalogue
  with a declared reference module of standard air wavelengths and
  approximate, planning-grade relative intensities (thorium blue
  forest deliberately not catalogued), explicit idempotent audited
  seeding, immutable reference rows, and custom-line CRUD with
  deletion refused while a stored fit cites the line.
- Wavelength solutions: `wavelength_solutions` with degree 1-3
  polynomials stored as exact integer nano-unit coefficients,
  `wavesol fit` exact rational (Fraction) least-squares normal
  equations over pixel-to-wavelength matches (bare pairs or cited
  catalogue lines with species snapshots), residuals/RMS/maximum
  measured on the stored rounded coefficients, no outlier
  rejection, monotonicity checked on the derivative, apply with
  flagged-only extrapolation, inverse by exact bisection, and
  draft/active/superseded lifecycle with atomic activation per
  instrument+configuration enforced by a partial unique index.
  `wavesol drift` compares a candidate against the active (or an
  explicitly named) solution at reference pixels over the overlap,
  partial answer (exit 1) beyond tolerance.
- Spectral features: `spectral_features` with target/product
  provenance, emission/absorption kinds, signed equivalent width,
  FWHM and SNR in exact milli-units, and stored redshift (micro)
  and Doppler velocity (milli-m/s, exact SI c, non-relativistic
  formula stated in payloads) derived from observed/rest
  wavelengths; `feature identify` ranked catalogue candidates
  (lamp lines plus declared astrophysical rest lines) with exact
  tolerance and optional assumed redshift; `feature redshift`
  exact median-of-ratios group estimate with outlier flags and
  partial answers; `feature doppler` and `feature record-rv`
  bridging into the existing radial-velocity series under its own
  bounds. No cross-correlation: Astrovault stores line lists, not
  spectrum arrays, and says so.
- CLI groups `lamp`, `wavesol`, and `feature`; spectroscopy counts
  (lamps near/over lifetime, active/draft/superseded solutions,
  reference/custom lines, features with redshift) in metrics,
  health, and Prometheus exposition.

### Changed

- Shared exact Fraction half-even rounding helper, shared
  spectrograph/window/parent-filter/identity helpers, and shared
  CLI argument tuples replace duplicated spectroscopy logic.
- Coverage floor ratcheted 99.85 -> 99.86 (measured 99.87);
  duplication raw ceiling ratcheted 34.16 -> 33.98 (filtered
  20.11, repeated 6-line blocks 0).

## [0.23.0] - 2025-12-18

### Added

- Exoplanet transit and radial-velocity programs (schema
  migration 22): `planet_candidates` with exact integer micro-day
  period/epoch (BJD-like day count treated as UTC, no barycentric
  or TDB correction, stated in payloads), duration minutes, depth
  ppm, discovery-method vocabulary, and a
  candidate/confirmed/false-positive/retired lifecycle;
  `ephemeris_versions` append-only history written at creation and
  on each applied refinement.
- Transit ephemeris: `transit predict` exact integer windows
  (centre, ingress/egress, uncertainty padding growing with cycle)
  including negative cycles; `transit observable` intersects
  windows with astronomical darkness and a target-altitude limit,
  ranked by floored coverage basis points, scan-capped partial
  answers; `transit record|show|list` observed centres with
  stored record-time offsets; `transit oc` residuals with trend;
  `transit refine` exact-rational least-squares suggestion and
  audited `transit apply-refinement` appending a new ephemeris
  version (old versions preserved; period/epoch never change by
  generic update).
- Radial velocities: `rv record|show|list` exact milli-m/s from a
  validated spectrograph, optional candidate/exposure provenance
  checked for target/instrument agreement; `rv periodogram`
  generalised (floating-mean, inverse-variance weighted)
  Lomb-Scargle in pure Python over a declared, capped frequency
  grid with top peaks, semi-amplitude, phase of maximum, and an
  honestly approximate false-alarm figure; `rv phase` exact
  integer binning with exact unweighted and weighted means.
- Follow-up prioritisation: `candidate priority` ranks
  candidate/confirmed planets by next observable transit coverage,
  depth SNR from the throughput/exposure model (saturating at
  SNR 10), and status, with declared weights, reported
  components, reason codes, and partial-answer exit 1.
- Metrics/health/Prometheus `exoplanets` summary: candidates by
  status, transit/RV totals, detected centres, ephemeris
  versions, and transit centres in the next seven days observable
  from at least one non-decommissioned site.

### Changed

- Duplication raw ceiling ratcheted 34.27 -> 34.16 (filtered
  20.11, repeated blocks 0); coverage floor raised to 99.85 (measured 99.86).
- Test suite: shared `candidate_store` fixture and exoplanet seed
  helpers; redundant capsys drains removed.

## [0.22.0] - 2025-10-07

### Added

- Virtual Observatory style data access (schema migration 21): a
  declared catalogue of queryable tables (`targets`, `exposures`,
  `products`, `publications`, `subjects`, `telescopes`, `sites`)
  with column specs (datatype, unit, UCD-like tag, description),
  listed by `vo tables` (with visible row counts) and `vo columns`.
  Only public data is exposed, enforced in the query layer on every
  read: validated/archived products whose proprietary embargo has
  passed (judged `--as-of` a date, default today UTC, embargo
  inclusive of `proprietary_until`), exposures and classification
  subjects only through a public product, publications only once
  published, targets only while active, facilities only while not
  decommissioned. Internal columns (product file paths/checksums,
  subject gold answers, hourly rates) are absent from the
  catalogue by construction.
- Cone search: `vo cone --ra --dec --radius-deg` over active
  targets (subjects carry no position), SQL bounding box with RA
  wrap and polar-cap handling plus exact great-circle post-filter,
  sorted by separation, paged against a total.
- ADQL subset: `vo query` parses
  `SELECT [TOP n] columns|* FROM table [WHERE ...] [ORDER BY ...]
  [LIMIT n]` with comparisons, `IN`, `LIKE`, `BETWEEN`, `IS NULL`,
  `AND`/`OR`/`NOT`, parentheses, and the
  `CONTAINS(POINT('ICRS', ra_deg, dec_deg), CIRCLE('ICRS', ...))`
  cone predicate, via a pure tokenizer/recursive-descent parser
  compiling to parameterised SQL over allowlisted identifiers with
  every value bound. Joins, subqueries, grouping, functions, and
  arithmetic are refused as `adql_unsupported` naming the
  construct; malformed syntax is `adql_parse_error` with the
  character position. Execution is read-only (`PRAGMA query_only`)
  under a row cap (`--max-rows`, default 1000, maximum 10000);
  truncation is reported and exits 1.
- Export: cone/query/saved results as VOTable XML (documented
  subset: `TABLE`, `FIELD` with datatype/unit/UCD, `TR`/`TD`,
  escaped, nulls empty, truncation/total `INFO`), CSV, or JSON via
  `--format`, or atomically to `--output` at `0600`.
- Saved queries (`saved_queries`): validated at save time, owner
  actor recorded, `public`/`private` sharing enforced in the
  domain (private visible only to the owner; anonymous readers see
  public ones), owner-only update/delete, run count and last-run
  recorded by the audited `vo run-saved`. CLI group `vo`;
  health/metrics gain a `vo` summary and Prometheus gauges.
  Duplication ceilings ratcheted down (34.27/20.11/0).

## [0.21.0] - 2025-08-30

### Added

- Structured logging on the standard library `logging` module,
  opt-in and silent by default: `--log-level debug|info|warning|error`
  (or `ASTROVAULT_LOG_LEVEL`), the existing `--log-json` /
  `ASTROVAULT_LOG_JSON=1` for JSON lines, text lines otherwise, stderr
  handler plus optional `--log-file PATH` append (created/tightened
  to `0600`). Every invocation carries a correlation id (uuid4 hex,
  or a validated `--correlation-id` override); records carry only
  timestamp, level, event, correlation id, command, actor when
  known, and the database basename. Mutation events (entity/action/
  id, no payloads) flush only on transaction commit; error events
  carry the error code and exit code. Invalid level/correlation id
  and unusable log files are typed refusals.
- Prometheus exposition: `metrics --format prometheus` renders
  deterministic text exposition with HELP/TYPE, entity and summary
  gauges, and audit-action/error-code counters (no histograms);
  `--format json` preserves the JSON metrics payload, and
  `--output PATH` writes any format atomically at `0600`. No HTTP
  server or exporter — scrape by cron into a textfile directory.
- Local error tracking (schema migration 20): an `error_events`
  ledger records typed errors and unexpected exceptions with time,
  correlation id, command, error code, exit code, message truncated
  to 500 characters, and actor when known. CLI: `errors
  list|show|summary|prune` (prune is an audited retention delete
  reporting its count). Unexpected exceptions print
  `internal_error` and exit 2, traceback only with `--debug`;
  recording is best-effort and never masks the original error.
  Health gains an `observability` block (error events last 24h and
  total, pending notifications, queued jobs, open alerts, resolved
  log configuration); recorded errors do not degrade health.

### Changed

- SQL literalisation: fragment-built queries were converted to
  literal named-CTE statements, closed mappings of literal SQL per
  table (`sql_literals.py`), and dimension-union report queries.
  S608 suppressions fell from 103 to 7, each remaining site naming
  its allowlist and ratcheted by a hygiene guard test; duplication
  ceilings ratcheted down and the coverage floor raised to 99.84.

## [0.20.0] - 2025-07-27

### Added

- Publications (schema migration 19): a code-keyed registry with a
  kind vocabulary (`journal-article`/`conference-proceeding`/
  `preprint`/`thesis`/`book-chapter`/`report`) and an editorial
  lifecycle (`draft`/`submitted`/`in-review`/`accepted`/`published`/
  `rejected`/`withdrawn`) recording a date per stage, stage dates
  ordered against the previous stage, resubmission and return-to-
  draft clearing later stages, and publication filling a missing
  year. Journal/venue text, year, a shape-validated unique nullable
  DOI, and a nullable arXiv identifier (modern `YYMM.NNNNN` and
  legacy archive forms) are recorded; identifier conflicts name the
  holder. Citation counts move only through time-ordered
  `citation_snapshots` (source vocabulary, previous count and delta
  reported); a decrease requires a correction reason. CLI:
  `publication create|show|list|update|status|record-citations|
  citations`.
- Authorship: `publication_authors` rows carry an investigator or an
  external name (exactly one), a per-publication unique author
  order, a corresponding flag (multiple corresponding authors are
  recorded, not refused), and an optional affiliation institution
  defaulting to the investigator's. Duplicate investigators or
  external names and occupied orders are refused naming the holder;
  `publication reorder-authors` rewrites the byline to 1..n
  atomically from an exact permutation of author ids. CLI:
  `publication add-author|authors|update-author|remove-author|
  reorder-authors`.
- Links and acknowledgements: many-to-many links to proposals,
  data products, releases, and grants, duplicates refused and
  referenced codes validated (`publication link-*|unlink-*|links`).
  `publication acknowledgement` renders deterministic text from a
  template over the linked proposals (with cycle), grants (with
  source), and the facilities/telescopes reached through proposal
  allocations; missing links render as `none recorded`, warn, and
  exit 1 with the full payload.
- Impact tracking: `publication impact` reports impact-bearing
  (accepted/published) publications per cycle, PI institution, and
  telescope (through awarded allocations, each paper counted once
  per group), citation totals and exact doubled medians, and the
  fraction of accepted proposals with a linked publication in basis
  points (any status and impact-bearing). `publication
  time-to-publication` measures exact whole calendar months (plus
  remainder days) from the earliest awarded allocation to the
  published date. `publication unpublished` lists awarded
  allocations older than a horizon (default 36 months) with no
  accepted/published linked paper, exiting 1 while any stand.
- Bibliography: `bibliography export` renders deterministic BibTeX
  for accepted/published publications sorted by first author, year,
  and title, escaping braces, `& % $ # _`, backslash, tilde, and
  caret and writing other Unicode as UTF-8; arXiv identifiers export
  as `eprint` with `archivePrefix`. `bibliography import` parses a
  BibTeX subset (nested braces, quoted values, `@string` macros,
  `#` concatenation, comments) with a pure parser that never raises:
  malformed entries, duplicate keys, and duplicate DOIs are entry
  errors, and the bulk contract rolls back by default with
  `--skip-invalid` partial commit and `--dry-run` validation,
  exiting 1 when any entry fails.
- Metrics and health gain a `publications` summary: totals by
  status, citation totals (all and impact-bearing), authors,
  citation snapshots, and proposal/grant link counts. Publication
  mutations declare `registry-write` in strict mode and bibliography
  import declares `import`; publication records do not travel in
  import/export bundles.

### Changed

- Shared shapes: calendar-month arithmetic
  (`validation_dates.add_calendar_months`/`whole_calendar_months`)
  behind mirror prediction and time-to-publication; link-row insert,
  notes/no-changes update handling, and the ingest
  commit-or-rollback/audit tail (`ingest_common.finish_ingest`)
  shared with releases and the existing ingesters; BibTeX scanner
  cursor helpers (`peek`/`expect`/`take_while`).

## [0.19.0] - 2025-06-23

### Added

- Optics lifecycle (schema migration 18): mirrors belong to a
  telescope with a role (`primary`/`secondary`/`tertiary`/`fold`),
  exact milli-metre diameter, substrate, and coating
  (`aluminium`/`silver`/`gold`/`protected-silver`/`dielectric`) with
  coated-on date and measured fresh reflectivity in basis points,
  capped per coating type. Status (`installed`/`stored`/`in-coating`/
  `retired`) moves only through the append-only, time-ordered event
  log (`install`/`remove`/`coat`/`clean`/`inspect`): one installed
  mirror per telescope and role (conflict naming the holder, backed
  by a partial unique index), coating requires a removed mirror and
  completes with the new coating and measured reflectivity, and
  retirement refuses an installed mirror. Predicted reflectivity
  subtracts the coating type's declared linear degradation (basis
  points per calendar month, pro-rated by the exact fraction of the
  month elapsed, loss floored); `mirror predict` gives the
  prediction and exact recoat due date, `mirror recoat-due` exits 1
  while any installed/stored mirror is below threshold (default
  8500 bps, optional horizon), and `mirror train` reports the
  installed train's combined reflectivity (exact floored product,
  weakest mirror named), exiting 1 with no installed primary or any
  installed mirror below threshold. CLI: `mirror create|show|list|
  install|remove|coat|inspect|retire|events|clean|cleanings|predict|
  train|recoat-due`.
- Mirror cleanings (`co2-snow`/`wet-wash`/`contact`) record measured
  before/after reflectivity with computed gain (negative gains
  recorded honestly), an optional staff operator, and the model
  prediction the before-measurement faced; a result above the
  coating's fresh cap is refused, and the cleaning row and its
  `clean` event write in one transaction. `cleaning effectiveness`
  ranks mirrors by mean measured gain, worst first, with method mix
  and last cleaning. CLI: `cleaning record|show|list|effectiveness`.
- Image quality: readings scope to a site and optional telescope
  there, with seeing, ellipticity, sky brightness, and extinction in
  exact milli-units from a declared source
  (`dimm`/`monitor`/`science-frame`/`manual`), optionally linked to
  the environmental reading at the same site and instant. `iq
  summary` reports a noon-to-noon night's median/p10/p90 seeing as
  exact nearest-rank order statistics, floored fractions below
  seeing thresholds, by-source counts, and the seeing/wind Pearson
  correlation from exact integer sums, exiting 1 while the night is
  empty or over a declared median ceiling; `iq nights` trends
  per-night medians over a range with a median of nightly medians,
  exiting 1 while the range holds no readings. CLI: `iq
  record|show|list|summary|nights`.
- Throughput measurements (one per instrument, filter, and date)
  carry throughput bps, zeropoint, and extinction; recording and
  `throughput trend` report latest-vs-previous drift (relative bps,
  round-half-even), exiting 1 while any decline exceeds tolerance.
  `throughput exposure` solves the documented SNR model (signal from
  magnitude, extinction, and measured throughput; sky rate from sky
  brightness and pixel scale; detector read/dark noise and full well
  from a characterisation) for the ceiling whole seconds a target
  SNR needs, refusing unreachable or saturating targets. CLI:
  `throughput record|show|list|trend|exposure`.
- Metrics and health gain an `optics` summary: mirrors by status,
  recoat-due mirrors, cleaning/image-quality/throughput counts, and
  median seeing of the most recent night with readings. Optics
  mutations declare `registry-write` in strict mode; optics records
  do not travel in import/export bundles.

### Changed

- Shared shapes: audited id-keyed child-row insert
  (`registry_common.insert_audited_row`) behind facility readings,
  cleanings, image-quality readings, and throughput measurements;
  one telescope-at-site check for enclosures and image quality; a
  shared test `factory` helper for `make_*` fixtures.

## [0.18.0] - 2025-05-14

### Added

- Facilities (schema migration 17): enclosures (`dome`/`roll-off`/
  `clamshell`/`open-air`) at a site, optionally bound to one telescope
  there, with exact milli-degree-per-second slew rates and an
  append-only event log (`open`/`close`/`rotate`/`fault`/`cleared`)
  from which shutter state and active fault derive. Opening is refused
  while the enclosure is not operational, a fault is active, a safety
  interlock covering its site or telescope is engaged, or conditions
  at the event instant are unsafe (unknown conditions are reported,
  not blocking); closing is never gated, rotating requires an open
  shutter, and rotate reports shortest-arc slew distance with ceiling
  seconds. CLI: `enclosure create|show|list|status|open|close|rotate|
  fault|cleared|events`, with enclosure mutations under the `safety`
  permission group in strict mode.
- Power systems (`grid`/`generator`/`ups`/`solar`/`battery`) with exact
  watt capacity and readings in load watts, voltage tenths, and
  frequency milli-hertz. Overload readings are recorded; `power load`
  reports floored load basis points, headroom, and systems without
  readings from each system's latest reading, exiting 1 while any
  system is overloaded. Outages record site, cause, affected systems,
  and duration, with interrupted runs derived by overlap (adjacency
  does not interrupt). CLI: `power create|show|list|status|reading|
  readings|load|outage-create|outage-show|outage-list|outage-end`.
- Cooling systems scoped to exactly one site or instrument, with
  setpoint and tolerance in exact tenths of a degree Celsius (decimal
  text in, fractions of a tenth refused). `cooling deviation` reports
  latest and mean deviation, maximum absolute deviation, out-of-band
  readings, and a documented sampling-interval estimate of
  out-of-band minutes, exiting 1 while any reading in range is out of
  band. CLI: `cooling create|show|list|status|reading|readings|
  deviation`.
- Network links with provider and exact megabit bandwidth; checks
  record an explicit ok/failed verdict with latency
  milli-milliseconds, packet-loss basis points, and throughput.
  `network sla` reports floored availability basis points over a range
  and exits 1 below target or with no checks; `network transfer` and
  `transfer-queue` estimate exact ceiling seconds for a byte count, a
  product, or a sequential archive-replication queue using stated,
  latest-ok-check, or nominal throughput scaled by efficiency. CLI:
  `network create|show|list|status|check|checks|sla|transfer|
  transfer-queue`.
- Facility readiness composes enclosure state, engaged interlocks,
  conditions, power headroom, cooling deviation, trailing-30-day
  network SLA, and ongoing outages into a ready/not-ready answer with
  stable named reasons and non-blocking warnings; unknown conditions
  block readiness. `facility readiness --site` and `facility report`
  exit 1 while any judged site is not ready. Metrics and health gain
  a `facilities` summary (operational/fault/open enclosures,
  overloaded power systems, ongoing outages, out-of-band cooling,
  fault links).

### Changed

- Test-suite performance: profiling showed fresh-database migrations,
  repeated argument-parser construction, and per-test seeding
  dominated wall time. Pending migrations now apply in one
  transaction, `main()` reuses a cached parser (append-action defaults
  do not leak between calls), and seeded test fixtures copy
  session-built database templates instead of reseeding. No tests were
  skipped or assertions weakened, and production durability settings
  were not relaxed.
- Facility systems share one lifecycle/reading/report shape
  (`facility_common`), enclosure opening and run starts share the
  interlock refusal, and CLI declarations gain partial-report,
  reading-pair, entity-spec, and system-group shapes used across the
  facility groups and existing partial reports.

### Fixed

- Cooling out-of-band minutes use exact epoch-second interval
  arithmetic instead of floating-point day fractions, so a 30-minute
  sampled interval reports 30 minutes rather than 29.
- A future-dated ongoing outage reports zero elapsed minutes instead
  of a negative duration.

## [0.17.0] - 2025-03-30

### Added

- Preservation (schema migration 16): preservation policies state a
  fixity interval, a media refresh age in calendar years, and a
  required copy count; products are assigned to a policy explicitly
  and unassigned archived products are reported separately. The copy
  ledger (`product_copies`) holds one primary copy per archived
  product at its archive location (backfilled for products archived
  before migration 16, with no capacity change) plus replica/offsite
  copies that each charge their location the product size again,
  transactionally, so location `used_bytes` always equals archived
  primary bytes plus non-primary copy bytes; `archive verify`
  reconciles the ledger. CLI: `preservation create|show|list|status|
  assign|unassign|compliance|refresh-due`, `copy register|show|list|
  remove`.
- Fixity audits check copies due under a policy (never checked, or
  last checked longer ago than the interval), metadata-only by
  default (snapshot size/checksum against the product row) or
  against real files under `--root` (SHA-256 computed, missing files
  reported missing, paths escaping the root never followed),
  stamping each copy's verdict and exiting 1 on any mismatch or
  missing file. CLI: `fixity audit|show|list`.
- Media migration moves every copy record off an aging location in
  resumable transactional batches with destination capacity checks;
  progress and failure reasons persist, re-executing resumes without
  double-moving, and the executor must differ from the planner.
  Replication compliance (under-replicated or, for policies
  requiring at least two copies, offsite-less products) and
  refresh-due reports exit 1 while anything is non-compliant or due.
  CLI: `media-migration plan|execute|cancel|show|list`. Metrics and
  health gain a `preservation` summary (active policies, copies by
  fixity status, unassigned archived products, under-replicated and
  offsite-less counts, open/failed migrations, running audits).

### Changed

- The declaration and validation god modules are split at subsystem
  seams (`vocab_registry`/`vocab_operations`/`vocab_coordination`/
  `vocab_engineering`/`vocab_funding_releases` and
  `validation_text`/`validation_numbers`/`validation_dates`), with
  all imports updated and no re-export facades. Shared helpers and
  vocabularies import by name when the import fits one line and
  through a short module alias otherwise.

### Fixed

- Coordinate parsing no longer swallows programming errors behind a
  bare `except Exception`; only decimal parse failures become
  validation refusals.

## [0.16.0] - 2025-03-06

### Added

- Data releases (schema migration 15): draft/frozen/published/
  withdrawn lifecycle over validated or archived products, items
  editable only in draft, freezing locks the item set and requires
  at least one item, and publishing refuses as a partial answer
  (exit 1, embargoed items listed, nothing written) while any
  item's proprietary embargo has not passed by the publish date.
  The checksum manifest is canonical JSON (items sorted by product
  code with checksums and byte sizes); its SHA-256 is stored at
  publication and `release verify` recomputes it, exiting 1 on
  tampering or before publication. The DOI-like identifier is
  shape-validated and recorded for citation only, never registered.
  CLI: `release create|show|list|add-item|remove-item|items|freeze|
  publish|withdraw|manifest|verify|summary`.
- Citizen-science classification: projects declare their answer
  vocabulary as option rows (growable only in draft), a retirement
  count, and a consensus threshold in floored basis points; subjects
  may reference a product and may be gold-standard with a known
  answer. One weighted vote per public classifier identifier per
  subject (duplicates refused), consensus recomputed transactionally
  on every vote (unique top answer, floored share meeting the
  threshold at retirement, ties never consensus), retired subjects
  queued for a segregated expert verdict. Classifier stats and
  leaderboards report agreement with consensus and gold-standard
  accuracy with a documented weight suggestion that is never applied
  automatically; bulk votes import from CSV/JSON-lines with the
  shared ingest row-error semantics. CLI: `classify-project
  create|show|list|status|add-option|progress`, `subject create|
  show|list|consensus|expert-queue|expert-verdict`, `classification
  record|list|import|stats|leaderboard|weight-suggestions`.
- Metrics and health gain a `releases` summary (published/frozen
  releases, release items, active classification projects,
  consensus/retired/expert-resolved and gold subjects, total and
  pending classifications). Release/classification mutations declare
  the `registry-write` permission group in strict mode, bulk import
  the `import` group. Telemetry ingest and classification import
  now share one ingest implementation (`ingest_common`).

## [0.15.0] - 2025-02-24

### Added

- Grants, budgets, and partner agreements (schema migration 14):
  funding sources (`government`/`foundation`/`industry`/`internal`/
  `in-kind`, close refused over live grants); grants from a source to
  an active PI at their institution with exact integer-cent totals,
  overhead basis points, and reporting cadence; one budget line per
  category summing to at most the award (re-read in the write
  transaction, refusal names unallocated cents), the overhead line
  auto-checked against the rate on the total award. CLI: `funding
  create|show|list|status|summary`, `grant create|show|list|status|
  budget-add|budget-adjust|budget|burn-rate|forecast|summary`.
- Expenditures against a grant category inside the grant period
  (outside only with an audited override reason), segregated
  approval/rejection, and the category cap enforced at approval over
  approved+reimbursed spending (pending recorded spending reported
  separately; refusal names remaining cents). The burn-rate report
  gives allocated/spent/pending/remaining/basis points per category,
  whole calendar months elapsed/remaining, and a linear projected
  exhaustion date in exact integer arithmetic, exiting 1 at
  over-budget risk, plus the cadence reporting schedule; forecast
  extrapolates projected final spend per category (exit 1 on
  overrun), portfolio/funding/expenditure summaries total the book,
  and the pending queue ages undecided items (exit 1 while stale).
  CLI: `expenditure create|show|list|approve|reject|reimburse|
  summary|pending`.
- Partner agreements (`mou`/`data-sharing`/`facility-access`/
  `joint-program`) with guaranteed minutes per cycle, optional credit
  terms, date-derived expiry, and a compliance report joining awarded
  allocations through proposals to the PI institution (exit 1 on
  shortfall); in-kind contributions pledged/received/verified with
  segregated verification. CLI: `agreement create|show|list|status|
  compliance|summary|expiring|inkind-create|inkind-show|
  inkind-list|inkind-receive|inkind-verify`.
- Grant milestones with evidence-gated submission, acceptance, return
  to pending, and derived overdue reporting (exit 1 while any
  stand); completing a grant requires all milestones accepted or an
  audited override reason. CLI: `milestone create|show|list|submit|
  accept|return|overdue|summary`.
- Metrics and health gain a `funding` summary (active grants, budget
  remaining cents, overdue milestones, pending expenditures, active
  agreements, unverified in-kind cents). Grant/agreement mutations
  declare the `billing` permission group in strict mode.

## [0.14.0] - 2025-01-20

### Added

- Survey cadence programs and transient follow-up (schema migration
  13): survey fields with exact micro-arcsecond centres, radius in
  arcminute tenths, and priority; cadence programs on a
  telescope/instrument with optional exposure-config reference;
  deterministic, idempotent visit generation on an anchor grid with
  maintenance/window conflicts listed at exit 1; cadence compliance
  with expected/completed visits, completion basis points, and gaps
  over 1.5 cadences by exact integer comparison. CLI: `survey-field
  create|show|list|status`, `survey create|show|list|status|
  generate-visits|visits|visit-show|visit-status|compliance`.
- Transient events with declared source/classification vocabularies,
  exact positions, milli-magnitude, and a documented computed
  0-1000 priority score (magnitude/uncertainty/age). CLI: `transient
  create|show|list|status|classify|score`.
- Follow-up requests with ToO expiry (derived expired flag plus an
  explicit expire command), segregated approval/decline, atomic
  scheduling into an observing run through the ordinary run rules
  (an allocation is required; no uncharged ToO pool), and a
  response-time report. Target-of-opportunity interrupt moves a
  scheduled/in-progress run to the new `interrupted` status under the
  safety permission group, records actual minutes (the allocation
  accounting consumes only those and the window frees for overlap),
  and notifies the PI (`run-interrupted` notification kind). CLI:
  `followup create|show|list|approve|decline|expire|schedule|
  complete|interrupt|report`.
- Metrics and health gain a `surveys` summary (active fields/programs,
  scheduled visits, open transients, pending/approved/expired
  follow-ups); utilisation, night schedule, and observers reports
  count interrupted runs and their actual minutes.

## [0.13.0] - 2024-12-15

### Added

- Engineering telemetry and alerts (schema migration 12): channels
  scoped to a site/telescope/instrument with declared unit, valid
  range, warn/crit thresholds, and sampling period in exact
  milli-units. Out-of-range readings are refused; threshold breaches
  are stored suspect and dedupe onto one unresolved alert per channel
  and severity, with acknowledge/resolve lifecycle and explicit
  critical-alert interlock engagement. Bulk CSV/JSON-lines ingest
  mirrors import semantics (savepoint per row, skip-invalid, dry-run,
  partial exit 1). Latest/aggregate/stale reports are set-based.
  CLI: `telemetry create|show|list|status|record|ingest|readings|
  latest|aggregate|stale`, `alert show|list|acknowledge|resolve|
  engage-interlock`.
- Pointing models: versioned per telescope with exact micro-degree
  terms, atomic activation superseding the incumbent, test
  observations with great-circle residuals, and a deterministic RMS
  acceptance report. CLI: `pointing create|show|list|activate|
  supersede|active|observe|observations|report`.
- Focus records with exact-rational focus-temperature regression,
  k-sigma outliers, and prediction. CLI: `focus record|list|
  regression`.
- Detector characterisation with acceptance criteria, drift in basis
  points against the previous accepted record, and a documented
  exposure SNR calculator using measured noise figures.
  CLI: `detector create|show|list|evaluate|accept|drift|snr`.
- Metrics and health gain an `engineering` summary (open/acknowledged/
  critical alerts, stale telemetry channels, active pointing models,
  accepted detector characterisations).

## [0.12.0] - 2024-11-16

### Added

- Time Allocation Committee panels (schema migration 11): panels scoped
  to a cycle and optionally one science category, chaired by an active
  investigator who is seated as chair member at creation; membership
  with activation requiring at least two members, and declared member
  conflicts against an institution or a proposal. Reviewer eligibility
  combines PI/co-investigator segregation with declared conflicts
  (institution conflicts match the PI's or any co-investigator's
  institution). CLI: `panel create|show|list|status|add-member|
  remove-member|members|declare-conflict|conflicts|remove-conflict`.
- Review assignment: manual assignment to eligible panel members and a
  deterministic balanced auto-assign (least-loaded eligible member,
  tie-break by investigator code, target = cycle `min_reviews` + buffer,
  existing reviews/assignments respected, unassignable proposals
  reported with reasons and exit 1). Assignments carry a due date;
  `overdue` is derived, completing requires and links the reviewer's
  actual review, and declining requires a reason and frees the pair for
  reassignment. CLI: `assignment assign|auto-assign|show|list|complete|
  decline`.
- Panel recommendations: ranked draft/final recommendations with
  recommended minutes capped at the request, ranks unique per panel,
  and finalisation requiring a quorum (at least half the panel, rounded
  up) of members with completed reviews. `proposal decide --panel`
  consumes a final recommendation and surfaces its minutes as the
  allocation suggestion on acceptance. CLI: `panel recommend|
  update-recommendation|finalise-recommendation|recommendation|
  recommendations`.
- Long-term research programs: PI-owned programs spanning cycles with
  exact total requested minutes; proposals optionally link at creation
  (`--program`) or later (`proposal link-program`), only while the
  program is active and the PI matches. Progress reports allocated and
  used minutes across cycles with completion basis points. CLI:
  `ltp create|show|list|status|progress`.
- Data rights: per-cycle proprietary-period policy (default 12 months,
  `cycle create --proprietary-months`, `rights set-policy`); a product
  created without an explicit `proprietary_until` is embargoed from its
  observation date plus the cycle policy (explicit dates win; month
  arithmetic clamps to the target month's last day, so Jan 31 + 1 month
  is Feb 28/29). Extension requests are approved or rejected by a
  different actor than the requester, stale requests are refused, and
  approval atomically extends the product embargo by the exact months.
  `rights releases` reports upcoming public releases. CLI:
  `rights set-policy|request-extension|approve-extension|
  reject-extension|extension|extensions|releases`.
- Metrics and health gain a `tac` summary (active panels, assigned and
  overdue reviews, draft recommendations, active long-term programs,
  pending extensions, embargoed products).

### Changed

- Shared list/CLI/audit shapes (`child_lister`, `query_lister`,
  rename-only CLI field mapping, keyword audit detail, error helpers)
  replace repeated per-domain implementations; behaviour is unchanged
  except that listing children of a ghost parent and unknown list
  filters are now uniformly refused.

## [0.11.0] - 2024-10-25

### Added

- Instrument configurations (schema migration 10): versioned per
  instrument and name, with kind vocabulary
  (imaging/spectroscopy/photometry/polarimetry), filter, grating,
  readout mode, binning 1-8 per axis, exact milli-gain, and exposure
  defaults. Activating a configuration atomically retires the previous
  active configuration for the same instrument and kind; reactivating a
  retired configuration rolls back. Exposures may reference an active
  configuration of their instrument and inherit its defaults, and
  `config check` reports compatibility with a run's instrument.
  CLI: `config create|show|list|update|new-version|activate|retire|check`.
- Data pipeline jobs: validated product/exposure/run inputs with
  provenance-derived links, priority vocabulary, atomic worker claim
  (exactly one of two racing workers wins), heartbeat, failure reason,
  bounded retry as a new attempt on the same job, validated output
  product on success, and derived queue-wait/duration. Dependencies
  refuse cycles, block claiming with typed blockers until every
  prerequisite has succeeded, and render a dependency graph report;
  stale-heartbeat report included. CLI: `job create|show|list|claim|
  claim-next|heartbeat|succeed|fail|retry|cancel|depend|undepend|
  dependencies|graph|stale`.
- Notification outbox: declared templates per kind with strict
  placeholder rendering, unique dedupe keys (re-enqueue is an
  idempotent duplicate), suppression list, and transactional enqueue
  from proposal decisions, allocation awards, critical incidents,
  booking confirmations, invoice issue, and maintenance scheduling,
  plus overdue-invoice and run-reminder scans. No real sending:
  `notify dispatch` renders pending messages as an external-mailer
  handoff (stdout or an exclusive 0600 file) and marks them sent only
  with `--mark-sent`. CLI: `notify enqueue|show|list|templates|
  dispatch|fail|requeue|suppress|unsuppress|suppressions|
  scan-overdue|scan-run-reminders`.
- Metrics/health counts for queued/running/failed/blocked jobs,
  pending/failed/suppressed notifications, and active configurations.

### Changed

- Equality-filter list queries, test factories, and CLI test drain
  helpers are shared instead of restated per module; configuration
  changes travel as one typed `ConfigChanges` value.

## [0.10.0] - 2024-09-14

### Added

- Staff operations (schema migration 9): staff members with roles,
  optional home site, exact maximum-shift/minimum-rest minutes, and
  dated certifications whose status is derived by date (valid through
  the expiry date; renewals supersede in expiry reports and the
  certification matrix). CLI: `staff create|show|list|status|certify|
  certifications|expiring|matrix`.
- Rostered shifts checked for overlap, minimum rest against both
  neighbours, maximum length, and required certification covering both
  shift dates; cancelled/no-show shifts occupy nobody. Per-site
  staffing requirements with coverage and coverage-range reports
  (distinct staff per kind per UTC date, exit 1 while understaffed),
  shift dry-run check, available-staff finder, workload report,
  iCalendar roster export, and a greedy least-loaded roster planner
  (`shift plan`/`apply-plan`, refusals reported on apply).
- Segregated shift swaps: approval/rejection actor must differ from
  the requesting staff code, with overlap/rest/certification/length
  rechecked for the replacement at approval and atomic reassignment.
- On-call rota derived from on-call shifts: `oncall at|next|gaps`,
  exit 1 while uncovered.
- Handovers with severity items and linked incidents; critical items
  must be acknowledged by the incoming member before resolution, and
  closing is refused over unacknowledged critical items. Append-only
  night log with correction entries referencing originals, enforced by
  database triggers refusing update/delete; search by date range,
  category, author, and escaped text substring.
- Run duty operator (`run create --duty-operator`): refused unless the
  member holds a night shift at the telescope site covering the run
  window; investigator observer semantics unchanged. Incident
  assignment to active staff (`incident assign`, `--assigned-staff`).
- Site brief assembling coverage, on-call, open handovers, night log,
  pending swaps, and expiring certifications; metrics/health staffing
  summary. Staff members travel in import/export bundles; operational
  staff history does not.

### Changed

- CLI declarations share `mutate`/`report_command` helpers and
  positional argument tuples; list filters are declared once in the
  shared lister; unique-email creation is an `insert_audited` option.
  Test seed scenarios are shared fixtures.

## [0.9.0] - 2024-07-15

### Added

- Astronomy engine: Julian date, GMST/LST, hour angle, altitude/azimuth,
  capped secant airmass (refused below the horizon), parallactic angle,
  and angular separation as pure functions; low-precision Sun (about
  0.01 degrees) and Moon (about 0.1-0.3 degrees) positions, Moon
  age/illumination/phase, and civil/nautical/astronomical twilight by
  root-finding over the night window centred on local apparent
  midnight, with polar day/night reported as always-light/always-dark.
  CLI: `astro lst|altaz|separation|twilight|moon`. Accuracy limits are
  documented; this is planning-grade, not ephemeris-grade.
- Target visibility: `visibility target` reports transit time/altitude,
  rise/set at an altitude limit (default 20 degrees), minutes above
  the limit during astronomical darkness, airmass at transit, Moon
  illumination/separation, classification
  (circumpolar/never-above-limit/rises-and-sets), and an observable
  flag with reasons.
- Observing constraint profiles on proposals (schema migration 8):
  minimum altitude and Moon separation in exact tenths of a degree,
  maximum airmass in exact tenths, maximum Moon illumination percent,
  required twilight level; set at proposal creation or revised with
  `proposal set-constraints` while live, shown by
  `proposal constraints`, and carried in import/export bundles (older
  bundles take network defaults). `run check-visibility` evaluates
  planned targets at run start/midpoint/end and exits 1 while
  violations stand; `run create --enforce-visibility` and
  `run add-target --enforce-visibility` refuse violating windows and
  targets at booking time.
- Queue scheduling assistant: `schedule suggest --telescope CODE
  --date DATE [--allocation ID] [--candidate
  CODE:MINUTES[:PRIORITY]]...` proposes a deterministic greedy block
  plan with per-block score breakdown (priority/altitude/Moon) and
  unscheduled candidates with reasons, exiting 1 while any candidate
  is unscheduled; candidates derive from planned-but-unobserved run
  targets when none are given. `schedule apply` books the plan as one
  run plus target plan in a single transaction through the usual
  conflict and allocation rules.

### Changed

- Registry entities declare getter/status-setter/lister shapes and the
  insert-audited creator tail once (`registry_shapes.py`); CLI read
  commands declare through `cli_common.read_command` with a shared
  `CODE` positional. Behaviour is unchanged.

## [0.8.0] - 2024-05-01

### Added

- Reporting and analytics: `report utilisation` (allocated vs scheduled,
  in-progress, completed, weather-lost, and cancelled minutes per
  telescope/site/cycle, with completion, weather-loss, and
  actual-vs-allocated rates), `report proposals` (decision counts,
  acceptance and oversubscription by cycle, science category, and PI
  institution, plus review score count/min/max/mean), `report archive`
  (holdings by type/status/location, embargoed vs public as of a date,
  growth by month with cumulative totals), `report billing` (invoiced,
  paid, outstanding, and overdue cents by institution and month, credit
  minutes by kind, visitor revenue/refunds by site and kind),
  `report safety` (incidents by severity/status/scope, interlock
  engagements and engaged minutes, maintenance by kind/status,
  conditions threshold breaches by site and threshold), and
  `report observers` (runs, minutes, distinct targets, proposals as
  PI/co-I, and reviews per investigator). `report catalogue` lists the
  reports and their filters. All reports are read-only, set-based, and
  share one envelope (`report`, `filters`, `totals`, paged sections with
  full totals), inclusive `--from`/`--to` UTC dates, `--json`, exact
  integer minutes/cents/bytes, and basis-point rates in round-half-even
  integer arithmetic (zero denominator reads 0 bps). Empty databases
  report zeros; unknown filter codes are typed not-found errors.
- `docs/command-reference.md`, generated from the CLI parser by
  `tools/command_reference.py` and guarded by tests (every leaf command
  documented, every documented flag real, report catalogue filters
  matching the parser). The README quick start is marked for execution
  and runs against a fresh database in the test suite.

### Changed

- Text output for lists and structured reports now uses one shared
  aligned table renderer (`render.py`); report-like commands declare
  kind `report` so their sections lay out as tables while `--json`
  emits the payload unchanged.
- Date-range parsing is shared (`validation.DateRange` /
  `reports_common.ReportWindow`) across archive search, calibration
  coverage, and the new reports; the archive embargo aggregate is
  shared between `archive embargo` and `report archive`.
- README, architecture, and operations documentation cover reporting;
  the roadmap section is replaced with future ideas not claimed as
  present, and duplicated runbook tutorials were deduplicated.

## [0.7.0] - 2024-03-10

### Added

- Import/export: versioned JSON bundles (envelope with format,
  format_version, exported_at, schema_version, counts, dependency-ordered
  entity sections) and per-entity CSV with a spreadsheet formula-injection
  guard, for actors, sites, institutions, telescopes, instruments,
  investigators, cycles, targets, archive locations, calibration plans,
  proposals, and visitor programs, driven by one declared entity registry.
  Import is one transaction with a savepoint per row: all-or-nothing by
  default, `--skip-invalid` for partial application, `--dry-run` to
  validate without writing, `--update-existing` for validated audited
  updates; new rows go through the domain creators, references resolve in
  dependency order, statuses replay through declared transitions, and
  decided proposals / full programs downgrade with a warning.
- Backup/restore: online-backup-API copies at `0600` with a
  `.meta.json` sidecar (created_at, schema_version, size, SHA-256),
  `backup list`/`info` verification, and checksum-verified restore via a
  temporary file, integrity check, and atomic rename; overwriting needs
  `--force --yes`.
- Actors and permissions (schema migration 7): registered actors with
  roles (admin/operator/observer/billing/safety-officer), a declared
  role-to-permission matrix, a permission group on every CLI command
  spec, and opt-in strict-actor enforcement (`--strict-actors` /
  `ASTROVAULT_STRICT_ACTORS=1`) with first-actor bootstrap. Default
  attribution-only behaviour is unchanged. Audit list gains
  `--since`/`--until` bounds.

### Changed

- Creators accept exact integer-unit spellings beside decimal text
  (`requested_minutes`, `exposure_ms`, `hourly_rate_cents`,
  `ticket_price_cents`, `max_requested_minutes`) so import never
  round-trips through decimal text; instruments gain a `status` command.
  Coverage floor raised to the measured 99.53 percent; duplication
  ceilings ratcheted down.

## [0.6.0] - 2024-01-12

### Added

- Visitor and public programs with capacity-checked bookings, waitlist
  promotion in creation order (oversized parties skipped, keeping their
  place), check-in/no-show windows, program cancellation refunds, and a
  set-based program report (schema migration 6), with `program` and
  `booking` CLI groups. Program `full` is stored but maintained by the
  booking rules, never set by hand.
- Allocation credits: per-institution accounts with an append-only ledger
  and a never-negative balance, allocation charging
  (`--charge-credits` / `--allow-unfunded`) with refunds on
  decline/expire, and ledger reconciliation (`credits verify`, exit 1 on
  mismatch), with a `credits` CLI group.
- Invoicing in fixed USD integer cents: quantity and minutes lines with
  validated sources, basis-point tax with round-half-even arithmetic,
  partial payments that cannot overpay, derived overdue reporting
  (exit 1 while anything is overdue), and invoice verification, with an
  `invoice` CLI group. Metrics and health include a billing summary.

### Changed

- Single-row writes share `registry_common.update_row` and single-table
  lists share `paged_table`/`list_child_rows`, replacing hand-written
  UPDATE and paging boilerplate across the domain modules; hourly-cost
  and tax rounding share one `round_half_even_div`. Tests assert typed
  error codes through one `raises_code` helper. Coverage floor raised
  to the measured 99.36 percent; duplication ceilings ratcheted down.

## [0.5.0] - 2023-10-22

### Added

- Maintenance windows scoped to site/telescope/instrument with overlap
  conflicts, scheduling blocks (site scope covers its telescopes),
  affected-run partial answers (exit 1, runs never silently cancelled),
  per-asset preventive intervals, and an overdue report (schema
  migration 5), with a `maintenance` CLI group.
- Safety interlocks with required engage reasons, in-progress run
  flagging, run-start refusal, and segregated release for every type;
  incidents with severity, scope-checked links, resolution-required
  lifecycle, and atomic escalation (manual-hold interlock plus emergency
  maintenance window in one transaction). `interlock` and `incident`
  CLI groups.
- Environmental readings in exact integer tenths/thousandths, per-site
  safety thresholds with defaults, safe/unsafe/unknown evaluation
  (exit 1 unless safe), and run-start condition gating with an audited
  `--override-conditions` reason; unknown conditions warn, never block.
  `conditions` CLI group. Metrics and health include a safety summary.

### Changed

- Schema migration data split into per-era modules
  (`schema_migrations_data`, `schema_migrations_operations`,
  `schema_migrations_safety`); asset scope is one shared `AssetScope`
  value object with one validation/run-matching implementation;
  allocation/run/review/audit lists share `paged_rows`; CLI list commands
  pass filter dests through without restated identity mappings; metrics
  and health share one entity registry. Coverage floor raised to the
  measured 98.98 percent; duplication ceilings ratcheted down.

## [0.4.0] - 2023-09-12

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

## [0.3.0] - 2023-08-21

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

## [0.2.0] - 2023-06-21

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

## [0.1.0] - 2023-04-08

### Added

- Core registry for observatory sites, telescopes, instruments, institutions,
  and investigators, with typed errors, an audit trail, and a thin CLI with
  text and JSON output.
