from decimal import Decimal

from app.exceptions.claim_exceptions import (
    ApprovalError,
    DuplicateReceiptError,
    InvalidStatusTransitionError,
)
from app.models.claim import Claim, ClaimStatus
from app.services.expense_policy import validate_expense_policy

FINANCE_APPROVAL_THRESHOLD = Decimal("25000.00")


class ClaimService:

    def __init__(self):
        self.claims: dict[str, Claim] = {}
        self.receipt_hashes: set[str] = set()

    def create_claim(self, claim: Claim) -> Claim:

        hashes = [
            line.receipt_hash
            for line in claim.expense_lines
        ]

        if len(hashes) != len(set(hashes)):
            raise DuplicateReceiptError(
                "Duplicate receipt within this claim"
            )

        if any(receipt in self.receipt_hashes for receipt in hashes):
            raise DuplicateReceiptError(
                "Receipt already used in another claim"
            )

        for expense in claim.expense_lines:
            validate_expense_policy(expense)

        if claim.claim_id in self.claims:
            raise ValueError("Claim already exists")

        self.claims[claim.claim_id] = claim
        self.receipt_hashes.update(hashes)

        return claim

    def _get_claim(self, claim_id: str) -> Claim:
        if claim_id not in self.claims:
            raise ValueError("Claim not found")

        return self.claims[claim_id]

    def _transition(
        self,
        claim: Claim,
        expected: ClaimStatus,
        new_status: ClaimStatus,
    ) -> Claim:

        if claim.status != expected:
            raise InvalidStatusTransitionError(
                f"Cannot move from {claim.status.value} "
                f"to {new_status.value}"
            )

        updated = claim.model_copy(update={"status": new_status})
        self.claims[claim.claim_id] = updated

        return updated

    def submit_claim(self, claim_id: str) -> Claim:
        claim = self._get_claim(claim_id)

        return self._transition(
            claim,
            ClaimStatus.DRAFT,
            ClaimStatus.SUBMITTED,
        )

    def manager_approve(self, claim_id: str) -> Claim:
        claim = self._get_claim(claim_id)

        return self._transition(
            claim,
            ClaimStatus.SUBMITTED,
            ClaimStatus.MANAGER_APPROVED,
        )

    def finance_approve(self, claim_id: str) -> Claim:
        claim = self._get_claim(claim_id)

        if claim.total_amount <= FINANCE_APPROVAL_THRESHOLD:
            raise ApprovalError(
                "Finance approval is only required above ₹25,000"
            )

        return self._transition(
            claim,
            ClaimStatus.MANAGER_APPROVED,
            ClaimStatus.FINANCE_APPROVED,
        )

    def return_claim(self, claim_id: str) -> Claim:
        claim = self._get_claim(claim_id)

        if claim.status != ClaimStatus.SUBMITTED:
            raise InvalidStatusTransitionError(
                "Only submitted claims can be returned"
            )

        return self._transition(
            claim,
            ClaimStatus.SUBMITTED,
            ClaimStatus.RETURNED,
        )

    def reject_claim(self, claim_id: str) -> Claim:
        claim = self._get_claim(claim_id)

        if claim.status not in (
            ClaimStatus.SUBMITTED,
            ClaimStatus.MANAGER_APPROVED,
        ):
            raise InvalidStatusTransitionError(
                "Claim cannot be rejected at this stage"
            )

        updated = claim.model_copy(
            update={"status": ClaimStatus.REJECTED}
        )

        self.claims[claim_id] = updated
        return updated

    def pay_claim(self, claim_id: str, role: str) -> Claim:
        claim = self._get_claim(claim_id)

        if role != "finance":
            raise ApprovalError(
                "Only finance can pay a claim"
            )

        required_status = (
            ClaimStatus.FINANCE_APPROVED
            if claim.total_amount > FINANCE_APPROVAL_THRESHOLD
            else ClaimStatus.MANAGER_APPROVED
        )

        return self._transition(
            claim,
            required_status,
            ClaimStatus.PAID,
        )