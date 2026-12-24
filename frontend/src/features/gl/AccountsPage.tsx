import { useId, useMemo, useState } from 'react'
import { Link } from 'react-router'
import { EmptyState, ResourceView } from '../../components/DataState'
import { CheckIcon, LockIcon } from '../../components/icons'
import { PageHeader } from '../../components/PageHeader'
import { RequirePermission } from '../../components/RequirePermission'
import { useAnnouncement } from '../../hooks/useAnnouncer'
import { useResource } from '../../hooks/useResource'
import { plural } from '../../services/format'
import { glApi } from '../../services/glApi'
import type { Account } from '../../types/gl'
import { ACCOUNT_TYPE_LABEL, useGlCompany, useGlLink } from './glCommon'

const SIDE_LABEL = { Dr: 'Debit', Cr: 'Credit', either: 'Either' } as const

function AccountsTable({ accounts }: { accounts: Account[] }) {
  const searchId = useId()
  const typeId = useId()
  const link = useGlLink()
  const [query, setQuery] = useState('')
  const [type, setType] = useState('')
  const types = useMemo(() => Array.from(new Set(accounts.map((account) => account.account_type))), [accounts])
  const rows = useMemo(() => {
    const needle = query.trim().toLowerCase()
    return accounts.filter(
      (account) =>
        (type === '' || account.account_type === type) &&
        (needle === '' || `${account.code} ${account.name}`.toLowerCase().includes(needle)),
    )
  }, [accounts, query, type])
  const summary = `Showing ${plural(rows.length, 'account')} of ${accounts.length}.`
  useAnnouncement(summary)

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-end gap-3">
        <div>
          <label htmlFor={searchId} className="label">
            Search accounts
          </label>
          <input
            id={searchId}
            type="search"
            className="field w-64"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            placeholder="Code or name"
          />
        </div>
        <div>
          <label htmlFor={typeId} className="label">
            Account type
          </label>
          <select id={typeId} className="field w-48" value={type} onChange={(event) => setType(event.target.value)}>
            <option value="">All types</option>
            {types.map((value) => (
              <option key={value} value={value}>
                {ACCOUNT_TYPE_LABEL[value] ?? value}
              </option>
            ))}
          </select>
        </div>
        <p className="meta pb-2" data-testid="account-count">
          {summary}
        </p>
      </div>
      {rows.length === 0 ? (
        <EmptyState title="No accounts match">Change the search or the account type.</EmptyState>
      ) : (
        <div className="table-region" role="region" aria-label="Chart of accounts" tabIndex={0}>
          <table className="table">
            <caption className="sr-only">Chart of accounts, group-wide</caption>
            <thead>
              <tr>
                <th scope="col">Code</th>
                <th scope="col">Name</th>
                <th scope="col">Type</th>
                <th scope="col">Normal side</th>
                <th scope="col">Control account</th>
                <th scope="col">Status</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((account) => (
                <tr key={account.id}>
                  <th scope="row" className="sticky-col">
                    <Link to={link('/gl/ledger', { account: account.code })} className="code">
                      {account.code}
                    </Link>
                  </th>
                  <td>
                    {account.name}
                    {account.is_contra ? <span className="meta"> (contra)</span> : null}
                  </td>
                  <td>{ACCOUNT_TYPE_LABEL[account.account_type] ?? account.account_type}</td>
                  <td>{SIDE_LABEL[account.normal_side]}</td>
                  <td>{account.control_type ? `${account.control_type === 'customer' ? 'Customer' : 'Supplier'} control` : 'No'}</td>
                  <td>
                    {account.is_active ? (
                      <span className="status status-open">
                        <CheckIcon />
                        Active
                      </span>
                    ) : (
                      <span className="status status-closed">
                        <LockIcon />
                        Inactive
                      </span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}

function AccountsBody() {
  const accounts = useResource('accounts:all', (signal) => glApi.accounts(true, signal))
  return (
    <ResourceView resource={accounts} what="the chart of accounts">
      {(data) => <AccountsTable accounts={data} />}
    </ResourceView>
  )
}

export function AccountsPage() {
  const company = useGlCompany()
  return (
    <>
      <PageHeader title="Chart of accounts">
        One group-wide chart, used by {company.code} and every other entity. It is read-only in the app; account maintenance is not built yet.
      </PageHeader>
      <RequirePermission permission="gl.accounts.read" what="the chart of accounts">
        <AccountsBody />
      </RequirePermission>
    </>
  )
}
