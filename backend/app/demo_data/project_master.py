"""Day 6 project master data for the 12 projects (AC1): start date, planned completion date,
client customer, project manager and a one-sentence description.

These are deterministic demonstration values, labelled demo in DEMO_DATA_SPECIFICATION.md; they are
not bar figures. The client is a seeded customer of the project's company (the bar customers where
the bar names one: TIU Thameside, BTH West Midlands Transit Partnership, CBE Noordzee Energie), the
project manager is a PROJECT_MANAGER user of the same company. BTH's dates follow its 2024 contract
(`CT-UK-2024-011`) and TIU's its 2025 contract (`CT-UK-2025-004`, expected practical completion
2026-11-20). `insert_project_master` runs after customers and users exist and fills the columns
that `insert_projects` leaves empty.
"""

from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Customer, Project, User

# (project code, start, planned completion, client customer code, project manager username,
#  description)
PROJECT_MASTER = (
    (
        "LCT",
        date(2025, 4, 7),
        date(2028, 3, 31),
        "CUS-UK-BEACON2",
        "michael.brennan",
        "Design and build of a 38-storey commercial office tower in the City of London.",
    ),
    (
        "TIU",
        date(2025, 4, 1),
        date(2026, 11, 20),
        "CUS-UK-THAMES",
        "rachel.stanton",
        "Upgrade of the Thames-side utilities corridor with new mains, culverts and access works.",
    ),
    (
        "BTH",
        date(2024, 7, 1),
        date(2027, 3, 31),
        "CUS-UK-WMTP",
        "rachel.stanton",
        "Construction of the Birmingham integrated rail, tram and bus transport hub.",
    ),
    (
        "MRD",
        date(2025, 9, 1),
        date(2027, 12, 17),
        "CUS-UK-JUBILE",
        "michael.brennan",
        "Development of 412 residential apartments with podium parking in Manchester.",
    ),
    (
        "CBE",
        date(2026, 9, 15),
        date(2028, 6, 30),
        "CUS-NL-NOORD",
        "rachel.stanton",
        "Cross-border offshore wind landfall and onshore substation works for a Dutch client.",
    ),
    (
        "FLC",
        date(2025, 6, 2),
        date(2027, 5, 28),
        "CUS-DE-RHEING",
        "tobias.fischer",
        "Construction of a high-bay logistics centre with rail siding near Frankfurt.",
    ),
    (
        "BEF",
        date(2026, 2, 2),
        date(2028, 1, 28),
        "CUS-DE-FRANKE2",
        "tobias.fischer",
        "Civil and structural works for a Berlin district-heating and energy facility.",
    ),
    (
        "MRE",
        date(2025, 10, 1),
        date(2027, 9, 30),
        "CUS-NL-DELTA",
        "melanie.braun",
        "Track bed, station and viaduct works for the Munich suburban rail expansion.",
    ),
    (
        "RPD",
        date(2026, 3, 2),
        date(2028, 3, 31),
        "CUS-NL-HAVENP2",
        "melanie.braun",
        "Quay wall, dredging and terminal works at the Rotterdam port development.",
    ),
    (
        "DWD",
        date(2025, 5, 5),
        date(2027, 6, 30),
        "CUS-AE-ALREEM",
        "yousef.khoury",
        "Mixed-use waterfront development with hotel, retail and promenade in Dubai.",
    ),
    (
        "ADA",
        date(2025, 11, 3),
        date(2028, 2, 29),
        "CUS-AE-ALFALA",
        "yousef.khoury",
        "Terminal extension and apron works for the Abu Dhabi airport expansion.",
    ),
    (
        "RIC",
        date(2026, 1, 12),
        date(2027, 12, 17),
        "CUS-SA-NAJRAN",
        "yousef.khoury",
        "Heavy-industry plots, utilities and warehousing for the Riyadh industrial complex.",
    ),
)


def insert_project_master(session: Session) -> None:
    """Fill the Day 6 project columns; projects, customers and users must already exist."""
    projects = {project.code: project for project in session.scalars(select(Project))}
    customer_ids = dict(session.execute(select(Customer.code, Customer.id)).all())
    user_ids = dict(session.execute(select(User.username, User.id)).all())
    for code, start_on, completion_on, customer_code, manager, description in PROJECT_MASTER:
        project = projects[code]
        project.start_on = start_on
        project.planned_completion_on = completion_on
        project.client_customer_id = customer_ids[customer_code]
        project.project_manager_user_id = user_ids[manager]
        project.description = description
    session.flush()
