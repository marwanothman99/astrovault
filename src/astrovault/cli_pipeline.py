"""CLI surface for instrument configs, pipeline jobs, and notifications.

Partial-answer commands: ``config check`` exits 1 while a config is
incompatible with a run, ``job claim-next`` exits 1 when no unblocked
job is queued, ``job graph`` exits 1 when truncated, and ``job stale``
exits 1 while any running job has gone quiet.
"""

from __future__ import annotations

from dataclasses import fields
from typing import Any

from astrovault import cli_args as ca
from astrovault import cli_command as cmd
from astrovault import cli_groups as cg
from astrovault import (
    config_activation,
    instrument_configs,
    job_dependencies,
    job_lifecycle,
    pipeline_jobs,
)
from astrovault.vocab_coordination import CONFIG_KINDS, JOB_PRIORITIES, JOB_STATUSES
from astrovault.vocab_registry import EXPOSURE_FILTERS, READOUT_MODES

_CONFIG_FIELD_DESTS = tuple(field.name for field in fields(instrument_configs.ConfigChanges))


def _config_changes(args: Any) -> instrument_configs.ConfigChanges:
    """Collect the shared config field flags into one changes value."""
    return instrument_configs.ConfigChanges(
        **{name: getattr(args, name) for name in _CONFIG_FIELD_DESTS}
    )


_CONFIG_FIELDS = (
    ca.choice("--filter", EXPOSURE_FILTERS, dest="filter_name"),
    ca.opt("--grating"),
    ca.choice("--readout-mode", READOUT_MODES, dest="readout_mode"),
    ca.int_arg("--binning-x", dest="binning_x"),
    ca.int_arg("--binning-y", dest="binning_y"),
    ca.opt("--gain"),
    ca.int_arg("--gain-milli", dest="gain_milli"),
    ca.int_arg("--default-exposure-seconds", dest="default_exposure_seconds"),
    ca.opt("--notes"),
)


def _changes_command(name: str, help_text: str, fn: Any, extra: tuple[Any, ...] = ()) -> Any:
    """One config mutation taking the shared field flags as changes."""
    return cmd.mutate(
        name,
        help_text,
        fn,
        (ca.CODE, *extra, *_CONFIG_FIELDS),
        omit=_CONFIG_FIELD_DESTS,
        derived={"changes": _config_changes},
    )


def _config(subparsers: Any) -> None:
    cg.registry_group(
        subparsers,
        "config",
        "versioned instrument configurations",
        cmd.mutate(
            "create",
            "create a draft instrument configuration",
            instrument_configs.create_config,
            (
                ca.CODE,
                ca.instrument_arg(),
                ca.NAME,
                ca.choice("--kind", CONFIG_KINDS, required=True),
                *_CONFIG_FIELDS,
                ca.int_arg("--version"),
            ),
            derived={
                "grating": lambda a: a.grating or "",
                "readout_mode": lambda a: a.readout_mode or "slow",
                "binning_x": lambda a: a.binning_x if a.binning_x is not None else 1,
                "binning_y": lambda a: a.binning_y if a.binning_y is not None else 1,
                "notes": lambda a: a.notes or "",
            },
        ),
        cmd.show_command("config", instrument_configs.get_config),
        cmd.list_command(
            "configs",
            instrument_configs.list_configs,
            extra_args=(ca.instrument_arg(required=False), ca.choice("--kind", CONFIG_KINDS)),
        ),
        _changes_command("update", "edit a draft configuration", instrument_configs.update_config),
        _changes_command(
            "new-version",
            "clone a configuration as the next draft version",
            instrument_configs.new_config_version,
            (ca.req("--new-code", "new_code"),),
        ),
        cmd.mutate(
            "activate",
            "activate a config, retiring the incumbent for instrument+kind",
            config_activation.activate_config,
            (ca.CODE,),
        ),
        cmd.mutate("retire", "retire a configuration", config_activation.retire_config, (ca.CODE,)),
        cmd.row_command(
            "active",
            "show the active config for an instrument and kind",
            config_activation.active_config,
            (ca.instrument_arg(), ca.choice("--kind", CONFIG_KINDS, required=True)),
        ),
        cmd.read_command(
            "check",
            "check config compatibility with a run (exit 1 if incompatible)",
            config_activation.check_config_for_run,
            (ca.CODE, ca.req("--run", "run_code")),
            exit_code=cmd.exit_unless("compatible"),
        ),
    )


_CODE_AT = (ca.CODE, ca.opt("--at"))
_DEPEND_ON = (ca.CODE, ca.req("--on", "depends_on_code"))


def _job_command(
    name: str, help_text: str, fn: Any, args: tuple[Any, ...] = _CODE_AT, **kw: Any
) -> Any:
    """One job mutation; most take just a code and an optional --at."""
    return cmd.mutate(name, help_text, fn, args, **kw)


def _job(subparsers: Any) -> None:
    cg.scheduling_group(
        subparsers,
        "job",
        "data pipeline jobs and dependencies",
        cmd.mutate(
            "create",
            "queue a pipeline job over a product, exposure, or run",
            pipeline_jobs.create_job,
            (
                ca.CODE,
                ca.req("--pipeline", "pipeline_name"),
                ca.req("--pipeline-version", "pipeline_version"),
                ca.opt("--product", "product_code"),
                ca.int_arg("--exposure", dest="exposure_id"),
                ca.opt("--run", "run_code"),
                ca.arg("--priority", default="normal", choices=JOB_PRIORITIES),
                ca.int_arg("--max-attempts", dest="max_attempts", default=3),
                ca.opt("--queued-at", "queued_at"),
                ca.arg(
                    "--depends-on",
                    action="append",
                    default=[],
                    dest="depends_on_list",
                    help="job code this job waits for (repeatable)",
                ),
                ca.NOTES,
            ),
            omit=("depends_on_list",),
            derived={"depends_on": lambda a: tuple(a.depends_on_list or [])},
        ),
        cmd.show_command("job", pipeline_jobs.get_job),
        cmd.paged_command(
            "list",
            "list pipeline jobs in queue order",
            pipeline_jobs.list_jobs,
            (
                ca.choice("--status", JOB_STATUSES),
                ca.choice("--priority", JOB_PRIORITIES),
                ca.opt("--pipeline", "pipeline_name"),
                ca.opt("--run", "run_code"),
                ca.opt("--product", "product_code"),
                ca.opt("--worker", "claimed_by"),
            ),
        ),
        _job_command("claim", "claim a queued job as this worker", job_lifecycle.claim_job),
        _job_command(
            "claim-next",
            "claim the highest-priority unblocked job (exit 1 if none)",
            job_lifecycle.claim_next_job,
            (ca.opt("--at"),),
            kind="report",
            exit_code=cmd.exit_unless("claimed"),
        ),
        _job_command(
            "heartbeat", "report worker liveness for a running job", job_lifecycle.heartbeat_job
        ),
        _job_command(
            "succeed",
            "mark a running job succeeded, optionally linking its output",
            job_lifecycle.succeed_job,
            (ca.CODE, ca.opt("--output-product", "output_product_code"), ca.opt("--at")),
        ),
        _job_command(
            "fail",
            "mark a running job failed with a reason",
            job_lifecycle.fail_job,
            (ca.CODE, ca.req("--reason"), ca.opt("--at")),
        ),
        _job_command(
            "cancel",
            "cancel a queued or running job",
            job_lifecycle.cancel_job,
            (ca.CODE, ca.REASON, ca.opt("--at")),
        ),
        _job_command("retry", "queue a failed job for its next attempt", job_lifecycle.retry_job),
        _job_command(
            "depend",
            "add a dependency: this job waits for another to succeed",
            job_dependencies.add_dependency,
            _DEPEND_ON,
            kind="report",
        ),
        _job_command(
            "undepend",
            "remove a job dependency",
            job_dependencies.remove_dependency,
            _DEPEND_ON,
            kind="report",
        ),
        cmd.read_command(
            "dependencies",
            "show a job's prerequisites, dependents, and blockers",
            job_dependencies.list_dependencies,
            (ca.CODE,),
        ),
        cmd.read_command(
            "graph",
            "dependency graph report (exit 1 if truncated)",
            job_dependencies.dependency_graph,
            (ca.opt("--root", "root_code"), ca.int_arg("--limit", default=500)),
            exit_code=cmd.exit_if("truncated"),
        ),
        cmd.read_command(
            "stale",
            "running jobs with no recent heartbeat (exit 1 if any)",
            job_dependencies.stale_jobs,
            (
                ca.opt("--as-of", "as_of"),
                ca.int_arg("--older-than-minutes", dest="older_than_minutes", default=30),
                ca.int_arg("--limit", default=100),
            ),
            exit_code=cmd.exit_if("stale_count"),
        ),
    )


def register_pipeline(subparsers: Any) -> None:
    _config(subparsers)
    _job(subparsers)
