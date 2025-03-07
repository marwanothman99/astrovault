"""Notification templates: declared placeholders, pure rendering."""

import pytest

from astrovault.declarations_coordination import NOTIFICATION_KINDS
from astrovault.errors import ValidationError
from astrovault.notification_templates import (
    TEMPLATES,
    declared_placeholders,
    render_notification,
    render_template,
    template_placeholders,
)
from tests.conftest import raises_code

VALUES = {
    "proposal-decided": {
        "proposal_code": "prop-1",
        "title": "Transits",
        "cycle_code": "cycle-2027a",
        "decision": "accepted",
    },
    "allocation-awarded": {
        "allocation_id": 3,
        "proposal_code": "prop-1",
        "allocated_minutes": 600,
        "telescope_code": "tel-1",
    },
    "run-reminder": {
        "run_code": "run-1",
        "telescope_code": "tel-1",
        "starts_at": "2027-03-01T20:00:00Z",
        "ends_at": "2027-03-01T23:00:00Z",
    },
    "incident-critical": {
        "incident_code": "inc-1",
        "title": "Dome fault",
        "scope": "telescope tel-1",
        "detail": "Escalated.",
    },
    "invoice-issued": {
        "invoice_code": "inv-1",
        "institution_code": "astro-inst",
        "issued_on": "2027-05-01",
        "due_on": "2027-05-31",
        "total": "1299.00",
    },
    "invoice-overdue": {
        "invoice_code": "inv-1",
        "institution_code": "astro-inst",
        "due_on": "2027-05-31",
        "outstanding": "1299.00",
        "as_of": "2027-06-15",
    },
    "booking-confirmed": {
        "booking_code": "bk-1",
        "visitor_name": "Ana",
        "party_size": 2,
        "program_code": "pub-night",
        "starts_at": "2027-04-10T20:00:00Z",
    },
    "run-interrupted": {
        "run_code": "run-1",
        "followup_code": "fu-1",
        "telescope_code": "tel-1",
        "interrupted_at": "2027-03-01T21:00:00Z",
        "event_code": "evt-1",
        "reason": "gamma-ray burst",
        "actual_minutes": 60,
    },
    "maintenance-scheduled": {
        "window_code": "maint-1",
        "kind": "preventive",
        "scope": "telescope tel-1",
        "starts_at": "2027-03-10T08:00:00Z",
        "ends_at": "2027-03-10T16:00:00Z",
    },
}


def test_every_kind_has_a_template_with_matching_placeholders() -> None:
    assert set(TEMPLATES) == set(NOTIFICATION_KINDS)
    for kind, template in TEMPLATES.items():
        used = set(template_placeholders(template.subject)) | set(
            template_placeholders(template.body)
        )
        assert used == set(template.placeholders), kind
        assert declared_placeholders(kind) == template.placeholders


@pytest.mark.parametrize("kind", NOTIFICATION_KINDS)
def test_render_each_kind(kind: str) -> None:
    subject, body = render_notification(kind, VALUES[kind])
    assert "{" not in subject and "{" not in body
    assert subject and body


def test_missing_and_blank_values_refused() -> None:
    values = dict(VALUES["proposal-decided"])
    del values["decision"]
    with raises_code(ValidationError, "missing_template_value", 2):
        render_notification("proposal-decided", values)
    with raises_code(ValidationError, "missing_template_value", 2):
        render_notification("proposal-decided", {**VALUES["proposal-decided"], "title": "  "})
    with raises_code(ValidationError, "missing_template_value", 2):
        render_template("Hi {name}", {"name": None})


def test_unknown_placeholders_and_values_refused() -> None:
    with raises_code(ValidationError, "unknown_placeholder", 2):
        render_notification("proposal-decided", {**VALUES["proposal-decided"], "surprise": "x"})
    with raises_code(ValidationError, "unknown_placeholder", 2):
        render_template("Hi {name} {other}", {"name": "Ana", "other": "x"}, allowed=("name",))
    with raises_code(ValidationError, "unknown_placeholder", 2):
        render_template("Hi {name:>10}", {"name": "Ana"})
    with raises_code(ValidationError, "unknown_placeholder", 2):
        render_template("Hi {user.name}", {"user": "Ana"})
    with raises_code(ValidationError, "invalid_choice", 2):
        render_notification("no-such-kind", {})


def test_malformed_template_and_literal_braces() -> None:
    with raises_code(ValidationError, "invalid_template", 2):
        render_template("Hi {name", {"name": "Ana"})
    assert render_template("{{literal}} {name}", {"name": "Ana"}) == "{literal} Ana"
    # A value containing braces is data, never re-scanned.
    assert render_template("{a} {b}", {"a": "{b}", "b": "x"}) == "{b} x"
    assert template_placeholders("{b} {a} {b}") == ("b", "a")
