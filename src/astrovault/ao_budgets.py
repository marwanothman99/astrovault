"""AO error budgets: declared terms, RSS total, measured comparison.

A budget declares the five classical error terms for one AO system
in whole nanometres -- fitting, temporal (servo lag), measurement
(noise), aliasing, and anisoplanatism -- as a design or as-built
statement. Terms combine by root-sum-square under the independence
assumption the model module states; the total and the dominant term
derive at read time, with the dominant term's share of total
variance in floored basis points, because the dominant term is where
the next engineering effort belongs and its variance share says how
much that effort can win. A budget of five zeros is refused: it
claims a perfect system, and the honest statement of no budget is
no budget row. Superseded budgets stay readable; a design budget
and its as-built successor are both history.

The comparison report answers whether the system meets its budget:
measured residual -- stated, or the latest performance row's
residual when unstated -- against the RSS total, exiting partial
while the measurement is over budget or while no measurement exists
to compare. With a wavelength stated it also reports the Maréchal
Strehl the budget total and the measurement each predict, so the
budget reads in the unit observers feel. The comparison never
rewrites the budget to fit the measurement; that decision is an
audited update with new terms, made by a person.

Why budgets are versioned by supersession
-----------------------------------------
An error budget is a claim about a system at a point in its life.
When the claim changes -- a faster camera cuts measurement error, a
new reconstructor cuts aliasing -- the old budget is superseded, not
edited into the new one, so a comparison run last season still
refers to the budget that was active then. Updates exist for
correcting mistakes in a budget that has not yet been relied on;
status changes mark the boundary between draft thinking and the
record. The distinction is social as much as technical, and the
vocabulary makes it visible in every list view.

Variance share, not amplitude share
-----------------------------------
The dominant term is reported with its share of total variance, not
its share of the root-sum-square amplitude, because variance is what
adds. A term at seventy percent of the amplitude carries half the
variance, and improvement effort allocated by amplitude share would
systematically underfund the dominant term. Reporting the variance
share makes the engineering priority legible: halving the dominant
term's variance contribution is the only move that matters until it
stops dominating.

Over budget is a partial answer, not an error
---------------------------------------------
A comparison that finds the system over budget has succeeded as a
measurement and failed as a hope. It exits as a partial answer so
scripts can branch on it without parsing text, while still printing
the full comparison -- margin, dominant term, predicted Strehl --
that the operator needs to decide what to do next. Refusing to print
would hide exactly the numbers that explain the failure.

Terms are named, never positional
---------------------------------
The five terms are stated by name in every interface, never as a
list in declared order. A positional list would make a transposed
pair -- temporal and measurement swapped in a spreadsheet export --
undetectable, and the dominant-term report would then send engineers
to improve the wrong subsystem with complete confidence. Named
terms cost a few characters per statement and buy immunity to the
most plausible data-entry error in the whole budget workflow.

Comparison source is always named
---------------------------------
A budget comparison states whether its measured residual was
supplied by the caller or taken from the latest performance row,
and if the latter, at what instant. Without the source, an over-
budget verdict from a stale row looks identical to one from this
morning's measurement, and the response -- investigate the system
versus record a fresh row -- is opposite. Naming the source makes
the verdict actionable without a second query.

Superseded budgets remain comparable
-----------------------------------
A superseded budget can still be compared against a stated
measured residual, because the historical question -- did the
system meet the budget it was built to -- outlives the budget's
active life. Status governs which budget is current, not which
budgets may be read.

Budget names carry the phase, codes carry identity
--------------------------------------------------
Names like "design budget" and "commissioning budget" are for
humans scanning a list; the code is the identity comparisons and
audits reference. Renaming a budget therefore never breaks a
reference, and two budgets may share a name across systems without
ambiguity.

Creating a budget requires a nonzero term
-----------------------------------------
An all-zero budget claims a perfect system and would make every
comparison a failure with no dominant term to improve. Refusing it
at creation keeps the comparison report meaningful by construction.

Term updates merge before judging emptiness
-------------------------------------------
Zeroing one term is judged against the merged budget, so a budget
can shed a term that no longer applies while remaining a real
budget through its other terms.

Dominant ties break by declared order
-------------------------------------
Equal largest terms report the earliest in the standard
decomposition, deterministically, every time.

Variance share floors, never rounds up
--------------------------------------
A share must not claim more of the variance than the term carries.

Comparison names its measured source
-----------------------------------
Stated, or latest performance with its instant.

Variance share sets the priority
--------------------------------
Amplitude share would underfund the dominant term.

A budget comparison against the latest performance row names that
row's instant, so a stale measurement cannot masquerade as this
morning's verdict about the system.
"""

from __future__ import annotations

from astrovault import validation_numbers as vn
from astrovault import validation_text as vt
from astrovault import vocab_ao as va
from astrovault.ao_model import (
    budget_terms,
    dominant_term,
    marechal_reliable,
    predicted_strehl_bps,
    rss_total_nm,
)
from astrovault.errors import refuse
from astrovault.registry_shapes import entity_shapes, inserter
from astrovault.registry_write import add_notes_change, apply_update, coded_values, require_changes
from astrovault.store import Row, Store


def enrich_budget(row: Row) -> Row:
    """RSS total, dominant term, and its variance share, derived."""
    terms = budget_terms(row)
    total = rss_total_nm(terms)
    dominant = dominant_term(terms)
    squares = sum(value * value for value in terms.values())
    row["total_rss_nm"] = total
    row["dominant_term"] = dominant
    row["dominant_term_nm"] = terms[dominant]
    row["dominant_variance_share_bps"] = vn.share_bps(terms[dominant] ** 2, squares)
    return row


_insert = inserter("ao_error_budgets", "ao_error_budget", enrich=enrich_budget)
get_ao_budget, list_ao_budgets, set_ao_budget_status = entity_shapes(
    "ao_error_budgets",
    "ao_error_budget",
    va.BUDGET_STATUSES,
    va.BUDGET_TRANSITIONS,
    ("code", "name", "notes"),
    enrich=enrich_budget,
    filters=(("ao_system_code", None),),
)


def _stated_terms(
    fitting_nm: int | None,
    temporal_nm: int | None,
    measurement_nm: int | None,
    aliasing_nm: int | None,
    anisoplanatism_nm: int | None,
) -> dict[str, int | None]:
    """The five term fields as one mapping, in declared order."""
    values = (fitting_nm, temporal_nm, measurement_nm, aliasing_nm, anisoplanatism_nm)
    return {f"{term}_nm": value for term, value in zip(va.BUDGET_TERMS, values, strict=True)}


def term_changes_to_fields(term_changes: dict[str, int]) -> dict[str, object]:
    """Term-keyed changes as column-keyed update fields."""
    return {f"{term}_nm": value for term, value in term_changes.items()}


def _term_values(values: dict[str, int | None]) -> dict[str, int]:
    terms = budget_terms(values)
    if not any(terms.values()):
        raise refuse("empty_error_budget", "an error budget with every term zero claims perfection")
    return {f"{term}_nm": value for term, value in terms.items()}


def create_ao_budget(
    store: Store,
    *,
    actor: str,
    code: str,
    ao_system_code: str,
    name: str,
    fitting_nm: int,
    temporal_nm: int,
    measurement_nm: int,
    aliasing_nm: int,
    anisoplanatism_nm: int,
    status: str = "active",
    notes: str = "",
) -> Row:
    """Declare one error budget for an AO system, audited."""
    actor, code = vt.require_actor_code(actor, code)
    ao_system_code = vt.require_code(ao_system_code, "ao_system_code")
    terms = _term_values(
        _stated_terms(fitting_nm, temporal_nm, measurement_nm, aliasing_nm, anisoplanatism_nm)
    )
    values = coded_values(
        code,
        status=vt.require_choice(status, va.BUDGET_STATUSES, "status"),
        ao_system_code=ao_system_code,
        name=vt.require_text(name, "name"),
        notes=vt.optional_text(notes, "notes"),
        **terms,
    )
    with store.transaction():
        store.fetch("ao_systems", ao_system_code, "ao_system")
        return _insert(store, values, actor, ao_system_code=ao_system_code)


def update_ao_budget(
    store: Store,
    *,
    actor: str,
    code: str,
    name: str | None = None,
    fitting_nm: int | None = None,
    temporal_nm: int | None = None,
    measurement_nm: int | None = None,
    aliasing_nm: int | None = None,
    anisoplanatism_nm: int | None = None,
    notes: str | None = None,
) -> Row:
    """Correct a budget's name or terms; the merged budget must stand."""
    actor, code = vt.require_actor_code(actor, code)
    stated = _stated_terms(fitting_nm, temporal_nm, measurement_nm, aliasing_nm, anisoplanatism_nm)
    changes: dict[str, object] = {}
    if name is not None:
        changes["name"] = vt.require_text(name, "name")
    term_changes: dict[str, int] = {}
    for field, value in stated.items():
        if value is not None:
            term_changes[field.removesuffix("_nm")] = vn.require_int(
                value, field, minimum=va.MIN_TERM_NM, maximum=va.MAX_TERM_NM
            )
    changes.update(term_changes_to_fields(term_changes))
    add_notes_change(changes, notes)
    require_changes(changes)
    with store.transaction():
        budget = store.fetch("ao_error_budgets", code, "ao_error_budget")
        merged = {**budget_terms(budget), **term_changes}
        if not any(merged.values()):
            raise refuse(
                "empty_error_budget", "an error budget with every term zero claims perfection"
            )
        detail = {"fields": sorted(changes)}
        updated = apply_update(
            store,
            actor,
            code,
            changes,
            "ao_error_budget.update",
            detail,
            table="ao_error_budgets",
            label="ao_error_budget",
        )
        return enrich_budget(updated)


def compare_ao_budget(
    store: Store,
    code: str,
    *,
    measured_nm: int | None = None,
    wavelength_nm: int | None = None,
) -> dict[str, object]:
    """Budget total against measured residual; partial while over.

    The measurement is stated, or the system's latest performance
    residual. No measurement is a partial answer, not a pass.
    """
    budget = get_ao_budget(store, code)
    measured = vn.optional_int(
        measured_nm, "measured_nm", minimum=va.MIN_RESIDUAL_NM, maximum=va.MAX_RESIDUAL_NM
    )
    source = "stated"
    recorded_at = None
    if measured is None:
        latest = store.query_one(
            "SELECT residual_rms_nm, recorded_at FROM ao_performance "
            "WHERE ao_system_code = ? ORDER BY recorded_at DESC, id DESC LIMIT 1",
            (budget["ao_system_code"],),
        )
        if latest is not None:
            measured = int(latest["residual_rms_nm"])
            recorded_at = latest["recorded_at"]
            source = "latest-performance"
    total = int(budget["total_rss_nm"])
    report: dict[str, object] = {
        "budget": budget,
        "total_rss_nm": total,
        "dominant_term": budget["dominant_term"],
        "measured_residual_nm": measured,
        "measured_source": source if measured is not None else None,
        "measured_at": recorded_at,
        "ok": measured is not None and measured <= total,
        "over_by_nm": max(0, measured - total) if measured is not None else None,
        "margin_nm": total - measured if measured is not None else None,
    }
    if wavelength_nm is not None:
        wavelength = vn.require_int(
            wavelength_nm,
            "wavelength_nm",
            minimum=va.MIN_WAVELENGTH_NM,
            maximum=va.MAX_WAVELENGTH_NM,
        )
        report["wavelength_nm"] = wavelength
        report["budget_predicted_strehl_bps"] = predicted_strehl_bps(total, wavelength)
        report["measured_predicted_strehl_bps"] = (
            predicted_strehl_bps(measured, wavelength) if measured is not None else None
        )
        report["marechal_reliable"] = marechal_reliable(total, wavelength)
    return report
