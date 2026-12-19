"""Fehlerklassen mit Exit-Codes und nächstem Schritt."""

from __future__ import annotations


class ToolError(Exception):
    exit_code = 1

    def __init__(self, message: str, next_step: str = "Erneut versuchen oder --help aufrufen."):
        super().__init__(message)
        self.message = message
        self.next_step = next_step


class NotFoundError(ToolError):
    exit_code = 1


class ContentError(ToolError):
    exit_code = 1


class UsageError(ToolError):
    exit_code = 2


class SourceError(ToolError):
    exit_code = 3
