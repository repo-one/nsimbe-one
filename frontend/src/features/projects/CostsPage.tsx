import { useId, useState } from 'react'
import { PageHeader } from '../../components/PageHeader'
import { EmptyState, ResourceView } from '../../components/DataState'
import { RequirePermission } from '../../components/RequirePermission'
import { useResource } from '../../hooks/useResource'
import { formatDate } from '../../services/format'
import { projectsApi } from '../../services/projectsApi'
import type { ActualCostLine, ActualCosts, CostReport } from '../../types/projects'
import { Figure, type RowColumn } from '../bank/bankUi'
import { useCompany } from '../documents/documentCommon'
import { Amount } from '../documents/DocumentUi'
import { useMoneyText } from '../treasury/treasuryCommon'
import { DateInput } from '../treasury/treasuryUi'
import { CATEGORY_MAPPING_STATEMENT, COMMITTED_STATEMENT, reportingCurrencyStatement, takeOnLabel, useAsAt, useProject } from './projectsCommon'
import { CATEGORY_LABEL, COST_CATEGORY_ORDER, varianceWords } from './projectsMath'
import { DrCr, JournalRef, ProjectLink, Statement, RowList } from './projectsUi'

function CostReportTable({ report, code }: { report: CostReport; code: string }) {
  const text = useMoneyText()
  const money = (minor: number) => text(minor, code)
  const header = ['Category', 'Original budget', 'Current budget', 'Actual cost', 'Committed (not in the ledger)', 'Uncommitted estimate', 'Estimate at completion', 'Against the current budget']
  const totals = report.totals
  return (
    <div className="table-region" role="region" aria-label="Cost report by category" tabIndex={0} data-testid="cost-report">
      <table className="table">
        <caption className="sr-only">Cost report by category: budget, actual, committed, uncommitted estimate and estimate at completion</caption>
        <thead>
          <tr>
            {header.map((title, index) => (
              <th key={title} scope="col" className={index > 0 ? 'text-right' : undefined}>
                {title}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {report.rows.map((row) => (
            <tr key={row.category} data-testid={`cost-row-${row.category}`}>
              <th scope="row" className="sticky-col">
                {row.label || CATEGORY_LABEL[row.category]}
              </th>
              <td className="text-right">
                <Amount minor={row.original_budget_minor} code={code} />
              </td>
              <td className="text-right">
                <Amount minor={row.current_budget_minor} code={code} />
              </td>
              <td className="text-right">
                <Amount minor={row.actual_minor} code={code} />
              </td>
              <td className="text-right">
                <Amount minor={row.committed_minor} code={code} />
              </td>
              <td className="text-right">
                <Amount minor={row.uncommitted_minor} code={code} />
              </td>
              <td className="text-right">
                <Amount minor={row.eac_minor} code={code} />
              </td>
              <td className="text-right">{varianceWords(row.variance_minor, money)}</td>
            </tr>
          ))}
          <tr data-testid="cost-row-variations">
            <th scope="row" className="sticky-col">
              {report.variations_row.label}
            </th>
            <td className="text-right">
              <span className="meta">None</span>
            </td>
            <td className="text-right">
              <Amount minor={report.variations_row.current_budget_minor} code={code} />
            </td>
            <td colSpan={5} />
          </tr>
        </tbody>
        <tfoot>
          <tr data-testid="cost-row-total">
            <th scope="row" className="sticky-col">
              Total
            </th>
            <td className="text-right">
              <Amount minor={totals.original_budget_minor} code={code} />
            </td>
            <td className="text-right">
              <Amount minor={totals.current_budget_minor} code={code} />
            </td>
            <td className="text-right">
              <Amount minor={totals.actual_minor} code={code} />
            </td>
            <td className="text-right">
              <Amount minor={totals.committed_minor} code={code} />
            </td>
            <td className="text-right">
              <Amount minor={totals.uncommitted_minor} code={code} />
            </td>
            <td className="text-right">
              <Amount minor={totals.eac_minor} code={code} />
            </td>
            <td className="text-right">{varianceWords(totals.variance_minor, money)}</td>
          </tr>
        </tfoot>
      </table>
    </div>
  )
}

function ActualLinesTable({ costs }: { costs: ActualCosts }) {
  const code = costs.currency_code
  const label = takeOnLabel(costs.take_on?.label)
  const columns: RowColumn<ActualCostLine>[] = [
    {
      key: 'source',
      header: 'Source',
      rowHeader: true,
      cell: (row) =>
        row.source === 'take_on' ? (
          <span data-testid="take-on-line">
            {label}
            {row.take_on_id !== null ? (
              <>
                {' '}
                <ProjectLink to={`/projects/${costs.project_id}/budget`} hash={`take-on-${row.take_on_id}`}>View the take-on record</ProjectLink>
              </>
            ) : null}
          </span>
        ) : (
          <>
            {row.journal_id !== null ? <JournalRef id={row.journal_id} number={row.journal_number} /> : <span className="code">{row.journal_number}</span>}
            {row.line_number !== null ? <span className="meta"> line {row.line_number}</span> : null}
          </>
        ),
    },
    { key: 'date', header: 'GL date', cell: (row) => <span className="num whitespace-nowrap">{formatDate(row.gl_date)}</span> },
    { key: 'account', header: 'Account', cell: (row) => (row.account_code ? <span className="code">{row.account_code}</span> : <span className="meta">None</span>) },
    { key: 'category', header: 'Category', cell: (row) => CATEGORY_LABEL[row.category] },
    { key: 'counterparty', header: 'Counterparty', cell: (row) => row.counterparty_code ?? <span className="meta">None</span> },
    { key: 'reference', header: 'Reference', cell: (row) => row.reference ?? <span className="meta">None</span> },
    { key: 'amount', header: 'Amount', align: 'right', cell: (row) => (row.source === 'take_on' ? <Amount minor={row.amount_minor} code={code} /> : <DrCr minor={row.amount_minor} code={code} />) },
  ]
  return <RowList label="Actual cost lines" rows={costs.lines} columns={columns} rowKey={(row) => `${row.source}:${row.journal_id ?? row.take_on_id}:${row.line_number ?? 0}:${row.category}:${row.amount_minor}`} testId="actual-lines" />
}

function ActualCostsSection({ asAt }: { asAt: string }) {
  const project = useProject()
  const company = useCompany()
  const filterId = useId()
  const [category, setCategory] = useState('')
  const resource = useResource(`pf-actuals:${company.id}:${project.id}:${asAt}:${category}`, (signal) => projectsApi.actualCosts(project.id, asAt, category || undefined, signal))
  return (
    <section aria-labelledby="actual-lines-heading" className="space-y-3">
      <h2 id="actual-lines-heading">Actual cost: where it comes from</h2>
      <p className="meta">Actual cost is the cost brought forward at go-live plus posted ledger entries that carry this project on a cost of sales or expense account. Each ledger line links to its journal.</p>
      <div>
        <label htmlFor={filterId} className="label">
          Category
        </label>
        <select id={filterId} className="field w-64" value={category} onChange={(event) => setCategory(event.target.value)}>
          <option value="">All categories</option>
          {COST_CATEGORY_ORDER.map((entry) => (
            <option key={entry} value={entry}>
              {CATEGORY_LABEL[entry]}
            </option>
          ))}
        </select>
      </div>
      <ResourceView resource={resource} what="actual cost lines" rows={5}>
        {(costs) => (
          <div className="space-y-3">
            <dl aria-label="Actual cost reconciliation" className="panel p-4">
              <Figure term="Actual cost to date" testId="actual-total" strong>
                <Amount minor={costs.total_minor} code={costs.currency_code} />
              </Figure>
              <Figure term="Brought forward at go-live" testId="actual-take-on">
                <Amount minor={costs.take_on_minor} code={costs.currency_code} />
              </Figure>
              <Figure term="Posted ledger entries for this project on cost accounts" testId="actual-ledger">
                <Amount minor={costs.ledger_minor} code={costs.currency_code} />
              </Figure>
            </dl>
            {costs.take_on ? <Statement testId="take-on-statement">{takeOnLabel(costs.take_on.label)}. Take-on reference {costs.take_on.reference}: it is a sub-ledger record, not a journal.</Statement> : null}
            {costs.lines.length === 0 ? <EmptyState title="No actual cost lines">No cost has been brought forward or posted for this project{category ? ' in this category' : ''} up to {formatDate(costs.as_at)}.</EmptyState> : <ActualLinesTable costs={costs} />}
          </div>
        )}
      </ResourceView>
    </section>
  )
}

function CostReportSection({ asAt }: { asAt: string }) {
  const project = useProject()
  const company = useCompany()
  const report = useResource(`pf-cost-report:${company.id}:${project.id}:${asAt}`, (signal) => projectsApi.costReport(project.id, asAt, signal))
  return (
    <section aria-labelledby="cost-report-heading" className="space-y-3">
      <h2 id="cost-report-heading">Cost report</h2>
      <ResourceView resource={report} what="the cost report" rows={7}>
        {(data) => (
          <div className="space-y-3">
            <p className="meta">
              As at {formatDate(data.as_at)}. {reportingCurrencyStatement(company.functional_currency.code)} Over or under budget is the estimate at completion less the current budget.
            </p>
            <CostReportTable report={data} code={company.functional_currency.code} />
            <Statement testId="committed-statement">{COMMITTED_STATEMENT}</Statement>
            <p className="meta" data-testid="category-mapping">
              {CATEGORY_MAPPING_STATEMENT}
            </p>
          </div>
        )}
      </ResourceView>
    </section>
  )
}

export function CostsPage() {
  const project = useProject()
  const asAt = useAsAt()
  return (
    <>
      <PageHeader title={`${project.label}: Costs`}>Budget, actual cost, commitments and the estimate at completion for each cost category, and the lines behind the actual cost.</PageHeader>
      <RequirePermission permission="projects.finance.read" what="project costs">
        <div className="space-y-6">
          <DateInput label="As at" field={asAt} />
          <CostReportSection asAt={asAt.valid} />
          <ActualCostsSection asAt={asAt.valid} />
        </div>
      </RequirePermission>
    </>
  )
}
