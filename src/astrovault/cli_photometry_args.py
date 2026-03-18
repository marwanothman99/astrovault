"""Shared photometry CLI argument shapes.

Decimal magnitude beside integer milli-magnitudes, filters as
argparse choices in their catalogue spelling (``V``, ``g``), and
the night/instrument/filter triple every calibration report
takes. Declared once; the photometry, lightcurve, and
standard-star group modules compose them.

Shared photometry flag shapes
-----------------------------
These declarations exist so the photometry, lightcurve, and
standard-star groups spell the same flags the same way: one
``--filter`` dest, one magnitude pair, one night argument. A
flag spelled per command would drift in dest or default within
a release or two, and the drift would surface as a domain
function receiving ``filter`` where it expected
``filter_name`` -- an error no test of either command alone
would catch if both were self-consistent. Declaring the shapes
here makes consistency structural.

Required versus optional filters
-------------------------------
Analysis commands require a filter, because a light curve
mixed across filters is not a light curve; list commands make
it optional, because browsing across filters is legitimate.
The two declarations are separate names so a command's intent
is readable in its declaration, and changing a command from
one to the other is a visible, reviewable edit.

Defaults are declared here, once
-------------------------------
The quality default of ``good``, the kind default of
``primary``, and the include-suspect switch are declared in
this module so every command that offers them offers the same
default. A default that differed between record and list would
make a point recorded as good invisible to a list defaulting
elsewhere -- the kind of inconsistency that presents as data
loss. Changing a default is therefore a one-line, reviewable
change with system-wide effect, which is exactly the blast
radius a default change should have, made visible.

Night is a date, stated plainly
-------------------------------
The night argument is a calendar date in UTC, matching the
calibration window definition, and its help says so. An
operator at a site whose night straddles UTC midnight names
the date their points fall in; the window arithmetic is the
domain's, stated once, not re-derived per command.

Include-suspect is one switch everywhere
---------------------------------------
The switch that admits suspect points to an analysis is
declared once, so stats, period, fold, and classify all spell
it identically and default identically. An analysis whose
series selection differed by command would make their answers
incomparable for invisible reasons.

One night argument, one window
-----------------------------
Every command that names a night uses this declaration and the
domain's single window definition, so calibrate, zero-point,
and extinction always mean the same hours by the same date.
Two definitions of night in one system would make their
answers quietly incomparable.

Argument names match domain names
--------------------------------
Dests here are the domain functions' parameter names verbatim,
so a declaration reads as the call it will make. Translation
between CLI words and domain words would be a table to drift;
identity cannot drift.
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
