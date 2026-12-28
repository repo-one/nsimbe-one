import { useId, useState, type FormEvent } from 'react'
import { Link, useSearchParams } from 'react-router'
import { EmptyState, ResourceView } from '../../components/DataState'
import { PageHeader } from '../../components/PageHeader'
import { RequirePermission } from '../../components/RequirePermission'
import { useAnnouncement } from '../../hooks/useAnnouncer'
import { useIsNarrow } from '../../hooks/useIsNarrow'
import { useResource } from '../../hooks/useResource'
import { arApi } from '../../services/arApi'
import { isIsoDate } from '../../services/dates'
import { formatDate, plural } from '../../services/format'
import type { AgeingBucket, AgeingCustomer, DebtorAgeing } from '../../types/ar'
import { useCompany, useDocLink } from '../documents/documentCommon'
import { Amount } from '../documents/DocumentUi'
import { FormField } from '../documents/FormKit'
import { BUCKET_LABEL, BUCKET_ORDER, RETENTION_COLUMN_LABEL } from './arMath'

function AsAtForm({ asAt, onApply }: { asAt: string; onApply: (asAt: string) => void }) {
  const base = useId()
  const [draft, setDraft] = useState(asAt)
  const [error, setError] = useState<string | null>(null)
  function submit(event: FormEvent) {
    event.preventDefault()
    if (!isIsoDate(draft)) return setError('Enter a valid date.')
    setError(null)
    onApply(draft)
  }
  return (
    <form onSubmit={submit} noValidate aria-label="Ageing date" className="flex flex-wrap items-start gap-3">
      <FormField id={`${base}-as-at`} label="As at" required error={error ?? undefined} hint="Days past due are counted to this date.">
        {(props) => <input {...props} type="date" className="field w-48" value={draft} onChange={(event) => setDraft(event.target.value)} />}
      </FormField>
      <button type="submit" className="btn-secondary mt-6">
        Show ageing
      </button>
    </form>
  )
}

const EMPTY: Record<AgeingBucket, number> = { not_due: 0, '1_30': 0, '31_60': 0, '61_90': 0, over_90: 0 }

const dash = <span aria-hidden="true">-</span>

function BucketCells({ totals, code, only }: { totals: Record<AgeingBucket, number>; code: string; only?: AgeingBucket }) {
  return (
    <>
      {BUCKET_ORDER.map((bucket) => (
        <td key={bucket} className="text-right" data-bucket={bucket}>
          {only !== undefined && only !== bucket ? dash : <Amount minor={totals[bucket] ?? 0} code={code} />}
        </td>
      ))}
    </>
  )
}

function CustomerRows({ customer, functional }: { customer: AgeingCustomer; functional: string }) {
  const link = useDocLink()
  const code = customer.currency_code
  return (
    <tbody data-testid={`ageing-customer-${customer.customer_code}`}>
      <tr className="bg-sunken font-semibold">
        <th scope="row" className="sticky-col">
          <Link to={link(`/ar/customers/${customer.customer_id}/statement`)} className="code">
            {customer.customer_code}
          </Link>{' '}
          {customer.customer_name} <span className="meta">(statement, {code})</span>
        </th>
        <td />
        <td />
        <BucketCells totals={customer.bucket_totals_minor} code={code} />
        <td className="text-right">
          <Amount minor={customer.outstanding_minor} code={code} />
        </td>
        <td className="text-right">
          <Amount minor={customer.outstanding_functional_minor} code={functional} />
        </td>
        <td className="text-right" data-testid="customer-retention">
          <Amount minor={customer.retention_held_minor} code={code} />
        </td>
      </tr>
      {customer.rows.map((row) => (
        <tr key={row.invoice_id}>
          <th scope="row" className="sticky-col pl-6 font-normal">
            <Link to={link(`/ar/invoices/${row.invoice_id}`)} className="code">
              {row.invoice_number}
            </Link>
          </th>
          <td className="num whitespace-nowrap">{formatDate(row.due_date)}</td>
          <td className="num text-right">{row.days_past_due > 0 ? row.days_past_due : 0}</td>
          <BucketCells totals={{ ...EMPTY, [row.bucket]: row.outstanding_minor }} code={row.currency_code} only={row.bucket} />
          <td className="text-right">
            <Amount minor={row.outstanding_minor} code={row.currency_code} />
          </td>
          <td className="text-right">
            <Amount minor={row.outstanding_functional_minor} code={functional} />
          </td>
          <td />
        </tr>
      ))}
    </tbody>
  )
}

function AgeingTable({ ageing }: { ageing: DebtorAgeing }) {
  const functional = ageing.functional_currency
  return (
    <div className="table-region" role="region" aria-label="Debtor ageing" tabIndex={0}>
      <table className="table">
        <caption className="sr-only">
          Debtor ageing as at {ageing.as_at}: outstanding by days past due per customer and invoice. Customer lines are in the customer's currency; the grand total is in {functional}.
        </caption>
        <thead>
          <tr>
            <th scope="col">Customer / invoice</th>
            <th scope="col">Due date</th>
            <th scope="col" className="text-right">
              Days past due
            </th>
            {BUCKET_ORDER.map((bucket) => (
              <th key={bucket} scope="col" className="text-right">
                {BUCKET_LABEL[bucket]}
              </th>
            ))}
            <th scope="col" className="text-right">
              Outstanding
            </th>
            <th scope="col" className="text-right">
              {`Outstanding in ${functional}`}
            </th>
            <th scope="col" className="text-right">
              {RETENTION_COLUMN_LABEL}
            </th>
          </tr>
        </thead>
        {ageing.customers.map((customer) => (
          <CustomerRows key={customer.customer_id} customer={customer} functional={functional} />
        ))}
        <tfoot>
          <tr data-testid="ageing-total">
            <th scope="row" colSpan={3}>
              {`Total (${functional})`}
            </th>
            <BucketCells totals={ageing.bucket_totals_functional_minor} code={functional} />
            <td />
            <td className="text-right font-semibold" data-testid="total-outstanding">
              <Amount minor={ageing.outstanding_functional_minor} code={functional} />
            </td>
            <td className="text-right font-semibold" data-testid="total-retention">
              <Amount minor={ageing.retention_held_functional_minor} code={functional} />
            </td>
          </tr>
        </tfoot>
      </table>
    </div>
  )
}

function AgeingCards({ ageing }: { ageing: DebtorAgeing }) {
  const link = useDocLink()
  const functional = ageing.functional_currency
  return (
    <div className="space-y-3">
      {ageing.customers.map((customer) => (
        <section key={customer.customer_id} aria-label={`${customer.customer_code} ageing`} className="panel space-y-2 p-3" data-testid="ageing-card">
          <h2 className="text-base">
            <Link to={link(`/ar/customers/${customer.customer_id}/statement`)} className="code">
              {customer.customer_code}
            </Link>{' '}
            {customer.customer_name}
          </h2>
          <ul className="space-y-2">
            {customer.rows.map((row) => (
              <li key={row.invoice_id} className="rounded-md border border-line p-2">
                <p className="font-semibold">
                  <Link to={link(`/ar/invoices/${row.invoice_id}`)} className="code">
                    {row.invoice_number}
                  </Link>
                </p>
                <dl className="mt-1 grid grid-cols-[max-content_1fr] gap-x-3 gap-y-1">
                  <dt className="meta">Due date</dt>
                  <dd className="num">{formatDate(row.due_date)}</dd>
                  <dt className="meta">Age</dt>
                  <dd>{BUCKET_LABEL[row.bucket]}</dd>
                  <dt className="meta">Outstanding</dt>
                  <dd className="text-right">
                    <Amount minor={row.outstanding_minor} code={row.currency_code} />
                  </dd>
                </dl>
              </li>
            ))}
          </ul>
          {/* Labels wrap, amounts keep their width: a long label (retention) must not push amounts off a 390 px card. */}
          <dl className="grid grid-cols-[minmax(0,1fr)_auto] gap-x-3 gap-y-1">
            {BUCKET_ORDER.map((bucket) => (
              <div key={bucket} className="contents">
                <dt className="meta">{BUCKET_LABEL[bucket]}</dt>
                <dd className="text-right">
                  <Amount minor={customer.bucket_totals_minor[bucket] ?? 0} code={customer.currency_code} />
                </dd>
              </div>
            ))}
            <dt className="font-semibold">Outstanding</dt>
            <dd className="text-right font-semibold">
              <Amount minor={customer.outstanding_minor} code={customer.currency_code} />
            </dd>
            <dt className="meta">{`Outstanding in ${functional}`}</dt>
            <dd className="text-right">
              <Amount minor={customer.outstanding_functional_minor} code={functional} />
            </dd>
            <dt className="meta">{RETENTION_COLUMN_LABEL}</dt>
            <dd className="text-right">
              <Amount minor={customer.retention_held_minor} code={customer.currency_code} />
            </dd>
          </dl>
        </section>
      ))}
      <section aria-label={`Total in ${functional}`} className="panel p-3" data-testid="ageing-total">
        <h2 className="text-base">{`Total (${functional})`}</h2>
        <dl className="mt-1 grid grid-cols-[minmax(0,1fr)_auto] gap-x-3 gap-y-1">
          {BUCKET_ORDER.map((bucket) => (
            <div key={bucket} className="contents">
              <dt className="meta">{BUCKET_LABEL[bucket]}</dt>
              <dd className="text-right">
                <Amount minor={ageing.bucket_totals_functional_minor[bucket] ?? 0} code={functional} />
              </dd>
            </div>
          ))}
          <dt className="font-semibold">Outstanding</dt>
          <dd className="text-right font-semibold" data-testid="total-outstanding">
            <Amount minor={ageing.outstanding_functional_minor} code={functional} />
          </dd>
          <dt className="meta">{RETENTION_COLUMN_LABEL}</dt>
          <dd className="text-right" data-testid="total-retention">
            <Amount minor={ageing.retention_held_functional_minor} code={functional} />
          </dd>
        </dl>
      </section>
    </div>
  )
}

function AgeingBody({ ageing }: { ageing: DebtorAgeing }) {
  const narrow = useIsNarrow()
  const invoices = ageing.customers.reduce((sum, customer) => sum + customer.rows.length, 0)
  useAnnouncement(`Debtor ageing as at ${ageing.as_at}: ${plural(ageing.customers.length, 'customer')}, ${plural(invoices, 'open invoice')}.`)
  if (ageing.customers.length === 0) {
    return <EmptyState title={`Nothing outstanding as at ${formatDate(ageing.as_at)}`}>There are no approved invoices with an amount outstanding at this date.</EmptyState>
  }
  return (
    <div className="space-y-3">
      <p className="meta">
        Each invoice is aged by days past its due date, from the amount due less receipts. Customer lines are in the customer's currency; the total is in {ageing.functional_currency}. Currencies are never added together.
      </p>
      {narrow ? <AgeingCards ageing={ageing} /> : <AgeingTable ageing={ageing} />}
      <p className="meta" data-testid="retention-note">
        {RETENTION_COLUMN_LABEL}. {ageing.retention_note}
      </p>
    </div>
  )
}

function AgeingLoader() {
  const company = useCompany()
  const [params, setParams] = useSearchParams()
  const asAtParam = params.get('as_at') ?? ''
  const valid = asAtParam !== '' && isIsoDate(asAtParam)
  const resource = useResource(`ageing:${company.id}:${valid ? asAtParam : 'default'}`, (signal) => arApi.ageing(company.id, valid ? asAtParam : undefined, signal))
  return (
    <div className="space-y-4">
      <ResourceView resource={resource} what="debtor ageing">
        {(ageing) => (
          <>
            <AsAtForm
              key={ageing.as_at}
              asAt={ageing.as_at}
              onApply={(next) =>
                setParams((previous) => {
                  const updated = new URLSearchParams(previous)
                  updated.set('as_at', next)
                  return updated
                })
              }
            />
            <AgeingBody ageing={ageing} />
          </>
        )}
      </ResourceView>
    </div>
  )
}

export function AgeingPage() {
  const company = useCompany()
  return (
    <>
      <PageHeader title="Debtor ageing">
        What customers of {company.legal_name} owe, by how long it is past due. Retention held is shown separately and is not aged.
      </PageHeader>
      <RequirePermission permission="ar.read" what="debtor ageing">
        <AgeingLoader />
      </RequirePermission>
    </>
  )
}
