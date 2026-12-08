"""Errores con código de salida estable, para que un agente pueda decidir qué hacer."""

from __future__ import annotations

from typing import Any


class CLIError(Exception):
    exit_code = 1
    code = "error"

    def __init__(self, message: str, *, hint: str | None = None, details: Any = None):
        super().__init__(message)
        self.message = message
        self.hint = hint
        self.details = details

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"error": self.code, "message": self.message}
        if self.hint:
            out["hint"] = self.hint
        if self.details is not None:
            out["details"] = self.details
        return out


class UsageError(CLIError):
    exit_code = 2
    code = "usage"


class AuthRequired(CLIError):
    exit_code = 3
    code = "auth_required"


class NotFound(CLIError):
    exit_code = 4
    code = "not_found"


class Unavailable(CLIError):
    exit_code = 4
    code = "unavailable"


class UpstreamError(CLIError):
    exit_code = 5
    code = "upstream"


class ValidationFailed(CLIError):
    exit_code = 6
    code = "validation"


class Blocked(CLIError):
    exit_code = 7
    code = "blocked"


class ConfirmationRequired(CLIError):
    exit_code = 8
    code = "confirmation_required"


class NotCalibrated(CLIError):
    exit_code = 9
    code = "not_calibrated"
