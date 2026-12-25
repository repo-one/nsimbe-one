"""35 synthetic customers (PART 4.1). All names are fictional; codes `CUS-{CC}-{X}` are unique
group-wide and are the journal counterparty codes.

Split: MCUK 20 (18 GBP, 2 EUR), MIEG 8 (all EUR), MPME 7 (5 AED, 2 USD).
The bar's four customers come first with the bar's exact codes, names and currencies:
Thameside Developments Ltd (scenario C), Harbour Retail Ltd (D, H), Noordzee Energie B.V. (E and
the EUR 2m contract, EUR) and West Midlands Transit Partnership (F). Terms are 30 days.
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.demo_data import SEED_TIMESTAMP
from app.demo_data.generators import CodeRegistry, pick_pairs, rng_for
from app.models import Company, Customer

# (company, code, name, country (ISO), currency, payment terms days, credit limit minor)
BAR_CUSTOMERS = (
    ("MCUK", "CUS-UK-THAMES", "Thameside Developments Ltd", "GB", "GBP", 30, 200_000_000),
    ("MCUK", "CUS-UK-HARBR", "Harbour Retail Ltd", "GB", "GBP", 30, 100_000_000),
    ("MCUK", "CUS-NL-NOORD", "Noordzee Energie B.V.", "NL", "EUR", 30, 300_000_000),
    ("MCUK", "CUS-UK-WMTP", "West Midlands Transit Partnership", "GB", "GBP", 30, 500_000_000),
)

_UK_PREFIXES = (
    "Albion",
    "Beacon",
    "Castlegate",
    "Dovecote",
    "Embankment",
    "Fulcrum",
    "Granary",
    "Harrow Hill",
    "Imperial Quay",
    "Jubilee",
    "Kingfisher",
    "Lantern",
    "Mulberry Row",
    "Northbank",
    "Orchard",
    "Pemberton",
)
_UK_TAILS = (
    "Developments Ltd",
    "Properties Ltd",
    "Estates Ltd",
    "Holdings Ltd",
    "Housing Association",
    "Healthcare Trust",
    "Logistics Ltd",
    "Education Trust",
    "Hospitality Group Ltd",
    "Infrastructure Fund LP",
)
_DE_PREFIXES = ("Hansa", "Rheingau", "Kaiserstuhl", "Frankenwald", "Lausitz", "Oberland")
_DE_TAILS = ("Immobilien GmbH", "Logistik GmbH", "Energie AG", "Klinikum gGmbH", "Wohnbau GmbH")
_NL_PREFIXES = ("Delta", "Havenpoort")
_NL_TAILS = ("Vastgoed B.V.", "Logistiek B.V.")
_AE_PREFIXES = ("Al Reem", "Sunrise", "Pearl Bay", "Horizon Gate", "Al Falah")
_AE_TAILS = ("Properties LLC", "Real Estate Development LLC", "Hospitality LLC")
_SA_PREFIXES = ("Najran", "Dammam")
_SA_TAILS = ("Industrial City Co.", "Petrochemicals Co.")

# (company, code country, ISO country, currency, total count incl. bar rows, prefixes, tails)
_PLAN = (
    ("MCUK", "UK", "GB", "GBP", 18, _UK_PREFIXES, _UK_TAILS),
    ("MCUK", "NL", "NL", "EUR", 2, _NL_PREFIXES, _NL_TAILS),
    ("MIEG", "DE", "DE", "EUR", 6, _DE_PREFIXES, _DE_TAILS),
    ("MIEG", "NL", "NL", "EUR", 2, _NL_PREFIXES, _NL_TAILS),
    ("MPME", "AE", "AE", "AED", 5, _AE_PREFIXES, _AE_TAILS),
    ("MPME", "SA", "SA", "USD", 2, _SA_PREFIXES, _SA_TAILS),
)
_TERMS = (30, 30, 45, 60)
_CREDIT_LIMITS = (25_000_000, 50_000_000, 100_000_000, 250_000_000, 500_000_000)
INACTIVE_EVERY = 17


def _build() -> tuple[dict, ...]:
    rows: list[dict] = []
    registry = CodeRegistry("CUS", tuple(row[1] for row in BAR_CUSTOMERS))
    for company, code, name, country, currency, terms, limit in BAR_CUSTOMERS:
        rows.append(
            {
                "company": company,
                "code": code,
                "name": name,
                "country_code": country,
                "currency_code": currency,
                "payment_terms_days": terms,
                "credit_limit_minor": limit,
                "is_active": True,
            }
        )
    rng = rng_for("customers")
    bar_names = {(row[0], row[2]) for row in BAR_CUSTOMERS}
    for company, code_cc, country, currency, count, prefixes, tails in _PLAN:
        bar_here = sum(1 for row in BAR_CUSTOMERS if row[0] == company and row[4] == currency)
        taken = {
            (prefix, tail)
            for prefix in prefixes
            for tail in tails
            if (company, f"{prefix} {tail}") in bar_names
        }
        # the MCUK UK group already holds three GBP bar customers; the NL/EUR group holds Noordzee
        for prefix, tail in pick_pairs(rng, prefixes, tails, count - bar_here, taken):
            rows.append(
                {
                    "company": company,
                    "code": registry.make(code_cc, prefix),
                    "name": f"{prefix} {tail}",
                    "country_code": country,
                    "currency_code": currency,
                    "payment_terms_days": rng.choice(_TERMS),
                    "credit_limit_minor": rng.choice(_CREDIT_LIMITS),
                    "is_active": True,
                }
            )
    bar_codes = {row[1] for row in BAR_CUSTOMERS}
    generated = [row for row in rows if row["code"] not in bar_codes]
    for index, row in enumerate(generated, start=1):
        row["is_active"] = index % INACTIVE_EVERY != 0
    return tuple(rows)


CUSTOMERS = _build()


def insert_customers(session: Session) -> None:
    company_ids = dict(session.execute(select(Company.code, Company.id)).all())
    session.add_all(
        Customer(
            company_id=company_ids[row["company"]],
            code=row["code"],
            name=row["name"],
            country_code=row["country_code"],
            currency_code=row["currency_code"],
            payment_terms_days=row["payment_terms_days"],
            credit_limit_minor=row["credit_limit_minor"],
            is_active=row["is_active"],
            created_at=SEED_TIMESTAMP,
            updated_at=SEED_TIMESTAMP,
        )
        for row in CUSTOMERS
    )
    session.flush()
