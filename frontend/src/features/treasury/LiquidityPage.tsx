import { useId, useState } from 'react'
import { EmptyState, ResourceView } from '../../components/DataState'
import { PageHeader } from '../../components/PageHeader'
import { RequirePermission } from '../../components/RequirePermission'
import { useResource } from '../../hooks/useResource'
import { formatDate } from '../../services/format'
import { treasuryApi } from '../../services/treasuryApi'
import type { LiquidityBucket, LiquidityCurrency, LiquidityForecast } from '../../types/treasury'
import { useCompany } from '../documents/documentCommon'
import { Amount, Note } from '../documents/DocumentUi'
import { RowList, type RowColumn } from '../bank/bankUi'
import { EntityGate } from './TreasuryLayout'
import { TODAY, useDateField } from './treasuryCommon'
import { Balance, DateInput, SyntheticNote } from './treasuryUi'

function BucketTable({ currency }: { currency: LiquidityCurrency }) {
  const code = currency.currency_code
  const columns: RowColumn<LiquidityBucket>[] = [
    {
      key: 'bucket',
      header: 'Bucket',
      rowHeader: true,
      cell: (row) => (
        <>
          {row.label}
          <br />
          <span className="meta num">{row.start_date ? `${formatDate(row.start_date)} to ${row.end_date ? formatDate(row.end_date) : ''}` : row.end_date ? `Due before ${formatDate(row.end_date)}` : 'Past due'}</span>
        </>
      ),
    },
    { key: 'opening', header: 'Opening', align: 'right', cell: (row) => <Balance minor={row.opening_minor} code={code} /> },
    { key: 'receipts', header: 'Receipts due', align: 'right', cell: (row) => <Amount minor={row.receipts_minor} code={code} /> },
    { key: 'payments', header: 'Payments due', align: 'right', cell: (row) => <Amount minor={row.payments_minor} code={code} /> },
    { key: 'closing', header: 'Closing', align: 'right', cell: (row) => <Balance minor={row.closing_minor} code={code} /> },
  ]
  return <RowList label={`${code} liquidity by week`} rows={currency.buckets} columns={columns} rowKey={(row) => row.key} />
}

function ForecastView({ forecast }: { forecast: LiquidityForecast }) {
  return (
    <div className="space-y-6">
      {forecast.currencies.length === 0 ? (
        <EmptyState title="No cash, receipts or payments to forecast">This entity has no bank balance and no open receivable or payable at this date.</EmptyState>
      ) : (
        forecast.currencies.map((currency) => (
          <section key={currency.currency_code} aria-labelledby={`liquidity-${currency.currency_code}`} className="space-y-2" data-testid={`liquidity-${currency.currency_code}`}>
            <h2 id={`liquidity-${currency.currency_code}`}>{currency.currency_code}</h2>
            <p>
              Opening cash at {formatDate(forecast.as_at)}: <Balance minor={currency.opening_cash_minor} code={currency.currency_code} />. Closing after the last bucket: <Balance minor={currency.closing_minor} code={currency.currency_code} />.
            </p>
            <BucketTable currency={currency} />
            <p data-testid={`beyond-${currency.currency_code}`}>
              Beyond the last bucket (not in the table above): receipts <Amount minor={currency.beyond_horizon_receipts_minor} code={currency.currency_code} />, payments{' '}
              <Amount minor={currency.beyond_horizon_payments_minor} code={currency.currency_code} />.
            </p>
            {currency.rate && currency.opening_functional_minor !== null && currency.closing_functional_minor !== null ? (
              <p className="meta" data-testid={`indicative-${currency.currency_code}`}>
                Indicative at {formatDate(forecast.as_at)} rates (<span className="num">{currency.rate}</span>): opening <Balance minor={currency.opening_functional_minor} code={forecast.functional_currency} />, closing{' '}
                <Balance minor={currency.closing_functional_minor} code={forecast.functional_currency} />.
              </p>
            ) : null}
          </section>
        ))
      )}
      {forecast.total_closing_functional_minor !== null ? (
        <p className="font-semibold" data-testid="indicative-total">
          Total closing cash in {forecast.functional_currency}, indicative at {formatDate(forecast.as_at)} rates: <Balance minor={forecast.total_closing_functional_minor} code={forecast.functional_currency} />
        </p>
      ) : null}
      <section aria-labelledby="assumptions-heading" className="panel p-4">
        <h2 id="assumptions-heading">Assumptions</h2>
        <ul className="mt-2 list-disc space-y-1 pl-5">
          {forecast.assumptions.map((assumption) => (
            <li key={assumption}>{assumption}</li>
          ))}
        </ul>
      </section>
    </div>
  )
}

function LiquidityBody() {
  const company = useCompany()
  const weeksId = useId()
  const asAt = useDateField(TODAY())
  const [weeksText, setWeeksText] = useState('13')
  const parsed = /^\d+$/.test(weeksText) ? Number(weeksText) : NaN
  const weeksValid = parsed >= 1 && parsed <= 26
  const [weeks, setWeeks] = useState(13)
  const resource = useResource(`liquidity:${company.id}:${asAt.valid}:${weeks}`, (signal) => treasuryApi.liquidity(company.id, asAt.valid, weeks, signal))
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap gap-4">
        <DateInput label="As at" field={asAt} />
        <div>
          <label htmlFor={weeksId} className="label">
            Weeks ahead
          </label>
          <input
            id={weeksId}
            className="field w-24"
            inputMode="numeric"
            value={weeksText}
            aria-invalid={weeksValid ? undefined : true}
            onChange={(event) => {
              setWeeksText(event.target.value)
              const next = /^\d+$/.test(event.target.value) ? Number(event.target.value) : NaN
              if (next >= 1 && next <= 26) setWeeks(next)
            }}
          />
          {weeksValid ? <p className="meta mt-1">1 to 26 weeks.</p> : <p className="mt-1 text-[0.8125rem] font-medium text-danger-700">Enter a whole number of weeks from 1 to 26.</p>}
        </div>
      </div>
      <ResourceView resource={resource} what="the liquidity forecast">
        {(forecast) => <ForecastView forecast={forecast} />}
      </ResourceView>
    </div>
  )
}

function LiquidityPageInner() {
  const company = useCompany()
  return (
    <>
      <PageHeader title="Liquidity">
        A weekly forecast of the cash of {company.legal_name} by currency: opening cash, the open customer receipts and supplier payments by their due dates, and the closing cash after each week. It is worked out live and never stored.
      </PageHeader>
      <SyntheticNote />
      <Note tone="info">Open items already past their due date are in the Overdue bucket, which comes first. Currencies are never added together.</Note>
      <div className="mt-4">
        <RequirePermission permission="fx.read" what="the liquidity forecast">
          <LiquidityBody />
        </RequirePermission>
      </div>
    </>
  )
}

export function LiquidityPage() {
  return (
    <EntityGate title="Liquidity" entryPath="/treasury/liquidity">
      <LiquidityPageInner />
    </EntityGate>
  )
}
