"""CLI declarations for the ``standard-star`` group.

Declarations only; domain rules live in ``standard_stars`` and
``standard_calibration``. Catalogue work is registry work
(``registry-write``); zero-point and extinction reports are
reads, the zero-point partial (exit 1) when no active standard
was measured that night.

Catalogue writes are registry writes
-----------------------------------
The standard-star catalogue is reference data the whole
calibration chain trusts, so its writes sit under
``registry-write`` with the other catalogues, not under
scheduling with the night's observing actions. Activating a
standard is the trust decision that lets it anchor zero-points;
that decision deserves the stricter permission and the audit
entry that comes with it. Zero-point and extinction reports are
reads with a partial exit: a night that cannot be calibrated
answers completely and exits 1, so a pipeline stops instead of
calibrating against an invented offset.

Magnitude pairs
---------------
Catalogue magnitudes use the same exact-unit argument pairs as
measured points, because a catalogue value of 9.000 and a
measured 9.000 must mean the same integer milli-magnitudes or
every offset computed from them is quietly wrong. Sharing the
argument declarations is what keeps that identity true as flags
evolve.

Activation is the audited decision
---------------------------------
Creating a candidate is bookkeeping; activating a standard is
the decision that lets it move every subsequent zero-point.
The commands keep those acts separate and separately audited,
so the history of a catalogue shows when trust was granted,
by whom, and what the magnitudes were at the time.

Zero-point is a read, activation is a write
-------------------------------------------
Asking what tonight's zero-point is changes nothing;
activating the standard that determines it changes everything
downstream. The permission split between the report commands
and the catalogue commands encodes exactly that difference.

Catalogue reads are open
------------------------
Listing standards and magnitudes is a read available to any
role that may look, because calibration transparency helps
everyone. Only the trust decisions -- create, activate,
retire, revise -- sit behind the registry-write permission.
"""

from __future__ import annotations

from typing import Any

from astrovault import cli_args as ca
from astrovault import cli_command as cmd
from astrovault import cli_groups as cg
from astrovault import cli_photometry_args as pa
from astrovault import standard_calibration, standard_stars
from astrovault import vocab_photometry as vp

_CALIBRATION_ARGS = (pa.FILTER_REQ, ca.instrument_arg(), pa.NIGHT_REQ)


def standard_star_group(subparsers: Any) -> None:
    """Standard catalogue, magnitudes, zero-point, extinction fit."""
    cg.registry_group(
        subparsers,
        "standard-star",
        "standard-star catalogue, zero-points, extinction fits",
        cmd.mutate(
            "create",
            "register a standard star against a target",
            standard_stars.create_standard,
            (
                ca.CODE,
                ca.target_arg(),
                ca.arg("--status", choices=vp.STANDARD_STATUSES, default="candidate"),
                ca.NOTES,
            ),
        ),
        *cg.entity_commands(
            cg.Entity(
                "standard star",
                "standard stars",
                standard_stars.get_standard,
                standard_stars.list_standards,
                vp.STANDARD_STATUSES,
                standard_stars.set_standard_status,
                list_extra=(ca.target_arg(required=False),),
            )
        ),
        cmd.code_mutate(
            "update",
            "correct a standard star's notes",
            standard_stars.update_standard,
            ca.NOTES,
        ),
        cmd.mutate(
            "magnitude-add",
            "add one catalogue magnitude to a standard star",
            standard_stars.add_magnitude,
            (
                ca.req("--standard", "standard_code"),
                pa.FILTER_REQ,
                *pa.MAGNITUDE_ARGS,
                *pa.UNCERTAINTY_ARGS,
                ca.NOTES,
            ),
        ),
        cmd.paged_command(
            "magnitude-list",
            "list catalogue magnitudes",
            standard_stars.list_magnitudes,
            (ca.opt("--standard", "standard_code"), pa.FILTER_OPT),
        ),
        cmd.mutate(
            "magnitude-update",
            "revise one catalogue magnitude",
            standard_stars.update_magnitude,
            (ca.ID, *pa.MAGNITUDE_ARGS, *pa.UNCERTAINTY_ARGS, ca.NOTES),
            fields={"magnitude_id": "id"},
        ),
        cmd.mutate(
            "magnitude-delete",
            "remove one catalogue magnitude",
            standard_stars.delete_magnitude,
            (ca.ID,),
            fields={"magnitude_id": "id"},
        ),
        cmd.partial_report(
            "zero-point",
            "median standard offset one night (exit 1 if none measured)",
            standard_calibration.zero_point,
            _CALIBRATION_ARGS,
            paged=False,
        ),
        cmd.read_command(
            "extinction",
            "exact extinction-coefficient fit for one night",
            standard_calibration.extinction_fit,
            _CALIBRATION_ARGS,
        ),
    )
