import { PageHeader } from '../../components/PageHeader'
import { EmptyState, ResourceView } from '../../components/DataState'
import { RequirePermission } from '../../components/RequirePermission'
import { useResource } from '../../hooks/useResource'
import { formatDate } from '../../services/format'
import { projectsApi } from '../../services/projectsApi'
import type { CommitmentLine, Commitments } from '../../types/projects'
import { Figure, type RowColumn } from '../bank/bankUi'
import { useCompany, useDocLink } from '../documents/documentCommon'
import { Amount, GuardedLink } from '../documents/DocumentUi'
import { DateInput } from '../treasury/treasuryUi'
import { COMMITTED_STATEMENT, reportingCurrencyStatement, useAsAt, useProject } from './projectsCommon'
import { CATEGORY_LABEL, COST_CATEGORY_ORDER } from './projectsMath'
import { RowList, Statement } from './projectsUi'

/** A functional amount; an excluded line has none and says why. */
function FunctionalAmount({ minor, code }: { minor: number | null; code: string }) {
  return minor === null ? <span className="meta">Excluded</span> : <Amount minor={minor} code={code} />
}

function CommitmentLinesTable({ data }: { data: Commitments }) {
  const link = useDocLink()
  const code = data.currency_code
  const columns: RowColumn<CommitmentLine>[] = [
    {
      key: 'po',
      header: 'Purchase order',
      rowHeader: true,
      cell: (row) => (
        <>
          <GuardedLink permission="ap.read" to={link(`/procurement/purchase-orders/${row.purchase_order_id}`)} className="code">
            {row.po_number}
          </GuardedLink>
          <span className="meta"> line {row.line_number}</span>
          <br />
          <span className="meta">Ordered {formatDate(row.order_date)}</span>
        </>
      ),
    },
    { key: 'supplier', header: 'Supplier', cell: (row) => <>{row.supplier_name}</> },
    {
      key: 'description',
      header: 'Description',
      cell: (row) => (
        <>
          {row.description}
          <br />
          <span className="meta">
            {CATEGORY_LABEL[row.category]}, account {row.account_code}
          </span>
        </>
      ),
    },
    { key: 'ordered', header: 'Ordered', align: 'right', cell: (row) => <FunctionalAmount minor={row.ordered_minor} code={code} /> },
    { key: 'received', header: 'Received', align: 'right', cell: (row) => <FunctionalAmount minor={row.received_minor} code={code} /> },
    { key: 'invoiced', header: 'Invoiced', align: 'right', cell: (row) => <FunctionalAmount minor={row.invoiced_minor} code={code} /> },
    {
      key: 'open',
      header: 'Open commitment',
      align: 'right',
      cell: (row) => (
        <>
          <FunctionalAmount minor={row.open_minor} code={code} />
          {row.currency_code !== code ? (
            <span className="meta block">
              <Amount minor={row.open_transaction_minor} code={row.currency_code} />
              {row.exchange_rate ? ` at ${row.exchange_rate}` : ''}
            </span>
          ) : null}
          {row.flag ? (
            <span className="block font-medium text-danger-700" data-testid="commitment-flag">
              {row.flag}. Excluded from every total.
            </span>
          ) : null}
        </>
      ),
    },
  ]
  return <RowList label="Purchase order lines" rows={data.lines} columns={columns} rowKey={(row) => row.line_id} testId="commitment-lines" />
}

function CommitmentsBody({ asAt }: { asAt: string }) {
  const project = useProject()
  const company = useCompany()
  const resource = useResource(`pf-commitments:${company.id}:${project.id}:${asAt}`, (signal) => projectsApi.commitments(project.id, asAt, signal))
  return (
    <ResourceView resource={resource} what="commitments" rows={5}>
      {(data) => (
        <div className="space-y-4">
          <p className="meta">
            As at {formatDate(data.as_at)}. {reportingCurrencyStatement(data.currency_code)} A purchase order in another currency is converted at the rate of the as-at date.
          </p>
          <Statement testId="committed-statement">{COMMITTED_STATEMENT}</Statement>
          {data.excluded_count > 0 ? (
            <Statement tone="warn" testId="excluded-notice">
              {data.excluded_count === 1 ? '1 line has' : `${data.excluded_count} lines have`} no exchange rate for the as-at date and {data.excluded_count === 1 ? 'is' : 'are'} left out of the totals: {data.flags.join('; ')}.
            </Statement>
          ) : null}
          <dl aria-label="Commitment totals" className="panel p-4">
            <Figure term="Open commitments (ordered but not yet invoiced)" testId="commit-open" strong>
              <Amount minor={data.total_minor} code={data.currency_code} />
            </Figure>
            <Figure term="Ordered" testId="commit-ordered">
              <Amount minor={data.ordered_minor} code={data.currency_code} />
            </Figure>
            <Figure term="Received (goods receipts)" testId="commit-received">
              <Amount minor={data.received_minor} code={data.currency_code} />
            </Figure>
            <Figure term="Invoiced" testId="commit-invoiced">
              <Amount minor={data.invoiced_minor} code={data.currency_code} />
            </Figure>
            {COST_CATEGORY_ORDER.filter((category) => (data.by_category[category] ?? 0) !== 0).map((category) => (
              <Figure key={category} term={`Open commitments: ${CATEGORY_LABEL[category]}`} testId={`commit-open-${category}`}>
                <Amount minor={data.by_category[category]} code={data.currency_code} />
              </Figure>
            ))}
          </dl>
          {data.lines.length === 0 ? <EmptyState title="No open purchase-order commitments">Approved purchase orders that carry this project appear here until they are invoiced.</EmptyState> : <CommitmentLinesTable data={data} />}
        </div>
      )}
    </ResourceView>
  )
}

export function CommitmentsPage() {
  const project = useProject()
  const asAt = useAsAt()
  return (
    <>
      <PageHeader title={`${project.label}: Commitments`}>Approved purchase-order lines that carry this project: what was ordered, received and invoiced, and what is still open.</PageHeader>
      <RequirePermission permission="projects.finance.read" what="project commitments">
        <div className="space-y-4">
          <DateInput label="As at" field={asAt} />
          <CommitmentsBody asAt={asAt.valid} />
        </div>
      </RequirePermission>
    </>
  )
}
