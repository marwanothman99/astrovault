"""Text and identity validation: actors, codes, choices, checksums.

Validators fail loudly with :class:`ValidationError`; nothing is
silently clamped, defaulted, or corrected. Numeric and date
validation live in ``validation_numbers`` and ``validation_dates``;
the three modules are the split of the former ``validation.py`` at
its real seams, with no re-export facade.
"""

from __future__ import annotations

import re

from astrovault.errors import denied, refuse

_CODE_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{1,63}$")


_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


_SHA256_RE = re.compile(r"^[0-9a-fA-F]{64}$")


_DOI_RE = re.compile(r"^10\.\d{4,9}/[^\s]+$")


_CLASSIFIER_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{1,63}$")


_VERSION_LABEL_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")

# Modern arXiv ids are YYMM.NNNNN with an optional version; legacy ids
# name an archive (astro-ph/9901234, math.GT/0309136).
_ARXIV_MODERN_RE = re.compile(r"^(\d{2})(\d{2})\.(\d{4,5})(v\d+)?$")
_ARXIV_LEGACY_RE = re.compile(r"^[a-z][a-z-]*(\.[A-Z]{2})?/\d{7}(v\d+)?$")


def require_actor(actor: str | None) -> str:
    """Return a non-blank actor or refuse the mutation."""
    if actor is None or not actor.strip():
        raise refuse(
            "actor_required",
            "an actor is required for every mutation (pass --actor or set ASTROVAULT_ACTOR)",
        )
    return actor.strip()


def _check_length(text: str, field: str, max_length: int) -> str:
    if len(text) > max_length:
        raise refuse("field_too_long", f"{field} must be at most {max_length} characters")
    return text


def require_text(value: str | None, field: str, *, max_length: int = 500) -> str:
    if value is None or not value.strip():
        raise refuse("blank_field", f"{field} must not be blank")
    return _check_length(value.strip(), field, max_length)


def optional_text(value: str | None, field: str, *, max_length: int = 2000) -> str:
    if value is None:
        return ""
    return _check_length(value.strip(), field, max_length)


def require_actor_code(actor: str | None, code: str | None, field: str = "code") -> tuple[str, str]:
    """Validate the actor/code pair every code-keyed mutation starts with."""
    return require_actor(actor), require_code(code, field)


def require_code(value: str | None, field: str = "code") -> str:
    """Codes are stable lowercase identifiers used in scripts and exports."""
    text = require_text(value, field, max_length=64)
    if not _CODE_RE.match(text):
        raise refuse("invalid_code", f"{field} must match [a-z0-9][a-z0-9_-]{{1,63}}: {text!r}")
    return text


def require_codes(**values: str | None) -> tuple[str, ...]:
    """Validate several required codes, naming each field once.

    Keyword names are the field names, so a creator states
    ``site_code, staff_code = require_codes(site_code=site_code,
    staff_code=staff_code)`` instead of restating every field name as
    both variable and validation label. Order is declaration order.
    """
    return tuple(require_code(value, field) for field, value in values.items())


def require_actor_codes(actor: str | None, **values: str | None) -> tuple[str, ...]:
    """Actor plus several required codes, validated in one statement."""
    return (require_actor(actor), *require_codes(**values))


def require_email(value: str | None, field: str = "email") -> str:
    text = require_text(value, field, max_length=254)
    if not _EMAIL_RE.match(text):
        raise refuse("invalid_email", f"{field} is not a valid email address: {text!r}")
    return text


def optional_code(value: str | None, field: str) -> str | None:
    """Validate an optional code filter/reference; None stays None."""
    return require_code(value, field) if value else None


def optional_codes(**values: str | None) -> tuple[str | None, ...]:
    """Optional-code twin of :func:`require_codes`; ``None`` stays None."""
    return tuple(optional_code(value, field) for field, value in values.items())


def optional_choice(value: str | None, choices: tuple[str, ...], field: str) -> str | None:
    """Validate an optional vocabulary filter; None stays None."""
    return require_choice(value, choices, field) if value is not None else None


def require_choice(value: str | None, choices: tuple[str, ...], field: str) -> str:
    text = require_text(value, field, max_length=64)
    if text not in choices:
        raise refuse("invalid_choice", f"{field} must be one of {', '.join(choices)}: {text!r}")
    return text


def require_segregated(actor: str, other: object, code: str, message: str) -> None:
    """Segregation of duties: the deciding actor must differ from ``other``.

    One implementation for follow-up approval, data-rights extensions,
    expenditure approval, and in-kind verification; each caller keeps
    its own stable code and wording.
    """
    if actor == other:
        raise denied(code, message)


def require_sha256(value: str | None, field: str = "checksum_sha256") -> str:
    """A SHA-256 checksum as 64 hex characters, normalised to lowercase."""
    text = require_text(value, field, max_length=64)
    if not _SHA256_RE.match(text):
        raise refuse("invalid_checksum", f"{field} must be 64 hexadecimal characters: {text!r}")
    return text.lower()


def is_sha256(value: object) -> bool:
    """True when a stored value is already a normalised SHA-256 checksum."""
    return isinstance(value, str) and bool(_SHA256_RE.match(value)) and value == value.lower()


def optional_doi(value: str | None, field: str = "doi") -> str | None:
    """A DOI-shaped identifier (``10.<registrant>/<suffix>``), or None.

    Shape only: the identifier is recorded for citation and is never
    registered with, or resolved through, a DOI agency. A leading
    ``doi:`` prefix or resolver URL is refused rather than stripped,
    so the stored spelling is the bare identifier.
    """
    if not value:
        return None
    text = require_text(value, field, max_length=255)
    if not _DOI_RE.match(text):
        raise refuse(
            "invalid_doi",
            f"{field} must look like 10.<4-9 digit registrant>/<suffix>: {text!r}",
        )
    return text


def require_classifier_id(value: str | None, field: str = "classifier_id") -> str:
    """A public volunteer identifier: lowercase, dot/underscore/dash inside.

    Classifier ids are public by design (they appear in leaderboards),
    so they are validated as stable handles, never as email addresses
    or free text that could carry private contact details.
    """
    text = require_text(value, field, max_length=64)
    if not _CLASSIFIER_RE.match(text):
        raise refuse(
            "invalid_classifier_id",
            f"{field} must match [a-z0-9][a-z0-9._-]{{1,63}}: {text!r}",
        )
    return text


def require_version_label(value: str | None, field: str = "version_label") -> str:
    """A release version label such as ``DR1`` or ``2026.1`` (no spaces)."""
    text = require_text(value, field, max_length=64)
    if not _VERSION_LABEL_RE.match(text):
        raise refuse(
            "invalid_version_label",
            f"{field} must match [A-Za-z0-9][A-Za-z0-9._-]{{0,63}}: {text!r}",
        )
    return text


def escape_like(value: str) -> str:
    """Escape LIKE wildcards so user search text matches literally."""
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def optional_arxiv_id(value: str | None, field: str = "arxiv_id") -> str | None:
    """An arXiv-shaped identifier, or None; shape only, never resolved.

    Modern ``YYMM.NNNNN`` (month 01-12, optional ``vN`` version) and
    legacy archive forms are accepted as written. A leading ``arXiv:``
    prefix is refused rather than stripped, so the stored spelling is
    the bare identifier, exactly as with DOIs.
    """
    if not value:
        return None
    text = require_text(value, field, max_length=64)
    modern = _ARXIV_MODERN_RE.match(text)
    if modern is not None:
        if 1 <= int(modern.group(2)) <= 12:
            return text
    elif _ARXIV_LEGACY_RE.match(text):
        return text
    raise refuse(
        "invalid_arxiv_id",
        f"{field} must look like 2401.01234 or astro-ph/9901234: {text!r}",
    )
