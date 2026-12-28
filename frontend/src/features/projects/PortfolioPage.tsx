import { EmptyState, ResourceView } from '../../components/DataState'
import { PageHeader } from '../../components/PageHeader'
import { RequirePermission } from '../../components/RequirePermission'
import { useCan } from '../../app/permissions'
import { useAnnouncement } from '../../hooks/useAnnouncer'
import { useResource } from '../../hooks/useResource'
import { formatDate, plural } from '../../services/format'
import { projectsApi } from '../../services/projectsApi'
import type { CompanyRetention, Portfolio, PortfolioRow, RetentionSummaryRow } from '../../types/projects'
import { Chip, Figure, type RowColumn } from '../bank/bankUi'
import { useCompany } from '../documents/documentCommon'
import { Amount } from '../documents/DocumentUi'
import { DateInput } from '../treasury/treasuryUi'
import { PROJECT_STATUS_LABEL, reportingCurrencyStatement, useAsAt } from './projectsCommon'
import { Pct, ProjectLink, RowList } from './projectsUi'

function PortfolioTable({ portfolio }: { portfolio: Portfolio }) {
  const code = portfolio.currency_code ?? ''
  const columns: RowColumn<PortfolioRow>[] = [
    {
      key: 'project',
      header: 'Project',
      rowHeader: true,
      cell: (row) => (
        <>
          <ProjectLink to={`/projects/${row.project_id}/summary`} className="code">
            {row.project_code}
          </ProjectLink>
          <br />
          <span className="meta">{row.project_name}</span>
        </>
      ),
    },
    { key: 'status', header: 'Status', cell: (row) => <Chip label={PROJECT_STATUS_LABEL[row.status] ?? row.status} tone={row.status === 'active' ? 'ok' : row.status === 'on_hold' ? 'proposed' : 'closed'} /> },
    { key: 'contract', header: 'Contract value', align: 'right', cell: (row) => <Amount minor={row.contract_value_minor} code={code} /> },
    { key: 'budget', header: 'Current budget', align: 'right', cell: (row) => <Amount minor={row.current_budget_minor} code={code} /> },
    { key: 'actual', header: 'Actual cost', align: 'right', cell: (row) => <Amount minor={row.actual_cost_to_date_minor} code={code} /> },
    { key: 'committed', header: 'Committed (not in the ledger)', align: 'right', cell: (row) => <Amount minor={row.open_commitments_minor} code={code} /> },
    { key: 'eac', header: 'Estimate at completion', align: 'right', cell: (row) => <Amount minor={row.revised_estimated_total_cost_eac_minor} code={code} /> },
    {
      key: 'margin',
      header: 'Revised margin',
      align: 'right',
      cell: (row) => (
        <>
          <Amount minor={row.revised_forecast_margin_minor} code={code} />
          <br />
          <span className="meta">
            <Pct value={row.revised_margin_pct} /> of revised contract value
          </span>
        </>
      ),
    },
    {
      key: 'overrun',
      header: 'Against the original budget',
      cell: (row) => <Chip label={row.overrun_flag ? 'Overrun: actual plus committed is over budget' : 'Within budget'} tone={row.overrun_flag ? 'attention' : 'ok'} />,
    },
  ]
  return <RowList label="Project portfolio" rows={portfolio.items} columns={columns} rowKey={(row) => row.project_id} testId="portfolio-table" />
}

function PortfolioSection({ asAt }: { asAt: string }) {
  const company = useCompany()
  const resource = useResource(`portfolio:${company.id}:${asAt}`, (signal) => projectsApi.portfolio(company.id, asAt, signal))
  const summary = resource.data ? (resource.data.total === 0 ? 'No projects.' : `${plural(resource.data.total, 'project')}.`) : null
  useAnnouncement(summary)
  return (
    <section aria-labelledby="portfolio-heading" className="space-y-3">
      <h2 id="portfolio-heading">Projects</h2>
      <ResourceView resource={resource} what="the project portfolio" rows={6}>
        {(portfolio) =>
          portfolio.total === 0 ? (
            <EmptyState title="No projects in this entity">Projects of {company.legal_name} appear here with their budget, cost and margin.</EmptyState>
          ) : (
            <div className="space-y-2">
              <p className="meta">
                As at {formatDate(portfolio.as_at)}. {reportingCurrencyStatement(portfolio.currency_code ?? company.functional_currency.code)} Committed cost is approved purchase-order value that is not in the ledger; it is shown beside actual cost, never inside it.
              </p>
              <PortfolioTable portfolio={portfolio} />
            </div>
          )
        }
      </ResourceView>
    </section>
  )
}

function RetentionOverviewTable({ data }: { data: CompanyRetention }) {
  const columns: RowColumn<RetentionSummaryRow>[] = [
    {
      key: 'contract',
      header: 'Contract',
      rowHeader: true,
      cell: (row) => (
        <ProjectLink to={`/projects/${row.project_id}/retention`} className="code">
          {row.contract_number}
        </ProjectLink>
      ),
    },
    { key: 'project', header: 'Project', cell: (row) => <span className="code">{row.project_code}</span> },
    { key: 'customer', header: 'Customer', cell: (row) => row.customer.name },
    { key: 'held', header: 'Retention held', align: 'right', cell: (row) => <Amount minor={row.held_minor} code={data.currency_code} /> },
    { key: 'due', header: 'Due after more than one year', align: 'right', cell: (row) => <Amount minor={row.due_after_one_year_minor} code={data.currency_code} /> },
    {
      key: 'next',
      header: 'Next release expected',
      cell: (row) =>
        row.ambiguous ? (
          <span data-testid={`ambiguous-${row.contract_id}`}>Ambiguous: {row.ambiguity_reason ?? 'more than one active contract has the same customer and project.'}</span>
        ) : row.next_expected_date ? (
          <span className="num whitespace-nowrap">{formatDate(row.next_expected_date)}</span>
        ) : (
          <span className="meta">Nothing held</span>
        ),
    },
  ]
  return <RowList label="Retention by contract" rows={data.items} columns={columns} rowKey={(row) => row.contract_id} />
}

function RetentionOverview({ asAt }: { asAt: string }) {
  const company = useCompany()
  const resource = useResource(`company-retention:${company.id}:${asAt}`, (signal) => projectsApi.companyRetention(company.id, asAt, signal))
  return (
    <section aria-labelledby="retention-overview-heading" className="space-y-3">
      <h2 id="retention-overview-heading">Retention held by customers</h2>
      <p className="meta">Retention is a contract asset (account 1110) until it is released on a certificate. The disclosure of what falls due after more than one year is on each contract.</p>
      <ResourceView resource={resource} what="retention" rows={3}>
        {(data) =>
          data.total === 0 ? (
            <EmptyState title="No contracts with retention">Contracts that hold retention are listed here with the amount held and when it is due.</EmptyState>
          ) : (
            <div className="space-y-3">
              <dl aria-label="Retention totals" className="panel p-4">
                <Figure term={`Retention held at ${formatDate(data.as_at)}`} testId="company-retention-held">
                  <Amount minor={data.held_minor} code={data.currency_code} />
                </Figure>
                <Figure term="Of which due after more than one year" testId="company-retention-due-after-one-year">
                  <Amount minor={data.due_after_one_year_minor} code={data.currency_code} />
                </Figure>
              </dl>
              <RetentionOverviewTable data={data} />
            </div>
          )
        }
      </ResourceView>
    </section>
  )
}

function PortfolioBody() {
  const can = useCan()
  const asAt = useAsAt()
  return (
    <div className="space-y-6">
      <DateInput label="As at" field={asAt} />
      {can('projects.finance.read') ? (
        <PortfolioSection asAt={asAt.valid} />
      ) : (
        <p className="meta">Your role can prepare retention releases but does not include the project portfolio, so only retention is shown.</p>
      )}
      <RetentionOverview asAt={asAt.valid} />
    </div>
  )
}

export function PortfolioPage() {
  const company = useCompany()
  return (
    <>
      <PageHeader title="Project Finance">
        The projects of {company.legal_name}: budget, commitments, actual cost, revenue and forecast margin, with every figure traceable to its source. Revenue is recognised on an illustrative cost-to-cost basis and nothing on these screens posts a journal.
      </PageHeader>
      <RequirePermission permission={['projects.finance.read', 'projects.retention.prepare']} what="Project Finance">
        <PortfolioBody />
      </RequirePermission>
    </>
  )
}
