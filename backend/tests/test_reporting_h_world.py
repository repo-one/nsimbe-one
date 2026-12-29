"""`h_world.build_h_world` works outside pytest fixtures (P7's script builds the browser DB with it)
and produces the H statement-date ledger: closing trial balance and statements equal the YAML."""

from datetime import date

import h_world
from bar_journeys import H
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.session import create_db_engine
from app.engines.reporting.statements import (
    generate_profit_and_loss,
    generate_trial_balance_columns,
)
from app.models import Company


def test_build_h_world_outside_pytest_reproduces_h(tmp_path):
    path, mapping = h_world.build_h_world_with_map(tmp_path)
    assert path.exists() and path.parent == tmp_path
    assert sorted(mapping) == sorted([*h_world.BEFORE_ATTEMPT_1, "E-J1", "H-J5"])
    assert len(set(mapping.values())) == 25
    engine = create_db_engine(f"sqlite:///{path.as_posix()}")
    try:
        with Session(engine) as db:
            company = db.scalar(select(Company.id).where(Company.code == H["entity"]))
            start = date.fromisoformat(H["inputs"]["period"]["start"])
            end = date.fromisoformat(H["inputs"]["period"]["end"])
            tb = generate_trial_balance_columns(db, company, start, end)
            want = H["expected"]["closing_trial_balance"]["totals"]
            assert tb.closing_debit_total_minor == want["dr_minor"]
            assert tb.closing_credit_total_minor == want["cr_minor"]
            profit = generate_profit_and_loss(db, company, start, end).line("profit_for_period")
            figure = next(
                f for f in H["expected"]["figures"] if f["figure"] == "Profit for the period"
            )
            assert profit.amount_minor == figure["minor"]
    finally:
        engine.dispose()
