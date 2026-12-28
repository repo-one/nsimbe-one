import { useState } from 'react'
import { Link, useParams } from 'react-router'
import { useCan } from '../../app/permissions'
import { useMe } from '../../app/session-context'
import { EmptyState, ResourceView } from '../../components/DataState'
import { PencilIcon, PlusIcon } from '../../components/icons'
import { PageHeader } from '../../components/PageHeader'
import { RequirePermission } from '../../components/RequirePermission'
import { useResource } from '../../hooks/useResource'
import { formatDate, formatTimestamp } from '../../services/format'
import { formatMoney } from '../../services/money'
import { requisitionsApi } from '../../services/requisitionsApi'
import { UNIT_LABEL, useCompany, useCurrencyFor, useDocLink, type ActionSpec, type DetailContext } from '../documents/documentCommon'
import { ActionBar, Amount, BackLink, DetailList, DetailShell, Field, Note, ResultNotice } from '../documents/DocumentUi'
import type { RowColumn } from '../bank/bankUi'
import { StateBadge } from '../expenses/expensesCommon'
import type { Requisition, RequisitionLine, RequisitionStatus, RequisitionSummary } from '../../types/workforce'
import { RowList } from '../projects/projectsUi'
import { REQUISITION_STATUS_LABEL } from './requisitionForm'

const READ = ['procurement.requisitions.create', 'procurement.requisitions.approve', 'procurement.po.prepare', 'ap.read']

const TONE: Record<RequisitionStatus, 'draft' | 'pending' | 'ok' | 'done' | 'bad'> = { draft: 'draft', pending_approval: 'pending', approved: 'ok', rejected: 'bad', converted: 'done', cancelled: 'bad' }

function RequisitionStatusBadge({ status }: { status: RequisitionStatus }) {
  return <StateBadge label={REQUISITION_STATUS_LABEL[status] ?? status} tone={TONE[status] ?? 'draft'} />
}

const NOT_A_COMMITMENT =
  'A requisition posts nothing and is not a commitment. Only its purchase order, once approved, is a commitment. Contractor purchase orders are not raised from requisitions.'

// ---- List ---------------------------------------------------------------------------------------------------------

export function RequisitionsPage() {
  const company = useCompany()
  const can = useCan()
  const link = useDocLink()
  const [scope, setScope] = useState<'mine' | 'all'>('mine')
  const [status, setStatus] = useState('')
  const canAll = can('procurement.requisitions.approve') || can('procurement.po.prepare') || can('ap.read')
  const mine = scope === 'mine' || !canAll
  return (
    <>
      <PageHeader title="Requisitions">Requests to buy, raised by employees for {company.legal_name}. A budget holder approves each one; procurement then converts it into a draft purchase order.</PageHeader>
      <RequirePermission permission={READ} what="requisitions">
        <div className="space-y-4">
          <div className="flex flex-wrap items-end gap-3">
            {can('procurement.requisitions.create') ? (
              <Link to={link('/procurement/requisitions/new')} className="btn-primary no-underline hover:text-white">
                <PlusIcon />
                New requisition
              </Link>
            ) : null}
            {canAll ? (
              <div>
                <label htmlFor="req-scope" className="label">
                  Show
                </label>
                <select id="req-scope" className="field w-60" value={scope} onChange={(event) => setScope(event.target.value as 'mine' | 'all')}>
                  <option value="mine">My requisitions</option>
                  <option value="all">All requisitions in {company.code}</option>
                </select>
              </div>
            ) : null}
            <div>
              <label htmlFor="req-status" className="label">
                Status
              </label>
              <select id="req-status" className="field w-64" value={status} onChange={(event) => setStatus(event.target.value)}>
                <option value="">All</option>
                {(Object.keys(REQUISITION_STATUS_LABEL) as RequisitionStatus[]).map((item) => (
                  <option key={item} value={item}>
                    {REQUISITION_STATUS_LABEL[item]}
                  </option>
                ))}
              </select>
            </div>
          </div>
          <RequisitionsList mine={mine} status={status} />
          <p className="meta" data-testid="req-not-commitment">
            {NOT_A_COMMITMENT}
          </p>
        </div>
      </RequirePermission>
    </>
  )
}

/** The list itself: it loads only inside the permission gate. */
function RequisitionsList({ mine, status }: { mine: boolean; status: string }) {
  const company = useCompany()
  const link = useDocLink()
  const resource = useResource(`reqs:${company.id}:${mine}:${status}`, (signal) => requisitionsApi.list({ companyId: company.id, mine, status }, signal))
  const columns: RowColumn<RequisitionSummary>[] = [
    {
      key: 'number',
      header: 'Requisition',
      rowHeader: true,
      cell: (row) => (
        <Link to={link(`/procurement/requisitions/${row.id}`)} className="code">
          {row.requisition_number}
        </Link>
      ),
    },
    { key: 'requester', header: 'Requested by', cell: (row) => row.requested_by.full_name },
    { key: 'description', header: 'Description', cell: (row) => row.description ?? <span className="meta">None</span> },
    { key: 'needed', header: 'Needed by', cell: (row) => (row.needed_by ? <span className="num whitespace-nowrap">{formatDate(row.needed_by)}</span> : <span className="meta">Not set</span>) },
    { key: 'status', header: 'Status', cell: (row) => <RequisitionStatusBadge status={row.status} /> },
    {
      key: 'po',
      header: 'Purchase order',
      cell: (row) =>
        row.purchase_order ? (
          <Link to={link(`/procurement/purchase-orders/${row.purchase_order.id}`)} className="code">
            {row.purchase_order.number}
          </Link>
        ) : (
          <span className="meta">None</span>
        ),
    },
    { key: 'total', header: 'Value', align: 'right', cell: (row) => <Amount minor={row.total_minor} code={row.currency_code} /> },
  ]
  return (
    <ResourceView resource={resource} what="requisitions">
      {(page) =>
        page.total === 0 ? (
          <EmptyState title={status !== '' ? 'No requisitions with this status' : `No requisitions in ${company.code} yet`}>{status !== '' ? 'Choose another status to see more.' : 'Requisitions raised here will be listed.'}</EmptyState>
        ) : (
          <RowList label={`${company.code} requisitions`} rows={page.items} columns={columns} rowKey={(row) => row.id} testId="requisitions-list" />
        )
      }
    </ResourceView>
  )
}

// ---- Detail -------------------------------------------------------------------------------------------------------

function useRequisitionSpecs(req: Requisition): Record<string, ActionSpec> {
  const link = useDocLink()
  const currency = useCurrencyFor()(req.currency_code)
  const name = req.requisition_number
  return {
    submit: {
      label: 'Submit for approval',
      variant: 'primary',
      title: `Submit ${name} for approval?`,
      description: 'Once submitted the requisition cannot be edited. A budget holder, not you, approves it.',
      confirmLabel: 'Submit requisition',
      run: async () => {
        await requisitionsApi.submit(req.id)
        return { message: `Requisition ${name} submitted for approval.` }
      },
    },
    approve: {
      label: 'Approve',
      variant: 'primary',
      title: `Approve ${name}?`,
      description: `You are approving a request to buy ${formatMoney(req.total_minor, currency)} for ${req.requested_by.full_name}. Procurement then converts it into a draft purchase order. Nothing is posted.`,
      confirmLabel: 'Approve requisition',
      run: async () => {
        await requisitionsApi.approve(req.id)
        return { message: `Requisition ${name} approved.` }
      },
    },
    reject: {
      label: 'Reject',
      title: `Reject ${name}?`,
      description: 'The requester sees your reason.',
      confirmLabel: 'Reject requisition',
      fields: [{ key: 'reason', label: 'Reason', type: 'textarea', required: true, min: 3, max: 500, hint: '3 to 500 characters.' }],
      run: async (values) => {
        await requisitionsApi.reject(req.id, values.reason ?? '')
        return { message: `Requisition ${name} rejected.` }
      },
    },
    convert: {
      label: 'Convert to purchase order',
      variant: 'primary',
      title: `Convert ${name} to a purchase order?`,
      description: 'This creates one draft purchase order from the approved lines. The draft then follows the usual purchase order approval. The requisition cannot be converted twice.',
      confirmLabel: 'Create draft purchase order',
      fields: [
        { key: 'supplier_code', label: 'Supplier code', type: 'text', required: false, max: 50, hint: 'Needed when no line names a suggested supplier.' },
        { key: 'order_date', label: 'Order date', type: 'date', required: false, hint: 'Optional. Left blank, the default order date is used.' },
      ],
      run: async (values) => {
        const order = await requisitionsApi.convert(req.id, { ...(values.supplier_code ? { supplier_code: values.supplier_code } : {}), ...(values.order_date ? { order_date: values.order_date } : {}) })
        return { message: `Requisition ${name} converted to draft purchase order ${order.po_number}.`, navigateTo: link(`/procurement/purchase-orders/${order.id}`) }
      },
    },
  }
}

function RequisitionView({ req, context }: { req: Requisition; context: DetailContext }) {
  const me = useMe()
  const link = useDocLink()
  const specs = useRequisitionSpecs(req)
  const own = req.requested_by.id === me.user.id
  const canDecide = req.allowed_actions.includes('approve') || req.allowed_actions.includes('reject')
  const columns: RowColumn<RequisitionLine>[] = [
    { key: 'line', header: 'Line', rowHeader: true, cell: (row) => <span className="num">{row.line_number}</span> },
    { key: 'description', header: 'Description', cell: (row) => row.description },
    { key: 'account', header: 'Account', cell: (row) => <><span className="code">{row.account.code}</span> {row.account.name}</> },
    { key: 'project', header: 'Project', cell: (row) => (row.project ? row.project.code : <span className="meta">None</span>) },
    { key: 'quantity', header: 'Quantity', align: 'right', cell: (row) => <span className="num">{row.quantity} {UNIT_LABEL[row.unit] ?? row.unit}</span> },
    { key: 'price', header: 'Unit price', align: 'right', cell: (row) => <Amount minor={row.unit_price_minor} code={req.currency_code} /> },
    { key: 'amount', header: 'Value', align: 'right', cell: (row) => <Amount minor={row.amount_minor} code={req.currency_code} /> },
    { key: 'supplier', header: 'Suggested supplier', cell: (row) => (row.suggested_supplier ? <><span className="code">{row.suggested_supplier.code}</span> {row.suggested_supplier.name}</> : <span className="meta">None</span>) },
  ]
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-3">
        <h2 className="code text-lg" data-testid="req-number">
          {req.requisition_number}
        </h2>
        <RequisitionStatusBadge status={req.status} />
      </div>
      <ResultNotice result={context.result} />
      {req.status === 'pending_approval' && own && !canDecide ? <Note testId="sod-note">You raised this requisition, so a different budget holder must approve or reject it (segregation of duties).</Note> : null}
      {req.status === 'pending_approval' && !own && !canDecide ? <p className="meta">Waiting for a budget holder who may approve it.</p> : null}
      {req.status === 'rejected' ? (
        <section aria-labelledby="req-rejection" className="panel border-danger-700 bg-danger-50 p-4 text-danger-700">
          <h2 id="req-rejection">Rejected{req.rejected_by ? ` by ${req.rejected_by.full_name}` : ''}</h2>
          <p className="mt-1" data-testid="req-rejection-reason">
            {req.rejection_reason}
          </p>
        </section>
      ) : null}

      <ActionBar allowed={req.allowed_actions} order={['submit', 'approve', 'reject', 'convert']} specs={specs} onDone={context.done} emptyText="No actions are available to you on this requisition right now.">
        {req.allowed_actions.includes('edit') ? (
          <Link to={link(`/procurement/requisitions/${req.id}/edit`)} className="btn-secondary no-underline">
            <PencilIcon />
            Edit draft
          </Link>
        ) : null}
      </ActionBar>

      <section aria-labelledby="req-details" className="panel p-4 max-md:p-3">
        <h2 id="req-details">Details</h2>
        <DetailList>
          <Field term="Requested by">{req.requested_by.full_name}</Field>
          <Field term="Needed by">{req.needed_by ? <span className="num">{formatDate(req.needed_by)}</span> : 'Not set'}</Field>
          {req.description ? <Field term="Description">{req.description}</Field> : null}
          <Field term="Value">
            <span data-testid="req-value">
              <Amount minor={req.total_minor} code={req.currency_code} />
            </span>
          </Field>
          <Field term="Raised">{formatTimestamp(req.created_at)}</Field>
          {req.approved_by ? (
            <Field term="Approved by">
              {req.approved_by.full_name}
              {req.approved_at ? `, ${formatTimestamp(req.approved_at)}` : ''}
            </Field>
          ) : null}
          <Field term="Purchase order">
            {req.purchase_order ? (
              <Link to={link(`/procurement/purchase-orders/${req.purchase_order.id}`)} className="code" data-testid="req-po-link">
                {req.purchase_order.number}
              </Link>
            ) : (
              <span className="meta">Not converted</span>
            )}
          </Field>
          {req.converted_by ? (
            <Field term="Converted by">
              {req.converted_by.full_name}
              {req.converted_at ? `, ${formatTimestamp(req.converted_at)}` : ''}
            </Field>
          ) : null}
        </DetailList>
      </section>

      <section aria-labelledby="req-lines" className="space-y-2">
        <h2 id="req-lines">Lines</h2>
        <RowList label={`Lines of ${req.requisition_number}`} rows={req.lines} columns={columns} rowKey={(row) => row.line_number} testId="req-lines" />
      </section>
      <p className="meta" data-testid="req-not-commitment">
        {NOT_A_COMMITMENT}
      </p>
    </div>
  )
}

export function RequisitionDetailPage() {
  const params = useParams()
  const id = Number(params.id)
  const link = useDocLink()
  return (
    <>
      <PageHeader title="Requisition">
        <BackLink to={link('/procurement/requisitions')}>Back to requisitions</BackLink>
      </PageHeader>
      <RequirePermission permission={READ} what="requisitions">
        {Number.isInteger(id) && id > 0 ? (
          <DetailShell key={id} id={id} what="requisition" load={(value, signal) => requisitionsApi.get(value, signal)}>
            {(req, context) => <RequisitionView req={req} context={context} />}
          </DetailShell>
        ) : (
          <EmptyState title="Requisition not found">There is no requisition at this address.</EmptyState>
        )}
      </RequirePermission>
    </>
  )
}
