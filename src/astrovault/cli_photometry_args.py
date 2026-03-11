"""Shared photometry CLI argument shapes.

Decimal magnitude beside integer milli-magnitudes, filters as
argparse choices in their catalogue spelling (``V``, ``g``), and
the night/instrument/filter triple every calibration report
takes. Declared once; the photometry, lightcurve, and
standard-star group modules compose them.
"""

from __future__ import annotations

from astrovault import cli_common as cc
from astrovault import vocab_photometry as vp

FILTER_REQ = cc.choice("--filter", vp.PHOTOMETRY_FILTERS, required=True, dest="filter_name")
FILTER_OPT = cc.choice("--filter", vp.PHOTOMETRY_FILTERS, dest="filter_name")
QUALITY_OPT = cc.choice("--quality", vp.POINT_QUALITIES, dest="quality")
MAGNITUDE_ARGS = (
    cc.opt("--magnitude"),
    cc.int_arg("--magnitude-milli", dest="magnitude_milli"),
)
UNCERTAINTY_ARGS = (
    cc.opt("--uncertainty"),
    cc.int_arg("--uncertainty-milli", dest="uncertainty_milli"),
)
KNOWN_MAGNITUDE_ARGS = (
    cc.opt("--known-magnitude", "known_magnitude"),
    cc.int_arg("--known-magnitude-milli", dest="known_magnitude_milli"),
)
AIRMASS_ARGS = (
    cc.opt("--airmass"),
    cc.int_arg("--airmass-milli", dest="airmass_milli"),
)
NIGHT_REQ = cc.req("--night")
AT_REQ = cc.req("--at", "observed_at")
INCLUDE_SUSPECT = cc.arg("--include-suspect", action="store_true", dest="include_suspect")
PERIOD_RANGE_ARGS = (
    cc.opt("--min-period-days", "min_period_days"),
    cc.int_arg("--min-period-micro-days", dest="min_period_micro_days"),
    cc.opt("--max-period-days", "max_period_days"),
    cc.int_arg("--max-period-micro-days", dest="max_period_micro_days"),
)
PERIOD_ARGS = (
    cc.opt("--period-days", "period_days"),
    cc.int_arg("--period-micro-days", dest="period_micro_days"),
)
