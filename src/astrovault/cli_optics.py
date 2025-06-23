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

from astrovault import cli_common as cc
from astrovault import exposure_calc, image_quality, iq_reports, throughput
from astrovault.vocab_optics import (
    EXPOSURE_DEFAULT_MAX_SECONDS,
    IQ_DEFAULT_SEEING_THRESHOLDS_MILLI,
    IQ_SOURCES,
    THROUGHPUT_DEFAULT_MAX_DECLINE_BPS,
)
from astrovault.vocab_registry import EXPOSURE_FILTERS

_FILTER = cc.choice("--filter", EXPOSURE_FILTERS, required=True, dest="filter_name")
_FILTER_OPT = cc.choice("--filter", EXPOSURE_FILTERS, dest="filter_name")


def _thresholds(args: argparse.Namespace) -> tuple[int, ...]:
    """Declared seeing thresholds, or the documented defaults."""
    given = args.threshold_milli_list
    return tuple(given) if given else IQ_DEFAULT_SEEING_THRESHOLDS_MILLI


def register_optics(subparsers: Any) -> None:
    _image_quality(subparsers)
    _throughput(subparsers)


def _image_quality(subparsers: Any) -> None:
    cc.registry_group(
        subparsers,
        "iq",
        "image-quality readings and nightly summaries",
        cc.mutate(
            "record",
            "record an image-quality reading at a site",
            image_quality.record_iq_reading,
            (
                cc.site_arg(),
                cc.telescope_arg(required=False),
                cc.req("--recorded-at", "recorded_at"),
                cc.choice("--source", IQ_SOURCES, required=True),
                cc.req("--seeing"),
                cc.opt("--ellipticity"),
                cc.opt("--sky-brightness", "sky_brightness"),
                cc.opt("--extinction"),
                cc.int_arg("--environmental-reading-id", dest="environmental_reading_id"),
                cc.NOTES,
            ),
        ),
        cc.row_command(
            "show",
            "show one image-quality reading",
            image_quality.get_iq_reading,
            (cc.ID,),
            fields={"reading_id": "id"},
        ),
        cc.paged_command(
            "list",
            "list image-quality readings, newest first",
            image_quality.list_iq_readings,
            (
                cc.site_arg(required=False),
                cc.telescope_arg(required=False),
                cc.choice("--source", IQ_SOURCES),
            ),
        ),
        cc.partial_report(
            "nights",
            "per-night seeing medians over a range (exit 1 while empty)",
            iq_reports.iq_nights_report,
            (
                cc.site_arg(),
                cc.opt("--from", "from_date"),
                cc.opt("--to", "to_date"),
                cc.telescope_arg(required=False),
            ),
        ),
        cc.partial_report(
            "summary",
            "nightly IQ summary (exit 1 while empty or over ceiling)",
            iq_reports.nightly_iq_summary,
            (
                cc.site_arg(),
                cc.opt("--night"),
                cc.telescope_arg(required=False),
                cc.arg(
                    "--threshold-milli",
                    action="append",
                    type=int,
                    default=None,
                    dest="threshold_milli_list",
                    help="seeing threshold in milli-arcsec (repeatable)",
                ),
                cc.int_arg("--max-median-seeing-milli", dest="max_median_seeing_milli"),
            ),
            paged=False,
            omit=("threshold_milli_list"),
            derived={"thresholds_milli": _thresholds},
        ),
    )


def _throughput(subparsers: Any) -> None:
    cc.registry_group(
        subparsers,
        "throughput",
        "throughput measurements, trend, exposure calculator",
        cc.mutate(
            "record",
            "record a throughput measurement for an instrument/filter",
            throughput.record_throughput,
            (
                cc.instrument_arg(),
                _FILTER,
                cc.req("--measured-on", "measured_on"),
                cc.int_arg("--throughput-bps", required=True, dest="throughput_bps"),
                cc.req("--zeropoint"),
                cc.opt("--extinction"),
                cc.NOTES,
            ),
        ),
        cc.row_command(
            "show",
            "show one throughput measurement with drift",
            throughput.get_throughput,
            (cc.ID,),
            fields={"measurement_id": "id"},
        ),
        cc.paged_command(
            "list",
            "list throughput measurements, newest first",
            throughput.list_throughput,
            (cc.instrument_arg(required=False), _FILTER_OPT),
        ),
        cc.partial_report(
            "trend",
            "latest-vs-previous drift per pair (exit 1 on decline)",
            throughput.throughput_trend_report,
            (
                cc.instrument_arg(required=False),
                _FILTER_OPT,
                cc.int_arg(
                    "--max-decline-bps",
                    dest="max_decline_bps",
                    default=THROUGHPUT_DEFAULT_MAX_DECLINE_BPS,
                ),
            ),
        ),
        cc.read_command(
            "exposure",
            "required exposure seconds for a target SNR",
            exposure_calc.exposure_plan,
            (
                cc.instrument_arg(),
                _FILTER,
                cc.req("--magnitude"),
                cc.req("--target-snr", "target_snr"),
                cc.req("--sky-brightness", "sky_brightness"),
                cc.req("--pixel-scale", "pixel_scale"),
                cc.opt("--detector", "detector_code"),
                cc.int_arg("--throughput-bps", dest="throughput_bps"),
                cc.opt("--airmass"),
                cc.opt("--extinction"),
                cc.int_arg("--aperture-pixels", dest="aperture_pixels", default=1),
                cc.int_arg(
                    "--max-seconds", dest="max_seconds", default=EXPOSURE_DEFAULT_MAX_SECONDS
                ),
                cc.int_arg("--reference-flux-e-per-s", dest="reference_flux_e_per_s"),
                cc.int_arg("--read-noise-milli-e", dest="read_noise_milli_e"),
                cc.int_arg("--dark-micro-e-per-s-per-pixel", dest="dark_micro_e_per_s_per_pixel"),
            ),
        ),
    )
