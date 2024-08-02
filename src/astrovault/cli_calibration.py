"""CLI surface for calibration plans and frames (declarations only).

``calibration-plan coverage`` is a partial-answer command: it prints the
full report and exits 1 while any plan is short of its required accepted
frames, 0 when every reported plan is met.
"""

from __future__ import annotations

from typing import Any

from astrovault import calibration_frames, calibration_plans
from astrovault import cli_common as cc
from astrovault.declarations import (
    CALIBRATION_CADENCES,
    CALIBRATION_FRAME_STATUSES,
    CALIBRATION_KINDS,
    CALIBRATION_PLAN_STATUSES,
)


def register_calibration(subparsers: Any) -> None:
    cc.add_group(
        subparsers,
        "calibration-plan",
        "calibration plans",
        cc.Command(
            "create",
            "declare a calibration plan for an instrument",
            calibration_plans.create_calibration_plan,
            args=(
                cc.CODE,
                cc.instrument_arg(),
                cc.choice("--kind", CALIBRATION_KINDS, required=True),
                cc.choice("--cadence", CALIBRATION_CADENCES, required=True),
                cc.int_arg("--required-count", required=True, dest="required_count"),
                cc.arg(
                    "--exposure-seconds",
                    required=True,
                    dest="exposure_seconds",
                    help="exact decimal seconds, stored as integer milliseconds",
                ),
                cc.opt("--valid-from", "valid_from"),
                cc.opt("--valid-until", "valid_until"),
                cc.NOTES,
            ),
        ),
        cc.show_command("calibration plan", calibration_plans.get_calibration_plan),
        cc.list_command(
            "calibration plans",
            calibration_plans.list_calibration_plans,
            extra_args=(
                cc.instrument_arg(required=False),
                cc.choice("--kind", CALIBRATION_KINDS),
            ),
        ),
        cc.status_command(
            "calibration plan",
            CALIBRATION_PLAN_STATUSES,
            calibration_plans.set_calibration_plan_status,
        ),
        cc.read_command(
            "coverage",
            "accepted frames vs required per plan (exit 1 on any deficit)",
            calibration_frames.calibration_coverage,
            args=(
                cc.req("--from", "from_date"),
                cc.req("--to", "to_date"),
                cc.instrument_arg(required=False),
                cc.choice("--kind", CALIBRATION_KINDS),
            ),
            exit_code=cc.exit_if("deficit_count"),
        ),
        permission="registry-write",
    )
    cc.add_group(
        subparsers,
        "calibration-frame",
        "calibration frames",
        cc.Command(
            "record",
            "record a captured calibration frame",
            calibration_frames.record_calibration_frame,
            args=(
                cc.req("--plan", "plan_code"),
                cc.opt("--run", "run_code"),
                cc.req("--captured-at", "captured_at"),
                cc.req("--file", "file_path"),
                cc.req("--checksum", "checksum_sha256"),
                cc.arg("--quality-notes", default="", dest="quality_notes"),
            ),
        ),
        cc.read_command(
            "show",
            "show one calibration frame",
            calibration_frames.get_calibration_frame,
            args=(cc.ID,),
            fields={"frame_id": "id"},
            kind="row",
        ),
        cc.paged_command(
            "list",
            "list calibration frames",
            calibration_frames.list_calibration_frames,
            args=(
                cc.opt("--plan", "plan_code"),
                cc.opt("--run", "run_code"),
                cc.choice("--status", CALIBRATION_FRAME_STATUSES),
            ),
        ),
        cc.Command(
            "accept",
            "accept a captured calibration frame",
            calibration_frames.accept_calibration_frame,
            args=(
                cc.ID,
                cc.arg("--quality-notes", default="", dest="quality_notes"),
            ),
            fields={"frame_id": "id", "quality_notes": "quality_notes"},
        ),
        cc.Command(
            "reject",
            "reject a calibration frame (reason required)",
            calibration_frames.reject_calibration_frame,
            args=(
                cc.ID,
                cc.req("--reason"),
                cc.arg("--quality-notes", default="", dest="quality_notes"),
            ),
            fields={"frame_id": "id", "reason": "reason", "quality_notes": "quality_notes"},
        ),
        permission="registry-write",
    )
