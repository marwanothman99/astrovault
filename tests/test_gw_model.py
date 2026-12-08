"""Pure multi-messenger arithmetic: probabilities, density, vetting.

Hand-computed expectations pin the documented rules: classification
sums refuse above 10000 basis points and state their residual,
dominant classification breaks ties by declared order, tile density
ordering is exact, and the vetting score tiers land where the
module docstring says they land, including the worked example.
"""

from __future__ import annotations

import pytest

from astrovault import gw_common, gw_vetting
from astrovault.errors import ValidationError
from tests.conftest import raises_code


def _event_values(**overrides: int) -> dict[str, int]:
    values = {
        "prob_bbh_bps": 1000,
        "prob_bns_bps": 6000,
        "prob_nsbh_bps": 500,
        "prob_terrestrial_bps": 1000,
    }
    values.update(overrides)
    return values


def test_probability_sum_and_residual() -> None:
    assert gw_common.check_probability_sum(_event_values()) == 8500
    assert gw_common.check_probability_sum(_event_values(prob_bns_bps=7500)) == 10000
    with raises_code(ValidationError, "probability_sum_exceeded", 2):
        gw_common.check_probability_sum(_event_values(prob_bns_bps=7501))


def test_dominant_classification_tie_breaks_by_declared_order() -> None:
    assert gw_common.dominant_classification(_event_values()) == ("bns", 6000)
    tied = _event_values(prob_bbh_bps=6000)
    assert gw_common.dominant_classification(tied) == ("bbh", 6000)
    terrestrial = _event_values(prob_terrestrial_bps=9000, prob_bns_bps=0)
    assert gw_common.dominant_classification(terrestrial) == ("terrestrial", 9000)


def test_event_quantities_decimal_and_exact_spellings() -> None:
    resolved = gw_common.event_quantities(
        {
            "false_alarm_rate_per_year": "0.01",
            "network_snr": "12.5",
            "distance_mpc": "40",
            "distance_uncertainty_mpc_milli": 8000,
            "prob_bns_percent": "90",
            "prob_terrestrial_bps": 500,
            "has_remnant_percent": "80.5",
            "localisation_area_sq_deg": "120.5",
        },
        partial=False,
    )
    assert resolved["false_alarm_rate_micro_per_year"] == 10_000
    assert resolved["network_snr_milli"] == 12_500
    assert resolved["distance_mpc_milli"] == 40_000
    assert resolved["distance_uncertainty_mpc_milli"] == 8_000
    assert resolved["prob_bns_bps"] == 9000
    assert resolved["prob_bbh_bps"] == 0
    assert resolved["has_remnant_bps"] == 8050
    assert resolved["localisation_area_sq_deg_tenths"] == 1205


def test_event_quantities_partial_and_ambiguous() -> None:
    assert gw_common.event_quantities({}, partial=True) == {}
    assert gw_common.event_quantities({"prob_bbh_bps": 100}, partial=True) == {"prob_bbh_bps": 100}
    with raises_code(ValidationError, "ambiguous_quantity", 2):
        gw_common.event_quantities(
            {"distance_mpc": "40", "distance_mpc_milli": 40_000}, partial=True
        )
    with raises_code(ValidationError, "blank_field", 2):
        gw_common.event_quantities({}, partial=False)
    with raises_code(ValidationError, "out_of_range", 2):
        gw_common.event_quantities({"prob_bbh_percent": "100.01"}, partial=True)


def test_enrich_gw_event_derives_classification_figures() -> None:
    row = {
        "false_alarm_rate_micro_per_year": 10_000,
        "network_snr_milli": 12_500,
        "distance_mpc_milli": 40_000,
        "distance_uncertainty_mpc_milli": 8_000,
        "localisation_area_sq_deg_tenths": 1205,
        "has_remnant_bps": 8050,
        **_event_values(),
    }
    enriched = gw_common.enrich_gw_event(row)  # type: ignore[arg-type]
    assert enriched["false_alarm_rate_per_year"] == "0.01"
    assert enriched["network_snr"] == "12.5"
    assert enriched["prob_bns_percent"] == "60"
    assert enriched["classification_probability_bps"] == 8500
    assert enriched["unclassified_bps"] == 1500
    assert enriched["astrophysical_bps"] == 7500
    assert enriched["dominant_classification"] == "bns"


def test_tile_area_and_density_ordering() -> None:
    # pi * 1^2 = 3.14159 sq deg -> 31 tenths; pi * 2^2 -> 126 tenths.
    assert gw_common.tile_area_sq_deg_tenths(10) == 31
    assert gw_common.tile_area_sq_deg_tenths(20) == 126
    small_dense = gw_common.tile_density_fraction(2000, 10)
    large_sparse = gw_common.tile_density_fraction(3000, 20)
    assert small_dense > large_sparse
    assert gw_common.tile_density_fraction(1000, 10) == gw_common.tile_density_fraction(4000, 20)


def test_enrich_tile_echoes() -> None:
    row = {
        "ra_microarcsec": 0,
        "dec_microarcsec": 0,
        "radius_deg_tenths": 10,
        "probability_bps": 2500,
    }
    enriched = gw_common.enrich_tile(row)  # type: ignore[arg-type]
    assert enriched["radius_deg"] == "1"
    assert enriched["probability_percent"] == "25"
    assert enriched["area_sq_deg_tenths"] == 31
    # 2500 bps over 3.1 sq deg, floored milli-bps per sq deg.
    assert enriched["probability_density_milli_bps_per_sq_deg"] == 2500 * 10_000 // 31


def _vetting(**overrides: object) -> dict[str, object]:
    inputs: dict[str, object] = {
        "delta_minutes": 120,
        "distance_mpc_milli": 40_000,
        "uncertainty_mpc_milli": 8_000,
        "host_distance_mpc_milli": 42_000,
        "tolerance_bps": 3000,
        "fading_milli_per_day": 600,
        "offset_arcmin_tenths": 200,
    }
    inputs.update(overrides)
    return gw_vetting.vetting_components(**inputs)  # type: ignore[arg-type]


def test_vetting_worked_example_scores_900() -> None:
    result = _vetting()
    # Allowance = 3000 + 8000*10000//40000 = 5000 bps; diff = 500 bps.
    assert result["host_distance_allowance_bps"] == 5000
    assert result["host_distance_diff_bps"] == 500
    assert result["coincident_time"] is True
    assert result["host_distance_consistent"] is True
    assert result["fading"] is True
    assert result["vetting_score"] == 900


@pytest.mark.parametrize(
    ("delta", "points", "coincident"),
    [
        (-61, 0, False),
        (-60, 300, True),
        (360, 300, True),
        (361, 200, True),
        (1440, 200, True),
        (1441, 100, False),
        (10080, 100, False),
        (10081, 0, False),
    ],
)
def test_vetting_time_tiers(delta: int, points: int, coincident: bool) -> None:
    result = _vetting(delta_minutes=delta)
    assert result["time_points"] == points
    assert result["coincident_time"] is coincident


def test_vetting_distance_tiers_and_unmeasured() -> None:
    # Allowance 5000 bps of 40 Mpc: half is 10 Mpc, full 20, twice 40.
    assert _vetting(host_distance_mpc_milli=50_000)["distance_points"] == 300
    assert _vetting(host_distance_mpc_milli=55_000)["distance_points"] == 200
    assert _vetting(host_distance_mpc_milli=60_000)["host_distance_consistent"] is True
    assert _vetting(host_distance_mpc_milli=70_000)["distance_points"] == 100
    assert _vetting(host_distance_mpc_milli=90_000)["distance_points"] == 0
    unmeasured = _vetting(host_distance_mpc_milli=None)
    assert unmeasured["distance_points"] == 0
    assert unmeasured["host_distance_consistent"] is None
    assert unmeasured["host_distance_diff_bps"] is None


@pytest.mark.parametrize(
    ("fading", "points"),
    [(None, 0), (-100, 0), (0, 0), (1, 50), (100, 100), (500, 150), (1000, 200)],
)
def test_vetting_fading_tiers(fading: int | None, points: int) -> None:
    result = _vetting(fading_milli_per_day=fading)
    assert result["fading_points"] == points
    assert result["fading"] is (None if fading is None else fading > 0)


@pytest.mark.parametrize(
    ("offset", "points"), [(100, 200), (101, 150), (300, 150), (600, 100), (1800, 50), (1801, 0)]
)
def test_vetting_offset_tiers(offset: int, points: int) -> None:
    assert _vetting(offset_arcmin_tenths=offset)["offset_points"] == points
