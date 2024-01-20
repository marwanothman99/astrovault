"""Declared entity registry for import/export: one spec per portable entity.

Each spec names the table, the export columns (exact stored units: integer
cents, minutes, and milliseconds — never decimal text that might not
round-trip), the domain creator import calls, the status lifecycle replayed
after creation, and the field rules the update path validates with. Export,
CSV, JSON import, and update-existing all read this one registry; there is
no per-entity copy of the plumbing.

Portable entities are the registries plus cycles, proposals, targets,
calibration plans, archive locations, visitor programs, and actors.
Operational history (runs, allocations, reviews, exposures, products,
bookings, credits, invoices, audit) is deliberately not in a bundle: those
rows encode other records and derived state, and backup/restore is the
full-fidelity path for them.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from astrovault import (
    actors,
    archive,
    calibration_plans,
    cycles,
    instruments,
    people,
    proposals,
    sites,
    targets,
    telescopes,
    visitor_programs,
)
from astrovault import declarations as d

Creator = Callable[..., Any]


@dataclass(frozen=True)
class Field:
    """One export column and how import validates and passes it on.

    ``kind`` drives type checking/coercion and the update-path validator;
    ``creator`` is the creator keyword it feeds (``None`` for columns the
    creator does not take, such as ``status`` or a mount's telescope).
    ``ref`` is ``(table, label)`` for reference columns the update path
    must resolve. Optional fields may be absent or null in a bundle.
    """

    name: str
    kind: str = "text"
    required: bool = True
    creator: str | None = None
    choices: tuple[str, ...] = ()
    minimum: float | None = None
    maximum: float | None = None
    max_length: int = 500
    ref: tuple[str, str] | None = None

    def __post_init__(self) -> None:
        if self.creator is None and self.kind != "status":
            object.__setattr__(self, "creator", self.name)


def _f(name: str, kind: str = "text", **kwargs: Any) -> Field:
    return Field(name, kind, **kwargs)


def _status(choices: tuple[str, ...]) -> Field:
    return Field("status", "status", required=False, choices=choices)


@dataclass(frozen=True)
class EntitySpec:
    """Everything import/export needs to know about one entity."""

    name: str
    table: str
    label: str
    fields: tuple[Field, ...]
    creator: Creator
    initial_status: str
    statuses: tuple[str, ...]
    transitions: dict[str, tuple[str, ...]]
    status_setter: Creator | None = None

    @property
    def columns(self) -> tuple[str, ...]:
        return tuple(item.name for item in self.fields)

    @property
    def field_map(self) -> dict[str, Field]:
        return {item.name: item for item in self.fields}


# Creation order is dependency order: references exist before rows that
# point at them. Status replay uses STATUS_ORDER in portability.py, which
# runs roughly in reverse so guards (live telescopes, active institutions)
# see the state the source database had.
ENTITIES: tuple[EntitySpec, ...] = (
    EntitySpec(
        "actors",
        "actors",
        "actor",
        (
            _f("code", "code"),
            _f("name", max_length=200),
            _f("role", "choice", choices=d.ACTOR_ROLES),
            _status(d.ACTOR_STATUSES),
        ),
        actors.create_actor,
        "active",
        d.ACTOR_STATUSES,
        d.ACTOR_TRANSITIONS,
        actors.set_actor_status,
    ),
    EntitySpec(
        "sites",
        "sites",
        "site",
        (
            _f("code", "code"),
            _f("name"),
            _f("country", "opt_text", required=False, max_length=100),
            _f("latitude_deg", "float", minimum=-90.0, maximum=90.0),
            _f("longitude_deg", "float", minimum=-180.0, maximum=180.0),
            _f("elevation_m", "float", minimum=-500.0, maximum=9000.0),
            _f("timezone", max_length=64),
            _status(d.SITE_STATUSES),
            _f("notes", "opt_text", required=False, max_length=2000),
        ),
        sites.create_site,
        "active",
        d.SITE_STATUSES,
        d.SITE_TRANSITIONS,
        sites.set_site_status,
    ),
    EntitySpec(
        "institutions",
        "institutions",
        "institution",
        (
            _f("code", "code"),
            _f("name"),
            _f("country", "opt_text", required=False, max_length=100),
            _f("contact_email", "opt_email", required=False),
            _status(d.INSTITUTION_STATUSES),
        ),
        people.create_institution,
        "active",
        d.INSTITUTION_STATUSES,
        d.INSTITUTION_TRANSITIONS,
        people.set_institution_status,
    ),
    EntitySpec(
        "telescopes",
        "telescopes",
        "telescope",
        (
            _f("code", "code"),
            _f("site_code", "code", ref=("sites", "site")),
            _f("name"),
            _f("aperture_m", "float", minimum=0.01, maximum=100.0),
            _f("focal_ratio", "float", minimum=0.5, maximum=100.0),
            _f("mount_type", "choice", choices=d.MOUNT_TYPES),
            _status(d.TELESCOPE_STATUSES),
            _f("commissioned_on", "opt_date", required=False),
            _f("notes", "opt_text", required=False, max_length=2000),
            _f("hourly_rate_cents", "int", required=False, minimum=0, maximum=10_000_000),
        ),
        telescopes.create_telescope,
        "operational",
        d.TELESCOPE_STATUSES,
        d.TELESCOPE_TRANSITIONS,
        telescopes.set_telescope_status,
    ),
    EntitySpec(
        "instruments",
        "instruments",
        "instrument",
        (
            _f("code", "code"),
            _f(
                "telescope_code",
                "opt_code",
                required=False,
                creator="",
                ref=("telescopes", "telescope"),
            ),
            _f("name"),
            _f("kind", "choice", choices=d.INSTRUMENT_KINDS),
            _f("detector", "opt_text", required=False, max_length=200),
            _f("pixel_scale_arcsec", "opt_float", required=False, minimum=0.001, maximum=3600.0),
            _status(d.INSTRUMENT_STATUSES),
            _f("notes", "opt_text", required=False, max_length=2000),
        ),
        instruments.create_instrument,
        "available",
        d.INSTRUMENT_STATUSES,
        d.INSTRUMENT_TRANSITIONS,
        instruments.set_instrument_status,
    ),
    EntitySpec(
        "investigators",
        "investigators",
        "investigator",
        (
            _f("code", "code"),
            _f("institution_code", "code", ref=("institutions", "institution")),
            _f("full_name", max_length=200),
            _f("email", "email"),
            _f("role", "choice", choices=d.INVESTIGATOR_ROLES),
            _status(d.INVESTIGATOR_STATUSES),
        ),
        people.create_investigator,
        "active",
        d.INVESTIGATOR_STATUSES,
        d.INVESTIGATOR_TRANSITIONS,
        people.set_investigator_status,
    ),
    EntitySpec(
        "cycles",
        "observing_cycles",
        "cycle",
        (
            _f("code", "code"),
            _f("name"),
            _f("starts_on", "date"),
            _f("ends_on", "date"),
            _status(d.CYCLE_STATUSES),
            _f("min_reviews", "int", required=False, minimum=1, maximum=20),
            _f("max_requested_minutes", "int", minimum=1, maximum=100_000 * 60),
        ),
        cycles.create_cycle,
        "draft",
        d.CYCLE_STATUSES,
        d.CYCLE_TRANSITIONS,
        cycles.set_cycle_status,
    ),
    EntitySpec(
        "targets",
        "targets",
        "target",
        (
            _f("code", "code"),
            _f("name"),
            _f("ra_deg", "float", minimum=0.0, maximum=360.0),
            _f("dec_deg", "float", minimum=-90.0, maximum=90.0),
            _f("magnitude", "opt_float", required=False, minimum=-30.0, maximum=40.0),
            _f("object_type", "choice", choices=d.TARGET_OBJECT_TYPES),
            _f("catalogue", "opt_text", required=False, max_length=200),
            _status(d.TARGET_STATUSES),
            _f("notes", "opt_text", required=False, max_length=2000),
        ),
        targets.create_target,
        "active",
        d.TARGET_STATUSES,
        d.TARGET_TRANSITIONS,
        targets.set_target_status,
    ),
    EntitySpec(
        "archive_locations",
        "archive_locations",
        "archive_location",
        (
            _f("code", "code"),
            _f("name"),
            _f("medium", "choice", choices=d.ARCHIVE_MEDIA),
            _f("capacity_bytes", "int", minimum=1, maximum=10**18),
            _status(d.ARCHIVE_LOCATION_STATUSES),
            _f("notes", "opt_text", required=False, max_length=2000),
        ),
        archive.create_archive_location,
        "active",
        d.ARCHIVE_LOCATION_STATUSES,
        d.ARCHIVE_LOCATION_TRANSITIONS,
        archive.set_archive_location_status,
    ),
    EntitySpec(
        "calibration_plans",
        "calibration_plans",
        "calibration_plan",
        (
            _f("code", "code"),
            _f("instrument_code", "code", ref=("instruments", "instrument")),
            _f("kind", "choice", choices=d.CALIBRATION_KINDS),
            _f("cadence", "choice", choices=d.CALIBRATION_CADENCES),
            _f("required_count", "int", minimum=1, maximum=10_000),
            _f("exposure_ms", "int", minimum=1, maximum=24 * 60 * 60 * 1000),
            _status(d.CALIBRATION_PLAN_STATUSES),
            _f("valid_from", "opt_date", required=False),
            _f("valid_until", "opt_date", required=False),
            _f("notes", "opt_text", required=False, max_length=2000),
        ),
        calibration_plans.create_calibration_plan,
        "active",
        d.CALIBRATION_PLAN_STATUSES,
        d.CALIBRATION_PLAN_TRANSITIONS,
        calibration_plans.set_calibration_plan_status,
    ),
    EntitySpec(
        "proposals",
        "proposals",
        "proposal",
        (
            _f("code", "code"),
            _f("cycle_code", "code", ref=("observing_cycles", "cycle")),
            _f("pi_code", "code", ref=("investigators", "investigator")),
            _f("title", max_length=300),
            _f("abstract", "opt_text", required=False, max_length=10_000),
            _f("science_category", "choice", choices=d.SCIENCE_CATEGORIES),
            _f("requested_minutes", "int", minimum=1, maximum=100_000 * 60),
            _status(d.PROPOSAL_STATUSES),
        ),
        proposals.create_proposal,
        "draft",
        d.PROPOSAL_STATUSES,
        d.PROPOSAL_TRANSITIONS,
    ),
    EntitySpec(
        "visitor_programs",
        "visitor_programs",
        "program",
        (
            _f("code", "code"),
            _f("site_code", "code", ref=("sites", "site")),
            _f("name"),
            _f("kind", "choice", choices=d.PROGRAM_KINDS),
            _status(d.PROGRAM_STATUSES),
            _f("starts_at", "datetime"),
            _f("ends_at", "datetime"),
            _f("capacity", "int", minimum=1, maximum=100_000),
            _f("ticket_price_cents", "int", required=False, minimum=0, maximum=10**12),
            _f("guide_code", "opt_code", required=False, ref=("investigators", "investigator")),
            _f("description", "opt_text", required=False, max_length=2000),
        ),
        visitor_programs.create_program,
        "draft",
        d.PROGRAM_STATUSES,
        d.PROGRAM_TRANSITIONS,
        visitor_programs.set_program_status,
    ),
)

ENTITY_MAP: dict[str, EntitySpec] = {spec.name: spec for spec in ENTITIES}
