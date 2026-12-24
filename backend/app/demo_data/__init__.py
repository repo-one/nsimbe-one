"""Deterministic synthetic demo data for Nsimbe One. All data is fictional."""

from datetime import datetime

SEED_VERSION = "day02.1"

# Fixed value for every created_at / updated_at the seed writes, so that two seed runs
# produce identical rows. It is a label for synthetic data, not a real event time.
SEED_TIMESTAMP = datetime(2025, 1, 1, 0, 0, 0)
