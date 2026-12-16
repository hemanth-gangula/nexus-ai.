class DatabaseNotConfiguredError(RuntimeError):
    """Raised when a DB-backed operation is attempted without DATABASE_URL set."""


class NotAuthenticatedError(Exception):
    pass


class InvalidCredentialsError(Exception):
    pass


class DuplicateEmailError(Exception):
    pass


class AuthorizationError(Exception):
    """Raised when an authenticated user lacks permission for the requested action."""
