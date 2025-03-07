"""Declared entity registry for import/export: one spec per portable entity.

Each spec names the table, the export columns (exact stored units: integer
cents, minutes, and milliseconds — never decimal text that might not
round-trip), the domain creator import calls, the status lifecycle replayed
after creation, and the field rules the update path validates with. Export,
CSV, JSON import, and update-existing all read this one registry; there is
no per-entity copy of the plumbing.

Portable entities are the registries (including staff members) plus
cycles, proposals, targets, calibration plans, archive locations,
visitor programs, and actors. Operational history (runs, allocations,
reviews, exposures, products, bookings, credits, invoices, shifts,
swaps, handovers, night-log entries, certifications, audit) is
deliberately not in a bundle: those
rows encode other records and derived state, and backup/restore is the
full-fidelity path for them.
"""

from __future__ import annotations  # noqa: I001 - grouped domain imports below

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from astrovault.declarations_coordination import (
    STAFF_ROLES,
    STAFF_TRANSITIONS,
)
from astrovault.declarations_operations import (
    ACTOR_ROLES,
    ACTOR_TRANSITIONS,
    PROGRAM_KINDS,
    PROGRAM_TRANSITIONS,
    TWILIGHT_LEVELS,
)
from astrovault.declarations_registry import (
    ARCHIVE_LOCATION_TRANSITIONS,
    ARCHIVE_MEDIA,
    CALIBRATION_CADENCES,
    CALIBRATION_KINDS,
    CALIBRATION_PLAN_TRANSITIONS,
    CYCLE_TRANSITIONS,
    INSTITUTION_TRANSITIONS,
    INSTRUMENT_KINDS,
    INSTRUMENT_TRANSITIONS,
    INVESTIGATOR_ROLES,
    INVESTIGATOR_TRANSITIONS,
    MOUNT_TYPES,
    PROPOSAL_TRANSITIONS,
    SCIENCE_CATEGORIES,
    SITE_TRANSITIONS,
    TARGET_OBJECT_TYPES,
    TARGET_TRANSITIONS,
    TELESCOPE_TRANSITIONS,
)
from astrovault.errors import refuse
from astrovault import actors, archive, calibration_plans, cycles, instruments, people
from astrovault import proposals, sites, staff, targets, telescopes, visitor_programs

Creator = Callable[..., Any]


def _no_status_setter(store: object, *, actor: str, code: str, status: str) -> None:
    """Proposals replay through submit/withdraw, never a generic setter."""
    raise refuse("status_unreachable", f"proposal {code} status {status} cannot be set directly")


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
    # Stored form when a bundle omits the field (older bundles predate
    # newer columns); None keeps the kind's generic absent value.
    default: object = None

    def __post_init__(self) -> None:
        if self.creator is None and self.kind != "status":
            object.__setattr__(self, "creator", self.name)


def _f(name: str, kind: str = "text", **kwargs: Any) -> Field:
    return Field(name, kind, **kwargs)


@dataclass(frozen=True)
class EntitySpec:
    """Everything import/export needs to know about one entity."""

    name: str
    fields: tuple[Field, ...]
    creator: Creator
    transitions: dict[str, tuple[str, ...]]
    status_setter: Creator = _no_status_setter
    table: str = ""
    label: str = ""

    def __post_init__(self) -> None:
        # Derived, never restated per entity: the table is the entity name
        # (cycles excepted), the label its singular, the code field leads
        # and the status field (choices = the transition keys, initial =
        # the first key) trails every export row.
        object.__setattr__(self, "table", self.table or self.name)
        object.__setattr__(self, "label", self.label or self.name.removesuffix("s"))
        status = Field("status", "status", required=False, choices=self.statuses)
        object.__setattr__(self, "fields", (Field("code", "code"), *self.fields, status))

    @property
    def statuses(self) -> tuple[str, ...]:
        return tuple(self.transitions)

    @property
    def initial_status(self) -> str:
        return self.statuses[0]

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
        (_f("name", max_length=200), _f("role", "choice", choices=ACTOR_ROLES)),
        actors.create_actor,
        ACTOR_TRANSITIONS,
        actors.set_actor_status,
    ),
    EntitySpec(
        "sites",
        (
            _f("name"),
            _f("country", "opt_text", required=False, max_length=100),
            _f("latitude_deg", "float", minimum=-90.0, maximum=90.0),
            _f("longitude_deg", "float", minimum=-180.0, maximum=180.0),
            _f("elevation_m", "float", minimum=-500.0, maximum=9000.0),
            _f("timezone", max_length=64),
            _f("notes", "opt_text", required=False, max_length=2000),
        ),
        sites.create_site,
        SITE_TRANSITIONS,
        sites.set_site_status,
    ),
    EntitySpec(
        "institutions",
        (
            _f("name"),
            _f("country", "opt_text", required=False, max_length=100),
            _f("contact_email", "opt_email", required=False),
        ),
        people.create_institution,
        INSTITUTION_TRANSITIONS,
        people.set_institution_status,
    ),
    EntitySpec(
        "telescopes",
        (
            _f("site_code", "code", ref=("sites", "site")),
            _f("name"),
            _f("aperture_m", "float", minimum=0.01, maximum=100.0),
            _f("focal_ratio", "float", minimum=0.5, maximum=100.0),
            _f("mount_type", "choice", choices=MOUNT_TYPES),
            _f("commissioned_on", "opt_date", required=False),
            _f("notes", "opt_text", required=False, max_length=2000),
            _f("hourly_rate_cents", "int", required=False, minimum=0, maximum=10_000_000),
        ),
        telescopes.create_telescope,
        TELESCOPE_TRANSITIONS,
        telescopes.set_telescope_status,
    ),
    EntitySpec(
        "instruments",
        (
            _f(
                "telescope_code",
                "opt_code",
                required=False,
                creator="",
                ref=("telescopes", "telescope"),
            ),
            _f("name"),
            _f("kind", "choice", choices=INSTRUMENT_KINDS),
            _f("detector", "opt_text", required=False, max_length=200),
            _f("pixel_scale_arcsec", "opt_float", required=False, minimum=0.001, maximum=3600.0),
            _f("notes", "opt_text", required=False, max_length=2000),
        ),
        instruments.create_instrument,
        INSTRUMENT_TRANSITIONS,
        instruments.set_instrument_status,
    ),
    EntitySpec(
        "investigators",
        (
            _f("institution_code", "code", ref=("institutions", "institution")),
            _f("full_name", max_length=200),
            _f("email", "email"),
            _f("role", "choice", choices=INVESTIGATOR_ROLES),
        ),
        people.create_investigator,
        INVESTIGATOR_TRANSITIONS,
        people.set_investigator_status,
    ),
    EntitySpec(
        "staff_members",
        (
            _f("full_name", max_length=200),
            _f("email", "email"),
            _f("staff_role", "choice", choices=STAFF_ROLES),
            _f("home_site_code", "opt_code", required=False, ref=("sites", "site")),
            _f("max_shift_minutes", "int", required=False, minimum=30, maximum=1440),
            _f("min_rest_minutes", "int", required=False, minimum=0, maximum=2880),
        ),
        staff.create_staff_member,
        STAFF_TRANSITIONS,
        staff.set_staff_status,
    ),
    EntitySpec(
        "cycles",
        (
            _f("name"),
            _f("starts_on", "date"),
            _f("ends_on", "date"),
            _f("min_reviews", "int", required=False, minimum=1, maximum=20),
            _f("max_requested_minutes", "int", minimum=1, maximum=100_000 * 60),
            _f("proprietary_months", "int", required=False, minimum=0, maximum=120, default=12),
        ),
        cycles.create_cycle,
        CYCLE_TRANSITIONS,
        cycles.set_cycle_status,
        table="observing_cycles",
    ),
    EntitySpec(
        "targets",
        (
            _f("name"),
            _f("ra_deg", "float", minimum=0.0, maximum=360.0),
            _f("dec_deg", "float", minimum=-90.0, maximum=90.0),
            _f("magnitude", "opt_float", required=False, minimum=-30.0, maximum=40.0),
            _f("object_type", "choice", choices=TARGET_OBJECT_TYPES),
            _f("catalogue", "opt_text", required=False, max_length=200),
            _f("notes", "opt_text", required=False, max_length=2000),
        ),
        targets.create_target,
        TARGET_TRANSITIONS,
        targets.set_target_status,
    ),
    EntitySpec(
        "archive_locations",
        (
            _f("name"),
            _f("medium", "choice", choices=ARCHIVE_MEDIA),
            _f("capacity_bytes", "int", minimum=1, maximum=10**18),
            _f("notes", "opt_text", required=False, max_length=2000),
        ),
        archive.create_archive_location,
        ARCHIVE_LOCATION_TRANSITIONS,
        archive.set_archive_location_status,
    ),
    EntitySpec(
        "calibration_plans",
        (
            _f("instrument_code", "code", ref=("instruments", "instrument")),
            _f("kind", "choice", choices=CALIBRATION_KINDS),
            _f("cadence", "choice", choices=CALIBRATION_CADENCES),
            _f("required_count", "int", minimum=1, maximum=10_000),
            _f("exposure_ms", "int", minimum=1, maximum=24 * 60 * 60 * 1000),
            _f("valid_from", "opt_date", required=False),
            _f("valid_until", "opt_date", required=False),
            _f("notes", "opt_text", required=False, max_length=2000),
        ),
        calibration_plans.create_calibration_plan,
        CALIBRATION_PLAN_TRANSITIONS,
        calibration_plans.set_calibration_plan_status,
    ),
    EntitySpec(
        "proposals",
        (
            _f("cycle_code", "code", ref=("observing_cycles", "cycle")),
            _f("pi_code", "code", ref=("investigators", "investigator")),
            _f("title", max_length=300),
            _f("abstract", "opt_text", required=False, max_length=10_000),
            _f("science_category", "choice", choices=SCIENCE_CATEGORIES),
            _f("requested_minutes", "int", minimum=1, maximum=100_000 * 60),
            _f("min_altitude_tenths", "int", required=False, minimum=0, maximum=900, default=200),
            _f("max_airmass_tenths", "int", required=False, minimum=10, maximum=400, default=20),
            _f(
                "max_moon_illumination_percent",
                "int",
                required=False,
                minimum=0,
                maximum=100,
                default=100,
            ),
            _f(
                "min_moon_separation_tenths",
                "int",
                required=False,
                minimum=0,
                maximum=1800,
                default=0,
            ),
            _f(
                "twilight_level",
                "choice",
                required=False,
                choices=TWILIGHT_LEVELS,
                default="astronomical",
            ),
        ),
        proposals.create_proposal,
        PROPOSAL_TRANSITIONS,
    ),
    EntitySpec(
        "visitor_programs",
        (
            _f("site_code", "code", ref=("sites", "site")),
            _f("name"),
            _f("kind", "choice", choices=PROGRAM_KINDS),
            _f("starts_at", "datetime"),
            _f("ends_at", "datetime"),
            _f("capacity", "int", minimum=1, maximum=100_000),
            _f("ticket_price_cents", "int", required=False, minimum=0, maximum=10**12),
            _f("guide_code", "opt_code", required=False, ref=("investigators", "investigator")),
            _f("description", "opt_text", required=False, max_length=2000),
        ),
        visitor_programs.create_program,
        PROGRAM_TRANSITIONS,
        visitor_programs.set_program_status,
        label="program",
    ),
)

ENTITY_MAP: dict[str, EntitySpec] = {spec.name: spec for spec in ENTITIES}
