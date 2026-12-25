"""180 synthetic suppliers (PART 4.1). All names are fictional; codes `SUP-{CC}-{X}` are unique
group-wide and are the journal counterparty codes.

Split: MCUK 120 (100 in GBP, 20 in EUR), MIEG 35 (all EUR), MPME 25 (18 AED, 7 USD).
The bar's seven suppliers come first and carry the bar's exact codes, names, currencies and terms
(30 days); every other supplier is generated deterministically (fixed seed, fixed pools).
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.demo_data import SEED_TIMESTAMP
from app.demo_data.generators import CodeRegistry, pick_pairs, rng_for
from app.models import Company, Supplier

# (company, code, name, country (ISO), currency, payment terms days, supplier type)
BAR_SUPPLIERS = (
    (
        "MCUK",
        "SUP-DE-RHEIN",
        "Rheinstahl Baustoffe GmbH",
        "DE",
        "EUR",
        30,
        "materials",
    ),  # scenarios A, H
    ("MCUK", "SUP-UK-KESTR", "Kestrel Scaffolding Ltd", "GB", "GBP", 30, "subcontractor"),
    ("MCUK", "SUP-UK-NORTH", "Northgate Plant Hire Ltd", "GB", "GBP", 30, "plant"),
    ("MCUK", "SUP-UK-APEX", "Apex Electrical Ltd", "GB", "GBP", 30, "subcontractor"),
    ("MCUK", "SUP-UK-MIDCV", "Midland Civil Subcontractors Ltd", "GB", "GBP", 30, "subcontractor"),
    ("MCUK", "SUP-DE-BAYRN", "Bayern Fertigteile GmbH", "DE", "EUR", 30, "materials"),
)

_UK_PREFIXES = (
    "Ashbourne",
    "Bramley",
    "Carrick",
    "Denholm",
    "Eastgate",
    "Fairlie",
    "Garrowby",
    "Halden",
    "Ironbridge",
    "Jesmond",
    "Kingsmere",
    "Lowther",
    "Marlowe",
    "Netherby",
    "Oakhurst",
    "Pennine",
    "Queensway",
    "Ravenscar",
    "Stanmore",
    "Thornbury",
    "Upwell",
    "Vantage",
    "Whitcombe",
    "Yarrow",
    "Aldwych",
    "Brackley",
    "Calder",
    "Dunmore",
    "Elmstead",
    "Foxcroft",
    "Greystone",
    "Hartwell",
    "Ingleby",
    "Kestwick",
    "Larkfield",
    "Millbrook",
    "Nunhead",
    "Orwell",
    "Penrose",
    "Redfern",
)
_UK_TAILS = (
    ("Steel Fabrication", "materials"),
    ("Ready Mix Concrete", "materials"),
    ("Aggregates", "materials"),
    ("Timber Supplies", "materials"),
    ("Plant Hire", "plant"),
    ("Scaffolding", "subcontractor"),
    ("Electrical", "subcontractor"),
    ("Mechanical Services", "subcontractor"),
    ("Groundworks", "subcontractor"),
    ("Roofing", "subcontractor"),
    ("Glazing Systems", "materials"),
    ("Drainage Solutions", "subcontractor"),
    ("Site Welfare Hire", "plant"),
    ("Survey Services", "services"),
    ("Engineering Consultants", "services"),
    ("Safety Equipment", "other"),
    ("Waste Management", "services"),
    ("Fuel and Lubricants", "utilities"),
    ("Telecoms and Data", "utilities"),
    ("Insulation Products", "materials"),
)
_DE_PREFIXES = (
    "Schwarzwald",
    "Elbe",
    "Harz",
    "Taunus",
    "Weser",
    "Isar",
    "Donau",
    "Spree",
    "Neckar",
    "Ruhr",
    "Saar",
    "Alster",
    "Eifel",
    "Allgaeu",
    "Havel",
    "Mosel",
    "Lahn",
    "Odenwald",
)
_DE_TAILS = (
    ("Betonwerk", "materials"),
    ("Stahlbau", "materials"),
    ("Baustoffhandel", "materials"),
    ("Geruestbau", "subcontractor"),
    ("Elektrotechnik", "subcontractor"),
    ("Baumaschinen", "plant"),
    ("Tiefbau", "subcontractor"),
    ("Haustechnik", "subcontractor"),
    ("Ingenieurbuero", "services"),
    ("Vermessung", "services"),
    ("Entsorgung", "services"),
    ("Energieversorgung", "utilities"),
)
_NL_PREFIXES = ("Maas", "IJssel", "Schelde", "Waal", "Zuiderzee", "Vecht", "Amstel", "Rijn")
_NL_TAILS = (
    ("Staalbouw", "materials"),
    ("Betoncentrale", "materials"),
    ("Grondverzet", "subcontractor"),
    ("Kraanverhuur", "plant"),
    ("Installatietechniek", "subcontractor"),
    ("Adviesbureau", "services"),
)
_FR_PREFIXES = ("Loire", "Garonne", "Vosges", "Jura")
_FR_TAILS = (
    ("Materiaux", "materials"),
    ("Electricite", "subcontractor"),
    ("Location Engins", "plant"),
)
_IE_PREFIXES = ("Shannon", "Liffey", "Corrib", "Boyne")
_IE_TAILS = (
    ("Precast", "materials"),
    ("Plant Hire", "plant"),
    ("Civil Engineering", "subcontractor"),
)
_AT_PREFIXES = ("Wachau", "Tirol", "Steiermark", "Salzach")
_AT_TAILS = (("Stahlhandel", "materials"), ("Elektro", "subcontractor"), ("Geruste", "plant"))
_AE_PREFIXES = (
    "Al Noor",
    "Gulf Star",
    "Emirates",
    "Falcon",
    "Desert Crest",
    "Marina",
    "Creekside",
    "Al Wasl",
    "Palm Horizon",
    "Sahara",
    "Al Barsha",
    "Oasis",
    "Khaleej",
)
_AE_TAILS = (
    ("Steel Trading", "materials"),
    ("Ready Mix", "materials"),
    ("Equipment Rental", "plant"),
    ("MEP Contracting", "subcontractor"),
    ("Scaffolding", "subcontractor"),
    ("Technical Services", "services"),
    ("Building Materials", "materials"),
)
_SA_PREFIXES = ("Najd", "Tabuk", "Qassim", "Hijaz", "Asir", "Jubail")
_SA_TAILS = (
    ("Industrial Supplies", "materials"),
    ("Heavy Equipment", "plant"),
    ("Contracting", "subcontractor"),
)
_IN_PREFIXES = ("Kaveri", "Sahyadri", "Deccan", "Malabar", "Konkan")
_IN_TAILS = (("Fabricators", "materials"), ("Engineering Works", "subcontractor"))
_US_PREFIXES = ("Lonestar", "Bayou", "Prairie", "Cascade", "Redwood")
_US_TAILS = (("Industrial Supply", "materials"), ("Equipment Leasing", "plant"))

# (company, code country, ISO country, currency, count, prefixes, tails, legal suffix)
_PLAN = (
    ("MCUK", "UK", "GB", "GBP", 100, _UK_PREFIXES, _UK_TAILS, "Ltd"),  # counts include the bar rows
    ("MCUK", "DE", "DE", "EUR", 10, _DE_PREFIXES, _DE_TAILS, "GmbH"),
    ("MCUK", "NL", "NL", "EUR", 6, _NL_PREFIXES, _NL_TAILS, "B.V."),
    ("MCUK", "FR", "FR", "EUR", 2, _FR_PREFIXES, _FR_TAILS, "SARL"),
    ("MCUK", "IE", "IE", "EUR", 2, _IE_PREFIXES, _IE_TAILS, "Ltd"),
    ("MIEG", "DE", "DE", "EUR", 24, _DE_PREFIXES, _DE_TAILS, "GmbH"),
    ("MIEG", "NL", "NL", "EUR", 7, _NL_PREFIXES, _NL_TAILS, "B.V."),
    ("MIEG", "AT", "AT", "EUR", 4, _AT_PREFIXES, _AT_TAILS, "GmbH"),
    ("MPME", "AE", "AE", "AED", 18, _AE_PREFIXES, _AE_TAILS, "LLC"),
    ("MPME", "SA", "SA", "USD", 3, _SA_PREFIXES, _SA_TAILS, "Co. Ltd"),
    ("MPME", "IN", "IN", "USD", 2, _IN_PREFIXES, _IN_TAILS, "Pvt Ltd"),
    ("MPME", "US", "US", "USD", 2, _US_PREFIXES, _US_TAILS, "Inc."),
)
_TERMS = (30, 30, 30, 45, 60)
INACTIVE_EVERY = 30  # one generated supplier in thirty is inactive, to exercise the active flag


def _build() -> tuple[dict, ...]:
    rows: list[dict] = []
    registry = CodeRegistry("SUP", tuple(code for _c, code, *_rest in BAR_SUPPLIERS))
    reserved_names = {(company, name) for company, _code, name, *_rest in BAR_SUPPLIERS}
    for company, code, name, country, currency, terms, kind in BAR_SUPPLIERS:
        rows.append(
            {
                "company": company,
                "code": code,
                "name": name,
                "country_code": country,
                "currency_code": currency,
                "payment_terms_days": terms,
                "supplier_type": kind,
                "is_active": True,
            }
        )
    rng = rng_for("suppliers")
    for company, code_cc, country, currency, count, prefixes, tails, suffix in _PLAN:
        # the bar suppliers already sit in the MCUK UK/DE groups: generate fewer there
        bar_here = sum(
            1 for c, _code, _n, ctry, *_r in BAR_SUPPLIERS if c == company and ctry == country
        )
        taken = {
            (prefix, tail)
            for prefix in prefixes
            for tail in (t[0] for t in tails)
            if (company, f"{prefix} {tail} {suffix}") in reserved_names
        }
        for prefix, tail in pick_pairs(rng, prefixes, tails, count - bar_here, taken):
            tail_text, kind = tail
            rows.append(
                {
                    "company": company,
                    "code": registry.make(code_cc, prefix),
                    "name": f"{prefix} {tail_text} {suffix}",
                    "country_code": country,
                    "currency_code": currency,
                    "payment_terms_days": rng.choice(_TERMS),
                    "supplier_type": kind,
                    "is_active": True,
                }
            )
    generated = [row for row in rows if row["code"] not in {r[1] for r in BAR_SUPPLIERS}]
    for index, row in enumerate(generated, start=1):
        row["is_active"] = index % INACTIVE_EVERY != 0
    return tuple(rows)


SUPPLIERS = _build()


def insert_suppliers(session: Session) -> None:
    company_ids = dict(session.execute(select(Company.code, Company.id)).all())
    session.add_all(
        Supplier(
            company_id=company_ids[row["company"]],
            code=row["code"],
            name=row["name"],
            country_code=row["country_code"],
            currency_code=row["currency_code"],
            payment_terms_days=row["payment_terms_days"],
            supplier_type=row["supplier_type"],
            is_active=row["is_active"],
            created_at=SEED_TIMESTAMP,
            updated_at=SEED_TIMESTAMP,
        )
        for row in SUPPLIERS
    )
    session.flush()
