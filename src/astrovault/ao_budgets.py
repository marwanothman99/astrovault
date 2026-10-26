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


def _term_values(values: dict[str, object]) -> dict[str, int]:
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
        {
            "fitting_nm": fitting_nm,
            "temporal_nm": temporal_nm,
            "measurement_nm": measurement_nm,
            "aliasing_nm": aliasing_nm,
            "anisoplanatism_nm": anisoplanatism_nm,
        }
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
    stated = {
        "fitting_nm": fitting_nm,
        "temporal_nm": temporal_nm,
        "measurement_nm": measurement_nm,
        "aliasing_nm": aliasing_nm,
        "anisoplanatism_nm": anisoplanatism_nm,
    }
    changes: dict[str, object] = {}
    if name is not None:
        changes["name"] = vt.require_text(name, "name")
    for field, value in stated.items():
        if value is not None:
            changes[field] = vn.require_int(
                value, field, minimum=va.MIN_TERM_NM, maximum=va.MAX_TERM_NM
            )
    add_notes_change(changes, notes)
    require_changes(changes)
    with store.transaction():
        budget = store.fetch("ao_error_budgets", code, "ao_error_budget")
        merged = {field: changes.get(field, budget[field]) for field in stated}
        _term_values(merged)
        row = apply_update(
            store,
            actor,
            code,
            changes,
            "ao_error_budget.update",
            {"fields": sorted(changes)},
            table="ao_error_budgets",
            label="ao_error_budget",
        )
        return enrich_budget(row)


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
