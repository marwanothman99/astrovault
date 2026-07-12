"""CLI surface for image quality and throughput.

Declarations only; domain rules live in ``image_quality``,
``iq_reports``, ``throughput``, and ``exposure_calc``. Partial answers
exit 1 with the full payload: the nightly IQ summary while the night
is empty or its median seeing exceeds a declared ceiling, and the
throughput trend while any pair's decline exceeds tolerance, and
the per-night ``iq nights`` trend while its range holds no
readings. ``throughput exposure`` is a read: it solves for the
required seconds from the latest measurement (or an explicit
throughput override) and refuses unreachable or saturating
targets with a typed state error rather than printing a number
nobody can take. Mutations declare the ``registry-write``
permission group.
"""

from __future__ import annotations

import argparse
from typing import Any

from astrovault import cli_args as ca
from astrovault import cli_command as cmd
from astrovault import cli_groups as cg
from astrovault import exposure_calc, image_quality, iq_reports, throughput
from astrovault.vocab_optics import (
    EXPOSURE_DEFAULT_MAX_SECONDS,
    IQ_DEFAULT_SEEING_THRESHOLDS_MILLI,
    IQ_SOURCES,
    THROUGHPUT_DEFAULT_MAX_DECLINE_BPS,
)
from astrovault.vocab_registry import EXPOSURE_FILTERS

_FILTER = ca.choice("--filter", EXPOSURE_FILTERS, required=True, dest="filter_name")
_FILTER_OPT = ca.choice("--filter", EXPOSURE_FILTERS, dest="filter_name")


def _thresholds(args: argparse.Namespace) -> tuple[int, ...]:
    """Declared seeing thresholds, or the documented defaults."""
    given = args.threshold_milli_list
    return tuple(given) if given else IQ_DEFAULT_SEEING_THRESHOLDS_MILLI


def register_optics(subparsers: Any) -> None:
    _image_quality(subparsers)
    _throughput(subparsers)


def _image_quality(subparsers: Any) -> None:
    cg.registry_group(
        subparsers,
        "iq",
        "image-quality readings and nightly summaries",
        cmd.mutate(
            "record",
            "record an image-quality reading at a site",
            image_quality.record_iq_reading,
            (
                ca.site_arg(),
                ca.telescope_arg(required=False),
                ca.req("--recorded-at", "recorded_at"),
                ca.choice("--source", IQ_SOURCES, required=True),
                ca.req("--seeing"),
                ca.opt("--ellipticity"),
                ca.opt("--sky-brightness", "sky_brightness"),
                ca.opt("--extinction"),
                ca.int_arg("--environmental-reading-id", dest="environmental_reading_id"),
                ca.NOTES,
            ),
        ),
        cmd.row_command(
            "show",
            "show one image-quality reading",
            image_quality.get_iq_reading,
            (ca.ID,),
            fields={"reading_id": "id"},
        ),
        cmd.paged_command(
            "list",
            "list image-quality readings, newest first",
            image_quality.list_iq_readings,
            (
                ca.site_arg(required=False),
                ca.telescope_arg(required=False),
                ca.choice("--source", IQ_SOURCES),
            ),
        ),
        cmd.partial_report(
            "nights",
            "per-night seeing medians over a range (exit 1 while empty)",
            iq_reports.iq_nights_report,
            (
                ca.site_arg(),
                ca.opt("--from", "from_date"),
                ca.opt("--to", "to_date"),
                ca.telescope_arg(required=False),
            ),
        ),
        cmd.partial_report(
            "summary",
            "nightly IQ summary (exit 1 while empty or over ceiling)",
            iq_reports.nightly_iq_summary,
            (
                ca.site_arg(),
                ca.opt("--night"),
                ca.telescope_arg(required=False),
                ca.arg(
                    "--threshold-milli",
                    action="append",
                    type=int,
                    default=None,
                    dest="threshold_milli_list",
                    help="seeing threshold in milli-arcsec (repeatable)",
                ),
                ca.int_arg("--max-median-seeing-milli", dest="max_median_seeing_milli"),
            ),
            paged=False,
            omit=("threshold_milli_list"),
            derived={"thresholds_milli": _thresholds},
        ),
    )


def _throughput(subparsers: Any) -> None:
    cg.registry_group(
        subparsers,
        "throughput",
        "throughput measurements, trend, exposure calculator",
        cmd.mutate(
            "record",
            "record a throughput measurement for an instrument/filter",
            throughput.record_throughput,
            (
                ca.instrument_arg(),
                _FILTER,
                ca.req("--measured-on", "measured_on"),
                ca.int_arg("--throughput-bps", required=True, dest="throughput_bps"),
                ca.req("--zeropoint"),
                ca.opt("--extinction"),
                ca.NOTES,
            ),
        ),
        cmd.row_command(
            "show",
            "show one throughput measurement with drift",
            throughput.get_throughput,
            (ca.ID,),
            fields={"measurement_id": "id"},
        ),
        cmd.paged_command(
            "list",
            "list throughput measurements, newest first",
            throughput.list_throughput,
            (ca.instrument_arg(required=False), _FILTER_OPT),
        ),
        cmd.partial_report(
            "trend",
            "latest-vs-previous drift per pair (exit 1 on decline)",
            throughput.throughput_trend_report,
            (
                ca.instrument_arg(required=False),
                _FILTER_OPT,
                ca.int_arg(
                    "--max-decline-bps",
                    dest="max_decline_bps",
                    default=THROUGHPUT_DEFAULT_MAX_DECLINE_BPS,
                ),
            ),
        ),
        cmd.read_command(
            "exposure",
            "required exposure seconds for a target SNR",
            exposure_calc.exposure_plan,
            (
                ca.instrument_arg(),
                _FILTER,
                ca.req("--magnitude"),
                ca.req("--target-snr", "target_snr"),
                ca.req("--sky-brightness", "sky_brightness"),
                ca.req("--pixel-scale", "pixel_scale"),
                ca.opt("--detector", "detector_code"),
                ca.int_arg("--throughput-bps", dest="throughput_bps"),
                ca.opt("--airmass"),
                ca.opt("--extinction"),
                ca.int_arg("--aperture-pixels", dest="aperture_pixels", default=1),
                ca.int_arg(
                    "--max-seconds", dest="max_seconds", default=EXPOSURE_DEFAULT_MAX_SECONDS
                ),
                ca.int_arg("--reference-flux-e-per-s", dest="reference_flux_e_per_s"),
                ca.int_arg("--read-noise-milli-e", dest="read_noise_milli_e"),
                ca.int_arg("--dark-micro-e-per-s-per-pixel", dest="dark_micro_e_per_s_per_pixel"),
            ),
        ),
    )
