# Astrovault

Astrovault is a production-quality Python CLI for research observatory network
operations. What exists today: the registry of sites, telescopes, and
instruments a network runs; the institutions and investigators who propose
for time; observing cycles with proposals, co-investigators, peer review
under segregation of duties, and telescope time allocation capped at each
proposal's requested time; catalogue targets with sexagesimal coordinates;
observing runs booked against allocations with telescope, instrument, and
observer conflict detection; night schedule reports; calibration plans and
frames with coverage reporting; exposures taken inside run windows; data
products with lineage and proprietary embargoes; an archive with exact
byte-capacity accounting, search, and integrity verification; maintenance
windows that block scheduling, safety interlocks with segregated release,
incidents with atomic escalation, and environmental readings evaluated
against per-site safety thresholds; visitor and public programs with
capacity-checked bookings and waitlist promotion; allocation credits with
a reconciled ledger; invoicing with exact tax and payments; import/export of the registries as
versioned JSON bundles or per-entity CSV; checksum-verified backup and
atomic restore; registered actors with roles and opt-in strict-mode
permission enforcement; a full audit trail; verified health and metrics,
structured logging with correlation ids, Prometheus text exposition, and a
local error ledger;
reporting and analytics over utilisation, proposals, the archive, billing,
safety, and observers; a planning-grade astronomy engine (sidereal time,
alt-az, Sun/Moon approximations, twilight, target visibility) with
per-proposal observing constraints and a queue scheduling assistant; staff
members with dated certifications, rostered shifts checked for overlap,
rest, length, and certification, site staffing requirements with coverage
reports, segregated shift swaps, on-call rota queries, handovers with
tracked items, an append-only night log, a greedy roster planner,
versioned instrument configurations with atomic activation, data
pipeline jobs with dependencies and atomic worker claiming, a
notification outbox drained by an external mailer (Astrovault sends no
mail itself), Time Allocation Committee panels with conflict-aware
review assignment and ranked recommendations, long-term research
programs spanning cycles, data-rights proprietary periods with
segregated extensions, engineering telemetry channels with deduped
threshold alerts, versioned pointing models with RMS acceptance,
focus-temperature regression, detector characterisation with
exposure SNR estimates, survey cadence programs with deterministic
visit generation and compliance reporting, transient events with a
documented priority score, target-of-opportunity follow-up with
segregated approval and run interruption, grants with category
budgets, segregated expenditure approval, and burn-rate projection,
partner agreements with guaranteed-time compliance and in-kind
contributions, grant milestones with derived overdue reporting,
data releases with embargo-gated publication and checksum manifests,
citizen-science classification projects with weighted consensus,
gold-standard accuracy tracking, and expert review, preservation
policies with a product copy ledger, fixity audits (metadata and
real-file), resumable media migration, facilities operations
(enclosures with interlock- and conditions-gated opening, power load
and outages, cooling deviation, network SLA and transfer estimates,
and a composite per-site readiness report), optics lifecycle and
image quality (mirrors with coating degradation and recoat planning,
measured cleanings, nightly seeing statistics with seeing/wind
correlation, throughput trend, and an exposure-time calculator),
publications and impact tracking (editorial lifecycle with stage
dates, ordered authorship, citation snapshots, proposal/product/
release/grant links, generated acknowledgements, impact and
time-to-publication reports, and BibTeX export/import), Virtual Observatory style data access (a declared catalogue of
queryable tables with embargo-gated public views, cone search, an
ADQL subset parser compiling to parameterised read-only SQL,
VOTable/CSV/JSON export, and owner-scoped saved queries),
exoplanet transit and radial-velocity programs (planet candidates
with exact micro-day ephemerides and versioned refinements,
observable-transit ranking by darkness/altitude coverage, O-C
residuals, spectrograph velocities with a Lomb-Scargle
periodogram and exact phase folding, and follow-up prioritisation
by next observable transit and depth SNR), spectroscopy
calibration and spectral analysis (arc lamps with lifetime
accounting, a declared reference line catalogue beside custom
lines, exact-rational wavelength-polynomial fits with atomic
activation and drift checks, and spectral features with line
identification, median-redshift grouping, and Doppler velocities
that can join the radial-velocity series), photometry and
variable-star light curves (exact milli-magnitude points with
quality flags and bulk ingest, differential calibration against
declared comparison stars, a standard-star catalogue with
median zero-points and exact extinction fits, Lomb-Scargle
period search shared with radial velocities, exact variability
statistics with a deterministic classification suggestion, and
eclipse timing with O-C residuals), astrometry (WCS-like
gnomonic solutions with atomic activation per exposure,
position measurements in exact micro-arcseconds, exact
proper-motion and parallax fits with distance and modulus,
galactic/ecliptic frame conversion and mean precession, and
positional cross-matching that reports ambiguity instead of
tie-breaking it), minor planets and stellar occultations
(Keplerian-element catalogue with position/ephemeris reports
and opposition/conjunction search, predicted occultation
events with exact-second station reports and a chord circle
fit), alert streams and microlensing (declared feeds with
dedupe and deterministic triage rules, packets promoted to
transients, point-lens model with residuals and refit), radio
interferometry (antennas with surveyed ENU positions, arrays
with derived baselines and uv coverage, radio observations
with radiometer sensitivity, spectral-line arithmetic, and RFI
overlap flagging), adaptive optics and laser guide stars (AO
systems with measured performance rows, Maréchal Strehl model,
error budgets, natural and laser guide stars, and laser
propagation gated on shutters, aircraft avoidance, interlocks,
and conditions), multi-messenger gravitational-wave follow-up
(events with exact classification probabilities, sky-map tiles
with credible regions, greedy density-ordered tiling plans
filtered by darkness and altitude, counterpart candidates with a
deterministic vetting score, and follow-up campaigns measuring
covered probability and detection-to-observation latency), and
opt-in structured JSON logging. Time
and angle are exact throughout: hours enter as decimal text
and are stored and compared as integer minutes, calibration
exposure seconds as integer milliseconds, seeing/airmass as
integer thousandths, sky positions as integer
micro-arcseconds and epochs as integer micro-years, sizes and
capacities as integer bytes, telescope charging is integer
cents, and temperature/wind/pressure are integer tenths.

It is a single-file-database tool: one SQLite database holds the whole
network, every mutation is audited with a required actor, and every command
speaks both human text and JSON with a strict exit-code contract
(0 answered, 1 negative or partial answer, 2 unusable input or environment).

### Future ideas (not present)

Ideas that do not exist today and are not claimed below: saved report
definitions, a web dashboard, and federation across multiple databases.
The sections below describe only shipped behaviour.

## Quick start

<!-- astrovault:exec quick-start -->
```bash
uv sync --locked
export ASTROVAULT_DB=observatory.db
export ASTROVAULT_ACTOR=ops-lead
uv run astrovault site create cerro-alto --name "Cerro Alto" \
  --latitude -30.2 --longitude -70.7 --elevation-m 2200
uv run astrovault telescope create tel-1 --site cerro-alto --name "Reflector One" \
  --aperture-m 2.2 --focal-ratio 8 --mount equatorial --hourly-rate 120.00
uv run astrovault instrument create cam-1 --name "Camera One" --kind imager \
  --detector "CCD 4k" --pixel-scale 0.25
uv run astrovault instrument mount cam-1 --telescope tel-1
uv run astrovault institution create astro-inst --name "Astronomy Institute"
uv run astrovault investigator create pi-1 --institution astro-inst \
  --name "Pat Investigator" --email pat@example.org --role principal-investigator
uv run astrovault cycle create cycle-2027a --name 2027A \
  --starts-on 2027-02-01 --ends-on 2027-07-31 \
  --min-reviews 1 --max-requested-hours 100
uv run astrovault cycle status cycle-2027a open
uv run astrovault proposal create prop-1 --cycle cycle-2027a --pi pi-1 \
  --title "Exoplanet transits" --abstract "We observe." \
  --science-category exoplanets --requested-hours 40
uv run astrovault proposal submit prop-1
uv run astrovault investigator create rev-1 --institution astro-inst \
  --name "Rue Reviewer" --email rue@example.org --role observer
uv run astrovault cycle status cycle-2027a review
uv run astrovault review add --proposal prop-1 --reviewer rev-1 --score 9 \
  --recommendation accept
uv run astrovault proposal decide prop-1 accepted
uv run astrovault allocation award --proposal prop-1 --telescope tel-1 --hours 10
uv run astrovault target create m31 --name "Andromeda Galaxy" --object-type galaxy \
  --ra 00:42:44.3 --dec=+41:16:09 --magnitude 3.4 --catalogue Messier
uv run astrovault run create run-1 --allocation 1 --telescope tel-1 \
  --instrument cam-1 --observer pi-1 \
  --starts-at 2027-03-01T20:00:00Z --ends-at 2027-03-01T23:00:00Z
uv run astrovault run add-target run-1 --target m31 --sequence 1 --planned-minutes 90
uv run astrovault target create south-1 --name "Southern Target" --object-type star \
  --ra-deg 160 --dec-deg -30
uv run astrovault astro twilight --site cerro-alto --date 2027-03-01
uv run astrovault visibility target south-1 --site cerro-alto --date 2027-03-01
uv run astrovault proposal constraints prop-1
uv run astrovault schedule suggest --telescope tel-1 --date 2027-03-01 \
  --allocation 1 --candidate south-1:60
uv run astrovault run schedule --site cerro-alto --date 2027-03-01
uv run astrovault calibration-plan create flat-nightly --instrument cam-1 \
  --kind flat --cadence nightly --required-count 1 --exposure-seconds 2.5
uv run astrovault calibration-frame record --plan flat-nightly --run run-1 \
  --captured-at 2027-03-01T19:30:00Z --file cal/flat-1.fits \
  --checksum aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa
uv run astrovault calibration-frame accept 1
uv run astrovault calibration-plan coverage --from 2027-03-01 --to 2027-03-01
uv run astrovault exposure create --run run-1 --target m31 --instrument cam-1 \
  --started-at 2027-03-01T20:05:00Z --duration-seconds 600 --filter V
uv run astrovault config create cfg-deep --instrument cam-1 --name deep \
  --kind imaging --filter V --binning-x 2 --binning-y 2 --gain 1.25 \
  --default-exposure-seconds 600
uv run astrovault config activate cfg-deep
uv run astrovault config check cfg-deep --run run-1
uv run astrovault job create job-reduce --pipeline reduce \
  --pipeline-version 2.0 --run run-1
uv run astrovault job claim job-reduce
uv run astrovault job succeed job-reduce
uv run astrovault notify list --status pending
uv run astrovault notify dispatch --dry-run
uv run astrovault archive location-create tape-1 --name "Tape Library" \
  --medium tape --capacity-bytes 1000000000000
uv run astrovault archive verify
uv run astrovault maintenance create mirror-wash --scope-type telescope \
  --scope-code tel-1 --kind preventive \
  --starts-at 2027-03-10T08:00:00Z --ends-at 2027-03-10T16:00:00Z
uv run astrovault conditions add --site cerro-alto \
  --recorded-at 2027-03-01T19:00:00Z --temperature-c 8.5 --humidity 40 \
  --wind-speed-ms 6.2 --wind-direction 270 --pressure-hpa 780.4
uv run astrovault conditions evaluate --site cerro-alto --at 2027-03-01T20:00:00Z
uv run astrovault enclosure create dome-1 --site cerro-alto --telescope tel-1 \
  --kind dome --slew-rate-milli-deg-per-sec 1000
uv run astrovault enclosure close dome-1 --at 2027-03-01T19:30:00Z
uv run astrovault enclosure open dome-1 --at 2027-03-01T20:00:00Z \
  --azimuth-milli-deg 180000
uv run astrovault power create grid-1 --site cerro-alto --kind grid \
  --capacity-watts 3000
uv run astrovault power reading --system grid-1 \
  --recorded-at 2027-03-01T20:00:00Z --load-watts 2000 \
  --voltage-tenths 2300 --frequency-milli-hz 50000
uv run astrovault power load --site cerro-alto
uv run astrovault cooling create hvac-1 --site cerro-alto --kind hvac \
  --setpoint-c 18.0
uv run astrovault cooling reading --system hvac-1 \
  --recorded-at 2027-03-01T20:00:00Z --temperature-c 18.5
uv run astrovault network create link-1 --site cerro-alto \
  --provider AndesNet --bandwidth-mbps 1000
uv run astrovault network check --link link-1 \
  --checked-at 2027-03-01T20:00:00Z --result ok \
  --latency-milli-ms 12000 --packet-loss-bps 0 --throughput-mbps 900
uv run astrovault network transfer --link link-1 --bytes 900000000
uv run astrovault facility readiness --site cerro-alto \
  --at 2027-03-01T20:10:00Z
uv run astrovault mirror create m1-primary --telescope tel-1 --role primary \
  --diameter-m 2.2 --substrate zerodur --coating aluminium \
  --coated-on 2027-01-15 --reflectivity-bps 9200
uv run astrovault mirror install m1-primary --at 2027-02-01T10:00:00Z
uv run astrovault mirror clean m1-primary --cleaned-at 2027-03-01T18:00:00Z \
  --method co2-snow --before-bps 9000 --after-bps 9125
uv run astrovault mirror recoat-due --as-of 2027-03-01
uv run astrovault iq record --site cerro-alto --recorded-at 2027-03-01T20:00:00Z \
  --source dimm --seeing 0.8 --sky-brightness 21.5 --extinction 0.15
uv run astrovault iq summary --site cerro-alto --night 2027-03-01
uv run astrovault throughput record --instrument cam-1 --filter V \
  --measured-on 2027-02-15 --throughput-bps 5000 --zeropoint 19.25 \
  --extinction 0.15
uv run astrovault throughput trend --instrument cam-1
uv run astrovault throughput exposure --instrument cam-1 --filter V \
  --magnitude 20 --target-snr 10 --sky-brightness 21.5 --pixel-scale 0.5
uv run astrovault candidate create south-1-b --target south-1 \
  --name "Southern One b" --period-days 2.5 --epoch-days 2461470.666667 \
  --period-uncertainty-micro-days 100 --epoch-uncertainty-micro-days 500 \
  --duration-minutes 180 --depth-ppm 10000
uv run astrovault transit predict south-1-b --from 2027-03-01 --to 2027-03-11
uv run astrovault transit observable south-1-b --site cerro-alto \
  --from 2027-03-01 --to 2027-03-31
uv run astrovault transit record --candidate south-1-b --cycle 0 \
  --observed-centre-days 2461470.669167 --observer pi-1 --depth-ppm 9800
uv run astrovault transit oc south-1-b
uv run astrovault instrument create spec-1 --name "Spectrograph One" \
  --kind spectrograph
uv run astrovault rv record --target south-1 --at 2027-03-01T04:00:00Z \
  --velocity-m-s -12.5 --uncertainty-m-s 0.8 --instrument spec-1 \
  --candidate south-1-b
uv run astrovault rv phase --target south-1 --period-days 2.5 --bins 4
uv run astrovault lamp create thar-1 --instrument spec-1 --type ThAr \
  --lifetime-hours 100 --status installed --installed-on 2027-01-15
uv run astrovault lamp seed-lines --type ThAr
uv run astrovault lamp usage-record thar-1 --at 2027-03-01T19:00:00Z --minutes 30
uv run astrovault wavesol fit ws-1 --instrument spec-1 --lamp thar-1 --degree 2 \
  --match 0:4000000 --match 1000000:5010000 --match 2000000:6040000 \
  --match 3000000:7090000 --match 4000000:8160000
uv run astrovault wavesol activate ws-1
uv run astrovault wavesol apply ws-1 --pixel 1234
uv run astrovault wavesol inverse ws-1 --wavelength-angstrom 5249.228
uv run astrovault feature record --target south-1 --instrument spec-1 \
  --at 2027-03-01T21:00:00Z --wavelength-angstrom 5001 \
  --rest-wavelength-angstrom 5000 --kind emission --element '[O III]' \
  --equivalent-width-angstrom -12.5 --fwhm-angstrom 2.25 --snr 18.5
uv run astrovault feature identify --wavelength-angstrom 7219.101 \
  --assumed-redshift-micro 100000
uv run astrovault feature redshift --target south-1
uv run astrovault feature doppler 1
uv run astrovault target create south-comp --name "Southern Comparison" \
  --object-type star --ra-deg 150.1 --dec-deg -30
uv run astrovault photometry comp-add --target south-1 --comp south-comp \
  --filter V --known-magnitude 10.000
uv run astrovault photometry record --target south-comp \
  --at 2027-03-01T01:00:00Z --filter V --magnitude 10.320 \
  --uncertainty 0.020 --instrument cam-1
uv run astrovault photometry record --target south-1 \
  --at 2027-03-01T01:10:00Z --filter V --magnitude 12.500 \
  --uncertainty 0.020 --instrument cam-1
uv run astrovault photometry calibrate --target south-1 --filter V \
  --instrument cam-1 --night 2027-03-01
uv run astrovault standard-star create std-a --target south-comp \
  --status active
uv run astrovault standard-star magnitude-add --standard std-a --filter V \
  --magnitude 10.000
uv run astrovault standard-star zero-point --filter V --instrument cam-1 \
  --night 2027-03-01
uv run astrovault lightcurve classify --target south-1 --filter V
uv run astrovault publication create pub-1 --title "Exoplanet transits" \
  --kind journal-article --journal "Journal of Examples" \
  --doi 10.12345/example.1 --drafted-on 2027-01-10
uv run astrovault publication add-author pub-1 --investigator pi-1 --corresponding
uv run astrovault publication status pub-1 submitted --on 2027-02-01
uv run astrovault publication status pub-1 accepted --on 2027-05-01
uv run astrovault publication status pub-1 published --on 2027-08-01
uv run astrovault publication record-citations pub-1 --count 25 --source ads \
  --at 2027-09-01T00:00:00Z
uv run astrovault publication link-proposal pub-1 --proposal prop-1
uv run astrovault program create pub-night --site cerro-alto --name "Public Night" \
  --kind public-night --starts-at 2027-04-10T20:00:00Z \
  --ends-at 2027-04-10T23:00:00Z --capacity 40 --ticket-price 12.50 --guide pi-1
uv run astrovault program status pub-night open
uv run astrovault booking create bk-1 --program pub-night --visitor-name Ana \
  --visitor-email ana@example.org --party-size 2
uv run astrovault program report pub-night
uv run astrovault credits open --institution astro-inst
uv run astrovault credits transact --institution astro-inst --delta-minutes 2400 \
  --kind grant --reference 2027A-pool
uv run astrovault allocation award --proposal prop-1 --telescope tel-1 --hours 5 \
  --charge-credits
uv run astrovault invoice create inv-1 --institution astro-inst \
  --tax-rate-basis-points 825
uv run astrovault invoice add-line inv-1 --description "Telescope time" \
  --kind minutes --quantity-minutes 600 --unit-price 120.00 --source-allocation 1
uv run astrovault invoice issue inv-1 --issued-on 2027-05-01 --due-on 2027-05-31
uv run astrovault invoice pay inv-1 --amount 1299.00 --paid-on 2027-05-10 \
  --method bank-transfer
uv run astrovault invoice overdue --as-of 2027-06-15
uv run astrovault telemetry create dome-temp --scope-type telescope --scope-code tel-1 \
  --name "Dome temperature" --unit celsius --min-value -20 --max-value 40 \
  --warn-high 25 --crit-high 30 --sampling-seconds 60
uv run astrovault telemetry record --channel dome-temp \
  --recorded-at 2027-03-01T20:00:00Z --value 12.5
uv run astrovault telemetry aggregate --channel dome-temp
uv run astrovault pointing create pm-1 --telescope tel-1 --azimuth-offset 0.001
uv run astrovault pointing observe --model pm-1 --recorded-at 2027-03-01T20:00:00Z \
  --commanded-alt 45 --commanded-az 180 --measured-alt 45.001 --measured-az 180
uv run astrovault pointing report --model pm-1
uv run astrovault pointing activate pm-1
uv run astrovault focus record --telescope tel-1 --instrument cam-1 \
  --recorded-at 2027-03-01T20:00:00Z --temperature-c 8.5 \
  --focus-position 12340 --fwhm-arcsec 1.25 --filter V
uv run astrovault detector create det-1 --instrument cam-1 --measured-on 2027-01-15 \
  --gain 1.25 --read-noise 4.5 --dark-current 0.02 \
  --full-well-electrons 100000 --linearity-deviation-bps 40 \
  --bad-pixel-count 1000 --total-pixel-count 16000000
uv run astrovault detector evaluate det-1
uv run astrovault detector accept det-1
uv run astrovault detector snr det-1 --magnitude 15 --exposure-seconds 600
uv run astrovault survey-field create field-1 --name "Deep Field" --ra 12:00:00 \
  --dec=-30:00:00 --radius-arcmin 30.5 --priority 2
uv run astrovault survey create survey-1 --field field-1 --telescope tel-1 \
  --instrument cam-1 --cadence-hours 24 --visits-planned 1 \
  --starts-on 2027-03-01 --ends-on 2027-03-10
uv run astrovault survey generate-visits survey-1 --starts-at 2027-03-01T20:00:00Z
uv run astrovault survey visit-status 1 completed --run run-1
uv run astrovault survey compliance survey-1
uv run astrovault transient create evt-1 --source gamma-ray-burst \
  --discovered-at 2027-03-01T20:00:00Z --ra 06:00:00 --dec=+10:00:00 \
  --magnitude 15 --uncertainty-arcmin 5.0
uv run astrovault transient score evt-1 --as-of 2027-03-02T06:00:00Z
uv run astrovault followup create fu-1 --event evt-1 --telescope tel-1 \
  --instrument cam-1 --allocation 1 --requested-minutes 60 \
  --expires-at 2027-03-05T00:00:00Z
uv run astrovault --actor approver followup approve fu-1 --at 2027-03-01T21:00:00Z
uv run astrovault followup schedule fu-1 --run run-fu \
  --starts-at 2027-03-02T20:00:00Z --observer pi-1
uv run astrovault followup complete fu-1 --completed-at 2027-03-02T21:00:00Z
uv run astrovault followup report --as-of 2027-03-03T00:00:00Z
uv run astrovault funding create nsf-like --name Foundation --kind foundation \
  --contact-email grants@example.org
uv run astrovault grant create grant-1 --source nsf-like --title Survey \
  --pi pi-1 --institution astro-inst --total 12000.00 \
  --starts-on 2027-01-01 --ends-on 2027-12-31 --overhead-bps 1000
uv run astrovault grant budget-add grant-1 --category personnel --allocated 6000.00
uv run astrovault grant budget-add grant-1 --category overhead --allocated 1200.00
uv run astrovault grant status grant-1 active
uv run astrovault expenditure create exp-1 --grant grant-1 --category personnel \
  --amount 100.00 --spent-on 2027-02-15 --payee Payroll --description Salary
uv run astrovault --actor approver expenditure approve exp-1
uv run astrovault grant burn-rate grant-1 --as-of 2027-03-01
uv run astrovault milestone create ms-1 --grant grant-1 --title Release \
  --due-on 2027-06-30
uv run astrovault milestone submit ms-1 --evidence archive:release-1
uv run astrovault milestone accept ms-1
uv run astrovault publication link-grant pub-1 --grant grant-1
uv run astrovault publication acknowledgement pub-1
uv run astrovault publication impact
uv run astrovault bibliography export
uv run astrovault agreement create agree-1 --institution astro-inst \
  --kind facility-access --starts-on 2027-01-01 --ends-on 2027-12-31 \
  --guaranteed-minutes-per-cycle 600
uv run astrovault agreement status agree-1 active
uv run astrovault agreement compliance agree-1
uv run astrovault actor create root --name "Root Operator" --role admin
uv run astrovault export --output bundle.json
uv run astrovault backup create backups/nightly.db
uv run astrovault health
uv run astrovault metrics
uv run astrovault metrics --format prometheus --output metrics.prom
uv run astrovault errors summary
uv run astrovault report catalogue
uv run astrovault report utilisation --from 2027-03-01 --to 2027-03-31
uv run astrovault report proposals --cycle cycle-2027a
uv run astrovault report archive --as-of 2027-03-31
uv run astrovault --json report billing --as-of 2027-06-15
uv run astrovault report safety --as-of 2027-03-31T00:00:00Z
uv run astrovault report observers
uv run astrovault --json site list
```

Global flags (`--db`, `--actor`, `--json`, `--log-json`, `--log-level`,
`--log-file`, `--correlation-id`, `--debug`, `--strict-actors`) come before
the command group. `ASTROVAULT_DB` and `ASTROVAULT_ACTOR` provide defaults; see
`.env.example`. Logging is opt-in and silent by default: `--log-json` (or
`ASTROVAULT_LOG_JSON=1`), `--log-level debug|info|warning|error` (or
`ASTROVAULT_LOG_LEVEL`), or `--log-file PATH` enables stdlib logging to stderr
(and appends to the file, created/tightened to `0600`, when given). Each
invocation carries a correlation id — a fresh uuid4 hex, or a validated
`--correlation-id` override — and records carry only documented fields:
timestamp, level, event, correlation id, command, actor when known, and
the database basename (never its directory); mutation events name the
entity/action/id only, never payloads or audit detail.

## Concepts

- **Sites** host telescopes and carry geographic coordinates and a status
  lifecycle (`active`, `maintenance`, `decommissioned`). A site with live
  telescopes cannot be decommissioned.
- **Telescopes** belong to a site, with aperture, focal ratio, and mount
  type. A telescope with mounted instruments cannot be decommissioned. An
  optional `--hourly-rate` (decimal USD, exact cents; default 0 = not
  charged) prices allocations and runs: every allocation and run reports
  `estimated_cost_cents` (round-half-even) and a formatted `estimated_cost`.
- **Instruments** mount on at most one telescope. Mounting an already
  mounted instrument is a conflict, never a silent move; unmounting is its
  own audited step.
- **Institutions and investigators** are the people side of the network.
  Investigator emails are unique; only active institutions accept new
  investigators.
- **Observing cycles** (`draft -> open -> review -> closed`) bound a
  proposal round: proposals submit while the cycle is open, are reviewed
  and decided while it is in review, and a closed cycle takes no new
  proposals. Each cycle sets a review quorum (`--min-reviews`) and a cap on
  requested time per proposal. Hours are decimal text (`--requested-hours
  1.5`) parsed exactly into integer minutes; a value that is not a whole
  number of minutes is refused, never rounded.
- **Proposals** need an active principal investigator, a science category
  from the declared vocabulary, and requested hours within the cycle cap.
  Co-investigators join only while the proposal is a draft (never the PI,
  never twice). Submission requires a non-blank abstract; withdrawal is
  possible until a decision lands.
- **Peer review** happens only in the cycle's review phase. The PI and
  co-investigators cannot review their own proposal
  (`reviewer_conflict_of_interest`); one review per reviewer, scored 0-10
  with a declared recommendation. A decision requires the cycle's review
  quorum.
- **TAC panels** (`panel`) are scoped to one cycle and optionally one
  science category; the chair named at creation is the chair member,
  activation needs at least two members, and members declare conflicts
  with an institution or a proposal. Review assignment (`assignment`)
  respects those conflicts plus PI/co-investigator segregation:
  `assignment auto-assign` deterministically balances proposals up to
  the cycle's `min_reviews` plus `--buffer` (least-loaded eligible
  member, code tie-break), reports proposals it cannot fill, and
  **exits 1** while any fall short. Completing an assignment requires
  the reviewer's review on record; declining needs a reason and frees
  reassignment; `overdue` is derived from the due date. Panels record
  ranked recommendations (unique rank per panel, minutes never above
  requested); finalising needs a quorum — at least half the members,
  rounded up, have reviewed the proposal — and
  `proposal decide CODE accepted --panel PANEL` consumes a final
  recommendation as the allocation suggestion.
- **Long-term programs** (`ltp`, distinct from visitor `program`s) are
  one PI's multi-cycle ask: total requested time, cycles spanned, and
  `active -> completed|terminated`. Proposals link at creation
  (`--program`) or while live (`proposal link-program`); only an
  active program led by the proposal's PI accepts links, so
  terminating blocks new links. `ltp progress` reports requested,
  allocated, and used minutes across cycles with completion in basis
  points.
- **Data rights** (`rights`): each cycle sets a default proprietary
  period (`--proprietary-months`, default 12, 0 = none). A product
  created without `--proprietary-until` gets an embargo computed from
  the observation date plus the cycle policy — an explicit date always
  wins, and month arithmetic clamps (Jan 31 + 1 month = Feb 28).
  Extensions are requested and then approved or rejected by a
  *different* actor; approval moves the embargo by the exact months
  atomically. `rights releases` lists upcoming public-release dates.
- **Time allocation** awards telescope time to accepted proposals only,
  never from a decommissioned telescope, and the awarded total may not
  exceed the requested minutes. Declining or expiring an award frees its
  minutes.
- **Targets** are catalogue objects positioned in decimal degrees or
  sexagesimal text (`--ra HH:MM:SS.ss`, `--dec [+-]DD:MM:SS.s`; the sign
  covers the whole declination), with a declared object type and optional
  magnitude. A target planned on an upcoming run cannot be retired.
- **Observing runs** book a telescope (and optionally its mounted
  instrument) for an observer in a UTC window of at most 24 hours, charged
  against one awarded allocation on that telescope. Overlapping
  non-cancelled runs for the same telescope, instrument, or observer
  conflict (adjacency is fine); a weather-lost run still blocks its slot
  but frees allocation time, as does a cancelled run. Scheduled and
  in-progress runs consume their planned duration against the allocation,
  completed runs their actual minutes (window plus one hour tolerance).
  Each run carries an ordered target plan — unique sequences, planned
  minutes within the window, outcomes marked while in progress.
- **Night schedule** (`run schedule --site CODE --date YYYY-MM-DD`) lists a
  site's runs starting that UTC date with scheduled/completed minute and
  target-outcome totals.
- **Calibration plans** declare, per instrument, a frame kind
  (`bias`/`dark`/`flat`/`arc`/`standard-star`/`twilight-flat`), cadence,
  required accepted-frame count, and exact exposure time (decimal seconds
  stored as integer milliseconds), with an optional validity window.
  **Calibration frames** record a file reference plus SHA-256 checksum
  against a plan (optionally tied to a run, whose instrument must match);
  the same checksum twice under one plan is refused. Frames are accepted
  or rejected (rejection needs a reason; an accepted frame may still be
  rejected later). `calibration-plan coverage --from D --to D` reports
  accepted frames vs required per active plan and **exits 1 while any
  plan is in deficit** — the full report still prints.
- **Exposures** are integrations inside a run: the window must lie
  strictly inside the run window (no tolerance, no clipping), the target
  must be on the run's target plan, the instrument must be the run's
  booked instrument, and non-failed exposures on one instrument may not
  overlap. Filters and readout modes are declared vocabularies; duration
  is integer seconds, seeing/airmass exact integer thousandths. Marking
  an exposure captured/failed requires the run to be in progress or
  completed.
- **Data products** record provenance (exposure and/or run, which must
  agree; the run is derived from the exposure when omitted), pipeline
  name/version, file reference, exact byte size, SHA-256 checksum, an
  optional `proprietary_until` embargo date, and the creating actor.
  `derived_from` lineage refuses self-reference, raw parents, and
  withdrawn parents, and is depth-bounded and cycle-checked.
  `product access CODE --on DATE` reports public vs embargoed and
  **exits 1 while embargoed**; a withdrawn product is a typed error
  (also exit 1). Lifecycle: `produced -> validated -> archived ->
  withdrawn`.
- **Archive locations** (disk/tape/cloud/object-storage) track exact
  byte capacity: archiving a validated product re-reads capacity inside
  the transaction and refuses overflow; filling a location marks it
  `full`, withdrawing an archived product frees its bytes. Locations
  holding archived products cannot retire. `archive search` filters by
  target/run/type/status/location/creation date; `archive embargo`
  counts public vs embargoed vs withdrawn products and bytes;
  `archive verify` reconciles checksum format, status consistency,
  provenance agreement, lineage cycles, and per-location used bytes
  against the archived sum, **exiting 1 on any problem**. Files are
  references only — verify checks the database against itself, it does
  not re-hash external bytes.
- **Maintenance windows** scope to a site, telescope, or instrument, with
  a declared kind (`preventive`/`corrective`/`upgrade`/`inspection`/
  `emergency`) and lifecycle `planned -> active -> completed/cancelled`.
  Live windows for one asset may not overlap. A blocking window (the
  default; `--no-blocks-scheduling` opts out) refuses new runs overlapping
  it — a site window covers every telescope there — and refuses starts of
  runs booked before it existed. Creating a blocking window over booked
  runs succeeds, lists the affected runs, and **exits 1**; runs are never
  silently cancelled. `maintenance due` reports assets whose last
  completed preventive maintenance is older than their interval (per-asset
  `--days` config, default 180) or never happened, **exiting 1** while
  anything is overdue.
- **Safety interlocks** scope the same way, with a declared type
  (`wind-limit`, `dome-fault`, `manual-hold`, and peers) and a required
  engage reason. Engaging is always allowed, even mid-run: the in-progress
  run is flagged and an incident suggested, never auto-created. Run
  creation is allowed but flagged; **run start is refused** while any
  covering interlock is engaged. Release is segregated for every type,
  including manual-hold: the engager cannot release their own interlock.
- **Incidents** record severity (`minor`/`major`/`critical`), title,
  optional linked maintenance window/run (which must cover the incident's
  asset), and a lifecycle `open -> investigating -> resolved -> closed`
  where resolving requires a resolution. A critical incident flags
  `operator_action_required` but changes no asset status by itself;
  `incident escalate` is the operator action — it engages a manual-hold
  interlock, opens an active emergency blocking window, links it, and
  moves the incident to investigating, all in one transaction.
- **Environmental conditions**: readings per site with temperature, wind
  speed, and pressure as exact integer tenths (fractions of a tenth are
  refused), humidity/cloud cover whole percents, seeing integer
  thousandths. Per-site thresholds (`conditions set-thresholds`; defaults
  wind 15 m/s, humidity 85%, temperature -10..30 C, freshness 180 minutes)
  drive `conditions evaluate --site`, which answers `safe`, `unsafe`
  (fresh breach, **exit 1**), or `unknown` (no/stale reading, also
  **exit 1**). At the limit is safe; one tenth over is a breach. Run start
  is refused on a fresh breach unless `--override-conditions REASON` is
  given — the reason and overriding actor land in the audit trail.
  Unknown conditions warn in the audit and response but do not block: a
  dead weather station must not silently ground the network.
- **Visitor programs** (`public-night`, `school-visit`, `open-day`,
  `lecture`, `workshop`, `guided-tour`) run at a site with a capacity, an
  exact-cent ticket price, and an optional guide. Lifecycle:
  `draft -> open -> completed/cancelled`, plus a stored `full` status the
  booking rules maintain (confirmed plus checked-in party sizes reaching
  capacity) — operators never set `full` by hand. **Bookings** snapshot
  `party_size * ticket_price` at booking; capacity is re-read inside the
  write transaction, overflow waitlists only with `--waitlist`, and a
  party larger than the whole capacity is refused outright. Cancelling a
  confirmed booking refunds it in full and promotes the waitlist in
  creation order in the same transaction, skipping parties too large for
  the seats currently free (they keep their place). Check-in runs from two
  hours before the program starts until it ends; no-show marking requires
  the program to have ended. Completing early needs an audited
  `--override-reason`; completion marks still-confirmed bookings no-show.
  Cancelling a program cancels confirmed/waitlisted bookings and refunds
  confirmed amounts (checked-in bookings already attended and stay).
  `program report` gives capacity, per-status booking and party totals,
  revenue, and refunds, set-based.
- **Allocation credits** are prepaid telescope minutes per institution:
  one account, an append-only ledger (`grant`, `purchase`, `adjustment`
  with a required reason, `expiry`, plus system-only `allocation-charge`
  and `refund`), and a balance that never goes negative — there is no
  overdraft. `allocation award --charge-credits` debits the PI
  institution's account by the allocated minutes in the award transaction;
  a short balance refuses the award unless `--allow-unfunded` records it
  unfunded (nothing debited). Declining or expiring a charged award
  refunds the debit exactly once. `credits verify` reconciles every
  balance against its ledger sum and **exits 1** on mismatch.
- **Invoices** are fixed USD, integer cents throughout. Lines are added
  while draft, either `quantity` lines (units times unit price) or
  `minutes` lines (minutes at an hourly rate, round-half-even), optionally
  citing a source allocation, run, or program. Stored subtotal/tax/total
  recompute with each line; tax is a basis-point rate on the subtotal,
  round-half-even in exact integer arithmetic. Issuing needs a line, a
  positive total, and `due_on >= issued_on`. Payments (bank transfer,
  card, cash, credit) may be partial, may never overpay (the paid total is
  re-read in the transaction), and settle the invoice to `paid` at the
  total. Voiding requires zero payments. `overdue` is derived — issued,
  past due, outstanding — never stored; `invoice overdue` lists it and
  **exits 1** while anything is overdue, and `invoice verify` reconciles
  totals, tax, and payments, also exit 1 on problems.
- **Actors and permissions**: `actor create CODE --name NAME --role ROLE`
  registers an identity (`admin`, `operator`, `observer`, `billing`,
  `safety-officer`; code and name unique, `active`/`disabled` lifecycle).
  By default the actor is attribution only, as always. With
  `--strict-actors` (or `ASTROVAULT_STRICT_ACTORS=1`) every mutation's actor
  must be registered, active, and hold the command's declared permission
  group (`registry-write`, `scheduling`, `safety`, `billing`, `import`,
  `backup`, `admin`; reads stay open). The first actor creation bootstraps
  while the actors table is empty — make it an admin. Strict mode is still
  not authentication: anyone who can run the CLI can claim a registered
  actor's code. See `SECURITY.md`.
- **Import/export**: `export` writes a versioned JSON bundle (envelope:
  format, format_version, exported_at, schema_version, counts, entity
  sections in dependency order, rows by code) for actors, sites,
  institutions, telescopes, instruments, investigators, cycles, targets,
  archive locations, calibration plans, proposals, and visitor programs,
  to `--output` or stdout; `--entities a,b` filters. `--format csv
  --entity X` exports one entity as CSV, with a formula-injection guard
  (text starting `=`, `+`, `-`, or `@` is single-quote prefixed, losslessly
  reversed on import). `import FILE` (or `-` for stdin) applies a bundle or
  per-entity CSV in one transaction with a savepoint per row: by default
  any row failure rolls the whole file back and exits 1 with a per-row
  report; `--skip-invalid` commits valid rows and reports skipped ones
  (exit 1); `--dry-run` validates and reports would-apply counts without
  writing; duplicate codes are refused unless `--update-existing` updates
  mutable fields through the validated, audited update path. New rows go
  through the domain creators, references resolve in dependency order,
  unknown fields/entities and format_version mismatches are refused
  (envelope problems exit 2), and statuses replay through the declared
  transitions. States that encode other records cannot replay from a
  bundle: a decided proposal imports as `submitted` and a `full` program
  as `open`, each with a warning and a partial exit. Operational history
  (runs, allocations, reviews, exposures, products, bookings, credits,
  invoices, audit) is not in a bundle — backup is the full-fidelity path.
  Exact units travel as stored integers (cents, minutes, milliseconds).
- **Backup/restore**: `backup create PATH` uses SQLite's online backup API
  (consistent under WAL), writes the file `0600` plus a
  `PATH.meta.json` sidecar (created_at, schema_version, size, SHA-256),
  and refuses to overwrite without `--force`. `backup list DIR` and
  `backup info PATH` read sidecars and verify size/checksum. `backup
  restore PATH [--target DB]` verifies the checksum first (mismatch exits
  2), restores to a temporary file, runs `integrity_check` and the
  schema-version check, then atomically renames over the target — a failed
  restore leaves the original untouched, and overwriting an existing
  database needs both `--force` and `--yes`. Restored files are `0600`.
- **Reports** (`report utilisation|proposals|archive|billing|safety|observers`,
  plus `report catalogue` listing each report and its filters) are
  read-only, set-based analytics over the whole network. Every report
  accepts `--from`/`--to` inclusive UTC dates (each report documents
  which timestamp the range bounds), `--limit`/`--offset` paging for its
  sections (each section carries its full `total`, so nothing is
  silently truncated), and `--json` for the structured payload; text
  mode lays the same payload out as tables. An empty database reports
  zeros, never an error; an unknown filter code is a typed not-found
  (exit 1) and a reversed range a validation error (exit 2). Minutes,
  cents, and bytes stay exact integers; rates are basis points
  (10000 = 100%) in round-half-even integer arithmetic, with a zero
  denominator reading 0 bps. Utilisation compares awarded allocations
  (by cycle/telescope/site) against scheduled, in-progress, completed
  (actual minutes), weather-lost, and cancelled runs, with completion
  and weather-loss rates over terminal runs. Proposals reports
  acceptance (accepted over decided) and oversubscription
  (ever-submitted requested over allocated, so it can exceed 10000 bps)
  by cycle, science category, and PI institution, plus review score
  count/min/max/mean in exact tenths. Archive reports holdings by
  type/status/location, embargoed vs public as of a date, and growth by
  creation month with cumulative totals. Billing reports invoiced,
  paid (cash in range), outstanding, and overdue cents by institution
  and month, credit minutes by kind and institution, and visitor
  revenue/refunds by site and kind. Safety reports incidents by
  severity/status/scope, interlock engagements and engaged minutes
  (open interlocks counted to `--as-of`), maintenance windows by
  kind/status, and conditions threshold breaches by site and threshold
  against configured or default limits. Observers reports runs,
  minutes, distinct targets observed, proposals as PI/co-I, and reviews
  done per investigator.
- **Astronomy, visibility, and queue scheduling** are planning-grade
  approximations, honestly labelled: sidereal time and alt-az transforms
  are exact spherical astronomy on the coordinates as given (no
  precession, nutation, or refraction), the Sun's position is accurate
  to about 0.01 degrees and the Moon's to about 0.1-0.3 degrees, and
  Moon illumination derives from the Sun-Moon elongation. That decides
  whether a target is up in darkness and clear of the Moon; it is not
  ephemeris grade. `astro lst|altaz|separation|twilight|moon` answers
  point questions; a night is the 24 hours centred on local apparent
  midnight, so twilight, visibility, and scheduling all mean the same
  night at any longitude, with polar day/night reported as
  `always_light`/`always_dark` rather than failing. `visibility target`
  reports transit time/altitude, rise/set at an altitude limit
  (default 20 degrees), minutes above the limit during astronomical
  darkness, airmass at transit, Moon illumination/separation, and an
  observable flag with reasons (`never_above_limit`,
  `no_astronomical_night`, `not_up_during_darkness`); circumpolar and
  never-rising targets are classifications, not errors. Every proposal
  carries an **observing constraint profile** — minimum altitude and
  Moon separation in exact tenths of a degree, maximum airmass in exact
  tenths, maximum Moon illumination in whole percent, required twilight
  level (civil/nautical/astronomical) — set at creation
  (`--min-altitude-deg 25.5 --max-airmass 1.8 ...`, fractional tenths
  refused) or revised with `proposal set-constraints` while the
  proposal is live; defaults are 20 degrees, airmass 2.0, any
  illumination, no separation floor, astronomical darkness.
  `run check-visibility` evaluates each planned target at the run's
  start, midpoint, and end against its proposal's profile, listing
  every violation with measured and required values and **exiting 1**
  while any stand. Enforcement is opt-in: `run create
  --enforce-visibility` refuses windows violating twilight/Moon limits,
  and `run add-target --enforce-visibility` refuses targets violating
  the full profile. `schedule suggest --telescope CODE --date DATE
  [--allocation ID] [--candidate CODE:MINUTES[:PRIORITY]]...` proposes
  an ordered block plan by a deterministic greedy (best score at the
  cursor; priority, altitude, and Moon components reported per block;
  ties by target code), listing unscheduled candidates with reasons
  (`never_visible`, `moon_illumination`, `insufficient_dark_time`,
  `constraint_violation`, `no_dark_time`) and **exiting 1** while any
  are unscheduled. Without `--candidate`, candidates derive from
  planned-but-unobserved run targets on awarded allocations for the
  telescope, strictest profile winning. Suggesting writes nothing and
  ignores existing bookings; `schedule apply RUN-CODE ... --observer
  CODE` books the plan as one run plus target plan in a single
  transaction through the usual conflict and allocation rules, so a
  clash refuses the whole apply.
- **Staff operations**: staff members carry a role, optional home site,
  exact maximum shift and minimum rest minutes, and dated certifications
  whose status is derived by date (valid on the expiry date, expired the
  day after; a renewal supersedes the old record in expiry reports).
  Shifts (`night`, `day`, `maintenance`, `on-call`, `visitor-program`)
  refuse overlaps, rest gaps below the member's minimum (exactly the
  minimum is allowed), over-length windows, and required certifications
  that do not cover both the start and end dates; cancelled and no-show
  shifts occupy nobody. `shift coverage` and `shift coverage-range`
  compare distinct rostered staff per kind and UTC date (a shift counts
  on every date it overlaps) against `shift set-requirement` minima and
  exit 1 while understaffed; `shift check` dry-runs a proposed shift,
  `shift available` lists who could take it and why others cannot, and
  `shift plan`/`shift apply-plan` greedily fill a shortfall
  least-loaded-first, rechecking every assignment on apply. Swap
  requests are approved or rejected only by an actor different from the
  requesting staff code (the audit actor is mapped directly to a staff
  code for this segregation), with overlap/rest/certification rechecked
  for the replacement at approval. On-call cover derives from `on-call`
  shifts (`oncall at|next|gaps`, exit 1 while uncovered). Handovers
  cannot close over unacknowledged critical items, which only the
  incoming member may acknowledge; the night log is append-only —
  corrections are new entries referencing the original, and database
  triggers refuse update/delete outright. A run may name a
  `--duty-operator` staff member, who must hold a night shift at the
  telescope's site covering the whole run window or the booking is
  refused (the investigator `observer` semantics are unchanged);
  incidents may be assigned to active staff. Staff members travel in
  import/export bundles; shifts, swaps, handovers, night-log entries,
  certifications, and duty/assignment history are operational records
  and do not — backup/restore is the full-fidelity path. `site brief`
  assembles one site's coverage, on-call, handovers, night log, pending
  swaps, and expiring certifications for a date.
- **Instrument configurations** are versioned detector setups per
  instrument (`imaging`/`spectroscopy`/`photometry`/`polarimetry`:
  filter, grating, readout mode, binning 1-8 per axis, exact gain in
  milli-units, optional default exposure seconds). Versions are unique
  per instrument and name and only increase; drafts are editable,
  active/retired configurations are immutable (change is a new version
  via `config new-version`). Activating a configuration atomically
  retires the previously active one for the same instrument and kind;
  re-activating a retired configuration rolls back the same way.
  `exposure create --config CODE` requires the config to belong to the
  exposure's instrument and be active, and inherits omitted duration,
  filter, and readout from it. `config check CODE --run RUN` reports
  run compatibility and **exits 1** while incompatible.
- **Pipeline jobs** queue data-processing work over a product,
  exposure, and/or run (references validated and required to agree;
  omitted links derive from provenance). Lifecycle
  `queued -> running -> succeeded/failed/cancelled`; retry requeues a
  failed job as a new attempt while attempts remain. A worker claims
  with `job claim`/`job claim-next` — claiming is atomic, so two
  workers racing produce exactly one winner — and only the claiming
  worker may heartbeat, succeed (optionally linking the output
  product), or fail (reason required). Jobs may depend on other jobs
  (`--depends-on`, `job depend`): cycles are refused, claiming is
  refused listing the unfinished blockers, and `job graph` reports
  nodes, edges, roots, leaves, and blocked jobs. `job stale` lists
  running jobs whose heartbeat has gone quiet, **exiting 1** while any
  stand. Queue order is priority, then oldest queued.
- **Notification outbox**: domain events enqueue rendered messages in
  the same transaction as the triggering mutation — proposal decisions
  and allocation awards to the PI, critical incident creation and
  escalation to assigned staff (else safety-officers/managers),
  booking confirmations (including waitlist promotion) to the visitor,
  invoice issue to the institution contact (skipped, and audited as
  skipped, when none is recorded), and maintenance scheduling to the
  assignee. Templates are declared per kind with strict placeholders;
  enqueue is idempotent on a unique dedupe key (a repeat is a reported
  duplicate no-op), and suppressed addresses enqueue as `suppressed`.
  Astrovault sends nothing itself and holds no mail secret:
  `notify dispatch --dry-run` renders pending mail to stdout or a
  0600 handoff file (`--output`, never overwritten) for an external
  mailer, and marks sent only with `--mark-sent` — delivery is
  at-least-once, deduplicated by the rendered dedupe keys. The mailer
  reports failures with `notify fail`; `notify requeue` returns
  failed/suppressed messages to pending. `notify scan-overdue` and
  `notify scan-run-reminders` enqueue overdue-invoice and run-reminder
  notices idempotently. Configs, jobs, and notifications are
  operational history: they do not travel in import/export bundles —
  backup/restore is the full-fidelity path.
- **Engineering telemetry and alerts**: channels scope to a site,
  telescope, or instrument with a declared unit, valid range, warn/crit
  thresholds, and sampling period — exact integer milli-units
  throughout. A reading outside the valid range is refused, never
  stored; strictly beyond a threshold breaches (exactly at one does
  not), is stored `suspect` if it arrived `good`, and opens or updates
  the one unresolved alert for its channel and severity (`bad`
  readings never alert). Alerts are acknowledged and resolved with a
  stated resolution; a critical alert engages an interlock only when
  an operator says so (`alert engage-interlock`). Bulk ingest from
  CSV/JSON-lines mirrors import semantics (one transaction, savepoint
  per row, `--skip-invalid`, `--dry-run`, exit 1 on row failures).
  Latest/aggregate (exact sum/count, half-even mean) and stale-channel
  reports (no reading within three sampling periods, exit 1) are
  set-based.
- **Pointing models** are versioned per telescope: azimuth/altitude
  offsets, collimation, and flexure coefficients in exact
  micro-degrees. Activating one supersedes the incumbent atomically.
  Test observations store the great-circle residual in
  milli-arcseconds; the RMS report (half-even, deterministic) checks
  acceptance against a threshold (default 5 arcsec, exit 1 unless
  accepted).
- **Focus records** pair exact temperature tenths with integer focus
  steps and milli-arcsec FWHM. The focus-temperature regression is
  exact-rational least squares (slope/intercept/R-squared as
  fractions), with k-sigma outlier flags and predicted focus at a
  temperature; too little data is a typed refusal.
- **Detector characterisation** records gain/read-noise (milli),
  dark current (micro), full well, linearity and bad-pixel basis
  points per instrument. Acceptance evaluates declared criteria
  (overridable per call); drift compares against the previous
  accepted record in basis points; `detector snr` estimates exposure
  SNR from the measured noise figures under a documented
  planning-grade formula, flagging full-well saturation.
- **Survey cadence programs**: fields carry an exact centre (integer
  micro-arcseconds from decimal-degree or sexagesimal text), radius in
  tenths of an arcminute, and a 1-5 priority. A program revisits a
  field on one telescope/instrument (optionally referencing an exposure
  configuration) every whole-number cadence of hours.
  `survey generate-visits` creates slots deterministically from a start
  instant on the program's anchor grid — re-running is idempotent
  (existing slots are reported skipped), and slots outside the program
  window or inside a blocking maintenance window are listed as
  conflicts with exit 1, never silently dropped. Visits complete
  (optionally linked to their run), miss, or are weather-lost;
  `survey compliance` reports expected vs completed visits, completion
  basis points, and gaps where the interval between completed visits
  exceeds 1.5 cadences (exact integer comparison), exiting 1 while
  non-compliant.
- **Transients and target-of-opportunity follow-up**: events record a
  declared source, discovery instant, exact position, optional
  magnitude (milli-magnitudes), and localisation uncertainty, with a
  classification vocabulary and a computed 0-1000 priority score
  (magnitude up to 500, uncertainty up to 300, age up to 200 decaying
  hourly; unknown magnitude is a neutral 100 — see
  `transient score`). Follow-up requests expire at a ToO deadline;
  approval/decline is segregated from the requester, expired
  requested/approved requests are derived-flagged in lists and the
  response report, and scheduling creates the observing run through
  the ordinary run rules atomically. Scheduling requires an allocation
  (named on the request or supplied then): there is deliberately no
  uncharged ToO pool, so ToO time is always accounted to a proposal.
  An approved follow-up can interrupt a scheduled/in-progress run on
  its telescope (`followup interrupt`, safety permission group in
  strict mode, reason required): the run becomes `interrupted`,
  consumes only its recorded actual minutes, frees the rest of its
  window for the follow-up to book, and its PI is notified.
  `followup report` gives discovery-to-first-completed-follow-up
  response minutes per event.
- **Grants and budgets**: funding sources (`government`, `foundation`,
  `industry`, `internal`, `in-kind`) fund grants held by an active PI at
  their institution, for an exact integer-cent total over an inclusive
  period, with an overhead rate in basis points and a reporting cadence
  in whole months. The budget is one line per category (`personnel`,
  `equipment`, `travel`, `computing`, `operations`, `overhead`,
  `other`) summing to at most the award total — the sum is re-read
  inside the write transaction and over-allocation refuses naming the
  unallocated cents. The overhead line is auto-checked: overhead is
  charged on the total award, so it must equal
  `round_half_even(total * overhead_bps / 10000)` exactly. A grant
  activates only with a budget; completing one requires every
  milestone accepted, or an override reason that is stored and audited
  with the unaccepted count. Money enters as decimal text
  (`--total 12000.00`) or exact cents (`--total-cents 1200000`), never
  both, and grant mutations need the `billing` permission group in
  strict mode.
- **Expenditures** record spending against one budget category of an
  active grant, inside the grant period (outside needs a stated
  override reason, stored and audited). Approval and rejection are
  segregated from the recorder. Only approved and reimbursed amounts
  count against the category allocation — recorded-but-undecided
  spending is pending — and the cap is enforced at approval, re-read
  in the transaction, refusing with the remaining cents named, so
  competing pending claims can never jointly overrun a line. A budget
  line likewise cannot shrink below counted spending.
  `grant burn-rate` reports allocated/spent/pending/remaining and
  spent basis points per category and in total, whole calendar months
  elapsed/remaining, a linear projected exhaustion date (integer
  arithmetic: remaining cents at the elapsed-days spend rate), and the
  reporting schedule implied by the cadence (due dates, next due,
  final report on the end date), **exiting 1** while any line projects
  to run out before the grant ends. `grant forecast` extrapolates
  counted spending to a projected final per category
  (`ceil(spent * period_days / elapsed_days)`) with variance against
  allocation, exiting 1 on a forecast overrun; `grant summary` is the
  portfolio glance (by status/source/kind, live budget totals, overdue
  milestones, next reports), `funding summary` the per-source book,
  `expenditure summary` per-category and largest-payee spending, and
  `expenditure pending` ages the undecided queue, exiting 1 while
  items are stale. Budget lines list with spent/pending/remaining.
- **Partner agreements** (`mou`, `data-sharing`, `facility-access`,
  `joint-program`) guarantee an institution telescope minutes per
  observing cycle, with optional credit terms. Expiry is derived by
  date in reads (`effective_status`), never swept. `agreement
  compliance` joins awarded allocations through proposals to the PI's
  institution and compares guaranteed vs awarded minutes per cycle,
  **exiting 1** on any shortfall; `agreement summary` totals
  guarantees, awards, and in-kind by status, and `agreement expiring`
  is the renewal watch-list (active agreements ending in a window,
  exiting 1 while any stand). In-kind contributions are pledged
  under an active agreement at an exact cent value, received, then
  verified by an actor different from the recorder.
- **Grant milestones** are deliverables owed by a live grant;
  submitting requires an evidence reference, acceptance follows
  submission, and a submitted milestone may be returned to pending.
  Overdue is derived (pending/submitted past the due date):
  `milestone overdue` lists them oldest first with exact
  `days_overdue` and **exits 1** while any stand; `milestone summary`
  counts by stored/effective status with the next due date.
- **Data releases** group validated or archived products into a
  citable whole (`draft -> frozen -> published -> withdrawn`). Items
  change only in draft; freezing locks the set and requires at least
  one item. Publishing re-reads every item's embargo in the write
  transaction: while any product's proprietary period has not passed
  by the publish date, `release publish` **exits 1 listing the
  embargoed items** and changes nothing. The manifest is canonical
  JSON (items sorted by product code, with checksums and byte sizes);
  its SHA-256 is stored at publication and `release verify`
  recomputes it, exiting 1 on any later tampering. The DOI-like
  identifier is validated for shape (`10.<registrant>/<suffix>`) and
  recorded for citation only — Astrovault never registers it.
- **Citizen-science classification**: a project declares its answer
  vocabulary (`--option code` or `--option code=Label`, at least two;
  options grow only while draft), a retirement count, and a consensus
  threshold in basis points. Subjects (optionally cut from a product,
  optionally gold-standard with a known answer) collect one vote per
  public classifier identifier, weighted by an integer expert weight.
  A subject retires at the retirement count: `consensus` when the
  unique top answer's weighted share — floored basis points, so two
  of three is 6666 and never rounds up to a 6667 threshold — meets
  the threshold, otherwise `retired-no-consensus` for the expert
  queue, where a segregated expert verdict (never one of the
  subject's classifiers) settles it. Classifier stats report
  agreement with consensus and gold-standard accuracy in exact bps,
  plus a documented weight *suggestion* (never applied
  automatically). Bulk votes import from CSV/JSON-lines with the
  same row-error semantics as telemetry ingest. Classification
  mutations need the `registry-write` permission group in strict
  mode, bulk import the `import` group.
- **Preservation and fixity**: a policy states the fixity interval,
  media refresh age, and copies required; products are assigned
  explicitly. Every archived product holds one `primary` copy at its
  archive location (backfilled for products archived before migration
  16); `replica`/`offsite` copies charge their own location's
  capacity in full, so `used_bytes` is always primary bytes plus
  non-primary copy bytes. `preservation compliance` **exits 1** while
  an assigned product is under-replicated or (when at least two
  copies are required) has no offsite copy; unassigned archived
  products are listed separately. `fixity audit` checks due copies —
  metadata-only against the copy snapshot by default, or hashing real
  files under `--root` (missing file = `missing`) — and **exits 1**
  on any mismatch/missing. `media-migration plan|execute` moves every
  copy off an aging location in persisted batches, segregated
  (executor != planner) and resumable after a capacity failure.
- **Facilities** (migration 17): enclosures (`dome`/`roll-off`/
  `clamshell`/`open-air`) belong to a site and optionally one telescope
  there, with slew rate in exact milli-degrees per second. Shutter
  state and active fault derive from the append-only event log
  (`open`/`close`/`rotate`/`fault`/`cleared`, recorded in time order);
  opening is refused while the enclosure is not operational, a fault
  is active, a safety interlock covering its site or telescope is
  engaged, or conditions at the event instant are unsafe (unknown
  conditions are flagged, not blocking), while closing is never gated
  and rotating requires an open shutter and reports a shortest-arc
  slew estimate in ceiling seconds. Power systems
  (`grid`/`generator`/`ups`/`solar`/`battery`) carry exact watt
  capacity; readings (load watts, voltage tenths, frequency
  milli-hertz) may exceed capacity — `power load` reports floored
  load basis points and headroom per system from its latest reading
  and **exits 1** while any system is overloaded. Outages record
  cause, affected systems, and duration, with interrupted runs derived
  by overlap. Cooling systems scope to exactly one site or instrument
  with setpoint/tolerance in exact tenths; `cooling deviation`
  reports deviation, out-of-band readings, and a documented
  sampling-interval out-of-band-minutes estimate, **exiting 1** while
  any reading in range is out of band. Network links carry provider
  and exact megabit bandwidth; checks record ok/failed with latency
  milli-milliseconds, packet-loss bps, and throughput, `network sla`
  reports floored availability bps (**exit 1** below target or with
  no checks), and `network transfer`/`transfer-queue` estimate exact
  ceiling seconds for a byte count, a product, or a sequential
  archive-replication queue. `facility readiness --site` composes
  enclosure state, interlocks, conditions, power headroom, cooling
  deviation, network SLA over the trailing 30 days, and ongoing
  outages into ready/not-ready with named reasons and warnings,
  **exiting 1** while not ready; `facility report` does every site.
  Enclosure mutations need the `safety` permission group in strict
  mode, the rest `registry-write`.
- **Optics and image quality** (migration 18): mirrors belong to a
  telescope with a role (`primary`/`secondary`/`tertiary`/`fold`),
  exact milli-metre diameter, substrate, and coating
  (`aluminium`/`silver`/`gold`/`protected-silver`/`dielectric`) with
  its coated-on date and measured fresh reflectivity in basis points.
  Status (`installed`/`stored`/`in-coating`/`retired`) moves only
  through the append-only event log (`install`/`remove`/`coat`/
  `clean`/`inspect`, in time order): one installed mirror per
  telescope and role (a conflict naming the holder, backed by a
  partial unique index), coating requires a removed mirror and
  completes with the new coating and measured reflectivity, and
  retirement refuses an installed mirror. Predicted reflectivity
  subtracts the coating type's declared linear degradation (basis
  points per calendar month, pro-rated by the exact fraction of the
  month elapsed, loss floored); `mirror predict` gives the prediction
  and exact recoat due date, and `mirror recoat-due` **exits 1**
  while any installed/stored mirror is predicted below threshold
  (default 8500 bps, optional horizon); `mirror train` reports a
  telescope's installed optic train — combined reflectivity as the
  exact floored product of predictions, weakest mirror named —
  **exiting 1** with no installed primary or any installed mirror
  below threshold. Cleanings record method
  (`co2-snow`/`wet-wash`/`contact`), measured before/after
  reflectivity, computed gain (negative gains are recorded honestly),
  and an optional staff operator; a result above the coating's
  declared fresh cap is refused; `cleaning effectiveness` ranks
  mirrors by mean measured cleaning gain, worst first, with method
  mix and last cleaning. Image-quality readings scope to a
  site and optional telescope with seeing, ellipticity, sky
  brightness, and extinction in exact milli-units from a declared
  source (`dimm`/`monitor`/`science-frame`/`manual`), optionally
  linked to the environmental reading at the same instant;
  `iq summary` reports a noon-to-noon night's median/p10/p90 seeing
  as exact nearest-rank order statistics, floored fractions below
  seeing thresholds, and the seeing/wind Pearson correlation from
  exact integer sums, **exiting 1** while the night is empty or over
  a declared median ceiling; `iq nights` trends per-night medians
  over a range with a median of nightly medians, **exiting 1**
  while the range holds no readings. Throughput measurements (one per
  instrument, filter, and date) carry throughput bps, zeropoint, and
  extinction; recording and `throughput trend` report drift against
  the previous measurement, **exiting 1** while any decline exceeds
  tolerance. `throughput exposure` solves the documented SNR model
  (signal from magnitude, extinction, and measured throughput; sky
  rate from sky brightness and pixel scale; detector read/dark noise
  and full well from a characterisation) for the ceiling whole
  seconds a target SNR needs, refusing unreachable or saturating
  targets. Optics mutations need `registry-write` in strict mode.
- **Publications and impact** (migration 19): a publication has a
  kind (`journal-article`/`conference-proceeding`/`preprint`/`thesis`/
  `book-chapter`/`report`), venue text, year, and shape-validated,
  unique-when-present DOI and arXiv identifiers. Status walks
  `draft -> submitted -> in-review -> accepted -> published` (with
  `rejected`/`withdrawn` branches, resubmission, and return to draft),
  stamping a date at every stage; stage dates may not run backwards.
  Authorship is an ordered byline of registered investigators or
  external names — unique order, multiple corresponding authors
  recorded as declared, affiliation defaulting to the investigator's
  institution — reordered atomically by author id. Citation counts
  move only through dated snapshots naming their source; a falling
  count needs a correction reason. Publications link many-to-many to
  proposals, products, releases, and grants; `publication
  acknowledgement` renders deterministic text from those links (a
  custom template may use `{proposals}`, `{grants}`, `{facilities}`,
  `{telescopes}`, `{publication}`, `{title}`) and **exits 1** while
  proposal, grant, or facility links are missing. `publication
  impact` counts distinct accepted/published papers and citations per
  cycle, PI institution, and telescope (through awarded allocations),
  with exact doubled medians and floored basis-point shares of
  accepted proposals carrying a publication; `publication
  time-to-publication` measures whole calendar months from earliest
  award to publication; `publication unpublished` **exits 1** while
  awarded allocations older than the horizon (default 36 months) have
  no accepted/published paper. `bibliography export` renders
  accepted/published work as BibTeX sorted by author/year/title with
  deterministic escaping (Unicode written as UTF-8); `bibliography
  import` parses the documented BibTeX subset (nested braces, quoted
  values, `@string` macros, concatenation) under the bulk contract —
  rollback by default, `--skip-invalid` partial, `--dry-run`
  validation — refusing duplicate keys and DOIs per entry and
  **exiting 1** on any failure. Publication mutations need
  `registry-write` in strict mode; bibliography import needs `import`.
- **Virtual Observatory data access** (migration 21): `vo tables`
  lists the declared catalogue — `targets`, `exposures`, `products`,
  `publications`, `subjects`, `telescopes`, `sites` — with column
  specs (datatype, unit, UCD-like tag) via `vo columns`. Only public
  data is exposed, enforced in the query layer on every read:
  validated/archived products whose proprietary embargo has passed
  (judged `--as-of` a date, default today UTC; the embargo covers
  `proprietary_until` inclusively), exposures and classification
  subjects only through a public product, publications only once
  published, targets only while active, facilities only while not
  decommissioned. Internal columns (product file paths and
  checksums, subject gold answers, hourly rates) are absent from
  the catalogue, so no query can select them. `vo cone --ra --dec
  --radius-deg` searches active targets with an SQL bounding box
  (RA wrap and polar caps handled) plus exact separation
  post-filter, sorted nearest-first and paged against a total;
  subjects carry no position, so targets are the cone-searchable
  catalogue. `vo query` runs a documented ADQL subset —
  `SELECT [TOP n] columns|* FROM table [WHERE ...] [ORDER BY ...]
  [LIMIT n]` with comparisons, `IN`, `LIKE`, `BETWEEN`, `IS NULL`,
  `AND`/`OR`/`NOT`, parentheses, and
  `CONTAINS(POINT('ICRS', ra_deg, dec_deg), CIRCLE('ICRS', ra, dec,
  radius))` — parsed by a pure tokenizer/recursive-descent parser
  and compiled to parameterised SQL over allowlisted identifiers
  with every value bound, executed read-only (`PRAGMA query_only`).
  Joins, subqueries, grouping, functions, and arithmetic are
  refused as `adql_unsupported` naming the construct; malformed
  subset syntax is `adql_parse_error` with the character position.
  Results cap at `--max-rows` (default 1000, maximum 10000);
  truncation is reported and **exits 1**, never silent. Cone and
  query results export as VOTable XML (documented subset: `TABLE`,
  `FIELD` with datatype/unit/UCD, `TR`/`TD`, escaped, nulls empty),
  CSV, or JSON via `--format`, or atomically to `--output` at
  `0600`. Saved queries (`vo save-query|list-queries|show-query|
  update-query|delete-query|run-saved`) are validated at save time,
  carry an owner actor and a `public`/`private` sharing flag
  (private queries are visible only to their owner, in strict and
  non-strict mode alike; anonymous readers see public ones), and
  record run count and last run — running one is an audited
  mutation, so it needs an actor (`registry-write` in strict mode).
  Health and metrics carry a `vo` summary (saved queries, public
  saved queries, recorded runs). There is no TAP/HTTP service:
  this is the catalogue, query language, and export layer a TAP
  endpoint would sit on, driven from the CLI.
- **Exoplanet programs** (migration 22): a planet candidate
  (`candidate create|show|list|status|update`) attaches a periodic
  signal to a catalogue target with a discovery-method vocabulary
  and a `candidate -> confirmed/false-positive -> retired`
  lifecycle. Period and epoch are exact integer micro-days (the
  epoch a BJD-like Julian day count treated as UTC — no
  barycentric or TDB correction is applied, and payloads say so),
  duration whole minutes, depth whole ppm. `transit predict`
  lists centres/ingress/egress for a date range in exact integer
  arithmetic (negative cycles included), with one-sigma padding
  that grows as `sqrt(epoch_sigma^2 + (cycle*period_sigma)^2)`;
  `transit observable --site` intersects each window with
  astronomical darkness and a target-altitude limit and ranks by
  floored coverage basis points. Observed centres
  (`transit record|show|list`, run and observer recorded) feed
  `transit oc` residuals against the current ephemeris and an
  exact-rational least-squares refinement (`transit refine`);
  `transit apply-refinement` appends a new ephemeris version
  (`transit ephemeris`) and moves the candidate atomically, old
  versions preserved — period/epoch never change by generic
  update. Radial velocities (`rv record|show|list`) are exact
  milli-m/s from a validated spectrograph, optionally linked to a
  candidate and exposure of the same target/instrument;
  `rv periodogram` is a generalised (floating-mean, weighted)
  Lomb-Scargle over a declared, capped frequency grid with top
  peaks and an honestly approximate false-alarm figure, and
  `rv phase` folds into exact bins with exact means.
  `candidate priority --site --instrument` ranks
  candidate/confirmed planets by a declared score (next-window
  coverage, depth SNR from the throughput/exposure model
  saturating at SNR 10, and a status term favouring unconfirmed
  candidates), exiting 1 while any candidate lacks an observable
  window or an SNR estimate. Health and metrics carry an
  `exoplanets` summary: candidates by status, transit/RV totals,
  ephemeris versions, and transit centres in the next seven days
  observable from at least one non-decommissioned site.
- **Spectroscopy** (migration 23): arc lamps (`lamp
  create|show|list|status|update`) belong to one spectrograph for
  life, with type vocabulary `ThAr|Ne|Ar|Xe|HgCd|He`, rated
  lifetime hours, and usage accumulated in exact minutes from a
  manual log (`lamp usage-record|usage-list`, optionally tied to
  an exposure of the same instrument; usage is never inferred
  from shutter time). Payloads report remaining minutes, used
  basis points, and near-lifetime (at or past 90% of rating)
  flags; usage may exceed the rating and reports
  `over_lifetime` rather than refusing. The line catalogue
  (`lamp line-add|line-show|line-list|line-update|line-delete`)
  holds custom lines beside seeded reference lines (`lamp
  seed-lines`, idempotent; `lamp catalogue` shows the declared
  data): standard air wavelengths in exact milli-angstrom with
  approximate relative intensities, planning-grade — verify
  against the manufacturer's atlas before publishing a solution
  that cites them. Reference rows are immutable once seeded.
  Wavelength solutions (`wavesol create|fit|show|list|status|
  update|activate|active`) are polynomials in pixel position
  with coefficients in integer nano-units of a milli-angstrom
  (`wavelength_mA = sum(coeff_nano[i] * pixel**i) / 1e9`),
  degree 1-3, fitted by exact rational least squares over
  `--match PIXEL_MILLI:WAVELENGTH_MILLI` or
  `--match PIXEL_MILLI@LINE_ID` pairs (cited lines snapshot
  wavelength/species and must match the lamp type). Stored RMS
  and per-match residuals (`wavesol matches`) describe the
  rounded coefficients actually kept; non-monotonic fits are
  refused. Exactly one solution is active per
  instrument/configuration — activation supersedes the
  incumbent atomically and rollback is re-activation.
  `wavesol apply|inverse` convert pixel/wavelength exactly
  (extrapolation refused unless `--allow-extrapolation`, then
  flagged); `wavesol drift` compares a candidate against the
  active solution at reference pixels and exits 1 beyond
  tolerance. Spectral features (`feature record|show|list|
  update|delete`) record observed/rest wavelengths, kind,
  element, signed equivalent width, FWHM, and SNR in exact
  milli-units against a target and/or product; redshift
  (micro-units) and non-relativistic Doppler velocity
  (`v = c * delta / rest`, exact SI c, stated in payloads) are
  derived at record time. `feature identify` ranks catalogue
  candidates (lamp lines plus declared astrophysical rest
  lines) within tolerance, optionally at an assumed redshift;
  `feature redshift` estimates a group's median redshift with
  outliers flagged (exit 1 while any stand); `feature doppler`
  and `feature record-rv` report a line's velocity and can
  record it into the RV series under the usual spectrograph
  rules. There is no cross-correlation: Astrovault stores line
  lists, not spectrum arrays. Health and metrics carry a
  `spectroscopy` summary (lamps near/over lifetime, active
  solutions, catalogue lines, features by kind).
- **Photometry and light curves** (migration 24): points
  (`photometry record|show|list|update|ingest`) store exact
  integer milli-magnitudes and uncertainties in declared
  broadband filters (`U|B|V|R|I|g|r|i|z|clear`) on imagers and
  photometers, with `good|suspect|rejected` quality flags, an
  optional exposure link that must match target/instrument/
  filter, and optional airmass. A duplicate target/instant/
  filter/instrument is a conflict; condemned points are flagged
  `rejected`, never deleted. Bulk ingest shares the telemetry
  row-error contract (rollback by default, `--skip-invalid`
  partial, `--dry-run` counts, exit 1 on any failed row).
  Comparison stars (`photometry comp-add|comp-list|comp-update|
  comp-delete`) declare known magnitudes per target and filter;
  `photometry calibrate --night` subtracts the exact median
  comparison offset for that night/instrument/filter
  (`calibrated = raw - offset`, exact fraction reported),
  exiting 1 uncalibrated when no comparison was measured.
  Standard stars (`standard-star create|show|list|status|update`,
  `magnitude-add|magnitude-list|magnitude-update|
  magnitude-delete`) carry catalogue magnitudes under a
  candidate/active/retired trust lifecycle; only active
  standards anchor `standard-star zero-point` (exact median
  offset per night/instrument/filter, exit 1 when none measured)
  and `standard-star extinction` (exact Fraction regression of
  offset against airmass: coefficient, zero-point, RMS).
  Light curves (`lightcurve stats|period|phase|classify`) read
  `good` points in one filter (`--include-suspect` widens,
  `rejected` never): weighted-mean chi-square as an exact
  Fraction, p95-p5 order-statistic amplitude, a documented
  Stetson-like consecutive-pair index, Lomb-Scargle period
  search through the module radial velocities share, exact
  phase folding, and a deterministic classification suggestion
  (`stable|periodic|eclipsing|irregular|insufficient-data`) with
  reason codes, stated as a heuristic in every payload. Eclipse
  minima (`lightcurve eclipse-record|eclipse-list|eclipse-oc|
  eclipse-refine`) keep primary and secondary apart; O-C
  residuals are exact seconds against a stated ephemeris and
  refinement suggests (never applies) a refitted period/epoch
  from the shared exact line fit. Health and metrics carry a
  `photometry` summary (points by quality, comparison stars,
  active standards, eclipse events).
- **Astrometry, positions, and cross-matching** (migration 25):
  solutions (`astrometry create|show|list|update|activate|
  supersede|active`) state a gnomonic (TAN) transform in exact
  integers -- centre micro-arcseconds, reference milli-pixels,
  plate scale milli-arcseconds per pixel, rotation
  milli-degrees, RMS, matched stars -- citing an exposure, a
  product, both (which must agree), or neither. Activation
  supersedes the incumbent for the same exposure/product in
  the same transaction (partial unique indexes back the
  promise), refuses fewer than three matched stars, and
  rollback is re-activation; evidence fields freeze once a
  solution leaves draft. `astrometry pixel-to-sky|sky-to-pixel|
  footprint` read any solution (status stated in the payload),
  refuse positions behind the tangent plane, and report
  corners, image centre, and spherical beside planar area.
  There are no distortion terms: the RMS is how an operator
  judges whether the linear model was honest. Position
  measurements (`position record|show|list|update`) store
  absolute micro-arcsecond positions at exact decimal epochs
  (micro-years), arriving as absolute coordinates or east/north
  offsets from the target's nominal position (east is
  delta-alpha cos dec), with method vocabulary, uncertainty,
  and good/suspect/rejected quality. `position pm-fit` is an
  unweighted exact-rational line per coordinate (mu-alpha-star
  and mu-delta in milli-arcseconds per year beside exact
  fractions, residual significance, outliers beyond 3x stated
  uncertainty exiting 1, nothing rejected); `position predict`
  evaluates it at an epoch, flagging extrapolation.
  `position parallax-fit` fits intercept, proper motion, and
  parallax per coordinate exactly over quantised annual
  factors from a circular-orbit Earth opposite the approximate
  Sun -- no eccentricity, aberration, or light-time, stated in
  the payload -- and reports both coordinates' parallaxes,
  their mean and disagreement, and exact-rational distance
  with distance modulus; a non-positive parallax is reported
  with distance null and exit 1. `position distance` converts
  a stated parallax to parsecs, light-years, modulus, and
  absolute magnitude. `astrometry convert` moves positions
  between equatorial, galactic (J2000 Hipparcos matrix), and
  mean ecliptic frames; `astrometry precess` applies IAU 1976
  mean precession between epochs (no nutation or proper
  motion). `crossmatch targets|nearest` matches target lists
  or catalogues by great-circle separation -- RA-wrap and pole
  safe -- marking the nearest candidate, listing ambiguous
  multiple matches (exit 1 while they stand) and unmatched
  entries on both sides. Health and metrics carry an
  `astrometry` summary (solutions by status, measurements by
  quality, measured targets).
- **Minor planets and occultations** (migration 26): the
  catalogue (`minor-planet create|show|list|status|update`)
  stores Keplerian elements in exact integers -- semi-major
  axis milli-AU, eccentricity micro, inclination/node/
  perihelion/mean-anomaly milli-degrees at a micro-year
  epoch, absolute magnitude H milli -- each arriving as
  decimal text or exact units, corrected as a set or not at
  all, with a numbered/unnumbered/lost lifecycle.
  `minor-planet position` propagates the elements (Newton
  Kepler solver, eccentricity refused at 0.9 and beyond)
  against a circular 1 AU Earth opposite the approximate
  Sun: geocentric RA/Dec, distance, elongation, phase angle,
  motion arcsec/hour, and predicted magnitude
  `H + 5*log10(r*delta)` with no phase function, the
  approximation stated in every payload. `minor-planet
  ephemeris` states positions over a date range at a step,
  judges observability from a named site by the same
  darkness/altitude geometry as fixed targets, and searches
  the range for opposition/conjunction; a lost object (or
  no observable row from the site) exits 1. Occultations
  (`occultation create|show|list|status|update`) record
  externally predicted events -- minor planet, star target,
  predicted instant to exact seconds, shadow width km,
  shadow velocity, probability basis points -- corrected
  only while predicted. Station reports (`occultation
  report|report-show|reports|report-update`) state
  positive disappearance/reappearance to exact seconds,
  with duration and chord length derived exactly (chord
  milli-km = duration seconds x shadow velocity milli-km/s;
  a chord exceeding the shadow width by more than a tenth
  is refused), or a negative with no times; a positive
  report moves a predicted event to observed, missed is
  never inferred from negatives, and cancelled events take
  no reports. `occultation chord-fit` fits an algebraic
  (Kasa) circle to positive chord endpoints in the shadow
  plane -- circular limb, straight shadow motion, offsets
  as reported -- stating centre, diameter, and residual
  RMS, flagging negative stations inside the fitted circle,
  and exiting 1 while fewer than two chords stand or
  negatives conflict. Health and metrics carry a
  `minor_planets` summary (planets and events by status,
  reports by outcome). These records do not travel in
  import/export bundles; backup/restore is the full-fidelity
  path.
- **Alert streams and microlensing** (migration 27): a stream
  (`alert-stream create|show|list|status|update`) declares one
  feed -- source (survey/broker/manual/satellite), format
  (json-lines/csv), dedupe window hours and radius arcseconds,
  and filter rules (minimum score basis points, magnitude
  window, minimum absolute galactic latitude via the J2000
  frame transform, declination window) -- with an optional
  auto-promote instruction. Packets (`alert record|ingest|
  packet-show|packet-list|triage|promote|reject`, joining the
  telemetry `alert` group) are stored every time, duplicates
  included: same external id on one stream, or position-plus-
  time inside the receiving stream's radius/window of a live
  packet, marks a duplicate pointing at the original. The raw
  payload is SHA-256 hashed in full and stored truncated.
  Triage evaluates the declared rules in fixed order and
  stores reason codes; auto-promote turns a passing packet
  into a transient event (`alert-<packet id>`) in the ingest
  transaction and rejects a failing one with its reasons,
  while manual triage/promote re-evaluate against current
  rules. Bulk ingest shares the row-error contract and counts
  duplicates/promoted/rejected instead of failing on them.
  Microlensing events (`microlensing create|show|list|status|
  update`) state the point-lens point-source model in exact
  integers -- t0 micro-days MJD, u0 micro-units, tE milli-days,
  source milli-magnitude, blend basis points of baseline flux
  -- with optional target/transient/alert-packet links.
  `microlensing predict` gives magnification and magnitude at
  an instant (exit 1 for a false-alarm), `threshold` inverts
  the model analytically for magnitude crossing times (exit 1
  when never or always crossed), `observe|observations|unlink`
  link photometry points into the light curve, `residuals`
  reports exact-rational chi-square with five-sigma anomaly
  flags (exit 1 while anomalies stand), and `refit` runs a
  deterministic bounded grid-plus-refine search over t0/u0/tE,
  applying only with `--apply`. `microlensing priority` ranks
  live events by a documented 0..1000 score and `followup`
  promotes one to an ordinary ToO follow-up request, creating
  and linking a transient when the event has none. Health and
  metrics carry a `microlensing` summary (streams, packets,
  and events by status). These records do not travel in
  import/export bundles; backup/restore is the full-fidelity
  path.
- **Radio interferometry** (migration 28): antennas
  (`antenna create|show|list|status|update`) declare a site,
  diameter in milli-metres, mount (alt-az/equatorial/transit/
  fixed), an operational/maintenance/offline lifecycle, and a
  surveyed east/north/up position in milli-metres in the common
  local frame their arrays use. Arrays (`array create|show|
  list|status|update|add-antenna|remove-antenna|members`)
  derive member and baseline counts (`n(n-1)/2`) and baseline
  length extremes from membership and positions; `array
  baselines` lists every pair's exact ENU difference, squared
  length, and rounded length. `array uv-coverage` rotates
  operational baselines into the sky plane at a stated
  declination, frequency (milli-MHz), and hour-angle
  range/step -- snapshot for one sample, synthesis for several
  -- reporting uv points including conjugates, maximum uv
  radius in wavelengths, the synthesised-beam approximation
  `206265/max_uv` arcseconds, and a deterministic grid
  filling factor in basis points (exit 1 without two
  operational antennas). Latitude comes from the single member
  site or an explicit statement for multi-site arrays; the
  approximation (geometric uv, no precession or
  Earth-orientation correction, beam as diffraction scale not
  a fitted PSF) is named in every payload. Radio observations
  (`radio create|show|list|status|update`) declare array,
  target, centre frequency and bandwidth in milli-MHz,
  integration minutes inside a UTC window, an optional run
  link and SEFD, with exact band edges and radiometer rms
  when an SEFD is stated. `radio sensitivity` is the
  radiometer calculator (`SEFD / sqrt(n_pol * bandwidth *
  integration)`, micro-Jy out, required integration for a
  target rms by exact inversion); `radio line` gives
  redshift, radio-convention velocity, and channel velocity
  resolution. RFI events (`radio rfi-record|rfi-show|rfi-list|
  rfi-mitigate|rfi-reopen`) record site and/or array, window,
  frequency range, strength in tenths of a decibel, and source;
  `radio rfi-check` flags observations overlapping open RFI in
  time (half-open) and frequency (closed, exact doubled
  milli-MHz), exiting 1 while any flag stands. Health and
  metrics carry a `radio` summary (antennas, arrays,
  observations, and RFI by status). These records do not
  travel in import/export bundles; backup/restore is the
  full-fidelity path.
- **Adaptive optics and laser guide stars** (migration 29):
  AO systems (`ao create|show|list|status|update|summary`)
  declare a telescope, an optional instrument that must
  currently be mounted on that telescope, deformable-mirror
  actuator count, wavefront-sensor kind
  (shack-hartmann/pyramid/curvature), loop rate in whole
  hertz, and the operational/maintenance/offline lifecycle.
  Performance rows (`ao performance-record|performance-show|
  performance-list`) record Strehl in basis points, residual
  rms in nanometres, seeing in milli-arcseconds, guide-star
  magnitude in milli-magnitudes, loop-closed, and the science
  wavelength when stated; a stated wavelength adds the
  Maréchal prediction `exp(-(2*pi*sigma/lambda)^2)`, the
  measured-minus-predicted delta, and a reliability flag
  (reliable while residual is at most a fifth of the
  wavelength -- an approximation boundary, named in every
  payload, not a cliff). Calculators `ao predict`, `ao
  required-residual` (analytic inverse, floored so it never
  promises a target the arithmetic does not deliver), and
  `ao fitting` (fitting error scaling as actuators to the
  -5/12 power at fixed pupil and Fried parameter) are reads
  with the same bounds. Sessions (`ao session-create|
  session-show|session-list|session-end|session-cancel`)
  link a system, an optional run on the same telescope, and a
  guide star whose kind is stated explicitly (natural, laser,
  or none); same-system sessions cannot overlap, adjacency is
  legal, and aggregates derive from performance rows in the
  half-open window: exact counts and totals, half-even mean
  Strehl and residual, floored loop-closure basis points, and
  null means for empty windows. Error budgets (`ao
  budget-create|budget-show|budget-list|budget-status|
  budget-update|budget-compare`) declare fitting, temporal,
  measurement, aliasing, and anisoplanatism terms in
  nanometres; the total is the root-sum-square rounded to the
  nearest nanometre by exact integer comparison (terms
  assumed independent), the dominant term carries its share
  of total variance in floored basis points, and comparison
  against a stated or latest measured residual exits 1 while
  over budget or unmeasured. Guide stars (`guide-star
  create|show|list|status|update`) are one registry with two
  kinds: natural stars link a catalogue target (one per
  target) and state magnitude; laser stars link an AO system
  and state power in tenths of a watt and wavelength in
  nanometres (589 nm sodium default); kind-specific fields
  for the other kind are refused, and kind and links never
  update. Laser safety (`laser shutter-open|shutter-close|
  shutter-events`, `laser avoidance-create|avoidance-show|
  avoidance-list|avoidance-cancel`, `laser
  propagation-create|propagation-show|propagation-list|
  propagation-approve|propagate|propagation-cancel|check|
  log`) records alternating shutter events (state derives
  from the latest event, default closed), site aircraft
  avoidance windows with required reasons, and propagation
  sessions whose requester cannot approve them. Planning is
  ungated; propagation is gated once, against the session
  window, and refused with every blocker stated: laser or AO
  system not operational, shutter closed, each overlapping
  active avoidance window, each engaged safety interlock
  covering site, telescope, or instrument, and unsafe
  environmental conditions at session start. Unknown
  conditions warn in the payload but do not block, matching
  run starts and enclosure opening. `laser check` reports
  the same gate without propagating (exit 1 while blocked);
  completed propagations accumulate exact minutes in the log
  and on the guide-star detail view. Health and metrics
  carry an `ao` summary (systems, guide stars, sessions,
  budgets, propagations, and minutes by status). These
  records do not travel in import/export bundles;
  backup/restore is the full-fidelity path.
- **Multi-messenger gravitational-wave follow-up** (migration 30):
  Events (`gw create|show|list|status|update|summary`) declare an
  external alert identifier (unique), detection instant,
  false-alarm rate in micro-events per year, network SNR in
  milli-units, luminosity distance and uncertainty in
  milli-megaparsecs, classification probabilities
  (bbh/bns/nsbh/terrestrial) and has-remnant probability in basis
  points -- the classification sum may fall short of 10000, and
  the residual is reported as unclassified rather than spread --
  and localisation area in tenths of a square degree. Sky-map
  tiles (`skymap create|show|list|status|update`) state a centre
  in exact micro-arcseconds, radius in tenths of a degree, and
  probability in basis points; active tiles for one event may not
  claim more than 10000 between them, and superseded tiles claim
  nothing. `skymap coverage` ranks active tiles by probability
  and states the exact 50/90 percent credible regions (exit 1
  while the 90 percent region cannot be stated); `skymap plan`
  greedily points a telescope field of view at observable tiles
  in probability-density order -- darkness and minimum-altitude
  filtered at the stated instant -- reporting plan blocks,
  covered probability, and the uncovered remainder (exit 1 below
  target). Counterpart candidates (`counterpart
  create|show|list|status|update|vet`) link a target and/or a
  transient, with offset, magnitude, host galaxy and distance,
  distance tolerance, and fading rate; the vetting checklist
  (coincident time, host-distance consistency, fading) and the
  0..1000 score derive at read time from documented tiers (exit
  1 while rejected or below 500). Campaigns (`gw
  campaign-create|campaign-show|campaign-list|campaign-status|
  campaign-update|campaign-assign|campaign-unassign|
  campaign-telescopes|campaign-link-run|campaign-runs|
  campaign-coverage`) assign telescopes and link observing runs,
  optionally naming the tile pointed at and the follow-up request
  that produced the run; coverage sums distinct tiles covered by
  completed runs (named tile, or tiles centred within their own
  radius of a planned run target -- the documented
  approximation) and latency measures detection to first
  started/completed run (exit 1 below the campaign target).
  Health and metrics carry a `gw` summary (events, tiles,
  candidates, and campaigns by status). These records do not
  travel in import/export bundles; backup/restore is the
  full-fidelity path.
- **Audit trail**: every mutation records actor, action, entity, and detail
  in the same transaction as the change itself. Read it with
  `astrovault audit list` (`--actor-filter`, `--entity`, `--entity-id`,
  `--since`, `--until`).
- **Health, metrics, and errors**: `astrovault health` verifies the database
  (`integrity_check`, `foreign_key_check`, schema currency, journal mode),
  exits 1 with status `degraded` when a check fails, and carries an
  `observability` block (error events in the last 24 hours and in total,
  pending notifications, queued jobs, open alerts, and the resolved log
  configuration — recorded errors are informational and do not degrade
  database health). `astrovault metrics` reports counts by status for the
  main entities as text or JSON (`--format json`); `--format prometheus`
  renders deterministic Prometheus text exposition (HELP/TYPE, entity and
  summary gauges, audit-action and error-code counters, no histograms —
  a CLI measures no request latencies worth bucketing), and `--output
  PATH` writes any format atomically at `0600`. There is no HTTP server
  or exporter: scrape by running it from cron into a textfile-collector
  directory. Typed errors and unexpected exceptions are recorded in a
  local `error_events` ledger (schema migration 20: time, correlation
  id, command, error code, exit code, message truncated to 500
  characters, actor when known); `errors list|show|summary` read it
  (grouped by code and exit code) and `errors prune
  --older-than-days N` deletes past a retention horizon, audited, with
  the deleted count. Unexpected exceptions print `internal_error` and
  exit 2, with a traceback only under `--debug`; recording is
  best-effort and never masks the original error. Both health and
  metrics include a
  `staffing` summary (active shifts, open handovers, pending swaps,
  on-call now, understaffed sites today), a `safety` summary (open incidents, engaged interlocks, active/planned
  maintenance windows), a `billing` summary (open programs,
  outstanding invoice cents, overdue invoices, total credit minutes),
  and a `pipeline` summary (queued/running/failed/blocked jobs,
  pending/failed/suppressed notifications, active configs), a `tac`
  summary, an `engineering` summary (open/acknowledged/critical
  alerts, stale telemetry channels, active pointing models, accepted
  detector characterisations), and a `surveys` summary (active survey
  fields/programs, scheduled visits, open transients, pending/approved/
  expired follow-ups), and a `funding` summary (active grants, budget
  remaining cents, overdue milestones, pending expenditures, active
  agreements, unverified in-kind cents), and a `releases` summary
  (published/frozen releases, release items, active classification
  projects, consensus/retired/expert-resolved subjects, pending
  classifications), and a `preservation` summary (active policies,
  copies by fixity status, under-replicated/offsite-less products,
  open/failed media migrations), and a `facilities` summary
  (operational/fault enclosures, open shutters, overloaded power
  systems, ongoing outages, out-of-band cooling, fault links), and
  an `optics` summary (mirrors by status, recoat-due mirrors,
  median seeing of the latest night with IQ readings), and a
  `publications` summary (published count, citations total, authors,
  snapshots, links), and a `vo` summary (saved queries, public saved
  queries, recorded runs),
  informational in health — neither degrades database health.

## Commands

| Group | Commands |
| --- | --- |
| `site` | `create`, `show`, `brief` (exit 1 if attention needed), `list`, `status` |
| `telescope`, `institution`, `investigator`, `cycle` | `create`, `show`, `list`, `status` |
| `instrument` | `create`, `show`, `list`, `mount`, `unmount`, `maintenance`, `status` |
| `proposal` | `create` (constraint/`--program` flags), `show`, `list`, `submit`, `withdraw`, `decide` (`--panel` consumes a recommendation), `link-program`, `add-co-investigator`, `list-co-investigators`, `constraints`, `set-constraints` |
| `review` | `add`, `list` |
| `allocation` | `award` (`--charge-credits`, `--allow-unfunded`), `list`, `decline`, `expire` |
| `target` | `create`, `show`, `list`, `status` |
| `run` | `create` (`--enforce-visibility`), `show`, `list`, `start`, `complete`, `cancel`, `weather-lost`, `add-target` (`--enforce-visibility`), `remove-target`, `list-targets`, `reorder-targets`, `mark-target`, `check-visibility` (exit 1 on violations), `schedule` |
| `calibration-plan` | `create`, `show`, `list`, `status`, `coverage` (exit 1 on deficit) |
| `calibration-frame` | `record`, `show`, `list`, `accept`, `reject` |
| `exposure` | `create`, `show`, `list`, `capture`, `fail` |
| `product` | `create`, `show`, `list`, `validate`, `withdraw`, `lineage`, `access` (exit 1 while embargoed) |
| `archive` | `location-create`, `location-show`, `location-list`, `location-status`, `add`, `search`, `embargo`, `verify` (exit 1 on problems) |
| `maintenance` | `create` (exit 1 if booked runs affected), `show`, `list`, `status`, `due` (exit 1 if overdue), `set-interval` |
| `interlock` | `engage`, `release` (segregated), `show`, `list` |
| `incident` | `create`, `show`, `list`, `status`, `escalate`, `assign` |
| `conditions` | `add`, `list`, `latest`, `thresholds`, `set-thresholds`, `evaluate` (exit 1 unless safe) |
| `program` | `create`, `show`, `list`, `status`, `report` |
| `booking` | `create` (`--waitlist`), `show`, `list`, `cancel` (promotes waitlist), `check-in`, `no-show` |
| `credits` | `open`, `show`, `list`, `transact`, `ledger`, `verify` (exit 1 on mismatch) |
| `invoice` | `create`, `show`, `list`, `add-line`, `lines`, `issue`, `void`, `pay`, `payments`, `overdue` (exit 1 if any), `verify` (exit 1 on problems) |
| `actor` | `create`, `show`, `list`, `status`, `role` |
| `backup` | `create`, `list`, `info`, `restore` |
| `audit` | `list` (`--since`, `--until`) |
| `report` | `utilisation`, `proposals`, `archive`, `billing`, `safety`, `observers`, `catalogue` |
| `astro` | `lst`, `altaz`, `separation`, `twilight`, `moon` |
| `visibility` | `target` |
| `schedule` | `suggest` (exit 1 while candidates unscheduled), `apply` |
| `staff` | `create`, `show`, `list`, `status`, `certify`, `certifications`, `expiring` (exit 1 if any expired), `matrix` |
| `shift` | `create`, `show`, `list`, `status`, `set-requirement`, `requirements`, `coverage`/`coverage-range` (exit 1 if understaffed), `check` (exit 1 if refused), `available` (exit 1 if nobody), `workload`, `plan`/`apply-plan` (exit 1 if unfilled), `calendar` |
| `swap` | `request`, `approve`/`reject` (segregated), `cancel`, `show`, `list` |
| `oncall` | `at`, `next`, `gaps` (exit 1 while uncovered) |
| `handover` | `create`, `show`, `list`, `digest` (exit 1 over unseen critical), `add-item`, `items`, `acknowledge`, `resolve`, `close` |
| `nightlog` | `add`, `show`, `list` (append-only; no update/delete) |
| `config` | `create`, `show`, `list`, `update` (drafts), `new-version`, `activate` (retires incumbent), `retire`, `active`, `check` (exit 1 if incompatible) |
| `job` | `create` (`--depends-on`), `show`, `list`, `claim`, `claim-next` (exit 1 if none unblocked), `heartbeat`, `succeed`, `fail`, `cancel`, `retry`, `depend`, `undepend`, `dependencies`, `graph` (exit 1 if truncated), `stale` (exit 1 if any) |
| `panel` | `create`, `show`, `list`, `status`, `add-member`, `remove-member`, `members`, `declare-conflict`, `conflicts`, `remove-conflict`, `recommend`, `update-recommendation`, `finalise-recommendation`, `recommendation`, `recommendations` |
| `assignment` | `assign`, `auto-assign` (exit 1 if any proposal short), `show`, `list`, `complete`, `decline` |
| `ltp` | `create`, `show`, `list`, `status`, `progress` |
| `rights` | `set-policy`, `request-extension`, `approve-extension`/`reject-extension` (segregated), `extension`, `extensions`, `releases` |
| `telemetry` | `create`, `show`, `list`, `status`, `record`, `ingest` (exit 1 on row failures), `readings`, `latest`, `aggregate`, `stale` (exit 1 if any) |
| `alert` | `show`, `list`, `acknowledge`, `resolve`, `engage-interlock` (crit only, explicit), `record`, `ingest` (exit 1 on row failures), `packet-show`, `packet-list`, `triage` (exit 1 if rejected), `promote`, `reject` |
| `pointing` | `create`, `show`, `list`, `activate` (supersedes incumbent), `supersede`, `active`, `observe`, `observations`, `report` (exit 1 unless RMS accepted) |
| `focus` | `record`, `list`, `regression` (exact-rational, outliers, prediction) |
| `detector` | `create`, `show`, `list`, `evaluate` (exit 1 unless passing), `accept`, `drift`, `snr` |
| `survey-field` | `create`, `show`, `list`, `status` |
| `survey` | `create`, `show`, `list`, `status`, `generate-visits` (exit 1 on conflicts), `visits`, `visit-show`, `visit-status`, `compliance` (exit 1 while non-compliant) |
| `transient` | `create`, `show`, `list`, `status`, `classify`, `score` |
| `followup` | `create`, `show`, `list` (`--expired-only`), `approve`/`decline` (segregated), `expire`, `schedule` (atomic run creation), `complete`, `interrupt` (safety permission), `report` (exit 1 while expired requests pend) |
| `funding` | `create`, `show`, `list`, `status` (close refused over live grants), `summary` |
| `grant` | `create`, `show`, `list`, `status` (completion gated on milestones, `--override-reason`), `budget-add`, `budget-adjust`, `budget`, `burn-rate` (exit 1 at over-budget risk), `forecast` (exit 1 on forecast overrun), `summary` |
| `expenditure` | `create` (`--period-override-reason`), `show`, `list`, `approve`/`reject` (segregated, cap enforced), `reimburse`, `summary`, `pending` (exit 1 while stale) |
| `agreement` | `create`, `show` (derived expiry), `list`, `status`, `compliance` (exit 1 on shortfall), `summary`, `expiring` (exit 1 in window), `inkind-create`, `inkind-show`, `inkind-list`, `inkind-receive`, `inkind-verify` (segregated) |
| `milestone` | `create`, `show` (derived overdue), `list` (`--overdue-only`), `submit` (evidence required), `accept`, `return`, `overdue` (exit 1 while any stand), `summary` |
| `release` | `create`, `show`, `list`, `add-item`, `remove-item`, `items`, `freeze`, `publish` (exit 1 listing embargoed items), `withdraw`, `manifest`, `verify` (exit 1 on mismatch), `summary` |
| `classify-project` | `create` (`--option` repeated), `show`, `list`, `status`, `add-option` (draft only), `progress` |
| `subject` | `create` (`--gold --gold-answer`), `show`, `list` (`--gold`/`--no-gold`), `consensus`, `expert-queue`, `expert-verdict` (segregated) |
| `classification` | `record`, `list`, `import` (exit 1 on row failures), `stats`, `leaderboard`, `weight-suggestions` |
| `preservation` | `create`, `show`, `list`, `status`, `assign`, `unassign`, `compliance` (exit 1 while non-compliant), `refresh-due` (exit 1 while due locations hold copies) |
| `copy` | `register`, `show`, `list`, `remove` |
| `fixity` | `audit` (exit 1 on mismatch/missing), `show`, `list` |
| `media-migration` | `plan`, `execute` (segregated, resumable; exit 1 if failed part-way), `cancel`, `show`, `list` |
| `enclosure` | `create`, `show`, `list`, `status`, `open` (gated on interlocks/conditions), `close` (never gated), `rotate`, `fault`, `cleared`, `events` |
| `power` | `create`, `show`, `list`, `status`, `reading`, `readings`, `load` (exit 1 while overloaded), `outage-create`, `outage-show`, `outage-list`, `outage-end` |
| `cooling` | `create`, `show`, `list`, `status`, `reading`, `readings`, `deviation` (exit 1 while out of band in range) |
| `network` | `create`, `show`, `list`, `status`, `check`, `checks`, `sla` (exit 1 below target), `transfer`, `transfer-queue` |
| `facility` | `readiness` (exit 1 while not ready), `report` (exit 1 while any site unready) |
| `mirror` | `create`, `show`, `list`, `install`, `remove`, `coat`, `inspect`, `retire`, `events`, `clean`, `cleanings`, `predict`, `train` (exit 1 while weak), `recoat-due` (exit 1 while any due) |
| `cleaning` | `record`, `show`, `list`, `effectiveness` |
| `iq` | `record`, `show`, `list`, `summary` (exit 1 while empty/over ceiling), `nights` (exit 1 while empty) |
| `throughput` | `record`, `show`, `list`, `trend` (exit 1 on decline), `exposure` |
| `publication` | `create`, `show`, `list`, `update`, `status`, `add-author`, `authors`, `update-author`, `remove-author`, `reorder-authors`, `record-citations`, `citations`, `link-proposal`/`unlink-proposal`, `link-product`/`unlink-product`, `link-release`/`unlink-release`, `link-grant`/`unlink-grant`, `links`, `acknowledgement` (exit 1 while links missing), `impact`, `time-to-publication`, `unpublished` (exit 1 while old allocations stand) |
| `bibliography` | `export` (accepted/published BibTeX), `import` (exit 1 on entry failures) |
| `notify` | `enqueue`, `show`, `list`, `dispatch` (dry run unless `--mark-sent`), `fail`, `requeue`, `suppress`, `unsuppress`, `suppressed`, `templates`, `scan-overdue`, `scan-run-reminders` |
| `errors` | `list`, `show`, `summary`, `prune` (audited retention) |
| `vo` | `tables`, `columns`, `cone`, `query` (exit 1 when truncated), `save-query`, `list-queries`, `show-query`, `update-query`, `delete-query`, `run-saved` (exit 1 when truncated) |
| `candidate` | `create`, `show`, `list`, `status`, `update`, `priority` (exit 1 while a candidate lacks a window/SNR) |
| `transit` | `predict` (exit 1 when truncated), `observable` (exit 1 when scan-capped), `record`, `show`, `list`, `oc`, `refine`, `apply-refinement`, `ephemeris` |
| `rv` | `record`, `show`, `list`, `periodogram`, `phase` |
| `lamp` | `create`, `show`, `list`, `status`, `update`, `usage-record`, `usage-list`, `line-add`, `line-show`, `line-list`, `line-update`, `line-delete`, `seed-lines`, `catalogue` |
| `wavesol` | `create`, `fit`, `show`, `list`, `status`, `update`, `activate`, `active`, `apply`, `inverse`, `matches`, `drift` (exit 1 beyond tolerance) |
| `feature` | `record`, `show`, `list`, `update`, `delete`, `identify` (exit 1 when truncated), `redshift` (exit 1 on outliers), `doppler`, `record-rv` |
| `photometry` | `record`, `show`, `list`, `update`, `ingest` (exit 1 on row failures), `comp-add`, `comp-list`, `comp-update`, `comp-delete`, `calibrate` (exit 1 if no comp measured) |
| `lightcurve` | `stats`, `period`, `phase`, `classify`, `eclipse-record`, `eclipse-list`, `eclipse-oc`, `eclipse-refine` |
| `standard-star` | `create`, `show`, `list`, `status`, `update`, `magnitude-add`, `magnitude-list`, `magnitude-update`, `magnitude-delete`, `zero-point` (exit 1 if none measured), `extinction` |
| `astrometry` | `create`, `show`, `list`, `update`, `activate` (supersedes incumbent), `supersede`, `active`, `pixel-to-sky`, `sky-to-pixel`, `footprint`, `convert`, `precess` |
| `position` | `record`, `show`, `list`, `update`, `pm-fit` (exit 1 on outliers), `predict`, `parallax-fit` (exit 1 if not ok), `distance` |
| `crossmatch` | `targets` (exit 1 while ambiguous), `nearest` (exit 1 if none in radius) |
| `minor-planet` | `create`, `show`, `list`, `status`, `update`, `position` (exit 1 if lost), `ephemeris` (exit 1 if lost/unobservable) |
| `occultation` | `create`, `show`, `list`, `status`, `update`, `report`, `report-show`, `reports`, `report-update`, `chord-fit` (exit 1 if not ok) |
| `alert-stream` | `create`, `show`, `list`, `status`, `update` |
| `microlensing` | `create`, `show`, `list`, `status`, `update`, `predict` (exit 1 if false-alarm), `threshold` (exit 1 if never/always), `observe`, `observations`, `unlink`, `residuals` (exit 1 on anomalies), `refit` (exit 1 if it cannot run), `priority`, `followup` |
| `antenna` | `create`, `show`, `list`, `status`, `update` |
| `array` | `create`, `show`, `list`, `status`, `update`, `add-antenna`, `remove-antenna`, `members`, `baselines`, `uv-coverage` (exit 1 without two operational antennas) |
| `radio` | `create`, `show`, `list`, `status`, `update`, `sensitivity`, `line`, `rfi-record`, `rfi-show`, `rfi-list`, `rfi-mitigate`, `rfi-reopen`, `rfi-check` (exit 1 while any observation overlaps RFI) |
| `ao` | `create`, `show`, `list`, `status`, `update`, `summary`, `performance-record`, `performance-show`, `performance-list`, `session-create`, `session-show`, `session-list`, `session-end`, `session-cancel`, `budget-create`, `budget-show`, `budget-list`, `budget-status`, `budget-update`, `budget-compare` (exit 1 while over budget or unmeasured), `predict`, `required-residual`, `fitting` |
| `guide-star` | `create`, `show`, `list`, `status`, `update` |
| `laser` | `shutter-open`, `shutter-close`, `shutter-events`, `avoidance-create`, `avoidance-show`, `avoidance-list`, `avoidance-cancel`, `propagation-create`, `propagation-show`, `propagation-list`, `propagation-approve`, `propagate`, `propagation-cancel`, `check` (exit 1 while blocked), `log` |
| `gw` | `create`, `show`, `list`, `status`, `update`, `summary`, `campaign-create`, `campaign-show`, `campaign-list`, `campaign-status`, `campaign-update`, `campaign-assign`, `campaign-unassign`, `campaign-telescopes`, `campaign-link-run`, `campaign-runs`, `campaign-coverage` (exit 1 below target) |
| `skymap` | `create`, `show`, `list`, `status`, `update`, `coverage` (exit 1 below 90 percent), `plan` (exit 1 below target) |
| `counterpart` | `create`, `show`, `list`, `status`, `update`, `vet` (exit 1 while weak or rejected) |
| (top level) | `health`, `metrics` (`--format json|prometheus`, `--output`), `export`, `import` |

List commands accept `--limit`, `--offset`, `--search`, and `--status`
plus entity-specific filters (for example `proposal list --cycle`).
The full surface — every command, positional, and flag — is in
`docs/command-reference.md`, generated from the parser and guarded by
tests so it cannot drift.

## Errors and exit codes

Failures are typed errors with stable codes, printed to stderr as
`error [code]: message`, or as JSON with `--json`, and recorded in the
local error ledger with the invocation's correlation id (argparse's own
usage errors happen before a command exists and are not recorded). Exit 0
means the command answered, 1 a negative or partial answer (not found,
conflict, invalid state transition), and 2 unusable input or environment
(validation failures, missing actor, unusable database, or an unexpected
`internal_error` — traceback only with `--debug`). Nothing is silently
clamped or defaulted:
invalid coordinates, fractional cents, fractional minutes, unknown statuses, and blank required
fields all fail loudly.

## Development

```bash
uv sync --locked
uv run pytest --cov
uv run ruff check src tests
uv run ruff format --check src tests
uv run mypy src
python tools/duplication.py src tests
```

Python 3.10, 3.11, and 3.12 are supported. The runtime has no third-party
dependencies; development tools are pinned in `uv.lock`.

### Dependency date policy

Every library, direct and transitive, is released December 2024 or earlier.
Version ranges are capped at their last pre-2025 release line,
`[tool.uv] exclude-newer = "2024-12-31"` is set, the lockfile is committed,
and CI installs with `uv sync --locked`. This freeze is deliberate policy;
see `SECURITY.md`.

## Documentation

- `docs/command-reference.md` — every command and flag, generated
  from the parser (`tools/command_reference.py`).
- `docs/architecture.md` — layering, transactions, and schema migrations.
- `docs/operations.md` — running, backing up, and auditing a deployment.
- `SECURITY.md` — actor attribution, database permissions, dependency cap.
- `CONTRIBUTING.md` — how changes are made and checked.
- `CHANGELOG.md` — release history.

## Author

Marwan Othman — [github.com/marwanothman99](https://github.com/marwanothman99)

## Licence

MIT. See `LICENSE`.
