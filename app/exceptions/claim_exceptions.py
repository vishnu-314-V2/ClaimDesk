"""Custom exceptions raised by ClaimDesk business rules."""


class ClaimError(Exception):
    """Base exception for claim-related errors."""


class InvalidClaimError(ClaimError):
    """Raised when claim data is invalid."""


class DuplicateReceiptError(ClaimError):
    """Raised when a receipt has already been used."""


class ExpenseLimitError(ClaimError):
    """Raised when an expense exceeds its category limit."""


class InvalidStatusTransitionError(ClaimError):
    """Raised when a claim cannot move to the requested status."""


class ApprovalError(ClaimError):
    """Raised when an approval or payment action is not allowed."""
