import { useId } from 'react'
import { Link, useSearchParams } from 'react-router'
import { EmptyState, ResourceView } from '../../components/DataState'
import { PageHeader } from '../../components/PageHeader'
import { RequirePermission } from '../../components/RequirePermission'
import { useAnnouncement } from '../../hooks/useAnnouncer'
import { useResource } from '../../hooks/useResource'
import { bankApi } from '../../services/bankApi'
import { formatDate, formatTimestamp, plural } from '../../services/format'
import type { ReconciliationStatus, ReconciliationSummary } from '../../types/bank'
import { PAGE_SIZE, useCompany, useDocLink } from '../documents/documentCommon'
import { Amount, Pager } from '../documents/DocumentUi'
import { RECON_STATUS_LABEL } from './bankCommon'
import { ReconStatusBadge, RowList, type RowColumn } from './bankUi'

export function ReconciliationsTable({ rows }: { rows: ReconciliationSummary[] }) {
  const link = useDocLink()
  const columns: RowColumn<ReconciliationSummary>[] = [
    {
      key: 'number',
      header: 'Reconciliation',
      rowHeader: true,
      cell: (row) => (
        <Link to={link(`/bank/reconciliations/${row.id}`)} className="code">
          {row.session_number}
        </Link>
      ),
    },
    {
      key: 'account',
      header: 'Bank account',
      cell: (row) => (
        <>
          <span className="code">{row.bank_account.code}</span> {row.bank_account.name}
        </>
      ),
    },
    {
      key: 'period',
      header: 'Period',
      cell: (row) => (
        <span className="num whitespace-nowrap">
          {formatDate(row.period_start)} to {formatDate(row.period_end)}
        </span>
      ),
    },
    { key: 'status', header: 'Status', cell: (row) => <ReconStatusBadge status={row.status} /> },
    {
      key: 'difference',
      header: 'Unreconciled difference',
      align: 'right',
      cell: (row) => <Amount minor={row.unreconciled_difference_minor} code={row.bank_account.currency_code} />,
    },
    { key: 'open', header: 'Open exceptions', align: 'right', cell: (row) => <span className="num">{row.open_exceptions}</span> },
    { key: 'prepared', header: 'Prepared by', cell: (row) => row.prepared_by.full_name },
    { key: 'signed', header: 'Signed off', cell: (row) => (row.signed_off_by ? `${row.signed_off_by.full_name}, ${formatTimestamp(row.signed_off_at ?? '')}` : 'Not signed off') },
  ]
  return <RowList label="Reconciliations" rows={rows} columns={columns} rowKey={(row) => row.id} />
}

const STATUSES: ReconciliationStatus[] = ['in_progress', 'pending_signoff', 'closed']

function ReconciliationsBody() {
  const company = useCompany()
  const statusId = useId()
  const [params, setParams] = useSearchParams()
  const status = (STATUSES as string[]).includes(params.get('status') ?? '') ? (params.get('status') as ReconciliationStatus) : undefined
  const offset = Math.max(0, Number(params.get('offset') ?? '0') || 0)
  const resource = useResource(`reconciliations:${company.id}:${status ?? ''}:${offset}`, (signal) =>
    bankApi.reconciliations({ companyId: company.id, status, limit: PAGE_SIZE, offset }, signal),
  )

  function update(changes: Record<string, string | null>) {
    setParams((previous) => {
      const next = new URLSearchParams(previous)
      for (const [key, value] of Object.entries(changes)) {
        if (value === null || value === '') next.delete(key)
        else next.set(key, value)
      }
      return next
    })
  }

  return (
    <div className="space-y-3">
      <div>
        <label htmlFor={statusId} className="label">
          Status
        </label>
        <select id={statusId} className="field w-56" value={status ?? ''} onChange={(event) => update({ status: event.target.value, offset: null })}>
          <option value="">All</option>
          {STATUSES.map((value) => (
            <option key={value} value={value}>
              {RECON_STATUS_LABEL[value]}
            </option>
          ))}
        </select>
      </div>
      <ResourceView resource={resource} what="reconciliations">
        {(page) => <ReconciliationsList page={page} status={status} offset={offset} entity={company.code} onPage={(next) => update({ offset: next === 0 ? null : String(next) })} />}
      </ResourceView>
    </div>
  )
}

function ReconciliationsList({
  page,
  status,
  offset,
  entity,
  onPage,
}: {
  page: { items: ReconciliationSummary[]; total: number }
  status: ReconciliationStatus | undefined
  offset: number
  entity: string
  onPage: (offset: number) => void
}) {
  const summary = page.total === 0 ? 'No reconciliations found.' : `Showing ${offset + 1} to ${offset + page.items.length} of ${plural(page.total, 'reconciliation')}.`
  useAnnouncement(summary)
  if (page.total === 0) {
    return (
      <EmptyState title={status ? 'No reconciliations with this status' : `No reconciliations in ${entity} yet`}>
        {status ? 'Choose another status to see more.' : 'Import a statement on the Statements tab, then start its reconciliation.'}
      </EmptyState>
    )
  }
  return (
    <div className="space-y-3">
      <ReconciliationsTable rows={page.items} />
      <Pager total={page.total} offset={offset} limit={PAGE_SIZE} shown={page.items.length} what="reconciliations" onPage={onPage} />
    </div>
  )
}

export function ReconciliationsPage() {
  const company = useCompany()
  return (
    <>
      <PageHeader title="Reconciliations">
        Bank reconciliations of {company.legal_name}: a statement matched against the ledger, adjusted, submitted and signed off by a second person.
      </PageHeader>
      <RequirePermission permission="bank.read" what="reconciliations">
        <ReconciliationsBody />
      </RequirePermission>
    </>
  )
}
