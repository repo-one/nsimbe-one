import { useState, type ReactNode } from 'react'
import { Link } from 'react-router'
import { EmptyState } from '../../components/DataState'
import type { BudgetVariance, DrillRequest, ForecastOutturn, Kpi, Kpis, ProjectProfitability, ProjectProfitabilityRow, VarianceCell } from '../../types/reporting'
import { Chip, Figure, type RowColumn } from '../bank/bankUi'
import { useDocLink } from '../documents/documentCommon'
import { PROJECT_STATUS_LABEL } from '../projects/projectsCommon'
import { RowList } from '../projects/projectsUi'
import { DrillPanel } from './DrillPanel'
import { VARIANCE_WORD } from './reportingCommon'
import { HonestyNotes, Money } from './reportingUi'

interface Target {
  request: DrillRequest
  label: string
}

function DrillHost({ target, onClose }: { target: Target | null; onClose: () => void }) {
  return target ? <DrillPanel key={JSON.stringify(target.request)} root={target.request} label={target.label} onClose={onClose} /> : null
}

function DrillButton({ label, onClick }: { label: string; onClick: () => void }) {
  return (
    <button type="button" className="btn-secondary relative" onClick={onClick}>
      Drill down
      {' '}
      <span className="sr-only">{`into ${label}`}</span>
    </button>
  )
}

const pct = (value: string | null, reason: string | null): ReactNode =>
  value === null ? (
    <span>
      Not defined
      {reason ? <span className="meta block font-normal">{reason}</span> : null}
    </span>
  ) : (
    <span className="num">{`${value}%`}</span>
  )

// ---- KPIs -----------------------------------------------------------------------------------------------------------------------

function KpiValue({ kpi, which, code }: { kpi: Kpi; which: 'month' | 'ytd'; code: string }) {
  const value = which === 'month' ? kpi.month : kpi.ytd
  const reason = which === 'month' ? kpi.reason : kpi.ytd_reason
  const testId = `kpi-${kpi.code}-${which}`
  if (value === null) {
    return (
      <span data-testid={testId}>
        Not defined
        <span className="meta block font-normal">{reason ?? (which === 'ytd' ? 'This is an as-at figure, so there is no year-to-date value.' : '')}</span>
      </span>
    )
  }
  if (kpi.unit === 'pct') return <span className="num" data-testid={testId}>{`${String(value)}%`}</span>
  return <Money minor={Number(value)} code={code} testId={testId} />
}

/** The five KPIs with the formula stated beside each; each drills to the statement lines it is computed from. */
export function KpiSection({ data, labelFor }: { data: Kpis; labelFor: (statement: string, line: string) => string }) {
  const [target, setTarget] = useState<Target | null>(null)
  return (
    <div className="space-y-3">
      <ul className="grid gap-3 md:grid-cols-2" aria-label="Key performance indicators">
        {data.kpis.map((kpi) => {
          const drill = kpi.drill as { statement?: 'pl' | 'bs' | 'cf'; lines?: string[]; date_from?: string | null; date_to?: string; as_at?: string }
          return (
            <li key={kpi.code} className="panel min-w-0 p-3" data-testid={`kpi-${kpi.code}`}>
              <p className="font-semibold">{kpi.label}</p>
              <dl className="mt-1">
                <Figure term="Period">
                  <KpiValue kpi={kpi} which="month" code={data.currency_code} />
                </Figure>
                <Figure term="Year to date">
                  <KpiValue kpi={kpi} which="ytd" code={data.currency_code} />
                </Figure>
              </dl>
              <p className="meta mt-1" data-testid={`kpi-${kpi.code}-formula`}>
                Formula: {kpi.formula}
              </p>
              {drill.statement && drill.lines ? (
                <div className="mt-2 flex flex-wrap gap-2">
                  {drill.lines.map((line) => {
                    const label = labelFor(drill.statement as string, line)
                    return (
                      <button
                        key={line}
                        type="button"
                        className="btn-secondary"
                        aria-label={`Drill into ${label} for ${kpi.label}`}
                        onClick={() =>
                          setTarget({
                            request: { statement: drill.statement as 'pl' | 'bs' | 'cf', line, date_from: drill.date_from ?? null, date_to: drill.date_to ?? drill.as_at ?? data.date_to, as_at: drill.as_at },
                            label: `${kpi.label}: ${label}`,
                          })
                        }
                      >
                        Drill into {label}
                      </button>
                    )
                  })}
                </div>
              ) : null}
            </li>
          )
        })}
      </ul>
      <p className="meta">{data.note}</p>
      <HonestyNotes labels={data.labels} />
      <DrillHost target={target} onClose={() => setTarget(null)} />
    </div>
  )
}

// ---- Project profitability (compact) -----------------------------------------------------------------------------------------

export function ProjectsSection({ data }: { data: ProjectProfitability }) {
  const link = useDocLink()
  const code = data.currency_code
  const columns: RowColumn<ProjectProfitabilityRow>[] = [
    {
      key: 'project',
      header: 'Project',
      rowHeader: true,
      cell: (row) => (
        <>
          <Link to={link(row.link)} className="code max-md:inline-flex max-md:min-h-11 max-md:items-center">
            {row.project_code}
          </Link>
          <br />
          <span className="meta">{row.project_name}</span>
        </>
      ),
    },
    { key: 'status', header: 'Status', cell: (row) => <Chip label={PROJECT_STATUS_LABEL[row.status] ?? row.status} tone={row.status === 'active' ? 'ok' : row.status === 'on_hold' ? 'proposed' : 'closed'} /> },
    { key: 'actual', header: 'Actual cost (ledger)', align: 'right', cell: (row) => <Money minor={Number(row.figures.actual_cost_to_date_minor ?? 0)} code={code} /> },
    { key: 'committed', header: 'Open commitments (not in the ledger)', align: 'right', cell: (row) => <Money minor={Number(row.figures.open_commitments_minor ?? 0)} code={code} /> },
    { key: 'eac', header: 'Estimate at completion', align: 'right', cell: (row) => <Money minor={Number(row.figures.revised_estimated_total_cost_eac_minor ?? 0)} code={code} /> },
    {
      key: 'margin',
      header: 'Revised margin',
      align: 'right',
      cell: (row) => (
        <>
          <Money minor={Number(row.figures.revised_forecast_margin_minor ?? 0)} code={code} />
          <br />
          <span className="meta">{pct((row.figures.revised_margin_pct as string | null) ?? null, row.reasons.revised_margin_pct ?? null)}</span>
        </>
      ),
    },
    { key: 'tie', header: 'Ledger tie-out', cell: (row) => <span>{row.tie_out.agrees ? 'Agrees' : 'Does not agree'}</span> },
  ]
  if (data.total === 0) return <EmptyState title="No projects in this entity" />
  return (
    <div className="space-y-2">
      <RowList label="Project profitability" rows={data.items} columns={columns} rowKey={(row) => row.project_id} />
      <HonestyNotes labels={Object.values(data.labels)} policies={data.honesty} />
      <p className="meta">
        Each project&apos;s take-on is shown separately on the project profitability report: {data.labels.take_on ?? 'pre-ledger take-on, not posted to this ledger'}.
      </p>
    </div>
  )
}

// ---- Budget versus actual ----------------------------------------------------------------------------------------------------

function VarianceText({ cell, code }: { cell: VarianceCell; code: string }) {
  return (
    <span>
      <Money minor={cell.variance_minor} code={code} />
      <span className="meta block">
        {VARIANCE_WORD[cell.status]}
        {cell.variance_pct !== null ? `, ${cell.variance_pct}%` : `, ${cell.variance_pct_reason ?? 'percentage not defined'}`}
      </span>
    </span>
  )
}

/** Budget against actual for the month and the year to date. Positive variance is favourable; the words say so. */
export function VarianceSection({ data, currency, labels }: { data: BudgetVariance; currency: string; labels?: readonly string[] }) {
  const [target, setTarget] = useState<Target | null>(null)
  const columns: RowColumn<BudgetVariance['lines'][number]>[] = [
    { key: 'line', header: 'Line', rowHeader: true, cell: (line) => line.label },
    { key: 'actual', header: 'Actual, period', align: 'right', cell: (line) => <Money minor={line.month.actual_minor} code={currency} /> },
    { key: 'budget', header: 'Budget, period', align: 'right', cell: (line) => <Money minor={line.month.budget_minor} code={currency} /> },
    { key: 'variance', header: 'Variance, period', align: 'right', cell: (line) => <VarianceText cell={line.month} code={currency} /> },
    { key: 'actual-ytd', header: 'Actual, year to date', align: 'right', cell: (line) => <Money minor={line.ytd.actual_minor} code={currency} /> },
    { key: 'budget-ytd', header: 'Budget, year to date', align: 'right', cell: (line) => <Money minor={line.ytd.budget_minor} code={currency} /> },
    { key: 'variance-ytd', header: 'Variance, year to date', align: 'right', cell: (line) => <VarianceText cell={line.ytd} code={currency} /> },
    {
      key: 'drill',
      header: 'Drill-down',
      cell: (line) => (
        <div className="flex flex-wrap gap-2">
          <DrillButton label={`${line.label}, period`} onClick={() => setTarget({ request: { statement: 'pl', line: line.line_code, date_from: data.date_from, date_to: data.date_to }, label: `${line.label} (period)` })} />
          <DrillButton label={`${line.label}, year to date`} onClick={() => setTarget({ request: { statement: 'pl', line: line.line_code, date_from: data.date_from, date_to: data.date_to, column: 'ytd' }, label: `${line.label} (year to date)` })} />
        </div>
      ),
    },
  ]
  return (
    <div className="space-y-2">
      <p className="meta">
        Budget {data.budget.code} ({data.budget.status}). {data.sign_convention}
      </p>
      <RowList label="Budget against actual" rows={data.lines} columns={columns} rowKey={(line) => line.line_code} />
      <dl aria-label="Profit against budget" className="panel p-3">
        <Figure term="Profit, period" strong>
          <VarianceText cell={data.profit.month} code={currency} />
        </Figure>
        <Figure term="Profit, year to date" strong>
          <VarianceText cell={data.profit.ytd} code={currency} />
        </Figure>
      </dl>
      <HonestyNotes labels={labels} extra={data.notes} />
      <DrillHost target={target} onClose={() => setTarget(null)} />
    </div>
  )
}

// ---- Forecast outturn --------------------------------------------------------------------------------------------------------

/** The latest approved forecast: actuals through the stated month are read from the ledger, later months are forecast. */
export function ForecastSection({ data, currency, labels }: { data: ForecastOutturn; currency: string; labels?: readonly string[] }) {
  const columns: RowColumn<ForecastOutturn['accounts'][number]>[] = [
    { key: 'account', header: 'Account', rowHeader: true, cell: (account) => <><span className="code max-md:inline-flex max-md:min-h-11 max-md:items-center">{account.account_code}</span> {account.account_name}</> },
    { key: 'actual', header: 'Actual to date (ledger)', align: 'right', cell: (account) => <Money minor={account.actual_to_date_minor} code={currency} /> },
    { key: 'remaining', header: 'Forecast remaining', align: 'right', cell: (account) => <Money minor={account.forecast_remaining_minor} code={currency} /> },
    { key: 'outturn', header: 'Full-year outturn', align: 'right', cell: (account) => <Money minor={account.outturn_minor} code={currency} /> },
    { key: 'budget', header: 'Budget', align: 'right', cell: (account) => <Money minor={account.budget_minor} code={currency} /> },
    { key: 'variance', header: 'Variance', align: 'right', cell: (account) => <VarianceText cell={{ ...account, actual_minor: account.actual_to_date_minor, variance_pct: account.variance_pct, variance_pct_reason: account.variance_pct_reason }} code={currency} /> },
  ]
  return (
    <div className="space-y-2">
      <p className="meta">
        Forecast {data.version.code} ({data.version.status}), actual months through {data.version.actuals_through}. Account rows are normal-side: income and costs are both positive.
      </p>
      <RowList label="Forecast outturn" rows={data.accounts} columns={columns} rowKey={(account) => account.account_code} />
      <dl aria-label="Forecast profit" className="panel p-3">
        <Figure term="Profit outturn" strong>
          <Money minor={data.profit.outturn_minor} code={currency} />
        </Figure>
        <Figure term="Profit budget">
          <Money minor={data.profit.budget_minor} code={currency} />
        </Figure>
        <Figure term="Profit variance" strong>
          <VarianceText cell={{ ...data.profit, actual_minor: data.profit.actual_to_date_minor }} code={currency} />
        </Figure>
      </dl>
      <HonestyNotes labels={labels} extra={data.notes} />
    </div>
  )
}
