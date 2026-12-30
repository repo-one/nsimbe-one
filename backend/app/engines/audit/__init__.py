"""Audit engine (Day 9): the common `record_audit_event` writer and the read side of `audit_logs`
(filtered query, entity trail, CSV export). UI-agnostic: a DB session in, plain rows out; the
caller owns the transaction and the permission checks."""
