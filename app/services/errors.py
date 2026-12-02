"""Domain errors that map to user-facing flash messages."""
from __future__ import annotations


class DomainError(Exception):
    """Base class for expected, user-facing business errors."""

    status_code = 400

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


class NotFoundError(DomainError):
    status_code = 404


class ConflictError(DomainError):
    status_code = 409


class AuthorizationError(DomainError):
    status_code = 403


class ValidationError(DomainError):
    status_code = 422
