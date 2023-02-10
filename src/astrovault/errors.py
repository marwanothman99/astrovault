"""Typed errors with stable codes.

Every failure a caller can act on is a :class:`AstrovaultError` carrying a
stable machine-readable ``code`` and the process exit status the CLI must
use. Exit contract: 0 = answered, 1 = negative or partial answer,
2 = unusable input or environment.
"""

from __future__ import annotations


class AstrovaultError(Exception):
    """Base class for all expected, typed failures."""

    code = "astrovault_error"
    exit_code = 1

    def __init__(self, message: str, *, code: str | None = None) -> None:
        super().__init__(message)
        self.message = message
        if code is not None:
            self.code = code

    def as_dict(self) -> dict[str, str]:
        return {"error": self.code, "message": self.message}


class ValidationError(AstrovaultError):
    """Input that cannot be used as given (exit 2)."""

    code = "validation_error"
    exit_code = 2


class NotFoundError(AstrovaultError):
    """A referenced record does not exist (exit 1)."""

    code = "not_found"
    exit_code = 1


class ConflictError(AstrovaultError):
    """The request conflicts with existing state (exit 1)."""

    code = "conflict"
    exit_code = 1


class StateError(AstrovaultError):
    """A state transition the lifecycle does not allow (exit 1)."""

    code = "invalid_state"
    exit_code = 1


class PermissionDeniedError(AstrovaultError):
    """The actor may not perform this mutation (exit 1)."""

    code = "permission_denied"
    exit_code = 1


class EnvironmentProblemError(AstrovaultError):
    """The database or filesystem cannot be used (exit 2)."""

    code = "environment_error"
    exit_code = 2
