import { useEntity } from '../../app/entity-context'
import { EmptyState, ResourceView, RestrictedState } from '../../components/DataState'
import { PageHeader } from '../../components/PageHeader'
import { RequirePermission } from '../../components/RequirePermission'
import { useMe } from '../../app/session-context'
import { useResource } from '../../hooks/useResource'
import { treasuryApi } from '../../services/treasuryApi'
import { formatDate } from '../../services/format'
import type { CashAccount, CashCompany, CashPosition } from '../../types/treasury'
import { Amount, Note } from '../documents/DocumentUi'
import { RowList, type RowColumn } from '../bank/bankUi'
import { TODAY, useDateField } from './treasuryCommon'
import { Balance, DateInput, SyntheticNote } from './treasuryUi'

function accountColumns(): RowColumn<CashAccount>[] {
  return [
    {
      key: 'account',
      header: 'Bank account',
      rowHeader: true,
      cell: (row) => (
        <>
          <span className="code">{row.bank_account.code}</span> {row.bank_account.name}
          <br />
          <span className="meta">
            Ledger account <span className="code">{row.bank_account.gl_account_code}</span>
          </span>
        </>
      ),
    },
    { key: 'currency', header: 'Currency', cell: (row) => row.bank_account.currency_code },
    { key: 'balance', header: 'Balance in the account currency', align: 'right', cell: (row) => <Balance minor={row.balance_minor} code={row.bank_account.currency_code} /> },
  ]
}

function CompanyCashPanel({ cash, groupCurrency }: { cash: CashCompany; groupCurrency: string | null }) {
  const code = cash.functional_currency
  const columns: RowColumn<CashAccount>[] = [
    ...accountColumns(),
    { key: 'carrying', header: `Carrying amount (${code})`, align: 'right', cell: (row) => <Balance minor={row.carrying_minor} code={code} /> },
    {
      key: 'statement',
      header: 'Latest statement closing',
      align: 'right',
      cell: (row) =>
        row.latest_statement_closing_minor === null ? (
          <span className="meta">No statement imported</span>
        ) : (
          <>
            <Balance minor={row.latest_statement_closing_minor} code={row.bank_account.currency_code} />
            <br />
            <span className="meta num">{row.latest_statement_date ? formatDate(row.latest_statement_date) : ''}</span>
          </>
        ),
    },
    { key: 'reconciled', header: 'Last reconciled to', cell: (row) => (row.last_reconciled_period_end ? <span className="num whitespace-nowrap">{formatDate(row.last_reconciled_period_end)}</span> : <span className="meta">Not yet reconciled</span>) },
  ]
  const headingId = `cash-${cash.company.code}`
  return (
    <section aria-labelledby={headingId} className="space-y-2" data-testid={`cash-company-${cash.company.code}`}>
      <h2 id={headingId}>
        {cash.company.code} - {cash.company.short_name} ({code})
      </h2>
      {cash.accounts.length === 0 ? (
        <EmptyState title={`No bank accounts in ${cash.company.code}`}>Bank accounts that are set up are listed here with their balances.</EmptyState>
      ) : (
        <RowList label={`${cash.company.code} bank accounts`} rows={cash.accounts} columns={columns} rowKey={(row) => row.bank_account.id} />
      )}
      <p className="font-semibold" data-testid={`cash-total-${cash.company.code}`}>
        Total carrying amount in {code}: <Amount minor={cash.total_functional_minor} code={code} />
        {groupCurrency && cash.total_group_minor !== null && cash.rate_to_group ? (
          <span className="meta font-normal">
            {' '}
            (<Amount minor={cash.total_group_minor} code={groupCurrency} /> at <span className="num">{cash.rate_to_group}</span>)
          </span>
        ) : null}
      </p>
    </section>
  )
}

function GroupSummary({ position }: { position: CashPosition }) {
  const code = position.group_currency
  return (
    <section aria-labelledby="group-total-heading" className="panel p-4" data-testid="group-total">
      <h2 id="group-total-heading">Group total in {code}</h2>
      {position.group_total_minor !== null ? (
        <p className="mt-1 text-lg font-semibold">
          <Amount minor={position.group_total_minor} code={code} />
        </p>
      ) : (
        <div className="mt-1 space-y-1">
          <p className="font-semibold">A group total cannot be shown.</p>
          <p className="meta">A group total needs a rate for every currency on the as-at date. These rates are missing:</p>
          <ul className="list-disc pl-5" aria-label="Missing rates">
            {position.missing_rates.map((pair) => (
              <li key={pair}>{pair}</li>
            ))}
          </ul>
        </div>
      )}
    </section>
  )
}

function CashBody({ position }: { position: CashPosition }) {
  const group = position.scope === 'group'
  if (position.companies.length === 0) return <EmptyState title="No bank accounts to show">There are no entities with bank accounts for you here.</EmptyState>
  return (
    <div className="space-y-5">
      {group ? <GroupSummary position={position} /> : null}
      {position.companies.map((cash) => (
        <CompanyCashPanel key={cash.company.id} cash={cash} groupCurrency={group ? position.group_currency : null} />
      ))}
    </div>
  )
}

function CashLoader({ companyId }: { companyId: number | null }) {
  const asAt = useDateField(TODAY())
  const resource = useResource(`cash:${companyId ?? 'group'}:${asAt.valid}`, (signal) => treasuryApi.cashPosition(asAt.valid, companyId, signal))
  return (
    <div className="space-y-4">
      <DateInput label="As at" field={asAt} />
      <ResourceView resource={resource} what="the cash position">
        {(position) => <CashBody position={position} />}
      </ResourceView>
    </div>
  )
}

export function CashPositionPage() {
  const { company, isGroup } = useEntity()
  const me = useMe()
  return (
    <>
      <PageHeader title="Cash position">
        {isGroup
          ? 'Every bank account of every entity you can see, each in its own currency, with the carrying amount in the entity’s functional currency. A group total is shown only when every rate it needs exists for the as-at date.'
          : `Every bank account of ${company?.legal_name ?? 'the entity'}: its balance in the account’s currency, its carrying amount in the functional currency, the latest statement and the last reconciliation.`}
      </PageHeader>
      <SyntheticNote />
      <Note tone="info">Balances come from the ledger, so a revaluation changes the carrying amount of a foreign account but not its balance.</Note>
      {isGroup ? (
        me.permissions.includes('fx.read') ? (
          <CashLoader companyId={null} />
        ) : (
          <RestrictedState what="the group cash position" permission="fx.read" />
        )
      ) : (
        <RequirePermission permission="fx.read" what="the cash position">
          <CashLoader companyId={company?.id ?? null} />
        </RequirePermission>
      )}
    </>
  )
}
