"""
backend/exceptions.py  --  ShopMind AI

Small, predictable error types. Services raise these; main.py turns them into
clean HTTP responses. This keeps HTTP details out of the business logic.
"""


class AppError(Exception):
    """Base class. Every subclass carries its own HTTP status code."""

    status_code = 500
    default_message = "Something went wrong."

    def __init__(self, message: str | None = None, *, extra: dict | None = None):
        self.message = message or self.default_message
        self.extra = extra or {}
        super().__init__(self.message)


class NotFoundError(AppError):
    status_code = 404
    default_message = "Resource not found."


class ConflictError(AppError):
    status_code = 409
    default_message = "This conflicts with existing data."


class ValidationFailedError(AppError):
    status_code = 422
    default_message = "The request could not be processed."


class PayloadTooLargeError(AppError):
    status_code = 413
    default_message = "The uploaded file is too large."


class UnsupportedFileError(AppError):
    status_code = 415
    default_message = "Unsupported file type."


class DatabaseUnavailableError(AppError):
    status_code = 503
    default_message = "The database is temporarily unavailable. Please try again in a moment."


class AIConfigurationError(AppError):
    """No usable Gemini key or model: a setup problem, not the user's fault."""

    status_code = 503
    default_message = "The AI service is not configured correctly. Please contact the administrator."


class AIRateLimitError(AppError):
    status_code = 429
    default_message = "The AI service is busy right now. Please try again in a few seconds."


class AIUnavailableError(AppError):
    status_code = 503
    default_message = "The AI service is temporarily unavailable. Please try again in a moment."


class AIEmptyResponseError(AppError):
    status_code = 502
    default_message = "The AI service returned no answer. Please rephrase your question and try again."


class StorageError(AppError):
    status_code = 502
    default_message = "File storage is temporarily unavailable. Please try again in a moment."


class TooManyRequestsError(AppError):
    status_code = 429
    default_message = "You are sending messages too quickly. Please wait a moment."
