"""Declared notification templates and their pure renderer.

One subject/body template per notification kind; the placeholder set
is derived from the declared subject and body, never restated.
Rendering is a pure function: a template placeholder outside the
declared set is an ``unknown_placeholder`` error, a declared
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

from astrovault.declarations_coordination import NOTIFICATION_KINDS
from astrovault.errors import refuse
from astrovault.validation_text import require_choice


@dataclass(frozen=True)
class Template:
    """One kind's subject and body; placeholders derive from the text."""

    subject: str
    body: str

    @property
    def placeholders(self) -> tuple[str, ...]:
        names = list(template_placeholders(self.subject))
        names.extend(name for name in template_placeholders(self.body) if name not in names)
        return tuple(names)


_TEMPLATE_TEXT: tuple[tuple[str, str, str], ...] = (
    (
        "proposal-decided",
        "Proposal {proposal_code} {decision}",
        "Proposal {proposal_code} ({title}) for cycle {cycle_code} " "was {decision}.",
    ),
    (
        "allocation-awarded",
        "Allocation {allocation_id} awarded for {proposal_code}",
        "Proposal {proposal_code} was awarded {allocated_minutes} minutes "
        "on telescope {telescope_code} (allocation {allocation_id}).",
    ),
    (
        "run-reminder",
        "Run {run_code} starts at {starts_at}",
        "Observing run {run_code} on telescope {telescope_code} "
        "starts at {starts_at} and ends at {ends_at}.",
    ),
    (
        "incident-critical",
        "Critical incident {incident_code}: {title}",
        "Critical incident {incident_code} ({title}) on {scope} " "needs operator action. {detail}",
    ),
    (
        "invoice-issued",
        "Invoice {invoice_code} issued, due {due_on}",
        "Invoice {invoice_code} for {institution_code} was issued on "
        "{issued_on} for USD {total}, due {due_on}.",
    ),
    (
        "invoice-overdue",
        "Invoice {invoice_code} is overdue",
        "Invoice {invoice_code} for {institution_code} was due {due_on} "
        "and still has USD {outstanding} outstanding as of {as_of}.",
    ),
    (
        "booking-confirmed",
        "Booking {booking_code} confirmed for {program_code}",
        "Booking {booking_code} for {visitor_name} ({party_size} seat(s)) "
        "is confirmed for program {program_code} starting {starts_at}.",
    ),
    (
        "run-interrupted",
        "Run {run_code} interrupted for transient follow-up {followup_code}",
        "Observing run {run_code} on telescope {telescope_code} was "
        "interrupted at {interrupted_at} for target-of-opportunity "
        "follow-up {followup_code} of transient {event_code}. "
        "Reason: {reason}. Actual minutes recorded: {actual_minutes}.",
    ),
    (
        "maintenance-scheduled",
        "Maintenance {window_code} scheduled on {scope}",
        "Maintenance window {window_code} ({kind}) on {scope} runs "
        "from {starts_at} to {ends_at}.",
    ),
)

TEMPLATES: dict[str, Template] = {
    kind: Template(subject, body) for kind, subject, body in _TEMPLATE_TEXT
}

_FORMATTER = string.Formatter()


def template_placeholders(template: str) -> tuple[str, ...]:
    """Placeholder names in order of first use; malformed braces refuse."""
    names: list[str] = []
    try:
        parsed = list(_FORMATTER.parse(template))
    except ValueError as exc:
        raise refuse("invalid_template", f"template is malformed: {exc}") from exc
    for _literal, field, spec, conversion in parsed:
        if field is None:
            continue
        if spec or conversion or not field.isidentifier():
            raise refuse("unknown_placeholder", f"placeholder {{{field}}} is not a plain name")
        if field not in names:
            names.append(field)
    return tuple(names)


def render_template(
    template: str, values: Mapping[str, object], *, allowed: tuple[str, ...] | None = None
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
            raise refuse(
                "unknown_placeholder", f"unknown placeholder {{{name}}} in notification template"
            )
    for name in placeholders:
        if name not in values or values[name] is None or str(values[name]).strip() == "":
            raise refuse("missing_template_value", f"no value supplied for placeholder {{{name}}}")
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
            raise refuse(
                "unknown_placeholder",
                f"value {name!r} is not a placeholder of {kind} notifications",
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
