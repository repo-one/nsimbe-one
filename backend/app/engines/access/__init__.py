"""Access controls (Day 9, plan D9 and D10; AC7 and AC8): the approval matrix, segregation of
duties beyond the document, and the role x permission and effective-access views.

- `approval_matrix`: `validate_approval` (the reasons an approval is refused) and
  `require_approval` (raises 403); called from the approve function of each hooked document type.
- `sod`: the live SoD conflict report (a user who effectively holds both permissions of a rule).
- `matrix`: the role x permission matrix and the effective permissions per user and company.

Engines are UI-agnostic: a database session in, no HTTP, the caller owns the transaction. Nothing
here writes to the database or posts a journal.
"""
