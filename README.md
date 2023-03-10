# Astrovault

Astrovault is a production-quality Python CLI for research observatory network
operations: the sites, telescopes, and instruments a network runs; the
institutions and investigators who propose for time; and, as the product
grows, proposals and time allocation, observing runs with conflict
detection, targets and catalogues, calibration, data products and archive,
maintenance and safety, visitor programs, allocation credits and invoicing,
import/export, backup/restore, and reporting.

It is a single-file-database tool: one SQLite database holds the whole
network, every mutation is audited with a required actor, and every command
speaks both human text and JSON with a strict exit-code contract
(0 answered, 1 negative or partial answer, 2 unusable input or environment).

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
uv run astrovault health
uv run astrovault --json site list
```

Global flags (`--db`, `--actor`, `--json`) come before the command group.
`ASTROVAULT_DB` and `ASTROVAULT_ACTOR` provide defaults; see `.env.example`.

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
- **Audit trail**: every mutation records actor, action, entity, and detail
  in the same transaction as the change itself. Read it with
  `astrovault audit list`.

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
