class AppError(Exception):
    """Base application error."""


class ConfigurationError(AppError):
    """Raised when a required configuration is invalid."""


class RuleEngineError(AppError):
    """Raised when deterministic rule execution fails."""


class AgentExecutionError(AppError):
    """Raised when agent execution fails."""


class DecisionConstraintError(AppError):
    """Raised when a decision violates risk constraints."""
