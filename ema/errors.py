"""Errors the tool raises on purpose, each with a message a person can act on."""


class EmaError(Exception):
    """Base class for all expected errors."""


class GitHubError(EmaError):
    """A GitHub request failed."""


class NotFoundError(GitHubError):
    """Repository (or resource) not found, or private without a token."""


class RateLimitError(GitHubError):
    """GitHub rate limit reached. `reset_at` is an ISO time when it ends, if known."""

    def __init__(self, message: str, reset_at: str | None = None):
        super().__init__(message)
        self.reset_at = reset_at



class LLMError(EmaError):
    """The language model could not be reached or gave an unusable answer."""




class TooBigError(EmaError):
    """A repository needs more requests than the limit allows for one run."""