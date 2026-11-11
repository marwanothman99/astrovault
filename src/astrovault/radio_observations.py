"""Radio observations: declared observing blocks on an array.

One row is one observing block: array, catalogue target, centre
frequency and bandwidth in milli-megahertz, integration minutes
inside a stated minute-aligned UTC window, and optionally the
observing run it belongs to and the SEFD its sensitivity
estimate should use. Integration may be shorter than the window
-- slewing, calibration, and flagging eat wall-clock time --
but never longer. Bandwidth must be narrower than twice the
centre frequency so the lower band edge stays above zero; band
edges are exact doubled integers beside decimal spellings,
because a half milli-megahertz edge is a real edge and rounding
it would move the RFI overlap boundary. Status is the block's
lifecycle (scheduled, observing, completed, failed, cancelled;
failed and cancelled reschedule), not the data's quality. With
a stated SEFD the row carries its radiometer rms; without one
the rms is null rather than guessed. Array and target are
identity and do not update.

Windows, integration, and honesty about time
-------------------------------------------
The window is when the array is committed; the integration
is how much of that commitment becomes data. Keeping both,
and refusing an integration longer than its window, lets a
scheduler see the overhead a programme carries without the
system inventing an efficiency factor. A block that integrates
sixty minutes inside a two-hour window is stating calibration
and slewing time explicitly, and the RFI overlap check uses
the window, not the integration, because interference during
calibration still corrupts the calibration. Frequency and
bandwidth corrections after completion are allowed and
audited: a mis-stated centre frequency discovered in
processing is a correction to the record, and refusing it
would leave the archive describing a band nobody observed.
What update cannot do is move the block to another array or
target; that would be a different observation wearing this
one's code and history.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime

from astrovault import validation_dates as vd
from astrovault import validation_numbers as vn
from astrovault import validation_text as vt
from astrovault import vocab_radio as vr
from astrovault.errors import refuse
from astrovault.exact_quantities import (
    echo_milli,
    milli_quantity,
    optional_milli_quantity,
    reject_unknown_fields,
    stated,
)
from astrovault.radio_sensitivity import rms_micro_jy
from astrovault.registry_shapes import entity_shapes, inserter
from astrovault.registry_write import add_notes_change, apply_update, coded_values, require_changes
from astrovault.store import Row, Store

_ECHOES = {"frequency_milli_mhz": "frequency_mhz", "bandwidth_milli_mhz": "bandwidth_mhz"}


def _format_doubled_milli(doubled: int) -> str:
    """Doubled milli-units as decimal text (2840811 -> '1420.4055').

    A band edge can sit on a half milli-megahertz; scaling by
    five into ten-thousandths keeps the spelling exact.
    """
    scaled = doubled * 5
    sign = "-" if scaled < 0 else ""
    whole, remainder = divmod(abs(scaled), 10_000)
    if remainder == 0:
        return f"{sign}{whole}"
    return f"{sign}{whole}.{remainder:04d}".rstrip("0")


def enrich_observation(row: Row) -> Row:
    """Band edges, decimal spellings, and radiometer rms when stated."""
    echo_milli(row, _ECHOES)
    frequency = int(row["frequency_milli_mhz"])
    bandwidth = int(row["bandwidth_milli_mhz"])
    row["band_low_doubled_milli_mhz"] = 2 * frequency - bandwidth
    row["band_high_doubled_milli_mhz"] = 2 * frequency + bandwidth
    row["band_low_mhz"] = _format_doubled_milli(2 * frequency - bandwidth)
    row["band_high_mhz"] = _format_doubled_milli(2 * frequency + bandwidth)
    sefd = row.get("sefd_milli_jy")
    row["sefd_jy"] = vn.format_milli(int(sefd)) if sefd is not None else None
    row["rms_micro_jy"] = (
        rms_micro_jy(
            sefd_milli_jy=int(sefd),
            bandwidth_milli_mhz=bandwidth,
            integration_minutes=int(row["integration_minutes"]),
            polarisations=int(row["polarisations"]),
        )
        if sefd is not None
        else None
    )
    return row


_insert = inserter("radio_observations", "radio_observation", enrich=enrich_observation)
get_observation, list_observations, set_observation_status = entity_shapes(
    "radio_observations",
    "radio_observation",
    vr.OBSERVATION_STATUSES,
    vr.OBSERVATION_TRANSITIONS,
    ("code", "notes"),
    enrich=enrich_observation,
    filters=(
        ("array_code", None),
        ("target_code", None),
        ("run_code", None),
    ),
)

QUANTITY_FIELDS = (
    "frequency_mhz",
    "frequency_milli_mhz",
    "bandwidth_mhz",
    "bandwidth_milli_mhz",
    "sefd_jy",
    "sefd_milli_jy",
)


def _band_values(inputs: Mapping[str, object], current: Row | None) -> dict[str, object]:
    """Frequency/bandwidth/SEFD values, merged with the current row.

    On update, an unstated quantity keeps its stored value for
    the cross-checks (bandwidth against frequency) while only
    stated quantities enter the change set.
    """
    values: dict[str, object] = {}
    frequency = (
        milli_quantity(
            inputs,
            "frequency_mhz",
            "frequency_milli_mhz",
            bounds=(vr.MIN_FREQUENCY_MILLI_MHZ, vr.MAX_FREQUENCY_MILLI_MHZ),
        )
        if current is None or stated(inputs, "frequency_mhz", "frequency_milli_mhz")
        else int(current["frequency_milli_mhz"])
    )
    bandwidth = (
        milli_quantity(
            inputs,
            "bandwidth_mhz",
            "bandwidth_milli_mhz",
            bounds=(vr.MIN_BANDWIDTH_MILLI_MHZ, vr.MAX_BANDWIDTH_MILLI_MHZ),
        )
        if current is None or stated(inputs, "bandwidth_mhz", "bandwidth_milli_mhz")
        else int(current["bandwidth_milli_mhz"])
    )
    if bandwidth >= 2 * frequency:
        raise refuse(
            "bandwidth_too_wide",
            f"bandwidth {vn.format_milli(bandwidth)} MHz must be narrower than "
            f"twice the centre frequency {vn.format_milli(frequency)} MHz",
        )
    if current is None or stated(inputs, "frequency_mhz", "frequency_milli_mhz"):
        values["frequency_milli_mhz"] = frequency
    if current is None or stated(inputs, "bandwidth_mhz", "bandwidth_milli_mhz"):
        values["bandwidth_milli_mhz"] = bandwidth
    if stated(inputs, "sefd_jy", "sefd_milli_jy"):
        values["sefd_milli_jy"] = optional_milli_quantity(
            inputs,
            "sefd_jy",
            "sefd_milli_jy",
            bounds=(vr.MIN_SEFD_MILLI_JY, vr.MAX_SEFD_MILLI_JY),
        )
    elif current is None:
        values["sefd_milli_jy"] = None
    return values


def _window(
    starts_at: str | None, ends_at: str | None, integration_minutes: int
) -> tuple[str, str]:
    """Minute-aligned window that must contain the integration."""
    if starts_at is None or ends_at is None:
        raise refuse("blank_field", "starts_at and ends_at are required")
    starts, ends, minutes = vd.parse_time_window(starts_at, ends_at, noun="observation")
    if integration_minutes > minutes:
        raise refuse(
            "integration_exceeds_window",
            f"integration {integration_minutes} minutes exceeds the " f"{minutes}-minute window",
        )
    return vd.format_datetime(starts), vd.format_datetime(ends)


def _integration(value: int | None) -> int:
    return vn.require_int(
        value,
        "integration_minutes",
        minimum=vr.MIN_INTEGRATION_MINUTES,
        maximum=vr.MAX_INTEGRATION_MINUTES,
    )


def _polarisations(value: int) -> int:
    if value not in vr.POLARISATIONS:
        raise refuse("invalid_choice", f"polarisations must be 1 or 2: {value}")
    return value


def create_observation(
    store: Store,
    *,
    actor: str,
    code: str,
    array_code: str,
    target_code: str,
    integration_minutes: int,
    starts_at: str,
    ends_at: str,
    run_code: str | None = None,
    polarisations: int = 2,
    status: str = "scheduled",
    notes: str = "",
    **quantities: object,
) -> Row:
    """Declare one radio observing block, audited."""
    actor, code = vt.require_actor_code(actor, code)
    array_code, target_code = vt.require_codes(array_code=array_code, target_code=target_code)
    (run_code,) = vt.optional_codes(run_code=run_code)
    reject_unknown_fields(quantities, QUANTITY_FIELDS)
    integration = _integration(integration_minutes)
    starts, ends = _window(starts_at, ends_at, integration)
    values = coded_values(
        code,
        status=vt.require_choice(status, vr.OBSERVATION_STATUSES, "status"),
        array_code=array_code,
        target_code=target_code,
        run_code=run_code,
        integration_minutes=integration,
        starts_at=starts,
        ends_at=ends,
        polarisations=_polarisations(polarisations),
        notes=vt.optional_text(notes, "notes"),
        **_band_values(quantities, None),
    )
    with store.transaction():
        store.fetch("antenna_arrays", array_code, "antenna_array")
        store.fetch("targets", target_code, "target")
        if run_code is not None:
            store.fetch("observing_runs", run_code, "observing_run")
        return _insert(store, values, actor, array_code=array_code, target_code=target_code)


def update_observation(
    store: Store,
    *,
    actor: str,
    code: str,
    integration_minutes: int | None = None,
    starts_at: str | None = None,
    ends_at: str | None = None,
    run_code: str | None = None,
    clear_run: bool = False,
    clear_sefd: bool = False,
    polarisations: int | None = None,
    notes: str | None = None,
    **quantities: object,
) -> Row:
    """Correct the band, window, integration, or links of a block.

    Window and integration cross-check against the merged
    statement, so shortening a window below the stored
    integration refuses exactly as creating it would.
    """
    actor, code = vt.require_actor_code(actor, code)
    reject_unknown_fields(quantities, QUANTITY_FIELDS)
    if run_code is not None and clear_run:
        raise refuse("ambiguous_quantity", "give either run_code or its clear flag, not both")
    if clear_sefd and stated(quantities, "sefd_jy", "sefd_milli_jy"):
        raise refuse("ambiguous_quantity", "give either sefd or its clear flag, not both")
    with store.transaction():
        current = store.fetch("radio_observations", code, "radio_observation")
        changes = _band_values(quantities, current)
        integration = (
            _integration(integration_minutes)
            if integration_minutes is not None
            else int(current["integration_minutes"])
        )
        starts, ends = _window(
            starts_at if starts_at is not None else str(current["starts_at"]),
            ends_at if ends_at is not None else str(current["ends_at"]),
            integration,
        )
        if integration_minutes is not None:
            changes["integration_minutes"] = integration
        if starts_at is not None:
            changes["starts_at"] = starts
        if ends_at is not None:
            changes["ends_at"] = ends
        if clear_run:
            changes["run_code"] = None
        elif run_code is not None:
            changes["run_code"] = vt.require_code(run_code, "run_code")
            store.fetch("observing_runs", changes["run_code"], "observing_run")  # type: ignore[arg-type]
        if clear_sefd:
            changes["sefd_milli_jy"] = None
        if polarisations is not None:
            changes["polarisations"] = _polarisations(polarisations)
        add_notes_change(changes, notes)
        require_changes(changes)
        row = apply_update(
            store,
            actor,
            code,
            changes,
            "radio_observation.update",
            {"fields": sorted(changes)},
            table="radio_observations",
            label="radio_observation",
        )
        return enrich_observation(row)


def observation_window(row: Row) -> tuple[datetime, datetime]:
    """Stored window as datetimes, for overlap arithmetic."""
    return vd.parse_datetime(str(row["starts_at"])), vd.parse_datetime(str(row["ends_at"]))
