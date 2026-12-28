"""Project cost categories (Day 6 AC4). Mapping is by chart-of-accounts code, stated on screen.

`contingency` exists in budgets and forecasts only: no ledger or purchase-order account maps to it.
"""

MATERIALS = "materials"
SUBCONTRACT = "subcontract"
LABOUR = "labour"
PLANT_AND_PRELIMINARIES = "plant_and_preliminaries"
OTHER = "other"
CONTINGENCY = "contingency"

# Categories an actual cost or a commitment can fall in (ledger / PO accounts).
COST_CATEGORIES = (MATERIALS, SUBCONTRACT, LABOUR, PLANT_AND_PRELIMINARIES, OTHER)
# Categories a budget or forecast can carry.
BUDGET_CATEGORIES = (*COST_CATEGORIES, CONTINGENCY)

CATEGORY_LABELS = {
    MATERIALS: "Materials",
    SUBCONTRACT: "Subcontract",
    LABOUR: "Labour",
    PLANT_AND_PRELIMINARIES: "Plant and preliminaries",
    OTHER: "Other",
    CONTINGENCY: "Contingency",
}

CATEGORY_ACCOUNT_CODES = {
    MATERIALS: ("5100",),
    SUBCONTRACT: ("5200",),
    LABOUR: ("6000", "6010", "6020", "6100", "6110"),
    PLANT_AND_PRELIMINARIES: ("6300", "6700", "6800"),
}
_BY_CODE = {code: cat for cat, codes in CATEGORY_ACCOUNT_CODES.items() for code in codes}

MAPPING_STATEMENT = (
    "Cost categories are fixed by account code: materials 5100; subcontract 5200; labour 6000, "
    "6010, 6020, 6100, 6110; plant and preliminaries 6300, 6700, 6800; other = every other "
    "cost of sales or expense account. Contingency exists in budgets and forecasts only."
)


def category_for_account(code: str) -> str:
    """The cost category of a cost_of_sales / expense account code."""
    return _BY_CODE.get(code, OTHER)


def empty_by_category(categories: tuple[str, ...] = BUDGET_CATEGORIES) -> dict[str, int]:
    return {category: 0 for category in categories}
