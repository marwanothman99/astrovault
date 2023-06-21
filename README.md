# Astrovault

Astrovault is a production-quality Python CLI for research observatory network
operations. What exists today: the registry of sites, telescopes, and
instruments a network runs; the institutions and investigators who propose
for time; observing cycles with proposals, co-investigators, peer review
under segregation of duties, and telescope time allocation capped at each
proposal's requested hours; a full audit trail; health and metrics
reporting; and opt-in structured JSON logging.

It is a single-file-database tool: one SQLite database holds the whole
network, every mutation is audited with a required actor, and every command
speaks both human text and JSON with a strict exit-code contract
(0 answered, 1 negative or partial answer, 2 unusable input or environment).

### Roadmap (not yet built)

Planned subsystems, in rough order: observing runs with conflict detection,
targets and catalogues, calibration, data products and archive, maintenance
and safety, visitor programs, allocation credits and invoicing,
import/export, backup/restore, and reporting. Nothing in this list exists
yet; the sections below describe only shipped behaviour.

## Quick start

```bash
uv sync --locked
export ASTROVAULT_DB=observatory.db
export ASTROVAULT_ACTOR=ops-lead
uv run astrovault site create cerro-alto --name "Cerro Alto" \
  --latitude -30.2 --longitude -70.7 --elevation-m 2200
uv run astrovault telescope create tel-1 --site cerro-alto --name "Reflector One" \
  --aperture-m 2.2 --focal-ratio 8 --mount equatorial
uv run astrovault instrument create cam-1 --name "Camera One" --kind imager \
  --detector "CCD 4k" --pixel-scale 0.25
uv run astrovault instrument mount cam-1 --telescope tel-1
uv run astrovault institution create astro-inst --name "Astronomy Institute"
uv run astrovault investigator create pi-1 --institution astro-inst \
  --name "Pat Investigator" --email pat@example.org --role principal-investigator
uv run astrovault cycle create cycle-2027a --name 2027A \
  --starts-on 2027-02-01 --ends-on 2027-07-31 \
  --min-reviews 2 --max-requested-hours 100
uv run astrovault cycle status cycle-2027a open
uv run astrovault proposal create prop-1 --cycle cycle-2027a --pi pi-1 \
  --title "Exoplanet transits" --abstract "We observe." \
  --science-category exoplanets --requested-hours 40
uv run astrovault proposal submit prop-1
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
  type. A telescope with mounted instruments cannot be decommissioned.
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
  requested hours per proposal.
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
- **Time allocation** awards telescope hours to accepted proposals only,
  never from a decommissioned telescope, and the awarded total may not
  exceed the requested hours. Declining or expiring an award frees its
  hours.
- **Audit trail**: every mutation records actor, action, entity, and detail
  in the same transaction as the change itself. Read it with
  `astrovault audit list`.
- **Health and metrics**: `astrovault health` reports version, schema version,
  and headline counts; `astrovault metrics` reports counts by status for the
  main entities.

## Commands

| Group | Commands |
| --- | --- |
| `site`, `telescope`, `institution`, `investigator`, `cycle` | `create`, `show`, `list`, `status` |
| `instrument` | `create`, `show`, `list`, `mount`, `unmount`, `maintenance` |
| `proposal` | `create`, `show`, `list`, `submit`, `withdraw`, `decide`, `add-co-investigator`, `list-co-investigators` |
| `review` | `add`, `list` |
| `allocation` | `award`, `list`, `decline`, `expire` |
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
invalid coordinates, fractional cents, unknown statuses, and blank required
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
