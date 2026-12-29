import { useId, type ReactNode } from 'react'
import { ResourceView } from '../../components/DataState'
import { PageHeader } from '../../components/PageHeader'
import { RequirePermission } from '../../components/RequirePermission'
import { useCan } from '../../app/permissions'
import { useAnnouncement } from '../../hooks/useAnnouncer'
import { useResource } from '../../hooks/useResource'
import { formatDate } from '../../services/format'
import { exportUrl, reportsApi } from '../../services/reportsApi'
import type { Statement, StatementKind } from '../../types/reporting'
import { useCompany } from '../documents/documentCommon'
import { DateInput } from '../treasury/treasuryUi'
import { fiscalYearOf, P_BUDGETS, P_READ, STATEMENT_TITLE, useDefaultRange, useUrlChoice, useUrlDate, useUrlFlag } from './reportingCommon'
import { Controls, ExportLink, HonestyNotes, IntegrityBanner, RangeInputs, Toggle } from './reportingUi'
import { StatementView } from './StatementView'
import { TrialBalanceView } from './TrialBalanceView'

function Frame({ title, intro, children }: { title: string; intro: string; children: ReactNode }) {
  return (
    <>
      <PageHeader title={title}>{intro}</PageHeader>
      <RequirePermission permission={P_READ} what="financial statements">
        <div className="space-y-4">{children}</div>
      </RequirePermission>
    </>
  )
}

function Basis({ currency, children }: { currency: string; children: ReactNode }) {
  return (
    <p className="meta">
      {children} Every amount is in {currency}, the functional currency of this entity. Negative amounts are in brackets.
    </p>
  )
}

// ---- Trial balance -------------------------------------------------------------------------------------------------------------

function TrialBalanceBody() {
  const company = useCompany()
  const range = useDefaultRange()
  const from = useUrlDate('date_from', range.from)
  const to = useUrlDate('date_to', range.to)
  const [showZero, setShowZero] = useUrlFlag('show_zero')
  const resource = useResource(`tb:${company.id}:${from.valid}:${to.valid}:${showZero}`, (signal) =>
    reportsApi.trialBalance(company.id, { date_from: from.valid, date_to: to.valid, include_zero: showZero }, signal),
  )
  useAnnouncement(resource.data ? `Trial balance of ${company.code} for ${formatDate(resource.data.date_from)} to ${formatDate(resource.data.date_to)} loaded.` : null)
  return (
    <>
      <Controls label="Trial balance selection">
        <RangeInputs from={from} to={to} />
        <Toggle label="Show zero balances" checked={showZero} onChange={setShowZero} testId="show-zero" />
      </Controls>
      <ResourceView resource={resource} what="the trial balance" rows={8}>
        {(tb) => (
          <div className="space-y-3">
            <Basis currency={tb.currency_code}>
              Trial balance of {company.legal_name}, {formatDate(tb.date_from)} to {formatDate(tb.date_to)}. The closing columns are the ledger trial balance at the end date.
            </Basis>
            {tb.integrity ? <IntegrityBanner integrity={tb.integrity} currency={tb.currency_code} /> : null}
            <HonestyNotes labels={tb.labels} policies={tb.policies} />
            {tb.allowed_actions?.includes('export') ? (
              <div className="flex flex-wrap gap-2">
                <ExportLink href={exportUrl('trial-balance', company.id, { date_from: tb.date_from, date_to: tb.date_to, include_zero: tb.include_zero })} label="Export trial balance (CSV)" testId="export-csv" />
              </div>
            ) : null}
            <TrialBalanceView tb={tb} />
          </div>
        )}
      </ResourceView>
    </>
  )
}

export function ReportTrialBalancePage() {
  return (
    <Frame title="Trial balance" intro="Opening, period and closing debits (Dr) and credits (Cr) for each account, from the posted ledger.">
      <TrialBalanceBody />
    </Frame>
  )
}

// ---- Statements ----------------------------------------------------------------------------------------------------------------

/** Picks a budget of the year of the period, so the profit and loss shows budget and variance columns. Offered only to a user who may read budgets. */
function BudgetPicker({ fiscalYear, value, onChange }: { fiscalYear: number; value: string | null; onChange: (value: string | null) => void }) {
  const company = useCompany()
  const id = useId()
  const resource = useResource(`budget-options:${company.id}:${fiscalYear}`, (signal) => reportsApi.budgets(company.id, fiscalYear, signal))
  const items = resource.data?.items ?? []
  return (
    <div>
      <label htmlFor={id} className="label">
        Compare with budget
      </label>
      <select id={id} className="field w-72" value={value ?? ''} disabled={resource.status !== 'success'} onChange={(event) => onChange(event.target.value || null)}>
        <option value="">{resource.status === 'loading' ? 'Loading budgets' : resource.status === 'success' ? 'No budget' : 'Budgets are not available'}</option>
        {items.map((budget) => (
          <option key={budget.id} value={String(budget.id)}>
            {budget.code} - {budget.name} ({budget.status})
          </option>
        ))}
        {value !== null && !items.some((budget) => String(budget.id) === value) ? <option value={value}>Budget {value}</option> : null}
      </select>
    </div>
  )
}

function StatementContent({ statement, exports, intro }: { statement: Statement; exports: ReactNode; intro: string }) {
  return (
    <div className="space-y-3">
      <Basis currency={statement.currency_code}>{intro}</Basis>
      <IntegrityBanner integrity={statement.integrity} currency={statement.currency_code} />
      <HonestyNotes labels={statement.labels} policies={statement.policies} />
      {statement.allowed_actions?.includes('export') ? <div className="flex flex-wrap gap-2">{exports}</div> : null}
      <StatementView statement={statement} />
    </div>
  )
}

function ProfitAndLossBody() {
  const company = useCompany()
  const can = useCan()
  const range = useDefaultRange()
  const from = useUrlDate('date_from', range.from)
  const to = useUrlDate('date_to', range.to)
  const [showZero, setShowZero] = useUrlFlag('show_zero')
  const [budgetText, setBudget] = useUrlChoice('budget_id')
  const budgetId = budgetText !== null && /^\d+$/.test(budgetText) ? Number(budgetText) : undefined
  const resource = useResource(`pl:${company.id}:${from.valid}:${to.valid}:${showZero}:${budgetId ?? ''}`, (signal) =>
    reportsApi.profitAndLoss(company.id, { date_from: from.valid, date_to: to.valid, budget_id: budgetId, show_zero: showZero }, signal),
  )
  useAnnouncement(resource.data ? `Profit and loss of ${company.code} loaded.` : null)
  return (
    <>
      <Controls label="Profit and loss selection">
        <RangeInputs from={from} to={to} />
        {can(P_BUDGETS) ? <BudgetPicker fiscalYear={fiscalYearOf(from.valid, company.fiscal_year_start_month)} value={budgetText} onChange={setBudget} /> : null}
        <Toggle label="Show zero lines" checked={showZero} onChange={setShowZero} testId="show-zero" />
      </Controls>
      <ResourceView resource={resource} what="the profit and loss" rows={10}>
        {(statement) => (
          <StatementContent
            statement={statement}
            intro={`Profit and loss of ${company.legal_name}, ${formatDate(statement.date_from ?? statement.date_to)} to ${formatDate(statement.date_to)}, with the year to date. Income is positive and costs are negative.`}
            exports={
              <>
                <ExportLink href={exportUrl('profit-and-loss', company.id, { date_from: statement.date_from ?? from.valid, date_to: statement.date_to, show_zero: statement.show_zero })} label="Export profit and loss (CSV)" testId="export-csv" />
                {statement.budget?.available && budgetId !== undefined ? (
                  <ExportLink href={exportUrl('budget-variance', company.id, { budget_id: budgetId, date_from: statement.date_from ?? from.valid, date_to: statement.date_to })} label="Export budget variance (CSV)" testId="export-variance-csv" />
                ) : null}
              </>
            }
          />
        )}
      </ResourceView>
    </>
  )
}

function BalanceSheetBody() {
  const company = useCompany()
  const range = useDefaultRange()
  const asAt = useUrlDate('as_at', range.to)
  const [compare, setCompare] = useUrlFlag('compare')
  const [showZero, setShowZero] = useUrlFlag('show_zero')
  const resource = useResource(`bs:${company.id}:${asAt.valid}:${compare}:${showZero}`, (signal) => reportsApi.balanceSheet(company.id, { as_at: asAt.valid, compare, show_zero: showZero }, signal))
  useAnnouncement(resource.data ? `Balance sheet of ${company.code} as at ${formatDate(asAt.valid)} loaded.` : null)
  return (
    <>
      <Controls label="Balance sheet selection">
        <DateInput label="As at" field={asAt} />
        <Toggle label="Compare with the prior month end" checked={compare} onChange={setCompare} testId="compare" />
        <Toggle label="Show zero lines" checked={showZero} onChange={setShowZero} testId="show-zero" />
      </Controls>
      <ResourceView resource={resource} what="the balance sheet" rows={10}>
        {(statement) => (
          <StatementContent
            statement={statement}
            intro={`Balance sheet of ${company.legal_name} as at ${formatDate(statement.as_at ?? statement.date_to)}. Assets are positive, liabilities are negative and equity is positive.`}
            exports={<ExportLink href={exportUrl('balance-sheet', company.id, { as_at: statement.as_at ?? statement.date_to, compare, show_zero: statement.show_zero })} label="Export balance sheet (CSV)" testId="export-csv" />}
          />
        )}
      </ResourceView>
    </>
  )
}

function CashFlowBody() {
  const company = useCompany()
  const range = useDefaultRange()
  const from = useUrlDate('date_from', range.from)
  const to = useUrlDate('date_to', range.to)
  const [showZero, setShowZero] = useUrlFlag('show_zero')
  const resource = useResource(`cf:${company.id}:${from.valid}:${to.valid}:${showZero}`, (signal) => reportsApi.cashFlow(company.id, { date_from: from.valid, date_to: to.valid, show_zero: showZero }, signal))
  useAnnouncement(resource.data ? `Cash flow of ${company.code} loaded.` : null)
  return (
    <>
      <Controls label="Cash flow selection">
        <RangeInputs from={from} to={to} />
        <Toggle label="Show zero lines" checked={showZero} onChange={setShowZero} testId="show-zero" />
      </Controls>
      <ResourceView resource={resource} what="the cash flow" rows={10}>
        {(statement) => (
          <StatementContent
            statement={statement}
            intro={`Cash flow (indirect method) of ${company.legal_name}, ${formatDate(statement.date_from ?? statement.date_to)} to ${formatDate(statement.date_to)}, with the year to date. Inflows are positive and outflows are negative. Drill a line to the opening, closing and movement of its accounts.`}
            exports={<ExportLink href={exportUrl('cash-flow', company.id, { date_from: statement.date_from ?? from.valid, date_to: statement.date_to, show_zero: statement.show_zero })} label="Export cash flow (CSV)" testId="export-csv" />}
          />
        )}
      </ResourceView>
    </>
  )
}

const INTRO: Record<StatementKind, string> = {
  pl: 'Income and costs of the period down to profit for the period, with the year to date and, if you choose one, a budget.',
  bs: 'What the entity owns and owes at a date, and the equity that balances it.',
  cf: 'How cash moved in the period, from profit to closing cash.',
}

export function ReportProfitAndLossPage() {
  return (
    <Frame title={STATEMENT_TITLE.pl} intro={INTRO.pl}>
      <ProfitAndLossBody />
    </Frame>
  )
}

export function ReportBalanceSheetPage() {
  return (
    <Frame title={STATEMENT_TITLE.bs} intro={INTRO.bs}>
      <BalanceSheetBody />
    </Frame>
  )
}

export function ReportCashFlowPage() {
  return (
    <Frame title={STATEMENT_TITLE.cf} intro={INTRO.cf}>
      <CashFlowBody />
    </Frame>
  )
}
