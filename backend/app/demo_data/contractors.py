"""120 synthetic contractors and their assignments (PART 4.1). All people and firms are fictional;
codes `CON-{CC}-{X}` are unique group-wide and are the journal counterparty codes.

Split: MCUK 70 (GBP), MIEG 25 (EUR), MPME 25 (18 AED, 7 USD). Every contractor has exactly one
assignment, on a project of its own company whose currency suits it (AED contractors on the Dubai
and Abu Dhabi projects, USD contractors on Riyadh), with an hourly rate, dates and a named
approver who holds `timesheets.approve` in that company (project managers).
CON-UK-OKAFOR and ASG-UK-2026-031 are the bar's scenario B contractor and assignment, per
scenario-B.yaml: LCT, GBP 62.50 an hour, 2026-09-01 to 2026-12-18, approver michael.brennan.
Assignment numbers are `ASG-{UK|EU|ME}-{YYYY}-{NNN}` by start year (all 2026), 001 upward per
company, skipping 031 in MCUK (reserved for the bar).
"""

from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.demo_data import SEED_TIMESTAMP
from app.demo_data.generators import CodeRegistry, rng_for
from app.engines.ledger.service import ENTITY_PREFIXES
from app.models import Company, Contractor, ContractorAssignment, Project, User

BAR_ASSIGNMENT_NUMBER = "ASG-UK-2026-031"
BAR_ASSIGNMENT_SEQUENCE = 31
ASSIGNMENT_YEAR = 2026

_UK_SURNAMES = (
    "Okafor",
    "Whitmore",
    "Pemberton",
    "Hargreaves",
    "Linacre",
    "Bannister",
    "Cartwright",
    "Dalgleish",
    "Everett",
    "Fothergill",
    "Gallagher",
    "Hollis",
    "Ibbotson",
    "Jennings",
    "Kavanagh",
    "Lockwood",
    "Moorcroft",
    "Naylor",
    "Osei",
    "Prendergast",
    "Quigley",
    "Rowntree",
    "Saunders",
    "Tennant",
    "Underhill",
    "Venables",
    "Waterhouse",
    "Yeoman",
    "Adeyemi",
    "Bhatt",
    "Chowdhury",
    "Drummond",
    "Eastwood",
    "Farrow",
    "Gilmour",
    "Haddow",
    "Iqbal",
    "Jarrett",
    "Kerrigan",
    "Lambert",
    "Mensah",
    "Nolan",
    "Ogilvie",
    "Pritchard",
    "Radcliffe",
    "Sutcliffe",
    "Tolliver",
    "Usher",
    "Vickers",
    "Wainwright",
    "Ainsley",
    "Brodie",
    "Calloway",
    "Dunstan",
    "Ellerby",
    "Fairbairn",
    "Garside",
    "Heslop",
    "Ingram",
    "Kirkby",
    "Lindqvist",
    "Maddox",
    "Nwosu",
    "Oldfield",
    "Parkhurst",
    "Redmayne",
    "Sheridan",
    "Thackray",
    "Ullah",
    "Vaughan",
    "Wedgwood",
)
_UK_FIRST = (
    "Daniel",
    "Priya",
    "Marcus",
    "Helen",
    "Joseph",
    "Fiona",
    "Callum",
    "Amara",
    "Gareth",
    "Naomi",
    "Stuart",
    "Beth",
    "Tariq",
    "Claire",
    "Owen",
    "Ruth",
    "Adrian",
    "Leila",
    "Ross",
    "Imogen",
)
_UK_SERVICES = (
    "Site Services",
    "Engineering",
    "Quantity Surveying",
    "Groundworks",
    "Steel Fixing",
    "Crane Operations",
    "Project Controls",
    "Safety Consulting",
    "Electrical Contracting",
    "Pipework",
    "Formwork",
    "Temporary Works Design",
)
_DE_SURNAMES = (
    "Brandt",
    "Conrad",
    "Dietrich",
    "Engel",
    "Fuchs",
    "Gruber",
    "Hartmann",
    "Jaeger",
    "Keller",
    "Lehmann",
    "Maurer",
    "Neumeier",
    "Ostermann",
    "Pfeiffer",
    "Rothe",
    "Seidel",
    "Thiele",
    "Ulrich",
    "Vogt",
    "Winkler",
    "Zimmer",
    "Albrecht",
    "Baumann",
    "Christ",
    "Decker",
)
_DE_FIRST = ("Lukas", "Anja", "Jonas", "Birgit", "Felix", "Katja", "Moritz", "Heike")
_DE_SERVICES = (
    "Bauleitung",
    "Tiefbau",
    "Stahlbetonbau",
    "Elektroplanung",
    "Vermessung",
    "Arbeitssicherheit",
    "Kranfuehrung",
    "Bauueberwachung",
)
_GULF_SURNAMES = (
    "Al Mazrouei",
    "Siddiqui",
    "Khalil",
    "Menon",
    "Haddad",
    "Qureshi",
    "Nasser",
    "Fernandes",
    "Rahman",
    "Pillai",
    "Al Suwaidi",
    "Hamdan",
    "Thomas",
    "Sharif",
    "Badawi",
    "Varghese",
    "Mansour",
    "Joshi",
    "Farouk",
    "Iyer",
    "Zaidi",
    "Abboud",
    "Nair",
    "Kapoor",
    "Saleh",
)
_GULF_FIRST = ("Omar", "Ayesha", "Rahul", "Sana", "Imran", "Layla", "Vikram", "Noura")
_GULF_SERVICES = (
    "MEP Supervision",
    "Structural Engineering",
    "Site Engineering",
    "Quantity Surveying",
    "Planning and Scheduling",
    "HSE Advisory",
    "Facade Engineering",
)

# (company, code country, currency, count, surnames, first names, services, legal suffix,
#  engagement pattern: cycled)
_PLAN = (
    (
        "MCUK",
        "UK",
        "GBP",
        70,
        _UK_SURNAMES,
        _UK_FIRST,
        _UK_SERVICES,
        "Ltd",
        (
            "limited_company",
            "limited_company",
            "umbrella",
            "limited_company",
            "sole_trader",
        ),
    ),
    (
        "MIEG",
        "DE",
        "EUR",
        25,
        _DE_SURNAMES,
        _DE_FIRST,
        _DE_SERVICES,
        "GmbH",
        ("limited_company", "limited_company", "sole_trader"),
    ),
    (
        "MPME",
        "AE",
        "AED",
        18,
        _GULF_SURNAMES,
        _GULF_FIRST,
        _GULF_SERVICES,
        "LLC",
        ("limited_company", "limited_company", "sole_trader"),
    ),
    (
        "MPME",
        "IN",
        "USD",
        7,
        _GULF_SURNAMES[18:],
        _GULF_FIRST,
        _GULF_SERVICES,
        "Pvt Ltd",
        ("limited_company", "sole_trader"),
    ),
)
_COUNTRY_OF_CODE = {"UK": "GB"}
_TERMS = (14, 30, 30, 45)
UMBRELLA_NAME = "Paycrest Umbrella Ltd"

# project codes a contractor of this company and currency can be assigned to
_PROJECTS = {
    ("MCUK", "GBP"): ("LCT", "TIU", "BTH", "MRD", "CBE"),
    ("MIEG", "EUR"): ("FLC", "BEF", "MRE", "RPD"),
    ("MPME", "AED"): ("DWD", "ADA"),
    ("MPME", "USD"): ("RIC",),
}
# the project's named approver (a project manager holding timesheets.approve in that company)
APPROVERS = {
    "LCT": "michael.brennan",
    "TIU": "michael.brennan",
    "BTH": "rachel.stanton",
    "MRD": "rachel.stanton",
    "CBE": "rachel.stanton",
    "FLC": "tobias.fischer",
    "BEF": "melanie.braun",
    "MRE": "melanie.braun",
    "RPD": "tobias.fischer",
    "DWD": "yousef.khoury",
    "ADA": "yousef.khoury",
    "RIC": "yousef.khoury",
}
_RATES = {  # (low, high, step) in minor units per hour
    "GBP": (3500, 9500, 250),
    "EUR": (4000, 9000, 250),
    "AED": (15000, 38000, 500),
    "USD": (4000, 11000, 250),
}
_FIRST_MONDAY = date(2026, 3, 2)
_START_WEEKS = 32  # starts between 2026-03-02 and 2026-10-05

BAR_CONTRACTOR = {
    "company": "MCUK",
    "code": "CON-UK-OKAFOR",
    "name": "Okafor Site Services Ltd",
    "contact_name": "Chidi Okafor",
    "service": "Site Services",
    "engagement_type": "limited_company",
    "currency_code": "GBP",
    "payment_terms_days": 30,
}
BAR_ASSIGNMENT = {
    "assignment_number": BAR_ASSIGNMENT_NUMBER,
    "project": "LCT",
    "description": "site engineering on LCT London Commercial Tower",
    "start_date": date(2026, 9, 1),
    "end_date": date(2026, 12, 18),
    "hourly_rate_minor": 6250,
    "currency_code": "GBP",
    "approver": "michael.brennan",
}


def _contractor_name(engagement: str, first: str, surname: str, service: str, suffix: str) -> str:
    if engagement == "limited_company":
        return f"{surname} {service} {suffix}"
    if engagement == "umbrella":
        return f"{first} {surname} ({UMBRELLA_NAME})"
    return f"{first} {surname}"


def _build() -> tuple[tuple[dict, ...], tuple[dict, ...]]:
    contractors: list[dict] = [dict(BAR_CONTRACTOR)]
    assignments: list[dict] = [{"contractor": BAR_CONTRACTOR["code"], **BAR_ASSIGNMENT}]
    registry = CodeRegistry("CON", (BAR_CONTRACTOR["code"],))
    rng = rng_for("contractors")
    sequence = {"MCUK": 0, "MIEG": 0, "MPME": 0}
    used_names = {(BAR_CONTRACTOR["company"], BAR_CONTRACTOR["name"])}
    for company, cc, currency, count, surnames, firsts, services, suffix, pattern in _PLAN:
        bar_here = 1 if company == "MCUK" else 0
        order = list(surnames)
        rng.shuffle(order)
        order = [s for s in order if not (company == "MCUK" and s == "Okafor")]
        made = 0
        while made < count - bar_here:
            surname = order[made % len(order)]
            first = firsts[(made * 3 + len(surname)) % len(firsts)]
            service = services[(made * 5 + 1) % len(services)]
            engagement = pattern[made % len(pattern)]
            name = _contractor_name(engagement, first, surname, service, suffix)
            made += 1
            if (company, name) in used_names:
                name = f"{name} {made}"
            used_names.add((company, name))
            contractors.append(
                {
                    "company": company,
                    "code": registry.make(cc, surname),
                    "name": name,
                    "contact_name": f"{first} {surname}",
                    "service": service,
                    "engagement_type": engagement,
                    "currency_code": currency,
                    "payment_terms_days": rng.choice(_TERMS),
                }
            )
    # one assignment per contractor, in contractor order
    for contractor in contractors:
        if contractor["code"] == BAR_CONTRACTOR["code"]:
            sequence["MCUK"] += 0  # the bar assignment holds sequence 31 in MCUK
            continue
        company, currency = contractor["company"], contractor["currency_code"]
        sequence[company] += 1
        if company == "MCUK" and sequence[company] == BAR_ASSIGNMENT_SEQUENCE:
            sequence[company] += 1
        project = rng.choice(_PROJECTS[(company, currency)])
        start = _FIRST_MONDAY + timedelta(weeks=rng.randrange(_START_WEEKS))
        end = start + timedelta(weeks=rng.randrange(12, 41), days=-3)  # a Friday
        low, high, step = _RATES[currency]
        prefix = ENTITY_PREFIXES[company]
        assignments.append(
            {
                "contractor": contractor["code"],
                "assignment_number": f"ASG-{prefix}-{ASSIGNMENT_YEAR}-{sequence[company]:03d}",
                "project": project,
                "description": f"{contractor['service']} on project {project}",
                "start_date": start,
                "end_date": end,
                "hourly_rate_minor": low + step * rng.randrange((high - low) // step + 1),
                "currency_code": currency,
                "approver": APPROVERS[project],
            }
        )
    return tuple(contractors), tuple(assignments)


CONTRACTORS, ASSIGNMENTS = _build()


def insert_contractors(session: Session, demo_date: date) -> None:
    """Contractors, then one assignment each (status `ended` once the end date has passed)."""
    company_ids = dict(session.execute(select(Company.code, Company.id)).all())
    session.add_all(
        Contractor(
            company_id=company_ids[row["company"]],
            code=row["code"],
            name=row["name"],
            contact_name=row["contact_name"],
            engagement_type=row["engagement_type"],
            currency_code=row["currency_code"],
            payment_terms_days=row["payment_terms_days"],
            is_active=True,
            created_at=SEED_TIMESTAMP,
            updated_at=SEED_TIMESTAMP,
        )
        for row in CONTRACTORS
    )
    session.flush()
    contractor_ids = {
        code: (contractor_id, company_id)
        for code, contractor_id, company_id in session.execute(
            select(Contractor.code, Contractor.id, Contractor.company_id)
        )
    }
    project_ids = dict(session.execute(select(Project.code, Project.id)).all())
    user_ids = dict(session.execute(select(User.username, User.id)).all())
    session.add_all(
        ContractorAssignment(
            company_id=contractor_ids[row["contractor"]][1],
            assignment_number=row["assignment_number"],
            contractor_id=contractor_ids[row["contractor"]][0],
            project_id=project_ids[row["project"]],
            description=row["description"],
            start_date=row["start_date"],
            end_date=row["end_date"],
            hourly_rate_minor=row["hourly_rate_minor"],
            currency_code=row["currency_code"],
            approver_user_id=user_ids[row["approver"]],
            status="ended" if row["end_date"] < demo_date else "active",
            created_at=SEED_TIMESTAMP,
            updated_at=SEED_TIMESTAMP,
        )
        for row in ASSIGNMENTS
    )
    session.flush()
