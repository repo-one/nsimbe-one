import { PageHeader } from '../../components/PageHeader'
import { EmptyState, ResourceView } from '../../components/DataState'
import { RequirePermission } from '../../components/RequirePermission'
import { useResource } from '../../hooks/useResource'
import { expensesApi } from '../../services/expensesApi'
import { formatDate } from '../../services/format'
import { useMoneyText } from '../treasury/treasuryCommon'
import { DateInput } from '../treasury/treasuryUi'
import { Figure, type RowColumn } from '../bank/bankUi'
import { useCompany } from '../documents/documentCommon'
import { Amount } from '../documents/DocumentUi'
import { useAsAt } from '../projects/projectsCommon'
import { AsAtLine, RowList, Statement } from '../projects/projectsUi'
import type { BalanceRow, Balances } from '../../types/workforce'
import { differenceWords } from './expensesLogic'

function BalancesBody({ data }: { data: Balances }) {
  const code = data.currency_code
  const text = useMoneyText()
  const money = (minor: number) => text(minor, code)
  const columns: RowColumn<BalanceRow>[] = [
    {
      key: 'employee',
      header: 'Employee',
      rowHeader: true,
      cell: (row) => (row.employee_number ? <><span className="code">{row.employee_number}</span> {row.employee_name}</> : <span>Not tied to an employee</span>),
    },
    { key: 'claimed', header: 'Claimed (posted)', align: 'right', cell: (row) => <Amount minor={row.claimed_minor} code={code} /> },
    { key: 'reimbursed', header: 'Reimbursed', align: 'right', cell: (row) => <Amount minor={row.reimbursed_minor} code={code} /> },
    { key: 'subledger', header: 'Expense sub-ledger', align: 'right', cell: (row) => <Amount minor={row.subledger_minor} code={code} /> },
    { key: 'ledger', header: `Ledger ${data.account}`, align: 'right', cell: (row) => <Amount minor={row.ledger_minor} code={code} /> },
    { key: 'difference', header: 'Difference', align: 'right', cell: (row) => differenceWords(row.difference_minor, money) },
  ]
  return (
    <div className="space-y-4">
      <AsAtLine asAt={data.as_at} currency={code} />
      <dl aria-label="2240 reconciliation" className="panel p-4" data-testid="balances-summary">
        <Figure term="Expense sub-ledger total (owed to employees)" testId="exp-balance-subledger" strong>
          <Amount minor={data.subledger_total_minor} code={code} />
        </Figure>
        <Figure term={`Ledger balance of ${data.account} Employee expenses payable`} testId="exp-balance-ledger" strong>
          <Amount minor={data.ledger_total_minor} code={code} />
        </Figure>
        <Figure term="Difference" testId="exp-balance-difference" strong>
          {differenceWords(data.difference_total_minor, money)}
        </Figure>
      </dl>
      {data.difference_total_minor === 0 ? (
        <Statement tone="info" testId="balances-agree">
          The expense sub-ledger agrees to account {data.account} at {formatDate(data.as_at)}.
        </Statement>
      ) : (
        <Statement testId="balances-differ">The expense sub-ledger does not agree to account {data.account}. The difference above is not explained and needs investigating.</Statement>
      )}
      {data.rows.length === 0 ? (
        <EmptyState title="Nothing is owed to employees">No expense claim has been posted up to {formatDate(data.as_at)}.</EmptyState>
      ) : (
        <RowList label="Employee expenses payable by employee" rows={data.rows} columns={columns} rowKey={(row) => row.employee_number ?? 'none'} testId="balances-rows" />
      )}
      <p className="meta" data-testid="balances-note">
        {data.note} Positive means owed to the employee.
      </p>
    </div>
  )
}

function BalancesLoader({ asAt }: { asAt: string }) {
  const company = useCompany()
  const resource = useResource(`exp-balances:${company.id}:${asAt}`, (signal) => expensesApi.balances(company.id, asAt, signal))
  return (
    <ResourceView resource={resource} what="the expense balances" rows={5}>
      {(data) => <BalancesBody data={data} />}
    </ResourceView>
  )
}

export function BalancesPage() {
  const asAt = useAsAt()
  return (
    <>
      <PageHeader title="Employee expenses payable">The expense sub-ledger by employee against the ledger balance of account 2240, with the difference shown.</PageHeader>
      <RequirePermission permission="expenses.read" what="the employee expenses payable reconciliation">
        <div className="space-y-4">
          <DateInput label="As at" field={asAt} />
          <BalancesLoader asAt={asAt.valid} />
        </div>
      </RequirePermission>
    </>
  )
}
