"""Pointing models and test observations per telescope.

A model is a versioned set of correction terms — azimuth and altitude
offsets, collimation, and sine/cosine flexure coefficients — stored as
exact integer micro-degrees, entered as decimal degrees. Versions only
increase per telescope. Activating a model supersedes the previously
active one for that telescope in the same transaction (the partial
unique index is the backstop); a superseded model may be re-activated
to roll back. Test observations record commanded vs measured alt-az
(exact micro-degrees) and the residual angular separation between
them in milli-arcseconds, computed with the astronomy engine's
great-circle form (azimuth plays the right-ascension role, altitude
the declination role). The RMS report rounds half-even to whole
milli-arcseconds via high-precision decimal square root, so the same
observations always produce the same figure.
"""

from __future__ import annotations

from astrovault import registry_common as rc
from astrovault import validation as v
from astrovault.declarations import POINTING_MODEL_STATUSES
from astrovault.errors import conflict, missing, state
from astrovault.registry_shapes import getter, insert_audited, lister
from astrovault.store import Row, Store

MAX_COEFFICIENT_MICRODEG = 10_000_000  # 10 degrees: beyond this is a typo
_TERMS = (
    "azimuth_offset",
    "altitude_offset",
    "collimation",
    "flexure_sin",
    "flexure_cos",
)


def microdeg_value(text: str | int | None, exact: int | None, field: str, maximum: int) -> int:
    return v.parse_exact_bounded(
        text,
        exact,
        v.parse_decimal_micro,
        field,
        minimum=-maximum,
        maximum=maximum,
        default=0,
    )


def enrich_model(row: Row) -> Row:
    """Attach exact decimal-degree text beside every stored term."""
    for term in _TERMS:
        row[f"{term}_deg"] = v.format_micro(int(row[f"{term}_microdeg"]))
    return row


def create_model(
    store: Store,
    *,
    actor: str,
    code: str,
    telescope_code: str,
    version: int | None = None,
    azimuth_offset: str | int | None = None,
    altitude_offset: str | int | None = None,
    collimation: str | int | None = None,
    flexure_sin: str | int | None = None,
    flexure_cos: str | int | None = None,
    azimuth_offset_microdeg: int | None = None,
    altitude_offset_microdeg: int | None = None,
    collimation_microdeg: int | None = None,
    flexure_sin_microdeg: int | None = None,
    flexure_cos_microdeg: int | None = None,
    notes: str = "",
) -> Row:
    actor, code = v.require_actor_code(actor, code)
    telescope_code = v.require_code(telescope_code, "telescope_code")
    given = {
        "azimuth_offset": (azimuth_offset, azimuth_offset_microdeg),
        "altitude_offset": (altitude_offset, altitude_offset_microdeg),
        "collimation": (collimation, collimation_microdeg),
        "flexure_sin": (flexure_sin, flexure_sin_microdeg),
        "flexure_cos": (flexure_cos, flexure_cos_microdeg),
    }
    values = rc.coded_values(
        code,
        "draft",
        telescope_code=telescope_code,
        notes=v.optional_text(notes, "notes"),
        **{
            f"{term}_microdeg": microdeg_value(text, exact, term, MAX_COEFFICIENT_MICRODEG)
            for term, (text, exact) in given.items()
        },
    )
    explicit = v.optional_int(version, "version", minimum=1, maximum=1_000_000)
    with store.transaction():
        rc.ensure_absent(store, "pointing_models", code, "pointing_model")
        store.fetch("telescopes", telescope_code, "telescope")
        row = store.query_one(
            "SELECT COALESCE(MAX(version), 0) AS top FROM pointing_models "
            "WHERE telescope_code = ?",
            (telescope_code,),
        )
        next_version = int(row["top"]) + 1 if row else 1
        if explicit is not None and explicit < next_version:
            raise conflict(
                "pointing_version_not_increasing",
                f"version {explicit} does not exceed existing versions for "
                f"{telescope_code} (next is {next_version})",
            )
        values["version"] = explicit if explicit is not None else next_version
        return insert_audited(
            store,
            "pointing_models",
            "pointing_model",
            values,
            actor,
            telescope=telescope_code,
            version=values["version"],
            enrich=enrich_model,
        )


get_model = getter("pointing_models", "pointing_model", enrich_model)

list_models = lister(
    "pointing_models",
    POINTING_MODEL_STATUSES,
    ("code", "notes"),
    filters=(("telescope_code", None),),
    enrich=enrich_model,
)


def activate_model(store: Store, *, actor: str, code: str) -> Row:
    """Activate a draft/superseded model, superseding the incumbent."""
    actor, code = v.require_actor_code(actor, code)
    with store.transaction():
        model = store.fetch("pointing_models", code, "pointing_model")
        if model["status"] == "active":
            raise state("pointing_model_already_active", f"pointing model {code} is active")
        incumbent = store.query_one(
            "SELECT code FROM pointing_models WHERE telescope_code = ? AND status = 'active'",
            (model["telescope_code"],),
        )
        if incumbent is not None:
            rc.update_row(store, "pointing_models", incumbent["code"], {"status": "superseded"})
            store.audit(
                actor,
                "pointing_model.supersede",
                "pointing_model",
                str(incumbent["code"]),
                telescope=model["telescope_code"],
                superseded_by=code,
            )
        rc.update_row(store, "pointing_models", code, {"status": "active"})
        store.audit(
            actor,
            "pointing_model.activate",
            "pointing_model",
            code,
            telescope=model["telescope_code"],
            version=model["version"],
            **{"from": model["status"]},
        )
        result = enrich_model(store.fetch("pointing_models", code, "pointing_model"))
        result["superseded_code"] = incumbent["code"] if incumbent else None
        return result


def supersede_model(store: Store, *, actor: str, code: str) -> Row:
    """Retire a draft/active model without activating a replacement."""
    actor, code = v.require_actor_code(actor, code)
    with store.transaction():
        model = store.fetch("pointing_models", code, "pointing_model")
        if model["status"] == "superseded":
            raise state("pointing_model_superseded", f"pointing model {code} is superseded")
        rc.update_row(store, "pointing_models", code, {"status": "superseded"})
        store.audit(
            actor, "pointing_model.supersede", "pointing_model", code, **{"from": model["status"]}
        )
        return enrich_model(store.fetch("pointing_models", code, "pointing_model"))


def active_model(store: Store, telescope_code: str) -> Row:
    """The active model for a telescope, or a typed not-found."""
    telescope_code = v.require_code(telescope_code, "telescope_code")
    store.fetch("telescopes", telescope_code, "telescope")
    row = store.query_one(
        "SELECT * FROM pointing_models WHERE telescope_code = ? AND status = 'active'",
        (telescope_code,),
    )
    if row is None:
        raise missing(
            "pointing_model_not_active", f"telescope {telescope_code} has no active pointing model"
        )
    return enrich_model(row)
