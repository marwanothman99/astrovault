"""CLI surface for surveys, transients, and follow-up (declarations only).

Partial answers exit 1 with the full payload: visit generation with
maintenance/window conflicts, cadence compliance while non-compliant,
and the follow-up response report while expired requests pend. The
interrupt command declares the ``safety`` permission group, so strict
mode limits the ToO override to safety-officer and admin actors.
"""

from __future__ import annotations

from typing import Any

from astrovault import cli_common as cc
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

# Exact sky-position spellings shared by fields and transients: decimal
# degrees text, sexagesimal text, or integer micro-arcseconds.
_POSITION_ARGS = (
    cc.opt("--ra-deg", "ra_deg"),
    cc.opt("--dec-deg", "dec_deg"),
    cc.opt("--ra", "ra_sexagesimal"),
    cc.opt("--dec", "dec_sexagesimal"),
    cc.int_arg("--ra-microarcsec", dest="ra_microarcsec"),
    cc.int_arg("--dec-microarcsec", dest="dec_microarcsec"),
)
_POSITION_DESTS = tuple(arg.dest for arg in _POSITION_ARGS)


def _position(args: Any) -> SkyPosition:
    return SkyPosition(**{dest: getattr(args, dest) for dest in _POSITION_DESTS})


_AS_OF = cc.opt("--as-of", "as_of")
_AT = cc.opt("--at", "at")


def register_surveys(subparsers: Any) -> None:
    cc.scheduling_group(
        subparsers,
        "survey-field",
        "survey fields",
        cc.mutate(
            "create",
            "create a survey field (exact centre, radius, priority)",
            survey_fields.create_survey_field,
            (
                cc.CODE,
                cc.NAME,
                *_POSITION_ARGS,
                cc.opt("--radius-arcmin", "radius_arcmin"),
                cc.int_arg("--radius-arcmin-tenths", dest="radius_arcmin_tenths"),
                cc.int_arg("--priority", default=3),
                cc.NOTES,
            ),
            omit=_POSITION_DESTS,
            derived={"position": _position},
        ),
        *cc.entity_commands(
            cc.Entity(
                "survey field",
                "survey fields",
                survey_fields.get_survey_field,
                survey_fields.list_survey_fields,
                ve.SURVEY_FIELD_STATUSES,
                survey_fields.set_survey_field_status,
            )
        ),
    )
    cc.scheduling_group(
        subparsers,
        "survey",
        "survey cadence programs and visits",
        cc.mutate(
            "create",
            "create a survey cadence program",
            survey_programs.create_survey_program,
            (
                cc.CODE,
                cc.req("--field", "field_code"),
                cc.telescope_arg(),
                cc.instrument_arg(required=False),
                cc.opt("--config", "config_code"),
                cc.int_arg("--cadence-hours", required=True, dest="cadence_hours"),
                cc.int_arg("--visits-planned", required=True, dest="visits_planned"),
                cc.int_arg("--visit-minutes", dest="visit_minutes", default=60),
                cc.req("--starts-on", "starts_on"),
                cc.req("--ends-on", "ends_on"),
                cc.NOTES,
            ),
        ),
        *cc.entity_commands(
            cc.Entity(
                "survey program",
                "survey programs",
                survey_programs.get_survey_program,
                survey_programs.list_survey_programs,
                ve.SURVEY_PROGRAM_STATUSES,
                survey_programs.set_survey_program_status,
                list_extra=(
                    cc.opt("--field", "field_code"),
                    cc.telescope_arg(required=False),
                    cc.instrument_arg(required=False),
                    cc.opt("--config", "config_code"),
                ),
            )
        ),
        cc.mutate_report(
            "generate-visits",
            "generate cadence visits from a start instant (exit 1 on conflicts)",
            survey_generation.generate_visits,
            (cc.CODE, cc.STARTS_AT, cc.int_arg("--count")),
            exit_code=cc.exit_if("conflict_count"),
        ),
        cc.paged_command(
            "visits",
            "list a program's visits",
            survey_visits.list_visits,
            (cc.CODE, cc.choice("--status", ve.SURVEY_VISIT_STATUSES)),
            fields={"program_code": "code"},
        ),
        cc.row_command(
            "visit-show",
            "show one survey visit",
            survey_visits.get_visit,
            (cc.arg("visit_id", type=int),),
        ),
        cc.mutate(
            "visit-status",
            "change a survey visit status (complete/missed/weather-lost/...)",
            survey_visits.set_visit_status,
            (
                cc.arg("visit_id", type=int),
                cc.arg("status", choices=ve.SURVEY_VISIT_STATUSES),
                cc.opt("--actual-at", "actual_at"),
                cc.opt("--run", "run_code"),
            ),
        ),
        cc.read_command(
            "compliance",
            "cadence compliance report (exit 1 while non-compliant)",
            survey_visits.compliance_report,
            (cc.CODE, cc.opt("--from", "from_date"), cc.opt("--to", "to_date")),
            exit_code=cc.exit_unless("compliant"),
        ),
    )
    cc.scheduling_group(
        subparsers,
        "transient",
        "transient events",
        cc.mutate(
            "create",
            "record a transient event",
            transients.create_transient,
            (
                cc.CODE,
                cc.choice("--source", ve.TRANSIENT_SOURCES, required=True),
                cc.req("--discovered-at", "discovered_at"),
                *_POSITION_ARGS,
                cc.opt("--magnitude"),
                cc.int_arg("--magnitude-milli", dest="magnitude_milli"),
                cc.opt("--uncertainty-arcmin", "uncertainty_arcmin"),
                cc.int_arg("--uncertainty-arcmin-tenths", dest="uncertainty_arcmin_tenths"),
                cc.arg(
                    "--classification",
                    choices=ve.TRANSIENT_CLASSIFICATIONS,
                    default="unclassified",
                ),
                cc.NOTES,
            ),
            omit=_POSITION_DESTS,
            derived={"position": _position},
        ),
        cc.row_command(
            "show",
            "show one transient event with its priority score",
            transients.get_transient,
            (cc.CODE, _AS_OF),
        ),
        cc.list_command(
            "transient events",
            transients.list_transients,
            extra_args=(
                cc.choice("--source", ve.TRANSIENT_SOURCES),
                cc.choice("--classification", ve.TRANSIENT_CLASSIFICATIONS),
                _AS_OF,
            ),
        ),
        cc.status_command(
            "transient event", ve.TRANSIENT_STATUSES, transients.set_transient_status
        ),
        cc.mutate(
            "classify",
            "classify a transient event",
            transients.classify_transient,
            (cc.CODE, cc.arg("classification", choices=ve.TRANSIENT_CLASSIFICATIONS), _AS_OF),
        ),
        cc.read_command(
            "score",
            "priority score breakdown for one transient event",
            transients.transient_score,
            (cc.CODE, _AS_OF),
        ),
    )
    cc.scheduling_group(
        subparsers,
        "followup",
        "transient follow-up requests",
        cc.mutate(
            "create",
            "request target-of-opportunity follow-up time",
            followups.create_followup,
            (
                cc.CODE,
                cc.req("--event", "event_code"),
                cc.telescope_arg(),
                cc.instrument_arg(required=False),
                cc.opt("--proposal", "proposal_code"),
                cc.int_arg("--allocation", dest="allocation_id"),
                cc.int_arg("--requested-minutes", required=True, dest="requested_minutes"),
                cc.req("--expires-at", "expires_at"),
                cc.NOTES,
            ),
        ),
        cc.row_command(
            "show",
            "show one follow-up request (derived expiry flag)",
            followups.get_followup,
            (cc.CODE, _AS_OF),
        ),
        cc.list_command(
            "follow-up requests",
            followups.list_followups,
            extra_args=(
                cc.opt("--event", "event_code"),
                cc.opt("--proposal", "proposal_code"),
                cc.telescope_arg(required=False),
                cc.opt("--requested-by", "requested_by"),
                _AS_OF,
                cc.arg("--expired-only", action="store_true", dest="expired_only"),
            ),
        ),
        cc.mutate(
            "approve",
            "approve a follow-up request (segregated from the requester)",
            followups.approve_followup,
            (cc.CODE, _AT),
        ),
        cc.mutate(
            "decline",
            "decline a follow-up request with a reason (segregated)",
            followups.decline_followup,
            (cc.CODE, cc.req("--reason"), _AT),
        ),
        cc.mutate(
            "expire",
            "expire a requested/approved follow-up past its deadline",
            followups.expire_followup,
            (cc.CODE, _AT),
        ),
        cc.mutate(
            "schedule",
            "schedule an approved follow-up as an observing run (atomic)",
            followup_schedule.schedule_followup,
            (
                cc.CODE,
                cc.req("--run", "run_code"),
                cc.STARTS_AT,
                cc.req("--observer", "observer_code"),
                cc.int_arg("--allocation", dest="allocation_id"),
                cc.instrument_arg(required=False),
            ),
        ),
        cc.mutate(
            "complete",
            "complete a scheduled follow-up",
            followups.complete_followup,
            (cc.CODE, cc.opt("--completed-at", "completed_at")),
        ),
        cc.mutate(
            "interrupt",
            "interrupt a run for an approved follow-up (safety permission)",
            followup_schedule.interrupt_run,
            (
                cc.CODE,
                cc.req("--run", "run_code"),
                cc.int_arg("--actual-minutes", required=True, dest="actual_minutes"),
                cc.req("--reason"),
                _AT,
            ),
            permission="safety",
        ),
        cc.read_command(
            "report",
            "response-time report (exit 1 while expired requests pend)",
            followup_schedule.response_report,
            (_AS_OF, *cc.LIMIT_OFFSET_ARGS),
            omit=("limit", "offset"),
            derived={"limit": lambda a: a.limit, "offset": lambda a: a.offset},
            exit_code=cc.exit_if("expired_pending"),
        ),
    )
