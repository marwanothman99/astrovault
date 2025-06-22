"""Mirror forecasts and the recoat-due report.

The report judges installed and stored mirrors (one already in
coating is being recoated; a retired one is done) against a
predicted-reflectivity threshold, optionally at a horizon date, and
is a partial answer (exit 1) while any mirror is due. Records are
the due mirrors only, worst predicted reflectivity first; the judged
and in-coating counts ride beside them so an empty report still says
how much of the fleet it looked at.

The optic-train report answers the telescope-level question the
per-mirror report cannot: what the installed train delivers as a
whole. Its combined reflectivity is the exact product of the
installed mirrors' predicted reflectivities, floored to whole
basis points, so two mirrors predicted at 9000 bps combine to
8100 bps and never a rounded-up 8101. The train is ``ok`` only
with an installed primary and every installed mirror at or above
the threshold; a train of excellent secondaries with no primary
is not an optic train. The weakest installed mirror is named
either way, because it is the one whose recoat buys back the most
combined reflectivity, and the records ride in role order so the
train reads primary-first the way light meets it.
"""

from __future__ import annotations

from datetime import date, timedelta

from astrovault import validation_numbers as vn
from astrovault import validation_text as vt
from astrovault import vocab_optics as vo
from astrovault.facility_common import optional_parent, partial_report
from astrovault.mirror_model import (
    degradation_bps,
    elapsed_months,
    predicted_reflectivity_bps,
    recoat_due_on,
    require_threshold_bps,
)
from astrovault.mirrors import enrich_mirror
from astrovault.store import Row, Store
from astrovault.validation_dates import parse_as_of_date, parse_date, utc_now


def mirror_forecast(
    store: Store,
    code: str,
    *,
    on_date: str | None = None,
    threshold_bps: int = vo.MIRROR_DEFAULT_RECOAT_THRESHOLD_BPS,
) -> dict[str, object]:
    """Predicted reflectivity and recoat date for one mirror on a date."""
    threshold = require_threshold_bps(threshold_bps)
    mirror = store.fetch("mirrors", vt.require_code(code), "mirror")
    coated_on = parse_date(str(mirror["coated_on"]), "coated_on")
    on = parse_date(on_date, "on_date") if on_date else utc_now().date()
    months = elapsed_months(coated_on, on)
    predicted = predicted_reflectivity_bps(
        int(mirror["reflectivity_bps"]), str(mirror["coating"]), coated_on, on
    )
    due_on = recoat_due_on(
        int(mirror["reflectivity_bps"]), str(mirror["coating"]), coated_on, threshold
    )
    return {
        "code": code,
        "telescope_code": mirror["telescope_code"],
        "role": mirror["role"],
        "status": mirror["status"],
        "coating": mirror["coating"],
        "coated_on": mirror["coated_on"],
        "fresh_reflectivity_bps": mirror["reflectivity_bps"],
        "on_date": on.isoformat(),
        "elapsed_months_milli": vn.round_half_even_div(months.numerator * 1000, months.denominator),
        "degradation_bps": degradation_bps(str(mirror["coating"]), coated_on, on),
        "predicted_reflectivity_bps": predicted,
        "threshold_bps": threshold,
        "recoat_due": mirror["status"] in ("installed", "stored") and predicted < threshold,
        "recoat_due_on": due_on.isoformat(),
        "days_until_due": (due_on - on).days,
    }


def recoat_due_report(
    store: Store,
    *,
    telescope_code: str | None = None,
    threshold_bps: int = vo.MIRROR_DEFAULT_RECOAT_THRESHOLD_BPS,
    as_of: str | None = None,
    horizon_days: int = 0,
    limit: int = 100,
    offset: int = 0,
) -> dict[str, object]:
    """Mirrors due for recoating; partial (exit 1) while any are due."""
    threshold = require_threshold_bps(threshold_bps)
    horizon = vn.require_int(horizon_days, "horizon_days", minimum=0, maximum=3650)
    telescope_code = optional_parent(
        store, telescope_code, "telescope_code", "telescopes", "telescope"
    )
    moment = parse_as_of_date(as_of)
    judged_on = moment + timedelta(days=horizon)
    rows = store.query(
        "SELECT * FROM mirrors WHERE status IN ('installed', 'stored') "
        "AND (:telescope IS NULL OR telescope_code = :telescope) ORDER BY code",
        {"telescope": telescope_code},
    )
    due: list[Row] = []
    for row in rows:
        coated_on = parse_date(str(row["coated_on"]), "coated_on")
        predicted = predicted_reflectivity_bps(
            int(row["reflectivity_bps"]), str(row["coating"]), coated_on, max(judged_on, coated_on)
        )
        if predicted >= threshold:
            continue
        enriched = enrich_mirror(row, moment)
        enriched["predicted_at_horizon_bps"] = predicted
        enriched["judged_on"] = judged_on.isoformat()
        due.append(enriched)
    due.sort(key=lambda item: (int(item["predicted_at_horizon_bps"]), str(item["code"])))
    in_coating = store.query_one(
        "SELECT COUNT(*) AS n FROM mirrors WHERE status = 'in-coating' "
        "AND (:telescope IS NULL OR telescope_code = :telescope)",
        {"telescope": telescope_code},
    )
    return partial_report(
        not due,
        due,
        limit,
        offset,
        telescope_code=telescope_code,
        threshold_bps=threshold,
        as_of=moment.isoformat(),
        horizon_days=horizon,
        judged_on=judged_on.isoformat(),
        mirrors_judged=len(rows),
        mirrors_due=len(due),
        mirrors_in_coating=int(in_coating["n"]) if in_coating else 0,
    )


def recoat_due_count(store: Store, as_of: date | None = None) -> int:
    """Installed/stored mirrors below the default threshold (metrics)."""
    moment = as_of or utc_now().date()
    rows = store.query(
        "SELECT coating, coated_on, reflectivity_bps FROM mirrors "
        "WHERE status IN ('installed', 'stored')"
    )
    return sum(
        1
        for row in rows
        if predicted_reflectivity_bps(
            int(row["reflectivity_bps"]),
            str(row["coating"]),
            parse_date(str(row["coated_on"]), "coated_on"),
            max(moment, parse_date(str(row["coated_on"]), "coated_on")),
        )
        < vo.MIRROR_DEFAULT_RECOAT_THRESHOLD_BPS
    )


def optic_train_report(
    store: Store,
    *,
    telescope_code: str,
    as_of: str | None = None,
    threshold_bps: int = vo.MIRROR_DEFAULT_RECOAT_THRESHOLD_BPS,
) -> dict[str, object]:
    """Combined reflectivity of a telescope's installed optic train.

    The train's reflectivity is the product of its installed mirrors'
    predicted reflectivities, exact integer arithmetic floored to
    whole basis points, so two mirrors at 9000 bps combine to 8100,
    never a rounded-up 8101. ``ok`` requires an installed primary and
    every installed mirror at or above the threshold; the weakest
    mirror is named either way, because it is the one to recoat first.
    """
    threshold = require_threshold_bps(threshold_bps)
    telescope_code = vt.require_code(telescope_code, "telescope_code")
    store.fetch("telescopes", telescope_code, "telescope")
    moment = parse_as_of_date(as_of)
    rows = store.query(
        "SELECT * FROM mirrors WHERE telescope_code = ? AND status = 'installed'", (telescope_code,)
    )
    role_order = {role: index for index, role in enumerate(vo.MIRROR_ROLES)}
    records = [enrich_mirror(row, moment) for row in rows]
    records.sort(key=lambda item: (role_order[str(item["role"])], str(item["code"])))
    predicted = [int(item["predicted_reflectivity_bps"]) for item in records]
    combined: int | None = None
    if predicted:
        product = 1
        for value in predicted:
            product *= value
        combined = product // 10_000 ** (len(predicted) - 1)
    weakest = min(records, key=lambda item: int(item["predicted_reflectivity_bps"]), default=None)
    has_primary = any(item["role"] == "primary" for item in records)
    below = [
        str(item["code"]) for item in records if int(item["predicted_reflectivity_bps"]) < threshold
    ]
    return {
        "ok": has_primary and not below,
        "telescope_code": telescope_code,
        "as_of": moment.isoformat(),
        "threshold_bps": threshold,
        "installed_mirrors": len(records),
        "installed_roles": [str(item["role"]) for item in records],
        "has_primary": has_primary,
        "combined_reflectivity_bps": combined,
        "weakest_mirror": weakest["code"] if weakest else None,
        "weakest_predicted_bps": (int(weakest["predicted_reflectivity_bps"]) if weakest else None),
        "mirrors_below_threshold": below,
        "records": records,
    }
