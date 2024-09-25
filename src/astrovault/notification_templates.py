"""Declared notification templates and their pure renderer.

One subject/body template per notification kind, each with a declared
placeholder set. Rendering is a pure function: a template placeholder
outside the declared set is an ``unknown_placeholder`` error, a declared
placeholder with no supplied value is ``missing_template_value``, and a
supplied value the template never uses is refused as unknown too, so a
caller typo cannot silently drop information. Values are stringified
exactly as given; there is no format-spec mini-language (``{x:>10}``
is refused) and no attribute/index access, so templates cannot reach
into objects. Doubled braces render as literal braces.
"""

from __future__ import annotations

import string
from collections.abc import Mapping
from dataclasses import dataclass

from astrovault.declarations import NOTIFICATION_KINDS
from astrovault.errors import ValidationError
from astrovault.validation import require_choice


@dataclass(frozen=True)
class Template:
    """One kind's subject and body with their declared placeholders."""

    subject: str
    body: str
    placeholders: tuple[str, ...]


TEMPLATES: dict[str, Template] = {
    "proposal-decided": Template(
        subject="Proposal {proposal_code} {decision}",
        body=("Proposal {proposal_code} ({title}) for cycle {cycle_code} " "was {decision}."),
        placeholders=("proposal_code", "title", "cycle_code", "decision"),
    ),
    "allocation-awarded": Template(
        subject="Allocation {allocation_id} awarded for {proposal_code}",
        body=(
            "Proposal {proposal_code} was awarded {allocated_minutes} minutes "
            "on telescope {telescope_code} (allocation {allocation_id})."
        ),
        placeholders=(
            "allocation_id",
            "proposal_code",
            "allocated_minutes",
            "telescope_code",
        ),
    ),
    "run-reminder": Template(
        subject="Run {run_code} starts at {starts_at}",
        body=(
            "Observing run {run_code} on telescope {telescope_code} "
            "starts at {starts_at} and ends at {ends_at}."
        ),
        placeholders=("run_code", "telescope_code", "starts_at", "ends_at"),
    ),
    "incident-critical": Template(
        subject="Critical incident {incident_code}: {title}",
        body=(
            "Critical incident {incident_code} ({title}) on {scope} "
            "needs operator action. {detail}"
        ),
        placeholders=("incident_code", "title", "scope", "detail"),
    ),
    "invoice-issued": Template(
        subject="Invoice {invoice_code} issued, due {due_on}",
        body=(
            "Invoice {invoice_code} for {institution_code} was issued on "
            "{issued_on} for USD {total}, due {due_on}."
        ),
        placeholders=(
            "invoice_code",
            "institution_code",
            "issued_on",
            "due_on",
            "total",
        ),
    ),
    "invoice-overdue": Template(
        subject="Invoice {invoice_code} is overdue",
        body=(
            "Invoice {invoice_code} for {institution_code} was due {due_on} "
            "and still has USD {outstanding} outstanding as of {as_of}."
        ),
        placeholders=(
            "invoice_code",
            "institution_code",
            "due_on",
            "outstanding",
            "as_of",
        ),
    ),
    "booking-confirmed": Template(
        subject="Booking {booking_code} confirmed for {program_code}",
        body=(
            "Booking {booking_code} for {visitor_name} ({party_size} seat(s)) "
            "is confirmed for program {program_code} starting {starts_at}."
        ),
        placeholders=(
            "booking_code",
            "visitor_name",
            "party_size",
            "program_code",
            "starts_at",
        ),
    ),
    "maintenance-scheduled": Template(
        subject="Maintenance {window_code} scheduled on {scope}",
        body=(
            "Maintenance window {window_code} ({kind}) on {scope} runs "
            "from {starts_at} to {ends_at}."
        ),
        placeholders=("window_code", "kind", "scope", "starts_at", "ends_at"),
    ),
}

_FORMATTER = string.Formatter()


def template_placeholders(template: str) -> tuple[str, ...]:
    """Placeholder names in order of first use; malformed braces refuse."""
    names: list[str] = []
    try:
        parsed = list(_FORMATTER.parse(template))
    except ValueError as exc:
        raise ValidationError(f"template is malformed: {exc}", code="invalid_template") from exc
    for _literal, field, spec, conversion in parsed:
        if field is None:
            continue
        if spec or conversion or not field.isidentifier():
            raise ValidationError(
                f"placeholder {{{field}}} is not a plain name",
                code="unknown_placeholder",
            )
        if field not in names:
            names.append(field)
    return tuple(names)


def render_template(
    template: str,
    values: Mapping[str, object],
    *,
    allowed: tuple[str, ...] | None = None,
) -> str:
    """Render one template text against ``values``, refusing surprises.

    With ``allowed`` given, a placeholder outside it is unknown even if
    a value was supplied; without it, the supplied keys are the allowed
    set. Every placeholder needs a non-blank value.
    """
    placeholders = template_placeholders(template)
    permitted = allowed if allowed is not None else tuple(values)
    for name in placeholders:
        if name not in permitted:
            raise ValidationError(
                f"unknown placeholder {{{name}}} in notification template",
                code="unknown_placeholder",
            )
    for name in placeholders:
        if name not in values or values[name] is None or str(values[name]).strip() == "":
            raise ValidationError(
                f"no value supplied for placeholder {{{name}}}",
                code="missing_template_value",
            )
    # Single pass over the parsed template: a value that itself contains
    # braces is data, never re-scanned for placeholders.
    parts: list[str] = []
    for literal, field, _spec, _conversion in _FORMATTER.parse(template):
        parts.append(literal)
        if field is not None:
            parts.append(str(values[field]))
    return "".join(parts)


def render_notification(kind: str, values: Mapping[str, object]) -> tuple[str, str]:
    """Render the declared subject and body for one notification kind."""
    kind = require_choice(kind, NOTIFICATION_KINDS, "kind")
    template = TEMPLATES[kind]
    for name in values:
        if name not in template.placeholders:
            raise ValidationError(
                f"value {name!r} is not a placeholder of {kind} notifications",
                code="unknown_placeholder",
            )
    subject = render_template(template.subject, values, allowed=template.placeholders)
    body = render_template(template.body, values, allowed=template.placeholders)
    return subject, body


def declared_placeholders(kind: str) -> tuple[str, ...]:
    """The placeholder names a caller must supply for ``kind``."""
    return TEMPLATES[require_choice(kind, NOTIFICATION_KINDS, "kind")].placeholders


def template_catalogue() -> dict[str, object]:
    """Every kind with its placeholders and templates, for operators."""
    return {
        "templates": [
            {
                "kind": kind,
                "placeholders": list(template.placeholders),
                "subject": template.subject,
                "body": template.body,
            }
            for kind, template in TEMPLATES.items()
        ]
    }
