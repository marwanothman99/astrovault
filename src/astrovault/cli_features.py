"""CLI declarations for the ``feature`` group: spectral features.

Declarations only; domain rules live in ``spectral_features`` and
``feature_analysis``. Mutations need ``scheduling``; a redshift
group with outliers and a truncated identification list are
partial answers (exit 1 with the full payload).

Features are measurements, not annotations
-----------------------------------------
A spectral feature recorded here is a measured line -- centre,
width, equivalent width, identification -- with provenance to
the spectrum it was measured on. The commands therefore look
like measurement recording, not note-taking: exact integer
units, an instrument that must be a spectrograph, and refusals
when the provenance contradicts the measurement. Identification
is a claim the operator makes and may revise; the measured
centre is not revisable, only supersedeable by a new
measurement, which is why update commands touch identification
and notes and nothing else.

Doppler and velocity words
--------------------------
Radial-velocity derivations from feature centres are reported
with their convention stated in the payload, because a sign
error in velocity is the classic silent corruption: the number
looks plausible either way. The CLI declarations keep the
convention words beside the command that produces them so the
command reference, generated from these declarations, carries
the warning where an operator will actually read it.

Identification versus measurement
--------------------------------
The measured centre of a feature and the identification of
which transition it is are different claims with different
lifetimes. The commands let identification be revised as
knowledge improves while the measurement stands, so the record
shows both what was seen and what it was believed to be, and
when the belief changed.

Widths and equivalent widths are exact too
-----------------------------------------
Feature widths arrive in the same exact integer units as
centres, so a line's measured shape survives storage without
float rounding. Derived quantities state their convention in
the payload, for the same reason velocities do: a width
without a definition is a number looking for a misunderstanding.

Features belong to spectra
--------------------------
A feature without its spectrum is a number without provenance,
so the spectrum reference is required and checked. The check
is the same provenance discipline as photometry points citing
exposures: contradiction is refused, absence is not invented.

Re-identification is audited
---------------------------
Changing what a feature is believed to be records actor and
fields, because identifications feed velocity and abundance
work downstream. The measurement stands; the belief's history
is preserved beside it.
"""

from __future__ import annotations

from typing import Any

from astrovault import cli_args as ca
from astrovault import cli_command as cmd
from astrovault import cli_groups as cg
from astrovault import cli_spectroscopy_args as sa
from astrovault import feature_analysis, feature_identify, spectral_features
from astrovault import vocab_spectroscopy as vs


def feature_group(subparsers: Any) -> None:
    """Feature registry plus identification/redshift/Doppler analysis."""
    cg.scheduling_group(
        subparsers,
        "feature",
        "spectral features, identification, redshift, Doppler velocity",
        cmd.mutate(
            "record",
            "record a measured spectral feature",
            spectral_features.record_feature,
            (
                ca.target_arg(required=False),
                ca.opt("--product", "product_code"),
                ca.instrument_arg(required=False),
                ca.opt("--at", "observed_at"),
                *sa.WAVELENGTH_ARGS,
                *sa.REST_ARGS,
                ca.choice("--kind", vs.FEATURE_KINDS, required=True),
                ca.text_arg("--element"),
                *sa.MEASUREMENT_ARGS,
                ca.NOTES,
            ),
        ),
        cmd.row_command(
            "show",
            "show one spectral feature",
            spectral_features.get_feature,
            (ca.ID,),
            fields={"feature_id": "id"},
        ),
        cmd.paged_command(
            "list",
            "list spectral features in wavelength order",
            spectral_features.list_features,
            (
                ca.target_arg(required=False),
                ca.opt("--product", "product_code"),
                ca.instrument_arg(required=False),
                ca.choice("--kind", vs.FEATURE_KINDS),
                ca.opt("--element"),
                *sa.WINDOW_ARGS,
            ),
        ),
        cmd.mutate(
            "update",
            "correct a feature measurement (provenance is fixed)",
            spectral_features.update_feature,
            (
                ca.ID,
                *sa.WAVELENGTH_ARGS,
                *sa.REST_ARGS,
                ca.arg(
                    "--clear-rest-wavelength",
                    action="store_true",
                    dest="clear_rest_wavelength",
                ),
                ca.choice("--kind", vs.FEATURE_KINDS),
                ca.opt("--element"),
                *sa.MEASUREMENT_ARGS,
                ca.NOTES,
            ),
            fields={"feature_id": "id"},
        ),
        cmd.mutate(
            "delete",
            "delete a feature recorded in error",
            spectral_features.delete_feature,
            (ca.ID,),
            fields={"feature_id": "id"},
        ),
        cmd.read_command(
            "identify",
            "rank catalogue candidates for an observed wavelength",
            feature_identify.identify_feature,
            (
                ca.int_arg("--feature-id", dest="feature_id"),
                *sa.WAVELENGTH_ARGS,
                ca.int_arg(
                    "--tolerance-milli-angstrom",
                    dest="tolerance_milli_angstrom",
                    default=vs.DEFAULT_IDENTIFY_TOLERANCE_MILLI_ANGSTROM,
                ),
                sa.TYPE_ARG,
                ca.int_arg("--assumed-redshift-micro", dest="assumed_redshift_micro", default=0),
                ca.int_arg("--limit", default=vs.DEFAULT_IDENTIFY_LIMIT),
            ),
            exit_code=cmd.exit_if("truncated"),
        ),
        cmd.partial_report(
            "redshift",
            "median redshift of a feature group (exit 1 on outliers)",
            feature_analysis.redshift_estimate,
            (
                ca.arg(
                    "--feature-id",
                    action="append",
                    type=int,
                    default=None,
                    dest="feature_ids",
                ),
                ca.target_arg(required=False),
                ca.opt("--product", "product_code"),
                ca.int_arg(
                    "--tolerance-micro",
                    dest="tolerance_micro",
                    default=vs.DEFAULT_REDSHIFT_TOLERANCE_MICRO,
                ),
            ),
            paged=False,
        ),
        cmd.read_command(
            "doppler",
            "Doppler velocity of a feature against its rest wavelength",
            feature_analysis.doppler_feature,
            (ca.ID, *sa.REST_ARGS),
            fields={"feature_id": "id"},
        ),
        cmd.mutate_report(
            "record-rv",
            "record a feature's Doppler velocity into the RV series",
            feature_analysis.record_feature_rv,
            (
                ca.ID,
                ca.opt("--uncertainty-m-s", "uncertainty_m_s"),
                ca.int_arg("--uncertainty-milli-m-s", dest="uncertainty_milli_m_s"),
                ca.opt("--at", "observed_at"),
                ca.instrument_arg(required=False),
                ca.opt("--candidate", "candidate_code"),
                ca.int_arg("--exposure-id", dest="exposure_id"),
                ca.NOTES,
            ),
            fields={"feature_id": "id"},
        ),
    )
