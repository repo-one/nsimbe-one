"""Pure project-margin arithmetic (Day 6 AC9 / AC10). Integers (minor units) and exact fractions.

Percentages are 2 dp `HALF_UP` strings computed from the unrounded fractions. A division by zero
gives `None` and a reason, never 0. No float anywhere.
"""

from fractions import Fraction

HUNDRED = Fraction(100)


def half_up(value: Fraction | int) -> int:
    """Round an exact value to an integer, an exact half away from zero (CONVENTIONS section 3)."""
    value = Fraction(value)
    whole, rest = divmod(abs(value.numerator), value.denominator)
    if rest * 2 >= value.denominator:
        whole += 1
    return -whole if value < 0 else whole


def pct_text(fraction: Fraction) -> str:
    """A percentage (a value already multiplied by 100) as 2 dp text, HALF_UP."""
    rounded = half_up(fraction * 100)  # hundredths of a percent
    sign = "-" if rounded < 0 else ""
    whole, cents = divmod(abs(rounded), 100)
    return f"{sign}{whole}.{cents:02d}"


def ratio_pct(numerator: int, denominator: int) -> Fraction | None:
    """numerator / denominator x 100 as an exact fraction; None when the denominator is zero."""
    if denominator == 0:
        return None
    return Fraction(numerator, denominator) * HUNDRED


def percent_complete_exact(actual: int, eac: int) -> Fraction | None:
    """Cost-to-cost fraction actual / EAC, floored at 0 and capped at 1; None when EAC <= 0."""
    if eac <= 0:
        return None
    if actual <= 0:
        return Fraction(0)
    return min(Fraction(1), Fraction(actual, eac))


def earned_revenue(contract_value: int, actual: int, eac: int) -> int | None:
    """HALF_UP(contract x actual / EAC), no intermediate rounding, % complete capped at 100."""
    fraction = percent_complete_exact(actual, eac)
    if fraction is None:
        return None
    return half_up(Fraction(contract_value) * fraction)


def _text(value: Fraction | None) -> str | None:
    return None if value is None else pct_text(value)


def margin_figures(
    *,
    contract_original: int,
    contract_revised: int,
    original_budget: int,
    actual: int,
    committed: int,
    uncommitted: int,
    billed: int,
    current_budget: int | None = None,
) -> dict:
    """Every scenario-F figure (bar key names), plus `reasons` for each figure that is None."""
    reasons: dict[str, str] = {}
    actual_plus_committed = actual + committed
    eac = actual_plus_committed + uncommitted
    original_margin = contract_original - original_budget
    revised_margin = contract_revised - eac

    original_pct = ratio_pct(original_margin, contract_original)
    revised_pct = ratio_pct(revised_margin, contract_revised)
    overrun_pct = ratio_pct(eac - original_budget, original_budget)
    erosion_pp = None if original_pct is None or revised_pct is None else original_pct - revised_pct
    complete = percent_complete_exact(actual, eac)
    earned = None if complete is None else half_up(Fraction(contract_revised) * complete)

    if original_pct is None:
        reasons["original_margin_pct"] = "Contract value is zero."
    if revised_pct is None:
        reasons["revised_margin_pct"] = "Revised contract value is zero."
    if overrun_pct is None:
        reasons["forecast_overrun_pct_of_budget_pct"] = "Original budget is zero."
    if erosion_pp is None:
        reasons["margin_erosion_pp"] = (
            "A margin percentage is not defined (contract value is zero)."
        )
    if complete is None:
        why = "Estimated total cost (EAC) is zero."
        for key in (
            "percent_complete_cost_to_cost_pct",
            "earned_revenue_to_date_minor",
            "earned_margin_to_date_minor",
            "contract_asset_under_billed_minor",
        ):
            reasons[key] = why

    figures: dict = {
        "contract_value_minor": contract_original,
        "original_budget_minor": original_budget,
        "original_margin_minor": original_margin,
        "original_margin_pct": _text(original_pct),
        "actual_cost_to_date_minor": actual,
        "open_commitments_minor": committed,
        "actual_plus_committed_minor": actual_plus_committed,
        "actual_plus_committed_over_original_budget_minor": actual_plus_committed - original_budget,
        "overrun_flag": actual_plus_committed > original_budget,
        "uncommitted_estimate_to_complete_minor": uncommitted,
        "revised_estimated_total_cost_eac_minor": eac,
        "cost_to_complete_etc_minor": eac - actual,
        "forecast_overrun_vs_budget_minor": eac - original_budget,
        "forecast_overrun_pct_of_budget_pct": _text(overrun_pct),
        "revised_forecast_margin_minor": revised_margin,
        "revised_margin_pct": _text(revised_pct),
        "margin_erosion_minor": original_margin - revised_margin,
        "margin_erosion_pp": _text(erosion_pp),
        "onerous_contract_provision_minor": max(0, eac - contract_revised),
        "percent_complete_cost_to_cost_pct": _text(
            None if complete is None else complete * HUNDRED
        ),
        "earned_revenue_to_date_minor": earned,
        "earned_margin_to_date_minor": None if earned is None else earned - actual,
        "billed_to_date_minor": billed,
        "contract_asset_under_billed_minor": None if earned is None else earned - billed,
    }
    if current_budget is not None:
        figures["current_budget_minor"] = current_budget
        figures["actual_plus_committed_over_current_budget_minor"] = (
            actual_plus_committed - current_budget
        )
    figures["reasons"] = reasons
    return figures
