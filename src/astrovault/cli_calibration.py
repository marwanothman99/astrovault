"""CLI surface for calibration plans and frames (declarations only).

``calibration-plan coverage`` is a partial-answer command: it prints the
full report and exits 1 while any plan is short of its required accepted
frames, 0 when every reported plan is met.
"""

from __future__ import annotations

from typing import Any

from astrovault import calibration_frames, calibration_plans
from astrovault import cli_args as ca
from astrovault import cli_command as cmd
from astrovault import cli_groups as cg
from astrovault import vocab_registry as vr


def register_calibration(subparsers: Any) -> None:
    cg.registry_group(
        subparsers,
        "calibration-plan",
        "calibration plans",
        cmd.mutate(
            "create",
            "declare a calibration plan for an instrument",
            calibration_plans.create_calibration_plan,
            (
                ca.CODE,
                ca.instrument_arg(),
                ca.choice("--kind", vr.CALIBRATION_KINDS, required=True),
                ca.choice("--cadence", vr.CALIBRATION_CADENCES, required=True),
                ca.int_arg("--required-count", required=True, dest="required_count"),
                ca.arg(
                    "--exposure-seconds",
                    required=True,
                    dest="exposure_seconds",
                    help="exact decimal seconds, stored as integer milliseconds",
                ),
                ca.opt("--valid-from", "valid_from"),
                ca.opt("--valid-until", "valid_until"),
                ca.NOTES,
            ),
        ),
        cmd.show_command("calibration plan", calibration_plans.get_calibration_plan),
        cmd.list_command(
            "calibration plans",
            calibration_plans.list_calibration_plans,
            extra_args=(
                ca.instrument_arg(required=False),
                ca.choice("--kind", vr.CALIBRATION_KINDS),
            ),
        ),
        cmd.status_command(
            "calibration plan",
            vr.CALIBRATION_PLAN_STATUSES,
            calibration_plans.set_calibration_plan_status,
        ),
        cmd.read_command(
            "coverage",
            "accepted frames vs required per plan (exit 1 on any deficit)",
            calibration_frames.calibration_coverage,
            (
                ca.req("--from", "from_date"),
                ca.req("--to", "to_date"),
                ca.instrument_arg(required=False),
                ca.choice("--kind", vr.CALIBRATION_KINDS),
            ),
            exit_code=cmd.exit_if("deficit_count"),
        ),
    )
    cg.registry_group(
        subparsers,
        "calibration-frame",
        "calibration frames",
        cmd.mutate(
            "record",
            "record a captured calibration frame",
            calibration_frames.record_calibration_frame,
            (
                ca.req("--plan", "plan_code"),
                ca.opt("--run", "run_code"),
                ca.req("--captured-at", "captured_at"),
                ca.req("--file", "file_path"),
                ca.req("--checksum", "checksum_sha256"),
                ca.arg("--quality-notes", default="", dest="quality_notes"),
            ),
        ),
        cmd.row_command(
            "show",
            "show one calibration frame",
            calibration_frames.get_calibration_frame,
            (ca.ID,),
            fields={"frame_id": "id"},
        ),
        cmd.paged_command(
            "list",
            "list calibration frames",
            calibration_frames.list_calibration_frames,
            (
                ca.opt("--plan", "plan_code"),
                ca.opt("--run", "run_code"),
                ca.choice("--status", vr.CALIBRATION_FRAME_STATUSES),
            ),
        ),
        cmd.mutate(
            "accept",
            "accept a captured calibration frame",
            calibration_frames.accept_calibration_frame,
            (ca.ID, ca.arg("--quality-notes", default="", dest="quality_notes")),
            fields={"frame_id": "id"},
        ),
        cmd.mutate(
            "reject",
            "reject a calibration frame (reason required)",
            calibration_frames.reject_calibration_frame,
            (
                ca.ID,
                ca.req("--reason"),
                ca.arg("--quality-notes", default="", dest="quality_notes"),
            ),
            fields={"frame_id": "id"},
        ),
    )
