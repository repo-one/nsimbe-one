"""Backup engine (Day 9, decision D12): SQLite online backup, verification by restoring into a
temporary database and comparing, and the offline restore used only by `scripts/restore_db.py`.
UI-agnostic: a DB session in, plain rows out; the caller owns the transaction and permissions.
A backup is `recoverable` only when its verification succeeded (PART 8.3)."""
