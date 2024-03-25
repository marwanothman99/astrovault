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
                cc.arg("code"),
                cc.arg("--instrument", required=True, dest="instrument_code"),
                cc.arg("--kind", required=True, choices=CALIBRATION_KINDS),
                cc.arg("--cadence", required=True, choices=CALIBRATION_CADENCES),
                cc.arg("--required-count", type=int, required=True, dest="required_count"),
                cc.arg(
                    "--exposure-seconds",
                    required=True,
                    dest="exposure_seconds",
                    help="exact decimal seconds, stored as integer milliseconds",
                ),
                cc.arg("--valid-from", default=None, dest="valid_from"),
                cc.arg("--valid-until", default=None, dest="valid_until"),
                cc.arg("--notes", default=""),
            ),
            permission="registry-write",
        ),
        cc.show_command("calibration plan", calibration_plans.get_calibration_plan),
        cc.list_command(
            "calibration plans",
            calibration_plans.list_calibration_plans,
            extra_args=(
                cc.arg("--instrument", default=None, dest="instrument_code"),
                cc.arg("--kind", default=None, choices=CALIBRATION_KINDS),
            ),
        ),
        cc.status_command(
            "calibration plan",
            CALIBRATION_PLAN_STATUSES,
            calibration_plans.set_calibration_plan_status,
            "registry-write",
        ),
        cc.Command(
            "coverage",
            "accepted frames vs required per plan (exit 1 on any deficit)",
            calibration_frames.calibration_coverage,
            args=(
                cc.arg("--from", required=True, dest="from_date"),
                cc.arg("--to", required=True, dest="to_date"),
                cc.arg("--instrument", default=None, dest="instrument_code"),
                cc.arg("--kind", default=None, choices=CALIBRATION_KINDS),
            ),
            mutating=False,
            kind="report",
            exit_code=cc.exit_if("deficit_count"),
            permission="read",
        ),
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
                cc.arg("--plan", required=True, dest="plan_code"),
                cc.arg("--run", default=None, dest="run_code"),
                cc.arg("--captured-at", required=True, dest="captured_at"),
                cc.arg("--file", required=True, dest="file_path"),
                cc.arg("--checksum", required=True, dest="checksum_sha256"),
                cc.arg("--quality-notes", default="", dest="quality_notes"),
            ),
            permission="registry-write",
        ),
        cc.Command(
            "show",
            "show one calibration frame",
            calibration_frames.get_calibration_frame,
            args=(cc.arg("id", type=int),),
            fields={"frame_id": "id"},
            mutating=False,
            permission="read",
        ),
        cc.paged_command(
            "list",
            "list calibration frames",
            calibration_frames.list_calibration_frames,
            args=(
                cc.arg("--plan", default=None, dest="plan_code"),
                cc.arg("--run", default=None, dest="run_code"),
                cc.arg("--status", default=None, choices=CALIBRATION_FRAME_STATUSES),
            ),
        ),
        cc.Command(
            "accept",
            "accept a captured calibration frame",
            calibration_frames.accept_calibration_frame,
            args=(
                cc.arg("id", type=int),
                cc.arg("--quality-notes", default="", dest="quality_notes"),
            ),
            fields={"frame_id": "id", "quality_notes": "quality_notes"},
            permission="registry-write",
        ),
        cc.Command(
            "reject",
            "reject a calibration frame (reason required)",
            calibration_frames.reject_calibration_frame,
            args=(
                cc.arg("id", type=int),
                cc.arg("--reason", required=True),
                cc.arg("--quality-notes", default="", dest="quality_notes"),
            ),
            fields={"frame_id": "id", "reason": "reason", "quality_notes": "quality_notes"},
            permission="registry-write",
        ),
    )
