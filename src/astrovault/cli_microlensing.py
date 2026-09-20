"""CLI declarations for ``alert-stream``, alert packets, ``microlensing``.

Declarations only; domain rules live in ``alert_streams``,
``alert_packets``, ``alert_ingest``, and the ``microlensing_*``
modules. Stream declaration is ``registry-write``; packet
record/ingest declare ``import`` (the feed-writing permission),
triage/promote/reject and microlensing observing actions
declare ``scheduling``. Packet commands join the existing
``alert`` group beside telemetry alerts -- one alert surface,
with packet verbs namespaced (``packet-show``, ``packet-list``)
where the telemetry verbs already own the plain names.
Partial answers exit 1 with the full payload: ingest with row
failures, triage rejecting a packet, prediction for a
false-alarm, a threshold never crossed, residuals with
anomalies, and a refit that cannot run.
Where the commands live
-----------------------
Packet commands join the existing ``alert`` group beside
telemetry alerts: operators already look there for things
called alerts, and splitting sky packets into a second group
would guarantee the wrong one gets checked at 3 a.m. The
permission split still separates the risks -- declaring a
stream is registry work, recording packets is import, and
triage or promotion is scheduling, because those decide what
the telescopes chase. Stream and event groups use the shared
entity trio for show/list/status so their shape cannot drift
from every other code-keyed entity.
Argument shapes are declared once and composed: the rule
arguments on stream create and update are the same tuple, the
parameter arguments on event create and update are the same
tuple, and the sky-position spellings are the shared set every
position-taking command uses. That is what keeps the generated
command reference honest -- a flag cannot mean one dest on
create and another on update, because there is only one
declaration for it to mean anything in. Reports that can say
not-ok declare their exit-code rule beside the command, so the
partial-failure convention is visible in the declaration
rather than buried in a handler.
"""

from __future__ import annotations

from typing import Any

from astrovault import (
    alert_ingest,
    alert_packets,
    alert_streams,
    microlensing_events,
    microlensing_observations,
    microlensing_predict,
    microlensing_priority,
)
from astrovault import cli_args as ca
from astrovault import cli_command as cmd
from astrovault import cli_groups as cg
from astrovault import vocab_microlensing as vm

_RULE_ARGS = (
    ca.int_arg("--min-score-bps", dest="min_score_bps"),
    ca.opt("--magnitude-min", "magnitude_min"),
    ca.int_arg("--magnitude-min-milli", dest="magnitude_min_milli"),
    ca.opt("--magnitude-max", "magnitude_max"),
    ca.int_arg("--magnitude-max-milli", dest="magnitude_max_milli"),
    ca.opt("--galactic-latitude-min-deg", "galactic_latitude_min_deg"),
    ca.int_arg("--galactic-latitude-min-milli-deg", dest="galactic_latitude_min_milli_deg"),
    ca.opt("--dec-min-deg", "dec_min_deg"),
    ca.int_arg("--dec-min-microarcsec", dest="dec_min_microarcsec"),
    ca.opt("--dec-max-deg", "dec_max_deg"),
    ca.int_arg("--dec-max-microarcsec", dest="dec_max_microarcsec"),
)
_MAGNITUDE_ARGS = (
    ca.opt("--magnitude"),
    ca.int_arg("--magnitude-milli", dest="magnitude_milli"),
)
_PARAMETER_ARGS = (
    ca.opt("--t0"),
    ca.int_arg("--t0-micro-day", dest="t0_micro_day"),
    ca.opt("--t0-at", "t0_at"),
    ca.opt("--u0"),
    ca.int_arg("--u0-micro", dest="u0_micro"),
    ca.opt("--te-days", "te_days"),
    ca.int_arg("--te-milli-days", dest="te_milli_days"),
    ca.opt("--source-magnitude", "source_magnitude"),
    ca.int_arg("--source-magnitude-milli", dest="source_magnitude_milli"),
    ca.opt("--blend"),
    ca.int_arg("--blend-bps", dest="blend_bps"),
)
_NOTES_OPT = ca.opt("--notes")
_INCLUDE_SUSPECT = ca.arg("--include-suspect", action="store_true", dest="include_suspect")
_TRANSIENT_OPT = ca.opt("--transient", "transient_code")
_TARGET_OPT = ca.target_arg(required=False)
_PACKET_FIELDS = {"packet_id": "id"}
_POSITION_KWARGS: dict[str, object] = {
    "omit": ca.SKY_POSITION_DESTS,
    "derived": {"position": ca.sky_position_from_args},
}


def _stream_group(subparsers: Any) -> None:
    """Alert stream declaration and lifecycle."""
    cg.registry_group(
        subparsers,
        "alert-stream",
        "alert stream declarations, dedupe, and filter rules",
        cmd.mutate(
            "create",
            "declare an alert stream with dedupe and filter rules",
            alert_streams.create_stream,
            (
                ca.CODE,
                ca.NAME,
                ca.choice("--source", vm.STREAM_SOURCES, required=True),
                ca.choice("--format", vm.STREAM_FORMATS, required=True, dest="stream_format"),
                ca.int_arg("--dedupe-window-hours", dest="dedupe_window_hours", default=24),
                ca.int_arg("--dedupe-radius-arcsec", dest="dedupe_radius_arcsec", default=120),
                ca.arg("--auto-promote", action="store_true", dest="auto_promote"),
                *_RULE_ARGS,
                ca.NOTES,
            ),
        ),
        *cg.entity_commands(
            cg.Entity(
                "alert stream",
                "alert streams",
                alert_streams.get_stream,
                alert_streams.list_streams,
                vm.STREAM_STATUSES,
                alert_streams.set_stream_status,
                list_extra=(
                    ca.choice("--source", vm.STREAM_SOURCES),
                    ca.choice("--format", vm.STREAM_FORMATS),
                ),
            )
        ),
        cmd.mutate(
            "update",
            "correct dedupe settings or replace the filter rule set",
            alert_streams.update_stream,
            (
                ca.CODE,
                ca.opt("--name"),
                ca.int_arg("--dedupe-window-hours", dest="dedupe_window_hours"),
                ca.int_arg("--dedupe-radius-arcsec", dest="dedupe_radius_arcsec"),
                ca.arg("--auto-promote", action="store_true", dest="auto_promote", default=None),
                ca.arg("--no-auto-promote", action="store_false", dest="auto_promote"),
                ca.arg("--clear-rules", action="store_true", dest="clear_rules"),
                *_RULE_ARGS,
                _NOTES_OPT,
            ),
        ),
    )


def alert_packet_commands() -> tuple[cmd.Command, ...]:
    """Packet commands joining the existing telemetry ``alert`` group."""
    return (
        cmd.mutate(
            "record",
            "record one alert packet (dedupe and triage applied)",
            alert_packets.record_packet,
            (
                ca.req("--stream", "stream_code"),
                ca.req("--external-id", "external_id"),
                ca.req("--received-at", "received_at"),
                *ca.SKY_POSITION_ARGS,
                *_MAGNITUDE_ARGS,
                ca.text_arg("--classification"),
                ca.int_arg("--score-bps", dest="score_bps", default=0),
                ca.text_arg("--payload"),
                ca.NOTES,
            ),
            **_POSITION_KWARGS,
            permission="import",
        ),
        cmd.mutate_report(
            "ingest",
            "bulk-ingest alert packets from a file (exit 1 on row failures)",
            alert_ingest.ingest_packets,
            (
                ca.req("--stream", "stream_code"),
                ca.arg("path"),
                ca.choice("--format", alert_ingest.INGEST_FORMATS, dest="input_format"),
                *ca.INGEST_FLAG_ARGS,
            ),
            exit_code=cmd.exit_if("failed"),
            permission="import",
        ),
        cmd.row_command(
            "packet-show",
            "show one alert packet",
            alert_packets.get_packet,
            (ca.ID,),
            fields=_PACKET_FIELDS,
        ),
        cmd.paged_command(
            "packet-list",
            "list alert packets, oldest first",
            alert_packets.list_packets,
            (
                ca.opt("--stream", "stream_code"),
                ca.choice("--status", vm.PACKET_STATUSES),
                ca.opt("--classification"),
                _TRANSIENT_OPT,
            ),
        ),
        cmd.mutate_report(
            "triage",
            "apply stream filter rules to one new packet (exit 1 if rejected)",
            alert_packets.triage_packet,
            (ca.ID,),
            fields=_PACKET_FIELDS,
            exit_code=cmd.exit_unless("ok"),
            permission="scheduling",
        ),
        cmd.mutate(
            "promote",
            "promote one alert packet to a transient event",
            alert_packets.promote_packet,
            (ca.ID, ca.req("--transient", "transient_code")),
            fields=_PACKET_FIELDS,
            permission="scheduling",
        ),
        cmd.mutate(
            "reject",
            "reject one alert packet by operator decision",
            alert_packets.reject_packet,
            (ca.ID, ca.text_arg("--reason")),
            fields=_PACKET_FIELDS,
            permission="scheduling",
        ),
    )


def _microlensing_group(subparsers: Any) -> None:
    """Microlensing events, model reports, observations, follow-up."""
    cg.scheduling_group(
        subparsers,
        "microlensing",
        "microlensing events, model, residuals, and follow-up",
        cmd.mutate(
            "create",
            "record a microlensing event with PSPL parameters",
            microlensing_events.create_event,
            (
                ca.CODE,
                *ca.SKY_POSITION_ARGS,
                _TARGET_OPT,
                _TRANSIENT_OPT,
                ca.int_arg("--alert-packet", dest="alert_packet_id"),
                ca.arg("--status", choices=vm.EVENT_STATUSES, default="ongoing"),
                *_PARAMETER_ARGS,
                ca.NOTES,
            ),
            **_POSITION_KWARGS,
        ),
        *cg.entity_commands(
            cg.Entity(
                "microlensing event",
                "microlensing events",
                microlensing_events.get_event,
                microlensing_events.list_events,
                vm.EVENT_STATUSES,
                microlensing_events.set_event_status,
                list_extra=(_TARGET_OPT, _TRANSIENT_OPT),
            )
        ),
        cmd.mutate(
            "update",
            "correct parameters, position, or links",
            microlensing_events.update_event,
            (
                ca.CODE,
                *ca.SKY_POSITION_ARGS,
                _TARGET_OPT,
                ca.arg("--clear-target", action="store_true", dest="clear_target"),
                _TRANSIENT_OPT,
                ca.arg("--clear-transient", action="store_true", dest="clear_transient"),
                *_PARAMETER_ARGS,
                _NOTES_OPT,
            ),
            omit=ca.SKY_POSITION_DESTS,
            derived={"position": ca.optional_sky_position_from_args},
        ),
        cmd.partial_report(
            "predict",
            "predicted magnification/magnitude at an instant (exit 1 if false-alarm)",
            microlensing_predict.predict_event,
            (ca.CODE, ca.opt("--at"), ca.opt("--mjd")),
            paged=False,
        ),
        cmd.partial_report(
            "threshold",
            "threshold magnitude crossing times (exit 1 if never/always)",
            microlensing_predict.threshold_report,
            (
                ca.CODE,
                ca.opt("--threshold-magnitude", "threshold_magnitude"),
                ca.int_arg("--threshold-magnitude-milli", dest="threshold_magnitude_milli"),
            ),
            paged=False,
        ),
        cmd.mutate(
            "observe",
            "link one photometry point into the light curve",
            microlensing_observations.link_observation,
            (ca.CODE, ca.int_arg("--point", required=True, dest="photometry_point_id"), ca.NOTES),
            fields={"event_code": "code"},
        ),
        cmd.paged_command(
            "observations",
            "list linked photometry points, oldest first",
            microlensing_observations.list_observations,
            (ca.CODE,),
            fields={"event_code": "code"},
        ),
        cmd.mutate(
            "unlink",
            "remove one observation link (the point itself stays)",
            microlensing_observations.unlink_observation,
            (ca.ID,),
            fields={"observation_id": "id"},
        ),
        cmd.partial_report(
            "residuals",
            "model residuals and chi-square (exit 1 on anomalies)",
            microlensing_observations.residuals_report,
            (ca.CODE, _INCLUDE_SUSPECT),
            paged=False,
        ),
        cmd.mutate_report(
            "refit",
            "refit t0/u0/tE against linked points (exit 1 if it cannot run)",
            microlensing_observations.refit_event,
            (
                ca.CODE,
                _INCLUDE_SUSPECT,
                ca.arg("--apply", action="store_true", dest="apply"),
            ),
            exit_code=cmd.exit_unless("ok"),
        ),
        cmd.report_command(
            "priority",
            "rank live events for follow-up by documented priority score",
            microlensing_priority.priority_report,
            (ca.opt("--as-of", "as_of"),),
        ),
        cmd.mutate(
            "followup",
            "promote a live event to a ToO follow-up request",
            microlensing_priority.promote_to_followup,
            (
                ca.CODE,
                ca.req("--followup-code", "followup_code"),
                ca.telescope_arg(),
                ca.int_arg("--requested-minutes", required=True, dest="requested_minutes"),
                ca.req("--expires-at", "expires_at"),
                _TRANSIENT_OPT,
                ca.instrument_arg(required=False),
                ca.opt("--proposal", "proposal_code"),
                ca.int_arg("--allocation", dest="allocation_id"),
                ca.opt("--at"),
                ca.NOTES,
            ),
        ),
    )


def register_microlensing(subparsers: Any) -> None:
    """Register alert-stream and microlensing groups."""
    _stream_group(subparsers)
    _microlensing_group(subparsers)
