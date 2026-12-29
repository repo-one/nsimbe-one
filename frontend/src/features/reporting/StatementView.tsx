import { useState, type ReactNode } from 'react'
import { EmptyState } from '../../components/DataState'
import { useIsNarrow } from '../../hooks/useIsNarrow'
import { formatDate } from '../../services/format'
import type { DrillColumn, DrillRequest, Statement, StatementLine, VarianceCell } from '../../types/reporting'
import { Figure } from '../bank/bankUi'
import { DrillPanel } from './DrillPanel'
import { allZero, COMPARATIVE_LABEL, EMPTY_TITLE, VARIANCE_WORD } from './reportingCommon'
import { Money } from './reportingUi'

type ColumnSpec =
  | { kind: 'amount'; header: string; sub: string | null }
  | { kind: 'comparative'; key: string; header: string; sub: string | null }
  | { kind: 'budget'; period: 'month' | 'ytd'; header: string; sub: null }
  | { kind: 'variance'; period: 'month' | 'ytd'; header: string; sub: null }

const rangeText = (from: string | null | undefined, to: string): string => (from ? `${formatDate(from)} to ${formatDate(to)}` : `as at ${formatDate(to)}`)

/** The columns a statement response carries: the main amount, each comparative the API sent, and the budget columns when a budget was chosen. */
function columnsOf(statement: Statement): ColumnSpec[] {
  const columns: ColumnSpec[] = [
    statement.statement === 'bs'
      ? { kind: 'amount', header: `As at ${formatDate(statement.as_at ?? statement.date_to)}`, sub: null }
      : { kind: 'amount', header: 'Period', sub: rangeText(statement.date_from, statement.date_to) },
  ]
  for (const [key, range] of Object.entries(statement.comparative_ranges)) {
    const [from, to] = Array.isArray(range) ? range : [range.date_from, range.date_to]
    columns.push({ kind: 'comparative', key, header: COMPARATIVE_LABEL[key] ?? key, sub: rangeText(from, to) })
  }
  if (statement.budget?.available) {
    columns.push(
      { kind: 'budget', period: 'month', header: 'Budget, period', sub: null },
      { kind: 'variance', period: 'month', header: 'Variance, period', sub: null },
      { kind: 'budget', period: 'ytd', header: 'Budget, year to date', sub: null },
      { kind: 'variance', period: 'ytd', header: 'Variance, year to date', sub: null },
    )
  }
  return columns
}

const columnKey = (column: ColumnSpec): string => (column.kind === 'comparative' ? `comparative-${column.key}` : column.kind === 'amount' ? 'amount' : `${column.kind}-${column.period}`)
const testSuffix = (column: ColumnSpec): string => (column.kind === 'amount' ? '' : column.kind === 'comparative' ? `-${column.key}` : `-${column.kind}-${column.period}`)

function VarianceText({ cell, code, testId }: { cell: VarianceCell; code: string; testId: string }) {
  return (
    <span>
      <Money minor={cell.variance_minor} code={code} testId={testId} />
      <span className="meta block">
        {VARIANCE_WORD[cell.status]}
        {cell.variance_pct !== null ? `, ${cell.variance_pct}%` : `, ${cell.variance_pct_reason ?? 'percentage not defined'}`}
      </span>
    </span>
  )
}

interface DrillTarget {
  request: DrillRequest
  label: string
}

/**
 * A statement as label and amount rows. On a phone each line is one row (label left, amount right, comparatives beneath) and a
 * tap on the label or a comparative amount opens the drill-down. Negatives are in brackets; subtotals are bold.
 * The drill panel opens beneath the statement; `drillable` lines always have a button, never a bare number.
 */
export function StatementView({ statement }: { statement: Statement }) {
  const narrow = useIsNarrow()
  const [target, setTarget] = useState<DrillTarget | null>(null)
  const columns = columnsOf(statement)
  const code = statement.currency_code
  const prefix = `fs-${statement.statement}`
  const retention = statement.notes['retention_due_after_more_than_one_year_minor']

  if (allZero(statement) && !statement.show_zero) {
    return <EmptyState title={EMPTY_TITLE}>Nothing has been posted to the ledger of {statement.company_code} for this view, so every line is zero. Choose another period, or tick show zero lines to see the layout.</EmptyState>
  }

  function open(line: StatementLine, column: DrillColumn, columnHeader: string | null) {
    const drill = line.drill ?? { statement: statement.statement, line_code: line.code, date_from: statement.date_from, date_to: statement.date_to }
    setTarget({
      request: {
        statement: drill.statement,
        line: drill.line_code,
        date_from: drill.date_from,
        date_to: drill.date_to,
        as_at: drill.statement === 'bs' ? drill.date_to : undefined,
        column,
      },
      label: columnHeader ? `${line.label} (${columnHeader.toLowerCase()})` : line.label,
    })
  }

  function cell(line: StatementLine, column: ColumnSpec): ReactNode {
    const testId = `${prefix}-${line.code}${testSuffix(column)}`
    const strong = line.line_type === 'subtotal'
    if (column.kind === 'amount') return <Money minor={line.amount_minor} code={code} testId={testId} strong={strong} />
    if (column.kind === 'comparative') {
      const value = line.comparatives[column.key]
      if (value === undefined) return <span className="meta">-</span>
      if (!line.drillable) return <Money minor={value} code={code} testId={testId} strong={strong} />
      return (
        <button type="button" className="num relative whitespace-nowrap underline max-md:inline-flex max-md:min-h-11 max-md:items-center" onClick={() => open(line, column.key as DrillColumn, column.header)}>
          <span className="sr-only">{`Drill into ${line.label}, ${column.header.toLowerCase()}:`}</span>{' '}
          <Money minor={value} code={code} testId={testId} strong={strong} />
        </button>
      )
    }
    const budgetCell = statement.budget?.lines[line.code]?.[column.period]
    if (!budgetCell) return <span className="meta">No budget line</span>
    if (column.kind === 'budget') return <Money minor={budgetCell.budget_minor} code={code} testId={testId} strong={strong} />
    return <VarianceText cell={budgetCell} code={code} testId={testId} />
  }

  function label(line: StatementLine): ReactNode {
    if (!line.drillable) return line.label
    return (
      <button type="button" className="text-left underline max-md:inline-flex max-md:min-h-11 max-md:items-center" aria-label={`Drill into ${line.label}`} onClick={() => open(line, 'amount', null)}>
        {line.label}
      </button>
    )
  }

  const rowClass = (line: StatementLine) => (line.line_type === 'subtotal' ? 'font-semibold' : '')
  const [main, ...others] = columns as [ColumnSpec, ...ColumnSpec[]]

  return (
    <div className="space-y-3">
      {narrow ? (
        <ul aria-label={`${statement.statement} statement lines`} className="divide-y divide-line rounded-md border border-line bg-panel" data-testid="statement-list">
          {statement.lines.map((line) => (
            <li key={line.code} className={`min-w-0 px-3 py-2 ${rowClass(line)}`} data-testid={`${prefix}-row-${line.code}`}>
              <div className="flex items-baseline justify-between gap-3">
                <span className="min-w-0 break-words">{label(line)}</span>
                <span className="shrink-0 text-right">{cell(line, main)}</span>
              </div>
              {others.length > 0 ? (
                <dl className="mt-1 grid grid-cols-[minmax(0,2fr)_minmax(0,3fr)] gap-x-3 gap-y-1 font-normal">
                  {others.map((column) => (
                    <div key={columnKey(column)} className="contents">
                      <dt className="meta">{column.header}</dt>
                      <dd className="min-w-0 break-words text-right">{cell(line, column)}</dd>
                    </div>
                  ))}
                </dl>
              ) : null}
            </li>
          ))}
        </ul>
      ) : (
        <div className="table-region" role="region" aria-label="Statement lines" tabIndex={0} data-testid="statement-table">
          <table className="table">
            <caption className="sr-only">{`${statement.statement === 'pl' ? 'Profit and loss' : statement.statement === 'bs' ? 'Balance sheet' : 'Cash flow'} lines in ${code}`}</caption>
            <thead>
              <tr>
                <th scope="col">Line</th>
                {columns.map((column) => (
                  <th key={columnKey(column)} scope="col" className="text-right">
                    {column.header}
                    {column.sub ? <span className="block font-normal">{column.sub}</span> : null}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {statement.lines.map((line) => (
                <tr key={line.code} className={rowClass(line)} data-testid={`${prefix}-row-${line.code}`}>
                  <th scope="row" className="sticky-col">
                    {label(line)}
                  </th>
                  {columns.map((column) => (
                    <td key={columnKey(column)} className="text-right">
                      {cell(line, column)}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {statement.budget ? (
        <p className="meta" data-testid="budget-note">
          {statement.budget.available
            ? `Budget ${statement.budget.budget_code ?? ''}${statement.budget.label ? `: ${statement.budget.label}` : ''}. Budget and variance use the same signs as the statement; favourable or adverse is stated in words.`
            : 'No budget figures are available for this view.'}
        </p>
      ) : null}
      {typeof retention === 'number' ? (
        <dl aria-label="Retention disclosure" className="panel p-3">
          <Figure term="Retention held (contract asset) due after more than one year">
            <Money minor={retention} code={code} testId="fs-bs-retention-due-after-one-year" />
          </Figure>
        </dl>
      ) : null}
      {target ? <DrillPanel key={JSON.stringify(target.request)} root={target.request} label={target.label} onClose={() => setTarget(null)} /> : null}
    </div>
  )
}
