"""Shared period-search report shaping for RV and light curves.

The Lomb-Scargle core lives in ``periodogram``; this module
states everything around it that both callers share: period
bound parsing within the declared caps, search validation, the
peak and report payload shapes in caller unit words, and the
validate-run-report sequence itself. A caller supplies its
series, its identity words, and its amplitude keys, and nothing
else -- so the two surfaces cannot drift in grid, caps, or
report shape while their units stay honestly distinct.

One report shape, two unit systems
---------------------------------
Radial velocities and magnitudes share the search but not the
words: a semi-amplitude in milli-magnitudes and one in
milli-metres-per-second must never be confusable in a payload,
so the caller supplies its amplitude keys and this module
guarantees everything else -- grid, caps, peak shape, method
note -- is identical. That guarantee is the point of the split:
when the false-alarm approximation improves, both surfaces
improve in one commit, and a script that parses one report
parses the other up to the unit words it already knows.

Bounds as a tuple
-----------------
Callers pass their six bound values as one tuple in declared
order, exactly as received from their own signatures, so the
validation here sees the operator's spellings -- decimal text
or integer micro-days -- and refuses ambiguity in one place.
Converting bounds in the caller would duplicate the exact-unit
rules; converting them here keeps the refusal codes identical
across both searches.

Method notes travel with numbers
--------------------------------
The report carries its method and false-alarm caveats as
payload fields, not only as documentation, because payloads
are what scripts store and papers quote. A peak copied into a
notebook without its approximation warning becomes a claim the
system never made; embedding the warning in the data is how
the system keeps its claims attached to their qualifications.

Identity words belong to the caller
----------------------------------
The report's identity fields -- target, filter, instrument, or
candidate -- are supplied by the caller and merged unchanged,
so this module never learns what a target is. That ignorance
is what makes the shared shape safe: the search machinery
cannot accidentally filter, rename, or reinterpret the
caller's identity, and the payload a script receives names
exactly what it asked about.

Caps are declared, not tuned silently
-------------------------------------
Grid caps come from the vocabulary and are echoed through the
report's grid fields. Raising a cap is a reviewed change with
a performance consequence stated, not a constant quietly
edited when a search felt slow.

Bounds echo in every report
---------------------------
Minimum and maximum searched period, oversample, and grid size
are reported with the peaks, so a peak at the range edge is
recognisable as such and a search can be repeated exactly from
its own report. Reproducibility is a payload property here, not
a hope about notebooks.
"""






from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from astrovault import validation_numbers as vn
from astrovault import vocab_exoplanets as vx
from astrovault.errors import refuse, state
from astrovault.periodogram import SearchResult, lomb_scargle


def parse_period_bound(
    text: str | int | None, micro: int | None, field: str, *, minimum: int, maximum: int
) -> int:
    """One period bound as exact micro-days within declared limits."""
    return vn.parse_exact_bounded(
        text, micro, vn.parse_decimal_micro, field, minimum=minimum, maximum=maximum
    )


def validate_search(
    *,
    min_period_days: str | int | None,
    min_period_micro_days: int | None,
    max_period_days: str | int | None,
    max_period_micro_days: int | None,
    oversample: int,
    top: int,
    min_period_micro: int,
    max_period_micro: int,
    max_oversample: int,
    max_top: int,
) -> tuple[int, int, int, int]:
    """Validated (min period, max period, oversample, top) for a search."""
    min_period = parse_period_bound(
        min_period_days,
        min_period_micro_days,
        "min_period_days",
        minimum=min_period_micro,
        maximum=max_period_micro,
    )
    max_period = parse_period_bound(
        max_period_days,
        max_period_micro_days,
        "max_period_days",
        minimum=min_period_micro,
        maximum=max_period_micro,
    )
    if min_period >= max_period:
        raise refuse(
            "invalid_period_range",
            f"min_period_days {vn.format_micro(min_period)} must be below "
            f"max_period_days {vn.format_micro(max_period)}",
        )
    return (
        min_period,
        max_period,
        vn.require_int(oversample, "oversample", minimum=1, maximum=max_oversample),
        vn.require_int(top, "top", minimum=1, maximum=max_top),
    )


def peak_records(
    result: SearchResult, *, amplitude_milli_key: str, amplitude_key: str
) -> list[dict[str, object]]:
    """Peak payload rows with the caller's amplitude unit words."""
    return [
        {
            "rank": rank,
            "period_micro_days": peak.period_micro_days,
            "period_days": vn.format_micro(peak.period_micro_days),
            "frequency_micro_cycles_per_day": peak.frequency_micro_cycles_per_day,
            "power_milli": peak.power_milli,
            "power": vn.format_milli(peak.power_milli),
            amplitude_milli_key: peak.semi_amplitude_milli,
            amplitude_key: vn.format_milli(peak.semi_amplitude_milli),
            "phase_of_maximum_milli": peak.phase_of_maximum_milli,
            "false_alarm_ppm": peak.false_alarm_ppm,
            "log10_false_alarm_milli": peak.log10_false_alarm_milli,
        }
        for rank, peak in enumerate(result.peaks, start=1)
    ]


def search_payload(
    identity: dict[str, object],
    *,
    count: int,
    result: SearchResult,
    min_period: int,
    max_period: int,
    oversample: int,
    records: list[dict[str, object]],
    extra: dict[str, object] | None = None,
) -> dict[str, object]:
    """The shared period-search report shape around caller identity."""
    return {
        **identity,
        "observation_count": count,
        "baseline_milli_days": round(result.baseline_days * 1000),
        "min_period_days": vn.format_micro(min_period),
        "max_period_days": vn.format_micro(max_period),
        "oversample": oversample,
        "frequency_count": result.frequency_count,
        "independent_frequencies_milli": round(result.independent_frequencies * 1000),
        "method": "generalised Lomb-Scargle (floating mean, inverse-variance weights)",
        "false_alarm_note": (
            "approximation over roughly independent frequencies; aliases and "
            "correlated noise move the true rate"
        ),
        **(extra or {}),
        "records": records,
        "total": len(records),
    }


@dataclass(frozen=True)
class SearchCaps:
    """Declared grid limits one caller imposes on a search."""

    min_period_micro: int
    max_period_micro: int
    max_oversample: int
    max_top: int
    max_frequencies: int
    max_work: int


def run_search(
    identity: dict[str, object],
    *,
    moments: list[datetime],
    values: list[float],
    sigmas: list[float],
    bounds: tuple[str | int | None, int | None, str | int | None, int | None, int, int],
    caps: SearchCaps,
    noun: str,
    amplitude_milli_key: str,
    amplitude_key: str,
    baseline_message: str,
    extra: dict[str, object] | None = None,
) -> dict[str, object]:
    """Validate bounds, run the search, and shape the shared report.

    ``bounds`` is (min days, min micro-days, max days, max
    micro-days, oversample, top) exactly as the caller received
    them; ``moments`` are datetimes, converted to days from the
    first. The caller states its identity, its amplitude unit
    words, and the noun its insufficient-baseline error uses.
    """
    min_period, max_period, oversample, top = validate_search(
        min_period_days=bounds[0],
        min_period_micro_days=bounds[1],
        max_period_days=bounds[2],
        max_period_micro_days=bounds[3],
        oversample=bounds[4],
        top=bounds[5],
        min_period_micro=caps.min_period_micro,
        max_period_micro=caps.max_period_micro,
        max_oversample=caps.max_oversample,
        max_top=caps.max_top,
    )
    first = moments[0]
    times = [(moment - first).total_seconds() / 86_400.0 for moment in moments]
    if times[-1] - times[0] <= 0:
        raise state("insufficient_baseline", baseline_message)
    result = lomb_scargle(
        times,
        values,
        sigmas,
        min_period_micro_days=min_period,
        max_period_micro_days=max_period,
        oversample=oversample,
        top=top,
        max_frequencies=caps.max_frequencies,
        max_work=caps.max_work,
        noun=noun,
    )
    return search_payload(
        identity,
        count=len(values),
        result=result,
        min_period=min_period,
        max_period=max_period,
        oversample=oversample,
        records=peak_records(
            result, amplitude_milli_key=amplitude_milli_key, amplitude_key=amplitude_key
        ),
        extra=extra,
    )


SEARCH_CAPS = SearchCaps(
    min_period_micro=vx.MIN_PERIOD_MICRO_DAYS,
    max_period_micro=vx.MAX_PERIOD_MICRO_DAYS,
    max_oversample=vx.MAX_OVERSAMPLE,
    max_top=vx.MAX_TOP_PEAKS,
    max_frequencies=vx.MAX_PERIODOGRAM_FREQUENCIES,
    max_work=vx.MAX_PERIODOGRAM_WORK,
)


def period_bound(text: str | int | None, micro: int | None, field: str) -> int:
    """One period bound as exact micro-days within the shared limits."""
    return parse_period_bound(
        text,
        micro,
        field,
        minimum=SEARCH_CAPS.min_period_micro,
        maximum=SEARCH_CAPS.max_period_micro,
    )
