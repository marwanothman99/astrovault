"""Wavelength solutions: fit storage, activation swap, apply/inverse.
Activation tests walk the full lifecycle -- draft, active,
superseded, re-activated -- because rollback is a promised
operation, not an accident of the transition table.  The
atomic swap is asserted from the payload: activating a
successor names the code it superseded, so a script can log
the handover without a second query.  Coefficient refusal
cases cover degree mismatch in both directions, a zero
leading coefficient, a non-monotonic cubic, and endpoints
outside the wavelength bounds, since each is a distinct way
an imported solution can be nonsense that still parses.

Fit-storage tests check the match rows, not only the
solution row: residuals beside each match, species snapshots
for cited lines, and the line count agreeing with the rows
actually stored.  A fit that reported the right RMS while
storing the wrong matches would pass a shallower test and
fail an operator auditing the calibration a year later.
"""

from astrovault import instruments
from astrovault.errors import ConflictError, NotFoundError, StateError, ValidationError
from astrovault.lamp_lines import seed_reference_lines
from astrovault.registry_common import Page
from astrovault.store import Store
from astrovault.wavelength_solutions import (
    activate_solution,
    active_solution,
    create_solution,
    get_solution,
    list_solutions,
    set_solution_status,
    update_solution,
)
from astrovault.wavesol_apply import apply_solution, inverse_solution
from astrovault.wavesol_fit import fit_solution, list_solution_matches
from tests.conftest import ACTOR, raises_code
from tests.spectroscopy_seed import make_lamp
from tests.test_wave_fit import QUADRATIC, quadratic_matches


def make_solution(store: Store, code: str = "ws-1", **overrides: object) -> dict:
    values: dict[str, object] = {
        "code": code,
        "instrument_code": "spec-1",
        "config_code": "cfg-spec",
        "degree": 2,
        "coeff0_nano": QUADRATIC[0],
        "coeff1_nano": QUADRATIC[1],
        "coeff2_nano": QUADRATIC[2],
        "pixel_min_milli": 0,
        "pixel_max_milli": 4_000_000,
    }
    values.update(overrides)
    return create_solution(store, actor=ACTOR, **values)  # type: ignore[arg-type]


def test_create_solution_enrichment(spectroscopy_store: Store) -> None:
    store = spectroscopy_store
    solution = make_solution(store)
    assert solution["status"] == "draft"
    assert solution["wavelength_min_angstrom"] == "4000"
    assert solution["wavelength_max_angstrom"] == "8160"
    assert solution["direction"] == "increasing"
    # Dispersion at midpoint x=2000: 1000 + 2*0.01*2000 = 1040.
    assert solution["dispersion_milli_angstrom_per_pixel"] == 1040
    assert solution["coefficients_nano"] == list(QUADRATIC)
    assert get_solution(store, "ws-1")["code"] == "ws-1"
    decreasing = make_solution(
        store,
        "ws-dec",
        degree=1,
        coeff0_nano=8_000_000_000_000_000,
        coeff1_nano=-1_000_000_000_000,
        coeff2_nano=0,
        config_code=None,
    )
    assert decreasing["direction"] == "decreasing"
    assert decreasing["wavelength_min_angstrom"] == "8000"


def test_create_solution_refusals(spectroscopy_store: Store) -> None:
    store = spectroscopy_store
    with raises_code(StateError, "instrument_not_spectrograph"):
        make_solution(store, "bad-1", instrument_code="cam-1", config_code=None)
    with raises_code(StateError, "config_not_spectroscopy"):
        make_solution(store, "bad-2", config_code="cfg-spec-imaging")
    with raises_code(ConflictError, "config_instrument_mismatch"):
        make_solution(store, "bad-3", instrument_code="spec-2")
    with raises_code(ValidationError, "coefficient_degree_mismatch"):
        make_solution(store, "bad-4", coeff3_nano=5)
    with raises_code(ValidationError, "coefficient_degree_mismatch"):
        make_solution(store, "bad-5", coeff2_nano=0)
    with raises_code(ValidationError, "invalid_pixel_range"):
        make_solution(store, "bad-6", pixel_max_milli=0)
    with raises_code(StateError, "solution_not_monotonic"):
        make_solution(
            store,
            "bad-7",
            degree=2,
            coeff0_nano=5_000_000_000_000_000,
            coeff1_nano=2_000_000_000_000,
            coeff2_nano=-500_000_000,
        )
    with raises_code(StateError, "solution_out_of_bounds"):
        make_solution(
            store,
            "bad-8",
            degree=1,
            coeff0_nano=50_000_000_000_000,
            coeff1_nano=1_000_000_000_000,
            coeff2_nano=0,
        )
    make_lamp(store, "thar-2", instrument_code="spec-2")
    with raises_code(ConflictError, "lamp_instrument_mismatch"):
        make_solution(store, "bad-9", lamp_code="thar-2")
    make_solution(store)
    with raises_code(ConflictError, "wavesol_exists"):
        make_solution(store)
    instruments.set_instrument_status(store, actor=ACTOR, code="spec-2", status="maintenance")
    instruments.set_instrument_status(store, actor=ACTOR, code="spec-2", status="retired")
    with raises_code(StateError, "instrument_retired"):
        make_solution(store, "bad-10", instrument_code="spec-2", config_code=None)


def test_fit_solution_stores_matches_and_residuals(spectroscopy_store: Store) -> None:
    store = spectroscopy_store
    make_lamp(store)
    fitted = fit_solution(
        store,
        actor=ACTOR,
        code="ws-fit",
        instrument_code="spec-1",
        config_code="cfg-spec",
        lamp_code="thar-1",
        degree=2,
        matches=quadratic_matches(),
    )
    assert fitted["coefficients_nano"] == list(QUADRATIC)
    assert fitted["rms_milli_angstrom"] == 0 and fitted["line_count"] == 9
    assert fitted["exact_fit"] is False
    rows, total = list_solution_matches(store, "ws-fit")
    assert total == 9
    assert rows[0]["pixel"] == "0" and rows[0]["wavelength_angstrom"] == "4000"
    assert all(row["residual_milli_angstrom"] == 0 for row in rows)
    with raises_code(ConflictError, "wavesol_exists"):
        fit_solution(
            store,
            actor=ACTOR,
            code="ws-fit",
            instrument_code="spec-1",
            degree=2,
            matches=quadratic_matches(),
        )
    with raises_code(NotFoundError, "wavesol_not_found"):
        list_solution_matches(store, "ghost-1")


def test_fit_solution_match_specs_and_line_citations(spectroscopy_store: Store) -> None:
    store = spectroscopy_store
    make_lamp(store, "ne-1", lamp_type="Ne")
    seed_reference_lines(store, actor=ACTOR, lamp_type="Ne")
    rows = store.query(
        "SELECT id, wavelength_milli_angstrom FROM lamp_lines "
        "WHERE lamp_type = 'Ne' ORDER BY wavelength_milli_angstrom LIMIT 4"
    )
    # Assign pixels so wavelength rises roughly linearly: use the
    # catalogue wavelengths themselves scaled as pixel positions.
    specs = [f"{int(row['wavelength_milli_angstrom']) // 10}@{row['id']}" for row in rows]
    fitted = fit_solution(
        store,
        actor=ACTOR,
        code="ws-ne",
        instrument_code="spec-1",
        lamp_code="ne-1",
        degree=1,
        matches=specs,
    )
    assert fitted["line_count"] == 4
    matches, _total = list_solution_matches(store, "ws-ne")
    assert all(match["species"] == "Ne I" for match in matches)
    assert all(match["lamp_line_id"] is not None for match in matches)
    # Text wavelength specs and mapping inputs.
    fitted2 = fit_solution(
        store,
        actor=ACTOR,
        code="ws-text",
        instrument_code="spec-1",
        degree=1,
        matches=[
            "0:4000000",
            {"pixel_milli": 1_000_000, "wavelength_milli_angstrom": 5_000_000, "species": "Ar I"},
        ],
    )
    assert fitted2["exact_fit"] is True
    with raises_code(ValidationError, "invalid_match"):
        fit_solution(
            store,
            actor=ACTOR,
            code="ws-bad",
            instrument_code="spec-1",
            degree=1,
            matches=["not-a-match", "0:4000000"],
        )
    with raises_code(ConflictError, "duplicate_match"):
        fit_solution(
            store,
            actor=ACTOR,
            code="ws-bad2",
            instrument_code="spec-1",
            degree=1,
            matches=["0:4000000", "0:4000000"],
        )
    seed_reference_lines(store, actor=ACTOR, lamp_type="Ar")
    ar_line = store.query_one("SELECT id FROM lamp_lines WHERE lamp_type = 'Ar' LIMIT 1")
    assert ar_line is not None
    with raises_code(StateError, "lamp_line_type_mismatch"):
        fit_solution(
            store,
            actor=ACTOR,
            code="ws-bad3",
            instrument_code="spec-1",
            lamp_code="ne-1",
            degree=1,
            matches=[f"0@{ar_line['id']}", "1000000:6000000"],
        )
    with raises_code(NotFoundError, "lamp_line_not_found"):
        fit_solution(
            store,
            actor=ACTOR,
            code="ws-bad4",
            instrument_code="spec-1",
            degree=1,
            matches=["0@99999", "1000000:6000000"],
        )


def test_activation_swap_rollback_and_status(spectroscopy_store: Store) -> None:
    store = spectroscopy_store
    make_solution(store, "ws-1")
    make_solution(store, "ws-2")
    make_solution(store, "ws-free", config_code=None)
    first = activate_solution(store, actor=ACTOR, code="ws-1")
    assert first["status"] == "active" and first["superseded_code"] is None
    with raises_code(StateError, "already_in_state"):
        activate_solution(store, actor=ACTOR, code="ws-1")
    second = set_solution_status(store, actor=ACTOR, code="ws-2", status="active")
    assert second["superseded_code"] == "ws-1"
    assert get_solution(store, "ws-1")["status"] == "superseded"
    assert (
        active_solution(store, instrument_code="spec-1", config_code="cfg-spec")["code"] == "ws-2"
    )
    # Configuration-less activation does not disturb the configured one.
    activate_solution(store, actor=ACTOR, code="ws-free")
    assert active_solution(store, instrument_code="spec-1")["code"] == "ws-free"
    assert (
        active_solution(store, instrument_code="spec-1", config_code="cfg-spec")["code"] == "ws-2"
    )
    # Rollback re-activates the superseded solution.
    rolled = activate_solution(store, actor=ACTOR, code="ws-1")
    assert rolled["superseded_code"] == "ws-2"
    # Manual supersede leaves no active solution for the config.
    set_solution_status(store, actor=ACTOR, code="ws-1", status="superseded")
    with raises_code(NotFoundError, "active_solution_not_found"):
        active_solution(store, instrument_code="spec-1", config_code="cfg-spec")
    with raises_code(StateError, "invalid_transition"):
        set_solution_status(store, actor=ACTOR, code="ws-1", status="draft")
    with raises_code(NotFoundError, "instrument_not_found"):
        active_solution(store, instrument_code="ghost-1")


def test_list_and_update_solution(spectroscopy_store: Store) -> None:
    store = spectroscopy_store
    make_solution(store, "ws-1")
    make_solution(store, "ws-2", config_code=None)
    rows, total = list_solutions(store, instrument_code="spec-1")
    assert total == 2
    rows, total = list_solutions(store, config_code="cfg-spec")
    assert total == 1 and rows[0]["code"] == "ws-1"
    rows, total = list_solutions(store, Page(status="draft"))
    assert total == 2
    with raises_code(NotFoundError, "instrument_not_found"):
        list_solutions(store, instrument_code="ghost-1")
    updated = update_solution(store, actor=ACTOR, code="ws-1", notes="blue arm")
    assert updated["notes"] == "blue arm"
    with raises_code(ValidationError, "no_changes"):
        update_solution(store, actor=ACTOR, code="ws-1")


def test_apply_and_inverse(spectroscopy_store: Store) -> None:
    store = spectroscopy_store
    make_solution(store)
    applied = apply_solution(store, "ws-1", pixel="1234")
    # 4000 + 1234 + 0.00001*1234^2 = 5249.228 angstrom (rounded).
    assert applied["wavelength_milli_angstrom"] == 5_249_228
    assert applied["wavelength_angstrom"] == "5249.228"
    assert applied["extrapolated"] is False and applied["status"] == "draft"
    with raises_code(StateError, "pixel_out_of_range"):
        apply_solution(store, "ws-1", pixel_milli=4_500_000)
    extrapolated = apply_solution(store, "ws-1", pixel_milli=4_500_000, allow_extrapolation=True)
    assert extrapolated["extrapolated"] is True
    inverse = inverse_solution(store, "ws-1", wavelength_angstrom="5249.228")
    assert abs(int(str(inverse["pixel_milli"])) - 1_234_000) <= 2
    with raises_code(StateError, "wavelength_out_of_range"):
        inverse_solution(store, "ws-1", wavelength_milli_angstrom=9_000_000)
    with raises_code(NotFoundError, "wavesol_not_found"):
        apply_solution(store, "ghost-1", pixel_milli=0)
