import { useId, useState, type FormEvent } from 'react'
import { Link, useSearchParams } from 'react-router'
import { EmptyState, ResourceView } from '../../components/DataState'
import { PageHeader } from '../../components/PageHeader'
import { RequirePermission } from '../../components/RequirePermission'
import { useResource } from '../../hooks/useResource'
import { formatDate, plural } from '../../services/format'
import { glApi } from '../../services/glApi'
import type { Account, AccountLedger } from '../../types/gl'
import { Money } from './GlUi'
import { formatBalance, useCurrencyFor, useGlCompany, useGlLink } from './glCommon'

function LedgerResult({ ledger, entity }: { ledger: AccountLedger; entity: string }) {
  const link = useGlLink()
  const currency = useCurrencyFor()(ledger.currency_code)
  const range =
    ledger.date_from || ledger.date_to
      ? `${ledger.date_from ? formatDate(ledger.date_from) : 'the start'} to ${ledger.date_to ? formatDate(ledger.date_to) : 'the latest entry'}`
      : 'all dates'
  return (
    <section aria-label={`Ledger of ${ledger.account.code}`} className="space-y-3">
      <h2>
        <span className="code">{ledger.account.code}</span> {ledger.account.name}
      </h2>
      <p className="meta">
        {entity}, {range}. Balances are Dr positive, Cr negative.
      </p>
      <dl className="flex flex-wrap gap-x-8 gap-y-2">
        <div>
          <dt className="meta">Opening balance</dt>
          <dd className="num font-semibold">{formatBalance(ledger.opening_balance_minor, currency)}</dd>
        </div>
        <div>
          <dt className="meta">Closing balance</dt>
          <dd className="num font-semibold">{formatBalance(ledger.closing_balance_minor, currency)}</dd>
        </div>
      </dl>
      {ledger.entries.length === 0 ? (
        <EmptyState title="No posted entries">Only posted journals reach the ledger. Drafts and rejected journals never do.</EmptyState>
      ) : (
        <div className="table-region" role="region" aria-label={`Ledger entries for ${ledger.account.code}`} tabIndex={0}>
          <table className="table">
            <caption className="sr-only">{`${plural(ledger.entries.length, 'entry', 'entries')} for account ${ledger.account.code}`}</caption>
            <thead>
              <tr>
                <th scope="col">GL date</th>
                <th scope="col">Journal</th>
                <th scope="col">Description</th>
                <th scope="col">Project</th>
                <th scope="col">Reference</th>
                <th scope="col">Bank ref</th>
                <th scope="col" className="text-right">
                  Debit
                </th>
                <th scope="col" className="text-right">
                  Credit
                </th>
                <th scope="col" className="text-right">
                  Running balance
                </th>
              </tr>
            </thead>
            <tbody>
              {ledger.entries.map((entry) => (
                <tr key={entry.id}>
                  <td className="num whitespace-nowrap">{formatDate(entry.gl_date)}</td>
                  <td>
                    <Link to={link(`/gl/journals/${entry.journal_id}`)} className="code">
                      {entry.journal_number ?? `Journal ${entry.journal_id}`}
                    </Link>
                    <span className="meta"> line {entry.line_number}</span>
                  </td>
                  <td className="min-w-40">{entry.description ?? ''}</td>
                  <td>{entry.project_code ?? ''}</td>
                  <td>{entry.reference ?? ''}</td>
                  <td className="code">{entry.bank_ref ?? ''}</td>
                  <td className="text-right">{entry.debit_minor > 0 ? <Money minor={entry.debit_minor} currency={currency} /> : null}</td>
                  <td className="text-right">{entry.credit_minor > 0 ? <Money minor={entry.credit_minor} currency={currency} /> : null}</td>
                  <td className="num text-right whitespace-nowrap">{formatBalance(entry.running_balance_minor, currency)}</td>
                </tr>
              ))}
            </tbody>
            <tfoot>
              <tr>
                <th scope="row" colSpan={6} className="px-3 py-1.5 text-left font-semibold">
                  Totals
                </th>
                <td className="px-3 py-1.5 text-right font-semibold">
                  <Money minor={ledger.total_debit_minor} currency={currency} />
                </td>
                <td className="px-3 py-1.5 text-right font-semibold">
                  <Money minor={ledger.total_credit_minor} currency={currency} />
                </td>
                <td className="num px-3 py-1.5 text-right font-semibold whitespace-nowrap">
                  {formatBalance(ledger.closing_balance_minor, currency)}
                </td>
              </tr>
            </tfoot>
          </table>
        </div>
      )}
    </section>
  )
}

function LedgerView({ accountCode, from, to }: { accountCode: string; from: string; to: string }) {
  const company = useGlCompany()
  const ledger = useResource(`ledger:${company.id}:${accountCode}:${from}:${to}`, (signal) =>
    glApi.ledger(company.id, accountCode, from || undefined, to || undefined, signal),
  )
  return (
    <ResourceView resource={ledger} what={`the ledger of ${accountCode}`}>
      {(data) => <LedgerResult ledger={data} entity={company.code} />}
    </ResourceView>
  )
}

function LedgerControls({ accounts }: { accounts: Account[] }) {
  const accountId = useId()
  const fromId = useId()
  const toId = useId()
  const [params, setParams] = useSearchParams()
  const [account, setAccount] = useState(params.get('account') ?? '')
  const [from, setFrom] = useState(params.get('from') ?? '')
  const [to, setTo] = useState(params.get('to') ?? '')
  const applied = { account: params.get('account') ?? '', from: params.get('from') ?? '', to: params.get('to') ?? '' }

  function apply(event: FormEvent) {
    event.preventDefault()
    setParams((previous) => {
      const next = new URLSearchParams(previous)
      for (const [key, value] of [['account', account], ['from', from], ['to', to]] as const) {
        if (value === '') next.delete(key)
        else next.set(key, value)
      }
      return next
    })
  }

  return (
    <div className="space-y-4">
      <form onSubmit={apply} className="panel flex flex-wrap items-end gap-3 p-3" aria-label="Ledger selection">
        <div>
          <label htmlFor={accountId} className="label">
            Account
          </label>
          <select id={accountId} className="field w-72" value={account} onChange={(event) => setAccount(event.target.value)}>
            <option value="">Choose an account</option>
            {accounts.map((entry) => (
              <option key={entry.id} value={entry.code}>
                {entry.code} - {entry.name}
              </option>
            ))}
          </select>
        </div>
        <div>
          <label htmlFor={fromId} className="label">
            From
          </label>
          <input id={fromId} type="date" className="field w-44" value={from} onChange={(event) => setFrom(event.target.value)} />
        </div>
        <div>
          <label htmlFor={toId} className="label">
            To
          </label>
          <input id={toId} type="date" className="field w-44" value={to} onChange={(event) => setTo(event.target.value)} />
        </div>
        <button type="submit" className="btn-primary">
          Show ledger
        </button>
      </form>
      {applied.account === '' ? (
        <EmptyState title="Choose an account">Pick an account and optionally a date range to see its ledger.</EmptyState>
      ) : (
        <LedgerView accountCode={applied.account} from={applied.from} to={applied.to} />
      )}
    </div>
  )
}

function LedgerBody() {
  const accounts = useResource('accounts:active', (signal) => glApi.accounts(false, signal))
  return (
    <ResourceView resource={accounts} what="accounts">
      {(data) => <LedgerControls accounts={data} />}
    </ResourceView>
  )
}

export function LedgerPage() {
  const company = useGlCompany()
  return (
    <>
      <PageHeader title="Ledger">Posted entries of one account in {company.code}, with opening, running and closing balances.</PageHeader>
      <RequirePermission permission="gl.ledger.read" what="the ledger">
        <LedgerBody />
      </RequirePermission>
    </>
  )
}
