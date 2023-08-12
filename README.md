# Astrovault

Astrovault is a production-quality Python CLI for research observatory network
operations. What exists today: the registry of sites, telescopes, and
instruments a network runs; the institutions and investigators who propose
for time; observing cycles with proposals, co-investigators, peer review
under segregation of duties, and telescope time allocation capped at each
proposal's requested time; catalogue targets with sexagesimal coordinates;
observing runs booked against allocations with telescope, instrument, and
observer conflict detection; night schedule reports; a full audit trail;
verified health and metrics reporting; and opt-in structured JSON logging.
Time is exact throughout: hours enter as decimal text and are stored and
compared as integer minutes, and telescope charging is integer cents.

It is a single-file-database tool: one SQLite database holds the whole
network, every mutation is audited with a required actor, and every command
speaks both human text and JSON with a strict exit-code contract
(0 answered, 1 negative or partial answer, 2 unusable input or environment).

### Roadmap (not yet built)

Planned subsystems, in rough order: calibration, data products and
archive, maintenance and safety, visitor programs, allocation credits and
invoicing, import/export, backup/restore, and reporting. Nothing in this
list exists yet; the sections below describe only shipped behaviour.

## Quick start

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
uv run astrovault run schedule --site cerro-alto --date 2027-03-01
uv run astrovault health
uv run astrovault metrics
uv run astrovault --json site list
```

Global flags (`--db`, `--actor`, `--json`, `--log-json`) come before the
command group. `ASTROVAULT_DB` and `ASTROVAULT_ACTOR` provide defaults; see
`.env.example`. `--log-json` (or `ASTROVAULT_LOG_JSON=1`) emits one JSON log
line per command start/finish on stderr — command, exit code, duration;
never the actor, database path, or record contents.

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
- **Audit trail**: every mutation records actor, action, entity, and detail
  in the same transaction as the change itself. Read it with
  `astrovault audit list`.
- **Health and metrics**: `astrovault health` verifies the database
  (`integrity_check`, `foreign_key_check`, schema currency, journal mode)
  and exits 1 with status `degraded` when a check fails; `astrovault metrics`
  reports counts by status for the main entities.

## Commands

| Group | Commands |
| --- | --- |
| `site`, `telescope`, `institution`, `investigator`, `cycle` | `create`, `show`, `list`, `status` |
| `instrument` | `create`, `show`, `list`, `mount`, `unmount`, `maintenance` |
| `proposal` | `create`, `show`, `list`, `submit`, `withdraw`, `decide`, `add-co-investigator`, `list-co-investigators` |
| `review` | `add`, `list` |
| `allocation` | `award`, `list`, `decline`, `expire` |
| `target` | `create`, `show`, `list`, `status` |
| `run` | `create`, `show`, `list`, `start`, `complete`, `cancel`, `weather-lost`, `add-target`, `remove-target`, `list-targets`, `reorder-targets`, `mark-target`, `schedule` |
| `audit` | `list` |
| (top level) | `health`, `metrics` |

List commands accept `--limit`, `--offset`, `--search`, and `--status`
plus entity-specific filters (for example `proposal list --cycle`).

## Errors and exit codes

Failures are typed errors with stable codes, printed to stderr as
`error [code]: message`, or as JSON with `--json`. Exit 0 means the command
answered, 1 a negative or partial answer (not found, conflict, invalid state
transition), and 2 unusable input or environment (validation failures,
missing actor, unusable database). Nothing is silently clamped or defaulted:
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

- `docs/architecture.md` — layering, transactions, and schema migrations.
- `docs/operations.md` — running, backing up, and auditing a deployment.
- `SECURITY.md` — actor attribution, database permissions, dependency cap.
- `CONTRIBUTING.md` — how changes are made and checked.
- `CHANGELOG.md` — release history.

## Licence

MIT. See `LICENSE`.
