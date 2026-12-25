import { useId, useState, type FormEvent } from 'react'
import { Link, useParams, useSearchParams } from 'react-router'
import { EmptyState, ResourceView } from '../../components/DataState'
import { PageHeader } from '../../components/PageHeader'
import { RequirePermission } from '../../components/RequirePermission'
import { useAnnouncement } from '../../hooks/useAnnouncer'
import { useIsNarrow } from '../../hooks/useIsNarrow'
import { useResource } from '../../hooks/useResource'
import { arApi } from '../../services/arApi'
import { isIsoDate } from '../../services/dates'
import { formatDate } from '../../services/format'
import type { Customer, CustomerStatement, StatementEntry } from '../../types/ar'
import { useDocLink } from '../documents/documentCommon'
import { Amount, BackLink, DetailList, DetailShell, Field } from '../documents/DocumentUi'
import { FormField } from '../documents/FormKit'

const KIND_LABEL: Record<StatementEntry['kind'], string> = { invoice: 'Invoice', receipt: 'Receipt' }

function entryPath(entry: StatementEntry): string {
  return entry.kind === 'invoice' ? `/ar/invoices/${entry.document_id}` : `/ar/receipts/${entry.document_id}`
}

function RangeForm({ from, to, onApply }: { from: string; to: string; onApply: (from: string, to: string) => void }) {
  const base = useId()
  const [draft, setDraft] = useState({ from, to })
  const [error, setError] = useState<string | null>(null)
  function submit(event: FormEvent) {
    event.preventDefault()
    if (!isIsoDate(draft.from) || !isIsoDate(draft.to)) return setError('Enter both dates.')
    if (draft.from > draft.to) return setError('The start date cannot be after the end date.')
    setError(null)
    onApply(draft.from, draft.to)
  }
  return (
    <form onSubmit={submit} noValidate aria-label="Statement dates" className="flex flex-wrap items-start gap-3">
      <FormField id={`${base}-from`} label="From" required error={error ?? undefined}>
        {(props) => <input {...props} type="date" className="field w-44" value={draft.from} onChange={(event) => setDraft((current) => ({ ...current, from: event.target.value }))} />}
      </FormField>
      <FormField id={`${base}-to`} label="To" required>
        {(props) => <input {...props} type="date" className="field w-44" value={draft.to} onChange={(event) => setDraft((current) => ({ ...current, to: event.target.value }))} />}
      </FormField>
      <button type="submit" className="btn-secondary mt-6">
        Show statement
      </button>
    </form>
  )
}

function StatementBody({ statement }: { statement: CustomerStatement }) {
  const link = useDocLink()
  const narrow = useIsNarrow()
  const code = statement.currency_code
  useAnnouncement(`Statement for ${statement.customer_code} from ${statement.date_from} to ${statement.date_to}: ${statement.entries.length} entries.`)
  return (
    <div className="space-y-4">
      <section aria-labelledby="statement-summary" className="panel p-4 max-md:p-3">
        <h2 id="statement-summary">
          {statement.customer_code} {statement.customer_name}
        </h2>
        <DetailList>
          <Field term="Period">
            <span className="num">
              {formatDate(statement.date_from)} to {formatDate(statement.date_to)}
            </span>
          </Field>
          <Field term="Currency">{code}</Field>
          <Field term="Opening balance">
            <span data-testid="opening-balance">
              <Amount minor={statement.opening_balance_minor} code={code} />
            </span>
          </Field>
          <Field term="Closing balance">
            <span data-testid="closing-balance">
              <Amount minor={statement.closing_balance_minor} code={code} />
            </span>
          </Field>
          <Field term="Retention held (not part of the balance)">
            <span data-testid="statement-retention">
              <Amount minor={statement.retention_held_minor} code={code} />
            </span>
          </Field>
        </DetailList>
        <p className="meta mt-2">Invoices are debited at the amount due (gross less retention); receipts are credited. Retention falls due on the certificate.</p>
      </section>

      <section aria-labelledby="statement-entries" className="space-y-2">
        <h2 id="statement-entries">Invoices and receipts</h2>
        {statement.entries.length === 0 ? (
          <EmptyState title="No invoices or receipts in this period">The balance stays at the opening balance.</EmptyState>
        ) : narrow ? (
          <ul className="space-y-2" aria-label="Statement entries">
            <li className="panel p-3">
              <p className="font-semibold">Opening balance</p>
              <p className="text-right">
                <Amount minor={statement.opening_balance_minor} code={code} />
              </p>
            </li>
            {statement.entries.map((entry) => (
              <li key={`${entry.kind}-${entry.document_id}`} className="panel p-3" data-testid="statement-card">
                <p className="font-semibold">
                  {KIND_LABEL[entry.kind]}{' '}
                  <Link to={link(entryPath(entry))} className="code">
                    {entry.number}
                  </Link>
                </p>
                <dl className="mt-2 grid grid-cols-[max-content_1fr] gap-x-3 gap-y-1">
                  <dt className="meta">Date</dt>
                  <dd className="num">{formatDate(entry.entry_date)}</dd>
                  {entry.description || entry.reference ? (
                    <>
                      <dt className="meta">Details</dt>
                      <dd>{[entry.description, entry.reference].filter(Boolean).join(' / ')}</dd>
                    </>
                  ) : null}
                  {entry.debit_minor > 0 ? (
                    <>
                      <dt className="meta">Debit</dt>
                      <dd className="text-right">
                        <Amount minor={entry.debit_minor} code={code} />
                      </dd>
                    </>
                  ) : null}
                  {entry.credit_minor > 0 ? (
                    <>
                      <dt className="meta">Credit</dt>
                      <dd className="text-right">
                        <Amount minor={entry.credit_minor} code={code} />
                      </dd>
                    </>
                  ) : null}
                  <dt className="meta">Balance</dt>
                  <dd className="text-right font-semibold">
                    <Amount minor={entry.balance_minor} code={code} />
                  </dd>
                </dl>
              </li>
            ))}
            <li className="panel p-3">
              <p className="font-semibold">Closing balance</p>
              <p className="text-right font-semibold">
                <Amount minor={statement.closing_balance_minor} code={code} />
              </p>
            </li>
          </ul>
        ) : (
          <div className="table-region" role="region" aria-label="Statement entries" tabIndex={0}>
            <table className="table">
              <caption className="sr-only">
                Statement of {statement.customer_code} from {statement.date_from} to {statement.date_to}, with a running balance
              </caption>
              <thead>
                <tr>
                  <th scope="col">Date</th>
                  <th scope="col">Type</th>
                  <th scope="col">Number</th>
                  <th scope="col">Details</th>
                  <th scope="col" className="text-right">
                    Debit
                  </th>
                  <th scope="col" className="text-right">
                    Credit
                  </th>
                  <th scope="col" className="text-right">
                    Balance
                  </th>
                </tr>
              </thead>
              <tbody>
                <tr data-testid="statement-opening">
                  <th scope="row" colSpan={6}>
                    Opening balance
                  </th>
                  <td className="text-right">
                    <Amount minor={statement.opening_balance_minor} code={code} />
                  </td>
                </tr>
                {statement.entries.map((entry) => (
                  <tr key={`${entry.kind}-${entry.document_id}`} data-testid="statement-row">
                    <td className="num whitespace-nowrap">{formatDate(entry.entry_date)}</td>
                    <td>{KIND_LABEL[entry.kind]}</td>
                    <th scope="row">
                      <Link to={link(entryPath(entry))} className="code">
                        {entry.number}
                      </Link>
                    </th>
                    <td>{[entry.description, entry.reference].filter(Boolean).join(' / ')}</td>
                    <td className="text-right">{entry.debit_minor > 0 ? <Amount minor={entry.debit_minor} code={code} /> : ''}</td>
                    <td className="text-right">{entry.credit_minor > 0 ? <Amount minor={entry.credit_minor} code={code} /> : ''}</td>
                    <td className="text-right">
                      <Amount minor={entry.balance_minor} code={code} />
                    </td>
                  </tr>
                ))}
              </tbody>
              <tfoot>
                <tr data-testid="statement-closing">
                  <th scope="row" colSpan={6}>
                    Closing balance
                  </th>
                  <td className="text-right font-semibold">
                    <Amount minor={statement.closing_balance_minor} code={code} />
                  </td>
                </tr>
              </tfoot>
            </table>
          </div>
        )}
      </section>
    </div>
  )
}

function StatementLoader({ customer }: { customer: Customer }) {
  const [params, setParams] = useSearchParams()
  const from = params.get('date_from') ?? ''
  const to = params.get('date_to') ?? ''
  const valid = (value: string) => value === '' || isIsoDate(value)
  const resource = useResource(`statement:${customer.id}:${from}:${to}`, (signal) =>
    arApi.statement(customer.id, from === '' || !valid(from) ? undefined : from, to === '' || !valid(to) ? undefined : to, signal),
  )
  return (
    <div className="space-y-4">
      <ResourceView resource={resource} what="the statement">
        {(statement) => (
          <>
            <RangeForm
              key={`${statement.date_from}:${statement.date_to}`}
              from={statement.date_from}
              to={statement.date_to}
              onApply={(nextFrom, nextTo) =>
                setParams((previous) => {
                  const next = new URLSearchParams(previous)
                  next.set('date_from', nextFrom)
                  next.set('date_to', nextTo)
                  return next
                })
              }
            />
            <StatementBody statement={statement} />
          </>
        )}
      </ResourceView>
    </div>
  )
}

export function StatementPage() {
  const params = useParams()
  const id = Number(params.id)
  const link = useDocLink()
  return (
    <>
      <PageHeader title="Customer statement">
        <BackLink to={link(`/ar/customers/${id}`)}>Back to the customer</BackLink>
      </PageHeader>
      <RequirePermission permission="ar.read" what="customer statements">
        {Number.isInteger(id) && id > 0 ? (
          <DetailShell key={id} id={id} what="customer" load={(value, signal) => arApi.customer(value, signal)}>
            {(customer) => <StatementLoader customer={customer} />}
          </DetailShell>
        ) : (
          <EmptyState title="Customer not found">There is no customer at this address.</EmptyState>
        )}
      </RequirePermission>
    </>
  )
}
