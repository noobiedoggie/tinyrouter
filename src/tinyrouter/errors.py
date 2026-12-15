"""TinyRouter error types (R7.3, R10.3): each has a message (what happened) and a hint (fix)."""


class TinyRouterError(Exception):
    def __init__(self, message: str, *, hint: str = "") -> None:
        super().__init__(message)
        self.message = message
        self.hint = hint


class ConfigError(TinyRouterError):
    """A configuration value is invalid."""


class DeniedToolError(TinyRouterError):
    """A request explicitly asks for a tool the user has denied (R7.3)."""
