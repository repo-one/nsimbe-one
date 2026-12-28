import { Link } from 'react-router'
import { EmptyState, ResourceView } from '../../components/DataState'
import { PageHeader } from '../../components/PageHeader'
import { RequirePermission } from '../../components/RequirePermission'
import { useCompany, useDocLink } from '../documents/documentCommon'
import { Amount, Note } from '../documents/DocumentUi'
import { useResource } from '../../hooks/useResource'
import { treasuryApi } from '../../services/treasuryApi'
import type { ContractExposure, CurrencyExposure, FxExposure } from '../../types/treasury'
import { RowList, type RowColumn } from '../bank/bankUi'
import { EntityGate } from './TreasuryLayout'
import { TODAY, useDateField } from './treasuryCommon'
import { Balance, DateInput, GainLoss, PositionItemsTable, SyntheticNote } from './treasuryUi'

function CurrencyTable({ exposure }: { exposure: FxExposure }) {
  const functional = exposure.functional_currency
  const columns: RowColumn<CurrencyExposure>[] = [
    { key: 'currency', header: 'Currency', rowHeader: true, cell: (row) => <span className="code">{row.currency_code}</span> },
    { key: 'assets', header: 'Monetary assets', align: 'right', cell: (row) => <Amount minor={row.monetary_assets_minor} code={row.currency_code} /> },
    { key: 'liabilities', header: 'Monetary liabilities', align: 'right', cell: (row) => <Amount minor={row.monetary_liabilities_minor} code={row.currency_code} /> },
    { key: 'net', header: 'Net exposure', align: 'right', cell: (row) => <Balance minor={row.net_exposure_minor} code={row.currency_code} /> },
    { key: 'carrying', header: `Carrying (${functional})`, align: 'right', cell: (row) => <Balance minor={row.carrying_minor} code={functional} /> },
    {
      key: 'value',
      header: `Value at the as-at rate (${functional})`,
      align: 'right',
      cell: (row) =>
        row.valued_minor !== null && row.as_at_rate ? (
          <>
            <Balance minor={row.valued_minor} code={functional} />
            <br />
            <span className="meta">
              at <span className="num">{row.as_at_rate}</span>
            </span>
          </>
        ) : (
          <span>{row.missing_rate_message ?? 'No rate on this date'}</span>
        ),
    },
  ]
  return <RowList label="Currency exposure figures" rows={exposure.currencies} columns={columns} rowKey={(row) => row.currency_code} />
}

function ContractExposureTable({ contracts, functional }: { contracts: ContractExposure[]; functional: string }) {
  const link = useDocLink()
  const columns: RowColumn<ContractExposure>[] = [
    {
      key: 'contract',
      header: 'Contract',
      rowHeader: true,
      cell: (row) => (
        <>
          <Link to={link(`/treasury/contracts/${row.contract_id}`)} className="code">
            {row.contract_number}
          </Link>
          <br />
          <span className="meta">
            {row.title}, {row.customer_name}
          </span>
        </>
      ),
    },
    { key: 'unbilled', header: 'Unbilled', align: 'right', cell: (row) => <Amount minor={row.unbilled_minor} code={row.currency_code} /> },
    {
      key: 'signing',
      header: 'At signing rate',
      align: 'right',
      cell: (row) => (
        <>
          <Amount minor={row.unbilled_at_signing_rate_minor} code={functional} />
          <br />
          <span className="meta">
            at <span className="num">{row.signing_rate}</span>
          </span>
        </>
      ),
    },
    {
      key: 'closing',
      header: 'At closing rate',
      align: 'right',
      cell: (row) =>
        row.unbilled_at_as_at_rate_minor !== null && row.as_at_rate ? (
          <>
            <Amount minor={row.unbilled_at_as_at_rate_minor} code={functional} />
            <br />
            <span className="meta">
              at <span className="num">{row.as_at_rate}</span>
            </span>
          </>
        ) : (
          <span>{row.missing_rate_message ?? 'No rate on this date'}</span>
        ),
    },
    {
      key: 'movement',
      header: 'Movement since signing — not posted',
      align: 'right',
      cell: (row) =>
        row.movement_since_signing_minor === null ? (
          <span className="meta">Not available</span>
        ) : (
          <span data-testid={`contract-movement-${row.contract_number}`}>
            <GainLoss minor={row.movement_since_signing_minor} code={functional} /> <span className="meta">(not posted)</span>
          </span>
        ),
    },
  ]
  return <RowList label="Contract exposures" rows={contracts} columns={columns} rowKey={(row) => row.contract_id} />
}

function ExposureView({ exposure }: { exposure: FxExposure }) {
  return (
    <div className="space-y-6">
      <section aria-labelledby="currency-heading" className="space-y-2">
        <h2 id="currency-heading">Monetary exposure by currency</h2>
        <p className="meta">Each currency on its own: assets, liabilities and their net, never added to another currency.</p>
        {exposure.currencies.length === 0 ? <EmptyState title="No foreign-currency monetary items">Every balance of this entity is in its functional currency at this date.</EmptyState> : <CurrencyTable exposure={exposure} />}
      </section>
      <section aria-labelledby="items-heading" className="space-y-2">
        <h2 id="items-heading">Items</h2>
        {exposure.items.length === 0 ? <EmptyState title="No items">There are no foreign-currency monetary items at this date.</EmptyState> : <PositionItemsTable items={exposure.items} functional={exposure.functional_currency} label="Foreign-currency monetary items" />}
        {exposure.anomalies.length > 0 ? (
          <Note>
            Some ledger entries were left out of an item because they are in another currency than the bank account:
            <span className="block">{exposure.anomalies.join(' ')}</span>
          </Note>
        ) : null}
      </section>
      <section aria-labelledby="contracts-heading" className="space-y-2">
        <h2 id="contracts-heading">Contract exposure</h2>
        <p className="meta">The economic exposure of foreign-currency customer contracts: the value not yet invoiced, at the signing rate and at the as-at rate. The movement is an indication only: it is not posted to the ledger.</p>
        {exposure.contracts.length === 0 ? <EmptyState title="No foreign-currency contracts">A customer contract in a foreign currency with unbilled milestones appears here.</EmptyState> : <ContractExposureTable contracts={exposure.contracts} functional={exposure.functional_currency} />}
      </section>
    </div>
  )
}

function ExposureBody() {
  const company = useCompany()
  const asAt = useDateField(TODAY())
  const resource = useResource(`exposure:${company.id}:${asAt.valid}`, (signal) => treasuryApi.exposure(company.id, asAt.valid, signal))
  return (
    <div className="space-y-4">
      <DateInput label="As at" field={asAt} />
      <ResourceView resource={resource} what="the currency exposure">
        {(exposure) => <ExposureView exposure={exposure} />}
      </ResourceView>
    </div>
  )
}

function ExposurePageInner() {
  const company = useCompany()
  return (
    <>
      <PageHeader title="Exposure">
        The foreign-currency monetary balances of {company.legal_name} by currency, valued at the rate of the as-at date where one exists, and the economic exposure of its foreign-currency contracts.
      </PageHeader>
      <SyntheticNote />
      <div className="mt-4">
        <RequirePermission permission="fx.read" what="currency exposure">
          <ExposureBody />
        </RequirePermission>
      </div>
    </>
  )
}

export function ExposurePage() {
  return (
    <EntityGate title="Exposure" entryPath="/treasury/exposure">
      <ExposurePageInner />
    </EntityGate>
  )
}
