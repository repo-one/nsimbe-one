"""Assurance engines (Day 9): audit findings with their actions and evidence (`findings`) and the
compliance calendar (`compliance`). Permissions are the API's decision; these modules check the
segregation-of-duties rules, the status flow and the company a record belongs to, and write every
action to the audit log through `record_audit_event`. Callers own the transaction."""
