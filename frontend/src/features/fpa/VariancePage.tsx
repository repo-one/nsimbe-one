import { useId, useState, type ReactNode } from 'react'
import { useCan } from '../../app/permissions'
import { EmptyState, ResourceView } from '../../components/DataState'
import { PageHeader } from '../../components/PageHeader'
import { RequirePermission } from '../../components/RequirePermission'
import { useAnnouncement } from '../../hooks/useAnnouncer'
import { useResource } from '../../hooks/useResource'
import { fpaApi } from '../../services/fpaApi'
import { exportUrl } from '../../services/reportsApi'
import type { BudgetHeader, BudgetVarianceResult, VarianceCell } from '../../types/fpa'
import type { DrillRequest } from '../../types/reporting'
import type { RowColumn } from '../bank/bankUi'
import { useCompany, useDocLink } from '../documents/documentCommon'
import { GuardedLink } from '../documents/DocumentUi'
import { RowList } from '../projects/projectsUi'
import { DrillPanel } from '../reporting/DrillPanel'
import { fiscalYearOf, useUrlChoice, useUrlFlag } from '../reporting/reportingCommon'
import { Controls, ExportLink, HonestyNotes, Money, Toggle } from '../reporting/reportingUi'
import { fiscalYearLabel, monthEnd, monthsOfYear, monthStart, NATURE_LABEL, NOT_BUILT, P_BUDGETS_READ, P_LEDGER_READ, P_REPORTS_READ, shortMonth } from './fpaCommon'
import { PctText, VarianceBadge } from './fpaUi'

interface Row {
  key: string
  label: string
  cell: VarianceCell
  line?: { code: string; drillable: boolean }
  account?: { code: string; nature: string }
}

function Select({ label, value, onChange, children, testId }: { label: string; value: string; onChange: (value: string) => void; children: ReactNode; testId?: string }) {
  const id = useId()
  return (
    <div>
      <label htmlFor={id} className="label">
        {label}
      </label>
      <select id={id} className="field w-52 max-md:w-full" value={value} data-testid={testId} onChange={(event) => onChange(event.target.value)}>
        {children}
      </select>
    </div>
  )
}

function VarianceBody({ data, basis, companyId }: { data: BudgetVarianceResult; basis: 'range' | 'ytd'; companyId: number }) {
  const can = useCan()
  const link = useDocLink()
  const [drill, setDrill] = useState<{ request: DrillRequest; label: string } | null>(null)
  const code = data.currency_code
  const ytd = basis === 'ytd'
  const pick = (cell: { month: VarianceCell; ytd: VarianceCell }) => (ytd ? cell.ytd : cell.month)
  const canDrill = data.allowed_actions.includes('drill') && can(P_REPORTS_READ)
  const from = ytd ? data.ytd_from : data.date_from

  const lineRows: Row[] = [
    ...data.lines.map((line) => ({ key: line.line_code, label: line.label, cell: pick(line), line: { code: line.line_code, drillable: line.line_type !== 'fixed' } })),
    { key: 'profit', label: 'Profit', cell: pick(data.profit) },
  ]
  const accountRows: Row[] = data.accounts.map((account) => ({ key: account.account_code, label: `${account.account_code} ${account.account_name}`, cell: pick(account), account: { code: account.account_code, nature: account.nature } }))

  function columns(kind: 'line' | 'account'): RowColumn<Row>[] {
    return [
      { key: 'label', header: kind === 'line' ? 'P&L line' : 'Account', rowHeader: true, cell: (row) => row.label },
      ...(kind === 'account' ? ([{ key: 'nature', header: 'Nature', cell: (row) => NATURE_LABEL[row.account?.nature ?? ''] ?? row.account?.nature }] as RowColumn<Row>[]) : []),
      {
        key: 'actual',
        header: 'Actual (ledger)',
        align: 'right',
        cell: (row) => {
          const amount = <Money minor={row.cell.actual_minor} code={code} testId={`va-actual-${row.key}`} />
          if (row.line && row.line.drillable && canDrill) {
            return (
              <button
                type="button"
                className="relative underline max-md:inline-flex max-md:min-h-11 max-md:items-center"
                onClick={() => setDrill({ request: { statement: 'pl', line: row.line?.code ?? '', date_from: data.date_from, date_to: data.date_to, column: ytd ? 'ytd' : undefined }, label: row.label })}
              >
                <span className="sr-only">{`Drill into actual of ${row.label}:`}</span>{' '}
                {amount}
              </button>
            )
          }
          if (row.account && can(P_LEDGER_READ)) {
            return (
              <GuardedLink permission={P_LEDGER_READ} to={link('/gl/ledger', { account: row.account.code, from, to: data.date_to })} className="max-md:inline-flex max-md:min-h-11 max-md:items-center">
                {amount}
              </GuardedLink>
            )
          }
          return amount
        },
      },
      { key: 'budget', header: 'Budget', align: 'right', cell: (row) => <Money minor={row.cell.budget_minor} code={code} testId={`va-budget-${row.key}`} /> },
      { key: 'variance', header: 'Variance', align: 'right', cell: (row) => <Money minor={row.cell.variance_minor} code={code} testId={`va-variance-${row.key}`} /> },
      { key: 'pct', header: 'Variance %', align: 'right', cell: (row) => <span data-testid={`va-pct-${row.key}`}><PctText value={row.cell.variance_pct} reason={row.cell.variance_pct_reason} /></span> },
      { key: 'result', header: 'Result', cell: (row) => <span data-testid={`va-status-${row.key}`}><VarianceBadge status={row.cell.status} /></span> },
    ]
  }

  const empty = data.lines.length === 0 && data.accounts.length === 0
  return (
    <div className="space-y-4">
      <HonestyNotes labels={data.labels} extra={data.notes} />
      <p className="meta" data-testid="variance-basis">
        {data.budget.name} ({data.budget.code}, {data.budget.status}), {fiscalYearLabel(data.budget.fiscal_year)}. {ytd ? `Year to date: ${shortMonth(data.ytd_from.slice(0, 7))} to ${shortMonth(data.date_to.slice(0, 7))}.` : `Selected months: ${shortMonth(data.date_from.slice(0, 7))} to ${shortMonth(data.date_to.slice(0, 7))}.`} Every amount is in {code}. Negatives are in brackets.
      </p>
      <p className="meta">{data.sign_convention}</p>
      {data.allowed_actions.includes('export') ? (
        <div>
          <ExportLink href={exportUrl('budget-variance', companyId, { budget_id: data.budget.id, date_from: data.date_from, date_to: data.date_to })} label="Export budget versus actual (CSV)" testId="export-csv" />
        </div>
      ) : null}
      {empty ? (
        <EmptyState title="No budget or actual figures in these months">Every account is at 0.00. Tick &quot;Show zero accounts&quot; to list them anyway.</EmptyState>
      ) : (
        <>
          <section aria-labelledby="va-lines" className="space-y-2">
            <h2 id="va-lines" className="text-base font-semibold">
              By profit and loss line
            </h2>
            <p className="meta">Income is positive and costs are negative on this table. A positive variance is favourable.</p>
            <RowList label="Budget versus actual by P&L line" rows={lineRows} columns={columns('line')} rowKey={(row) => row.key} testId="va-lines-table" />
          </section>
          {drill ? <DrillPanel key={`${drill.request.line}:${drill.request.column ?? ''}`} root={drill.request} label={drill.label} onClose={() => setDrill(null)} /> : null}
          <section aria-labelledby="va-accounts" className="space-y-2">
            <h2 id="va-accounts" className="text-base font-semibold">
              By account
            </h2>
            <p className="meta">Income and costs are both positive. For income a positive variance (actual above budget) is favourable; for costs a positive variance is an overspend and adverse. Actual figures open the ledger of the account.</p>
            <RowList label="Budget versus actual by account" rows={accountRows} columns={columns('account')} rowKey={(row) => row.key} testId="va-accounts-table" />
          </section>
        </>
      )}
    </div>
  )
}

function VarianceControlsAndBody({ budgets }: { budgets: BudgetHeader[] }) {
  const company = useCompany()
  const [budgetParam, setBudgetParam] = useUrlChoice('budget_id')
  const [fromParam, setFromParam] = useUrlChoice('from')
  const [toParam, setToParam] = useUrlChoice('to')
  const [basisParam, setBasisParam] = useUrlChoice('basis')
  const [showZero, setShowZero] = useUrlFlag('show_zero')
  const budget = budgets.find((item) => String(item.id) === budgetParam) ?? budgets.find((item) => item.status === 'approved') ?? (budgets[0] as BudgetHeader)
  const months = monthsOfYear(budget.fiscal_year, company.fiscal_year_start_month)
  const thisMonth = new Date().toISOString().slice(0, 7)
  const fallback = months.includes(thisMonth) && fiscalYearOf(`${thisMonth}-01`, company.fiscal_year_start_month) === budget.fiscal_year ? thisMonth : (months[0] as string)
  const from = fromParam && months.includes(fromParam) ? fromParam : fallback
  const rawTo = toParam && months.includes(toParam) ? toParam : from
  const to = rawTo < from ? from : rawTo
  const basis = basisParam === 'ytd' ? 'ytd' : 'range'
  const resource = useResource(`variance:${company.id}:${budget.id}:${from}:${to}:${showZero}`, (signal) =>
    fpaApi.variance(company.id, { budget_id: budget.id, date_from: monthStart(from), date_to: monthEnd(to), include_zero: showZero }, signal),
  )
  useAnnouncement(resource.data ? `Budget versus actual for ${shortMonth(from)} to ${shortMonth(to)} loaded.` : null)
  return (
    <>
      <Controls label="Budget versus actual selection">
        <Select label="Budget" value={String(budget.id)} onChange={(value) => setBudgetParam(value)} testId="va-budget">
          {budgets.map((item) => (
            <option key={item.id} value={item.id}>
              {item.code} - {item.name} ({item.status})
            </option>
          ))}
        </Select>
        <Select label="From month" value={from} onChange={(value) => setFromParam(value)} testId="va-from">
          {months.map((month) => (
            <option key={month} value={month}>
              {shortMonth(month)}
            </option>
          ))}
        </Select>
        <Select label="To month" value={to} onChange={(value) => setToParam(value)} testId="va-to">
          {months.filter((month) => month >= from).map((month) => (
            <option key={month} value={month}>
              {shortMonth(month)}
            </option>
          ))}
        </Select>
        <Select label="Show" value={basis} onChange={(value) => setBasisParam(value === 'ytd' ? 'ytd' : null)} testId="va-basis">
          <option value="range">Selected months</option>
          <option value="ytd">Year to date</option>
        </Select>
        <Toggle label="Show zero accounts" checked={showZero} onChange={setShowZero} testId="show-zero" />
      </Controls>
      <ResourceView resource={resource} what="budget versus actual" rows={8}>
        {(data) => <VarianceBody data={data} basis={basis} companyId={company.id} />}
      </ResourceView>
    </>
  )
}

function VarianceGate() {
  const company = useCompany()
  const budgets = useResource(`variance-budgets:${company.id}`, (signal) => fpaApi.budgets(company.id, signal))
  return (
    <div className="space-y-4">
      <ResourceView resource={budgets} what="budgets" rows={3}>
        {(page) =>
          page.items.length === 0 ? (
            <EmptyState title="No budget to compare with">Budget versus actual needs a budget. Prepare one on the Budgets tab.</EmptyState>
          ) : (
            <VarianceControlsAndBody budgets={page.items} />
          )
        }
      </ResourceView>
      <p className="meta">{NOT_BUILT}</p>
    </div>
  )
}

export function VariancePage() {
  return (
    <>
      <PageHeader title="Budget versus actual">Actual figures from the posted ledger beside the budget, per profit and loss line and per account, with the variance, the variance % and whether it is favourable or adverse.</PageHeader>
      <RequirePermission permission={P_BUDGETS_READ} what="budget versus actual">
        <VarianceGate />
      </RequirePermission>
    </>
  )
}
