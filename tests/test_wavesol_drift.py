"""Drift: hand-computed shifts against the active solution.
Drift oracles are chosen so every point can be checked by
mental arithmetic: a constant quarter-angstrom shift, a
slope change whose shift grows linearly with pixel, and an
explicit baseline running the comparison backwards to pin
the sign convention.  Tolerance boundary behaviour is
asserted at equality -- a maximum shift exactly at the
tolerance passes -- because boundary semantics are where
operator trust in a gate is won or lost.

Refusal cases cover the missing incumbent, self-comparison,
mismatched setups, non-overlapping ranges, and reference
pixels outside the overlap.  Each refusal protects the same
invariant from a different direction: a drift number must
only ever compare two calibrations of the same setup over
pixels where both were actually constrained.
"""

from astrovault.errors import NotFoundError, StateError, ValidationError
from astrovault.lamp_lines import add_lamp_line, delete_lamp_line
from astrovault.store import Store
from astrovault.wavelength_solutions import activate_solution
from astrovault.wavesol_drift import solution_drift
from astrovault.wavesol_fit import fit_solution
from tests.conftest import ACTOR, raises_code
from tests.test_wavelength_solutions import make_solution


def test_drift_zero_point_shift(spectroscopy_store: Store) -> None:
    store = spectroscopy_store
    make_solution(store, "ws-active")
    activate_solution(store, actor=ACTOR, code="ws-active")
    # Candidate is the same polynomial shifted +0.25 angstrom:
    # coeff0 grows by 250 mA = 250 * 1e9 nano-units.
    make_solution(store, "ws-candidate", coeff0_nano=4_000_250_000_000_000)
    report = solution_drift(store, "ws-candidate")
    assert report["against_code"] == "ws-active"
    assert report["mean_shift_milli_angstrom"] == 250
    assert report["max_abs_shift_milli_angstrom"] == 250
    assert report["ok"] is False  # default tolerance 100 mA
    points = report["points"]
    assert isinstance(points, list) and len(points) == 5
    assert [point["pixel_milli"] for point in points] == [
        0,
        1_000_000,
        2_000_000,
        3_000_000,
        4_000_000,
    ]
    assert all(point["shift_angstrom"] == "0.25" for point in points)
    tolerant = solution_drift(store, "ws-candidate", tolerance_milli_angstrom=250)
    assert tolerant["ok"] is True


def test_drift_dispersion_change_and_explicit_pixels(spectroscopy_store: Store) -> None:
    store = spectroscopy_store
    make_solution(store, "ws-active")
    activate_solution(store, actor=ACTOR, code="ws-active")
    # Slope +10 mA/pixel: shift grows 0 at x=0 to 40000 mA at 4000.
    make_solution(store, "ws-candidate", coeff1_nano=1_010_000_000_000)
    report = solution_drift(store, "ws-candidate", reference_pixels_milli=[0, 2_000_000, 4_000_000])
    points = report["points"]
    assert isinstance(points, list)
    assert [point["shift_milli_angstrom"] for point in points] == [0, 20_000, 40_000]
    assert report["mean_shift_milli_angstrom"] == 20_000
    assert report["max_abs_shift_milli_angstrom"] == 40_000
    explicit = solution_drift(store, "ws-active", against_code="ws-candidate")
    assert explicit["mean_shift_milli_angstrom"] == -20_000


def test_drift_refusals(spectroscopy_store: Store) -> None:
    store = spectroscopy_store
    make_solution(store, "ws-1")
    with raises_code(NotFoundError, "active_solution_not_found"):
        solution_drift(store, "ws-1")
    activate_solution(store, actor=ACTOR, code="ws-1")
    with raises_code(StateError, "drift_against_self"):
        solution_drift(store, "ws-1")
    with raises_code(ValidationError, "drift_against_self"):
        solution_drift(store, "ws-1", against_code="ws-1")
    make_solution(store, "ws-other", config_code=None)
    with raises_code(StateError, "drift_setup_mismatch"):
        solution_drift(store, "ws-1", against_code="ws-other")
    make_solution(store, "ws-2")
    with raises_code(StateError, "pixel_out_of_range"):
        solution_drift(store, "ws-2", reference_pixels_milli=[5_000_000])
    with raises_code(ValidationError, "invalid_reference_pixels"):
        solution_drift(store, "ws-2", reference_pixels_milli=[])
    with raises_code(ValidationError, "invalid_reference_pixels"):
        solution_drift(store, "ws-2", reference_pixels_milli=[0] * 51)
    with raises_code(ValidationError, "out_of_range"):
        solution_drift(store, "ws-2", tolerance_milli_angstrom=-1)
    # Non-overlapping pixel ranges cannot be compared.
    make_solution(
        store,
        "ws-far",
        degree=1,
        coeff0_nano=4_000_000_000_000_000,
        coeff1_nano=1_000_000_000_000,
        coeff2_nano=0,
        pixel_min_milli=5_000_000,
        pixel_max_milli=6_000_000,
    )
    with raises_code(StateError, "solutions_do_not_overlap"):
        solution_drift(store, "ws-far")


def test_lamp_line_cited_by_fit_cannot_be_deleted(spectroscopy_store: Store) -> None:
    store = spectroscopy_store
    line = add_lamp_line(
        store, actor=ACTOR, lamp_type="Ar", wavelength_angstrom="5000", species="Ar I"
    )
    fit_solution(
        store,
        actor=ACTOR,
        code="ws-cite",
        instrument_code="spec-1",
        degree=1,
        matches=[f"0@{line['id']}", "1000000:6000000"],
    )
    from astrovault.errors import ConflictError

    with raises_code(ConflictError, "lamp_line_in_use"):
        delete_lamp_line(store, actor=ACTOR, line_id=int(line["id"]))
