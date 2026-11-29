"""Application errors with a stable API shape."""


class AppError(Exception):
    """Error that routes turn into the typed JSON error contract."""

    def __init__(
        self,
        code: str,
        message: str,
        status_code: int = 400,
        *,
        retryable: bool = False,
        resource: str | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code
        self.retryable = retryable
        self.resource = resource


class FractionOutOfRange(AppError):
    def __init__(self, field: str, value: object) -> None:
        super().__init__(
            "fraction_out_of_range",
            f"{field} must be a fraction from 0 to 1 (for example 0.20). Received {value}.",
            422,
            resource=field,
        )


class MissingInput(AppError):
    def __init__(self, field: str) -> None:
        super().__init__(
            "missing_input",
            f"{field} is required and was not supplied.",
            422,
            resource=field,
        )


class PaidApiDisabled(AppError):
    def __init__(self) -> None:
        super().__init__(
            "paid_api_disabled",
            "Paid API execution is disabled. VENTURELAB_PAID_API_ENABLED is false and budgets are not available.",
            409,
        )


class FixtureResearchRejected(AppError):
    def __init__(self) -> None:
        super().__init__(
            "fixture_cannot_be_research",
            "Fixture or DEMO records cannot be marked supported, reviewed, or presented as research.",
            422,
        )


class PathRejected(AppError):
    def __init__(self, message: str) -> None:
        super().__init__("path_rejected", message, 400)


class BundleRejected(AppError):
    def __init__(self, message: str, code: str = "bundle_rejected") -> None:
        super().__init__(code, message, 400)


class ConflictError(AppError):
    def __init__(self, message: str, resource: str | None = None) -> None:
        super().__init__("conflict", message, 409, resource=resource)


class NotFound(AppError):
    def __init__(self, resource: str) -> None:
        super().__init__("not_found", f"{resource} was not found.", 404, resource=resource)


class Unauthorized(AppError):
    def __init__(self, message: str = "A local session is required for this action.") -> None:
        super().__init__("unauthorized", message, 401)


class OriginRejected(AppError):
    def __init__(self) -> None:
        super().__init__(
            "origin_rejected",
            "The request origin is not allowed for this local application.",
            403,
        )


class PreconditionRequired(AppError):
    def __init__(self) -> None:
        super().__init__(
            "precondition_required",
            "Send If-Match with the current project version.",
            428,
        )


class BudgetRejected(AppError):
    def __init__(self, message: str) -> None:
        super().__init__("budget_rejected", message, 409)


class AdapterDisabled(AppError):
    def __init__(self, adapter_id: str, reason: str) -> None:
        super().__init__(
            "adapter_disabled",
            f"Research adapter {adapter_id} is disabled: {reason}",
            409,
            resource=adapter_id,
        )


class BlockedUrl(AppError):
    def __init__(self, url: str) -> None:
        super().__init__(
            "blocked_url",
            f"Refusing to request a non-public or local address: {url}",
            400,
            resource=url,
        )


class AccountingError(AppError):
    def __init__(self, message: str) -> None:
        super().__init__("accounting_error", message, 422)
