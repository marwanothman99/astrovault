"""Deterministic alert triage: declared rules, reason codes.

Rules evaluate in one fixed order -- score, magnitude window,
absolute galactic latitude via the J2000 frame transform,
declination window -- and every failure contributes its reason
code, so a packet rejected for three reasons says all three.
An absent rule does not constrain; a magnitude window with no
magnitude to judge fails as ``magnitude_missing`` rather than
passing by omission. The same evaluation runs at record time
(preview reasons, or the auto-promote decision), at manual
triage, and again at promotion, against the stream's current
declaration each time.
"""

from __future__ import annotations

from astrovault import validation_numbers as vn
from astrovault import vocab_microlensing as vm
from astrovault.coordinates import enrich_sky_position
from astrovault.reference_frames import equatorial_to_galactic
from astrovault.store import Row


def galactic_latitude_milli_deg(ra_microarcsec: int, dec_microarcsec: int) -> int:
    """Galactic latitude b in milli-degrees (J2000 frame transform)."""
    _longitude, latitude_uas = equatorial_to_galactic(ra_microarcsec, dec_microarcsec)
    return vn.round_half_even_div(latitude_uas, 3_600_000)


def evaluate_rules(stream: Row, packet: Row) -> list[str]:
    """Reason codes for every declared rule the packet fails, in order."""
    reasons: list[str] = []
    min_score = stream["min_score_bps"]
    if min_score is not None and int(packet["score_bps"]) < int(min_score):
        reasons.append(vm.REASON_SCORE_BELOW_MIN)
    magnitude = packet["magnitude_milli"]
    magnitude_min, magnitude_max = stream["magnitude_min_milli"], stream["magnitude_max_milli"]
    if magnitude is None and (magnitude_min is not None or magnitude_max is not None):
        reasons.append(vm.REASON_MAGNITUDE_MISSING)
    elif magnitude is not None:
        if magnitude_min is not None and int(magnitude) < int(magnitude_min):
            reasons.append(vm.REASON_MAGNITUDE_BELOW_MIN)
        if magnitude_max is not None and int(magnitude) > int(magnitude_max):
            reasons.append(vm.REASON_MAGNITUDE_ABOVE_MAX)
    latitude_min = stream["galactic_latitude_min_milli_deg"]
    if latitude_min is not None:
        latitude = galactic_latitude_milli_deg(
            int(packet["ra_microarcsec"]),
            int(packet["dec_microarcsec"]),
        )
        if abs(latitude) < int(latitude_min):
            reasons.append(vm.REASON_GALACTIC_LATITUDE_BELOW_MIN)
    dec = int(packet["dec_microarcsec"])
    if stream["dec_min_microarcsec"] is not None and dec < int(stream["dec_min_microarcsec"]):
        reasons.append(vm.REASON_DECLINATION_BELOW_MIN)
    if stream["dec_max_microarcsec"] is not None and dec > int(stream["dec_max_microarcsec"]):
        reasons.append(vm.REASON_DECLINATION_ABOVE_MAX)
    return reasons


def enrich_packet(row: Row) -> Row:
    """Display spellings and derived galactic latitude beside the row."""
    enrich_sky_position(row)
    magnitude = row["magnitude_milli"]
    row["magnitude"] = vn.format_milli(int(magnitude)) if magnitude is not None else None
    row["score_percent"] = vn.format_milli(int(row["score_bps"]) * 10)
    latitude = galactic_latitude_milli_deg(int(row["ra_microarcsec"]), int(row["dec_microarcsec"]))
    row["galactic_latitude_milli_deg"] = latitude
    row["galactic_latitude_deg"] = vn.format_milli(latitude)
    reasons = str(row["triage_reasons"])
    row["triage_reason_list"] = reasons.split(",") if reasons else []
    row["payload_was_truncated"] = bool(row["payload_was_truncated"])
    return row
