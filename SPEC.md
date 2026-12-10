# ClaimDesk — Specification

## 1. Project Overview

ClaimDesk is an employee expense-claims application.

Employees submit expense claims with expense lines and receipt references. Managers review claims. Finance additionally approves claims above ₹25,000 and marks approved claims as paid from the department's monthly budget.

## 2. User Roles

- Employee
- Manager
- Finance

## 3. Main Entities

### Employee
- employee_id
- name
- department

### Claim
- claim_id
- employee_id
- expense_lines
- total_amount
- status

### ExpenseLine
- category
- description
- amount
- receipt_hash

## 4. Claim Status Workflow

- DRAFT
- SUBMITTED
- MANAGER_APPROVED
- FINANCE_APPROVED
- PAID
- RETURNED
- REJECTED

## 5. Approval Rules

- Employees create and submit claims.
- Managers approve submitted claims.
- Claims above ₹25,000 require finance approval.
- Claims of ₹25,000 or less can proceed to payment after manager approval.
- Finance marks eligible claims as paid.
- Only valid status transitions are allowed.

## 6. Expense Policies

Expense policies are maintained per category.

Initial example limits:
- Travel: ₹20,000
- Food: ₹5,000
- Accommodation: ₹15,000

These are configurable example limits, not fixed limits supplied by the workshop.

## 7. Validation Rules

- Claim must contain at least one expense line.
- Expense amounts must be positive.
- Money calculations use Decimal.
- Every expense line must have a valid category.
- Duplicate receipt hashes are not allowed.
- An expense line cannot exceed its category limit.

## 8. Acceptance Criteria

- Create a claim.
- Calculate the claim total accurately.
- Validate category limits.
- Detect duplicate receipts.
- Enforce valid status transitions.
- Apply manager and finance approval rules.
- Send asynchronous notifications.

## 9. Edge Cases

- Empty expense lines.
- Negative expense amount.
- Duplicate receipt in the same claim.
- Duplicate receipt across different claims.
- Invalid status transition.
- Finance approval attempted on a low-value claim.
- Manager approval attempted on an unsubmitted claim.
- Payment attempted before required approvals.
- Invalid expense category.