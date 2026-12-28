"""Currency exposure (Day 5 AC8): monetary exposure per currency plus the economic exposure of
foreign-currency customer contracts.

`currency_exposure(session, company_id, as_at)`:

- monetary: `calculate_fx_position` (AC5) per currency: assets, liabilities, net, the carrying
  amount, and the value at the as-at rate where one exists (rate None with a message "no rate for
  EUR to GBP on 2026-10-31" otherwise); the items and the anomalies are returned with it;
- contracts: every ACTIVE foreign-currency contract of the company signed on or before `as_at`:
  unbilled value (contract value less the gross of the linked invoices dated <= as_at), valued at
  the signing rate and at the as-at rate, and the movement since signing (at as-at rate - at
  signing, gain +; None without a rate). It is an ECONOMIC exposure, labelled NOT POSTED: nothing
  here reads or writes a journal line for it.

Read-only; no HTTP; permissions are the API's.
"""

from dataclasses import dataclass, field
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engines.errors import DocumentError
from app.engines.fx.positions import ItemAnomaly, MonetaryItem, calculate_fx_position
from app.engines.fx_rates import rate_for
from app.engines.ledger.money import convert_half_up
from app.engines.treasury.contracts import unbilled_minor
from app.models import Company, Contract, Customer

NOT_POSTED_LABEL = "Not posted: an economic exposure, no journal line carries it."


@dataclass(frozen=True)
class CurrencyExposure:
    """One currency of the monetary exposure (field names as `frontend/src/types/treasury.ts`)."""

    currency_code: str
    monetary_assets_minor: int  # >= 0
    monetary_liabilities_minor: int  # magnitude, >= 0
    net_exposure_minor: int  # assets - liabilities, signed
    carrying_minor: int  # functional, signed Dr +
    as_at_rate: str | None
    valued_minor: int | None  # HALF_UP(net x rate), functional
    missing_rate_message: str | None
    items: int = 0


@dataclass(frozen=True)
class ContractExposure:
    """Economic exposure of one foreign-currency contract (NOT POSTED, see `label`)."""

    contract_id: int
    contract_number: str
    title: str
    customer_name: str
    currency_code: str
    contract_value_minor: int
    unbilled_minor: int
    signing_rate: str
    as_at_rate: str | None
    unbilled_at_signing_rate_minor: int
    unbilled_at_as_at_rate_minor: int | None
    movement_since_signing_minor: int | None
    missing_rate_message: str | None
    label: str = NOT_POSTED_LABEL


@dataclass
class FxExposureReport:
    company_id: int
    as_at: date
    functional_currency: str
    currencies: list[CurrencyExposure]
    items: list[MonetaryItem]
    contracts: list[ContractExposure]
    anomalies: list[ItemAnomaly] = field(default_factory=list)

    @property
    def anomaly_messages(self) -> list[str]:
        return [anomaly.message for anomaly in self.anomalies]


def contract_exposures(session: Session, company: Company, as_at: date) -> list[ContractExposure]:
    """Every active foreign-currency contract of the company signed on or before `as_at`."""
    functional = company.functional_currency_code
    contracts = session.execute(
        select(Contract, Customer.name)
        .join(Customer, Customer.id == Contract.customer_id)
        .where(
            Contract.company_id == company.id,
            Contract.status == "active",
            Contract.currency_code != functional,
            Contract.signed_on <= as_at,
        )
        .order_by(Contract.contract_number)
    ).all()
    result = []
    for contract, customer_name in contracts:
        unbilled = unbilled_minor(session, contract, as_at)
        at_signing = convert_half_up(unbilled, contract.signing_rate)
        try:
            rate = rate_for(session, contract.currency_code, functional, as_at)
        except DocumentError:
            rate = None
        result.append(
            ContractExposure(
                contract_id=contract.id,
                contract_number=contract.contract_number,
                title=contract.title,
                customer_name=customer_name,
                currency_code=contract.currency_code,
                contract_value_minor=contract.contract_value_minor,
                unbilled_minor=unbilled,
                signing_rate=contract.signing_rate,
                as_at_rate=rate,
                unbilled_at_signing_rate_minor=at_signing,
                unbilled_at_as_at_rate_minor=(
                    convert_half_up(unbilled, rate) if rate is not None else None
                ),
                movement_since_signing_minor=(
                    convert_half_up(unbilled, rate) - at_signing if rate is not None else None
                ),
                missing_rate_message=(
                    None
                    if rate is not None
                    else f"no rate for {contract.currency_code} to {functional} on "
                    f"{as_at.isoformat()}"
                ),
            )
        )
    return result


def currency_exposure(session: Session, company_id: int, as_at: date) -> FxExposureReport:
    """Monetary and contract exposure of a company at `as_at` (see the module docstring)."""
    position = calculate_fx_position(session, company_id, as_at)
    company = session.get(Company, company_id)
    return FxExposureReport(
        company_id=company_id,
        as_at=as_at,
        functional_currency=position.functional_currency,
        currencies=[
            CurrencyExposure(
                currency_code=currency.currency_code,
                monetary_assets_minor=currency.assets_minor,
                monetary_liabilities_minor=currency.liabilities_minor,
                net_exposure_minor=currency.net_minor,
                carrying_minor=currency.carrying_net_minor,
                as_at_rate=currency.rate,
                valued_minor=currency.net_value_minor,
                missing_rate_message=currency.note,
                items=currency.items,
            )
            for currency in position.currencies
        ],
        items=position.items,
        contracts=contract_exposures(session, company, as_at),
        anomalies=position.anomalies,
    )
