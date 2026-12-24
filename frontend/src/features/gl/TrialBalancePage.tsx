import { useId, useState, type FormEvent } from 'react'
import { Link, useSearchParams } from 'react-router'
import { EmptyState, ResourceView } from '../../components/DataState'
import { AlertIcon, CheckIcon } from '../../components/icons'
import { PageHeader } from '../../components/PageHeader'
import { RequirePermission } from '../../components/RequirePermission'
import { useResource } from '../../hooks/useResource'
import { formatDate } from '../../services/format'
import { glApi } from '../../services/glApi'
import type { TrialBalance } from '../../types/gl'
import { describeImbalance } from './journalForm'
import { Money } from './GlUi'
import { ACCOUNT_TYPE_LABEL, useCurrencyFor, useGlCompany, useGlLink } from './glCommon'

function TrialBalanceResult({ tb, entity }: { tb: TrialBalance; entity: string }) {
  const link = useGlLink()
  const currency = useCurrencyFor()(tb.currency_code)
  const difference = tb.total_debit_minor - tb.total_credit_minor
  const balanced = difference === 0 && tb.is_balanced
  return (
    <section aria-label={`${entity} trial balance as at ${tb.as_at}`} className="space-y-3">
      <p
        role="status"
        data-testid="tb-balance"
        className={`flex items-center gap-2 font-semibold ${balanced ? 'text-ok-700' : 'text-danger-700'}`}
      >
        {balanced ? <CheckIcon className="size-5" /> : <AlertIcon className="size-5" />}
        {balanced
          ? 'Debits equal credits'
          : difference !== 0
            ? `Debits do not equal credits: difference ${describeImbalance(difference, currency)}`
            : 'Debits and credits are reported as not balanced'}
      </p>
      {tb.rows.length === 0 ? (
        <EmptyState title={`No balances in ${entity} as at ${formatDate(tb.as_at)}`}>
          Only posted journals count. Drafts, awaiting approval and rejected journals never reach the trial balance.
        </EmptyState>
      ) : (
        <div className="table-region" role="region" aria-label={`${entity} trial balance`} tabIndex={0}>
          <table className="table">
            <caption className="sr-only">{`${entity} trial balance as at ${formatDate(tb.as_at)}, in ${tb.currency_code}`}</caption>
            <thead>
              <tr>
                <th scope="col">Code</th>
                <th scope="col">Account</th>
                <th scope="col">Type</th>
                <th scope="col" className="text-right">
                  Debit
                </th>
                <th scope="col" className="text-right">
                  Credit
                </th>
              </tr>
            </thead>
            <tbody>
              {tb.rows.map((row) => (
                <tr key={row.account_id}>
                  <th scope="row" className="sticky-col">
                    <Link to={link('/gl/ledger', { account: row.code, to: tb.as_at })} className="code" aria-label={`${row.code}, open ledger`}>
                      {row.code}
                    </Link>
                  </th>
                  <td>{row.name}</td>
                  <td>{ACCOUNT_TYPE_LABEL[row.account_type] ?? row.account_type}</td>
                  <td className="text-right">{row.debit_minor > 0 ? <Money minor={row.debit_minor} currency={currency} /> : null}</td>
                  <td className="text-right">{row.credit_minor > 0 ? <Money minor={row.credit_minor} currency={currency} /> : null}</td>
                </tr>
              ))}
            </tbody>
            <tfoot>
              <tr data-testid="tb-totals">
                <th scope="row" colSpan={3} className="px-3 py-1.5 text-left font-semibold">
                  Totals
                </th>
                <td className="px-3 py-1.5 text-right font-semibold">
                  <Money minor={tb.total_debit_minor} currency={currency} />
                </td>
                <td className="px-3 py-1.5 text-right font-semibold">
                  <Money minor={tb.total_credit_minor} currency={currency} />
                </td>
              </tr>
            </tfoot>
          </table>
        </div>
      )}
    </section>
  )
}

function Controls({ asAt, includeZero }: { asAt: string; includeZero: boolean }) {
  const dateId = useId()
  const zeroId = useId()
  const [, setParams] = useSearchParams()
  const [draft, setDraft] = useState<string | null>(null)
  const dateValue = draft ?? asAt

  function setParam(key: string, value: string | null) {
    setParams((previous) => {
      const next = new URLSearchParams(previous)
      if (value === null || value === '') next.delete(key)
      else next.set(key, value)
      return next
    })
  }

  function apply(event: FormEvent) {
    event.preventDefault()
    if (draft !== null) setParam('as_at', draft)
    setDraft(null)
  }

  return (
    <form onSubmit={apply} className="panel flex flex-wrap items-end gap-3 p-3" aria-label="Trial balance options">
      <div>
        <label htmlFor={dateId} className="label">
          As at
        </label>
        <input id={dateId} type="date" className="field w-44" value={dateValue} onChange={(event) => setDraft(event.target.value)} />
      </div>
      <button type="submit" className="btn-secondary">
        Update
      </button>
      <div className="flex min-h-8 items-center gap-2 max-md:min-h-11">
        <input
          id={zeroId}
          type="checkbox"
          className="size-4"
          checked={includeZero}
          onChange={(event) => setParam('include_zero', event.target.checked ? 'true' : null)}
        />
        <label htmlFor={zeroId} className="text-sm">
          Include zero-balance accounts
        </label>
      </div>
    </form>
  )
}

function TrialBalanceBody() {
  const company = useGlCompany()
  const [params] = useSearchParams()
  const asAtParam = params.get('as_at') ?? ''
  const includeZero = params.get('include_zero') === 'true'
  const tb = useResource(`tb:${company.id}:${asAtParam}:${includeZero}`, (signal) =>
    glApi.trialBalance(company.id, asAtParam || undefined, includeZero, signal),
  )
  // With no date chosen the server uses the demonstration date and returns it as `as_at`.
  const shownDate = asAtParam !== '' ? asAtParam : (tb.data?.as_at ?? '')
  return (
    <div className="space-y-4">
      <Controls key={shownDate} asAt={shownDate} includeZero={includeZero} />
      <ResourceView resource={tb} what="the trial balance">
        {(data) => <TrialBalanceResult tb={data} entity={company.code} />}
      </ResourceView>
    </div>
  )
}

export function TrialBalancePage() {
  const company = useGlCompany()
  return (
    <>
      <PageHeader title="Trial balance">
        {company.code} balances in {company.functional_currency.code}, built from posted ledger entries only.
      </PageHeader>
      <RequirePermission permission="gl.ledger.read" what="the trial balance">
        <TrialBalanceBody />
      </RequirePermission>
    </>
  )
}
