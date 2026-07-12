"""CLI surface for surveys, transients, and follow-up (declarations only).

Partial answers exit 1 with the full payload: visit generation with
maintenance/window conflicts, cadence compliance while non-compliant,
and the follow-up response report while expired requests pend. The
interrupt command declares the ``safety`` permission group, so strict
mode limits the ToO override to safety-officer and admin actors.
"""

from __future__ import annotations

from typing import Any

from astrovault import cli_args as ca
from astrovault import cli_command as cmd
from astrovault import cli_groups as cg
from astrovault import (
    followup_schedule,
    followups,
    survey_fields,
    survey_generation,
    survey_programs,
    survey_visits,
    transients,
)
from astrovault import vocab_engineering as ve
from astrovault.coordinates import SkyPosition

_POSITION_ARGS = ca.SKY_POSITION_ARGS
_POSITION_DESTS = tuple(item.dest for item in _POSITION_ARGS)


def _position(args: Any) -> SkyPosition:
    return SkyPosition(**{dest: getattr(args, dest) for dest in _POSITION_DESTS})


_AS_OF = ca.opt("--as-of", "as_of")
_AT = ca.opt("--at", "at")


def register_surveys(subparsers: Any) -> None:
    cg.scheduling_group(
        subparsers,
        "survey-field",
        "survey fields",
        cmd.mutate(
            "create",
            "create a survey field (exact centre, radius, priority)",
            survey_fields.create_survey_field,
            (
                ca.CODE,
                ca.NAME,
                *_POSITION_ARGS,
                ca.opt("--radius-arcmin", "radius_arcmin"),
                ca.int_arg("--radius-arcmin-tenths", dest="radius_arcmin_tenths"),
                ca.int_arg("--priority", default=3),
                ca.NOTES,
            ),
            omit=_POSITION_DESTS,
            derived={"position": _position},
        ),
        *cg.entity_commands(
            cg.Entity(
                "survey field",
                "survey fields",
                survey_fields.get_survey_field,
                survey_fields.list_survey_fields,
                ve.SURVEY_FIELD_STATUSES,
                survey_fields.set_survey_field_status,
            )
        ),
    )
    cg.scheduling_group(
        subparsers,
        "survey",
        "survey cadence programs and visits",
        cmd.mutate(
            "create",
            "create a survey cadence program",
            survey_programs.create_survey_program,
            (
                ca.CODE,
                ca.req("--field", "field_code"),
                ca.telescope_arg(),
                ca.instrument_arg(required=False),
                ca.opt("--config", "config_code"),
                ca.int_arg("--cadence-hours", required=True, dest="cadence_hours"),
                ca.int_arg("--visits-planned", required=True, dest="visits_planned"),
                ca.int_arg("--visit-minutes", dest="visit_minutes", default=60),
                ca.req("--starts-on", "starts_on"),
                ca.req("--ends-on", "ends_on"),
                ca.NOTES,
            ),
        ),
        *cg.entity_commands(
            cg.Entity(
                "survey program",
                "survey programs",
                survey_programs.get_survey_program,
                survey_programs.list_survey_programs,
                ve.SURVEY_PROGRAM_STATUSES,
                survey_programs.set_survey_program_status,
                list_extra=(
                    ca.opt("--field", "field_code"),
                    ca.telescope_arg(required=False),
                    ca.instrument_arg(required=False),
                    ca.opt("--config", "config_code"),
                ),
            )
        ),
        cmd.mutate_report(
            "generate-visits",
            "generate cadence visits from a start instant (exit 1 on conflicts)",
            survey_generation.generate_visits,
            (ca.CODE, ca.STARTS_AT, ca.int_arg("--count")),
            exit_code=cmd.exit_if("conflict_count"),
        ),
        cmd.paged_command(
            "visits",
            "list a program's visits",
            survey_visits.list_visits,
            (ca.CODE, ca.choice("--status", ve.SURVEY_VISIT_STATUSES)),
            fields={"program_code": "code"},
        ),
        cmd.row_command(
            "visit-show",
            "show one survey visit",
            survey_visits.get_visit,
            (ca.arg("visit_id", type=int),),
        ),
        cmd.mutate(
            "visit-status",
            "change a survey visit status (complete/missed/weather-lost/...)",
            survey_visits.set_visit_status,
            (
                ca.arg("visit_id", type=int),
                ca.arg("status", choices=ve.SURVEY_VISIT_STATUSES),
                ca.opt("--actual-at", "actual_at"),
                ca.opt("--run", "run_code"),
            ),
        ),
        cmd.read_command(
            "compliance",
            "cadence compliance report (exit 1 while non-compliant)",
            survey_visits.compliance_report,
            (ca.CODE, ca.opt("--from", "from_date"), ca.opt("--to", "to_date")),
            exit_code=cmd.exit_unless("compliant"),
        ),
    )
    cg.scheduling_group(
        subparsers,
        "transient",
        "transient events",
        cmd.mutate(
            "create",
            "record a transient event",
            transients.create_transient,
            (
                ca.CODE,
                ca.choice("--source", ve.TRANSIENT_SOURCES, required=True),
                ca.req("--discovered-at", "discovered_at"),
                *_POSITION_ARGS,
                ca.opt("--magnitude"),
                ca.int_arg("--magnitude-milli", dest="magnitude_milli"),
                ca.opt("--uncertainty-arcmin", "uncertainty_arcmin"),
                ca.int_arg("--uncertainty-arcmin-tenths", dest="uncertainty_arcmin_tenths"),
                ca.arg(
                    "--classification",
                    choices=ve.TRANSIENT_CLASSIFICATIONS,
                    default="unclassified",
                ),
                ca.NOTES,
            ),
            omit=_POSITION_DESTS,
            derived={"position": _position},
        ),
        cmd.row_command(
            "show",
            "show one transient event with its priority score",
            transients.get_transient,
            (ca.CODE, _AS_OF),
        ),
        cmd.list_command(
            "transient events",
            transients.list_transients,
            extra_args=(
                ca.choice("--source", ve.TRANSIENT_SOURCES),
                ca.choice("--classification", ve.TRANSIENT_CLASSIFICATIONS),
                _AS_OF,
            ),
        ),
        cmd.status_command(
            "transient event", ve.TRANSIENT_STATUSES, transients.set_transient_status
        ),
        cmd.mutate(
            "classify",
            "classify a transient event",
            transients.classify_transient,
            (ca.CODE, ca.arg("classification", choices=ve.TRANSIENT_CLASSIFICATIONS), _AS_OF),
        ),
        cmd.read_command(
            "score",
            "priority score breakdown for one transient event",
            transients.transient_score,
            (ca.CODE, _AS_OF),
        ),
    )
    cg.scheduling_group(
        subparsers,
        "followup",
        "transient follow-up requests",
        cmd.mutate(
            "create",
            "request target-of-opportunity follow-up time",
            followups.create_followup,
            (
                ca.CODE,
                ca.req("--event", "event_code"),
                ca.telescope_arg(),
                ca.instrument_arg(required=False),
                ca.opt("--proposal", "proposal_code"),
                ca.int_arg("--allocation", dest="allocation_id"),
                ca.int_arg("--requested-minutes", required=True, dest="requested_minutes"),
                ca.req("--expires-at", "expires_at"),
                ca.NOTES,
            ),
        ),
        cmd.row_command(
            "show",
            "show one follow-up request (derived expiry flag)",
            followups.get_followup,
            (ca.CODE, _AS_OF),
        ),
        cmd.list_command(
            "follow-up requests",
            followups.list_followups,
            extra_args=(
                ca.opt("--event", "event_code"),
                ca.opt("--proposal", "proposal_code"),
                ca.telescope_arg(required=False),
                ca.opt("--requested-by", "requested_by"),
                _AS_OF,
                ca.arg("--expired-only", action="store_true", dest="expired_only"),
            ),
        ),
        cmd.mutate(
            "approve",
            "approve a follow-up request (segregated from the requester)",
            followups.approve_followup,
            (ca.CODE, _AT),
        ),
        cmd.mutate(
            "decline",
            "decline a follow-up request with a reason (segregated)",
            followups.decline_followup,
            (ca.CODE, ca.req("--reason"), _AT),
        ),
        cmd.mutate(
            "expire",
            "expire a requested/approved follow-up past its deadline",
            followups.expire_followup,
            (ca.CODE, _AT),
        ),
        cmd.mutate(
            "schedule",
            "schedule an approved follow-up as an observing run (atomic)",
            followup_schedule.schedule_followup,
            (
                ca.CODE,
                ca.req("--run", "run_code"),
                ca.STARTS_AT,
                ca.req("--observer", "observer_code"),
                ca.int_arg("--allocation", dest="allocation_id"),
                ca.instrument_arg(required=False),
            ),
        ),
        cmd.mutate(
            "complete",
            "complete a scheduled follow-up",
            followups.complete_followup,
            (ca.CODE, ca.opt("--completed-at", "completed_at")),
        ),
        cmd.mutate(
            "interrupt",
            "interrupt a run for an approved follow-up (safety permission)",
            followup_schedule.interrupt_run,
            (
                ca.CODE,
                ca.req("--run", "run_code"),
                ca.int_arg("--actual-minutes", required=True, dest="actual_minutes"),
                ca.req("--reason"),
                _AT,
            ),
            permission="safety",
        ),
        cmd.read_command(
            "report",
            "response-time report (exit 1 while expired requests pend)",
            followup_schedule.response_report,
            (_AS_OF, *ca.LIMIT_OFFSET_ARGS),
            omit=("limit", "offset"),
            derived={"limit": lambda a: a.limit, "offset": lambda a: a.offset},
            exit_code=cmd.exit_if("expired_pending"),
        ),
    )
