import { useId, useState, type FormEvent } from 'react'
import { Link, useParams } from 'react-router'
import { useCan } from '../../app/permissions'
import { useMe } from '../../app/session-context'
import { EmptyState } from '../../components/DataState'
import { PencilIcon, PlusIcon } from '../../components/icons'
import { PageHeader } from '../../components/PageHeader'
import { RequirePermission } from '../../components/RequirePermission'
import { useAnnouncer } from '../../hooks/useAnnouncer'
import { apApi } from '../../services/apApi'
import { formatDate, formatTimestamp } from '../../services/format'
import { formatMoney } from '../../services/money'
import { formatCenti } from '../../services/quantity'
import type { PoAction, PurchaseOrder, PurchaseOrderSummary } from '../../types/ap'
import { UNIT_LABEL, useCompany, useCurrencyFor, useDocLink, type ActionSpec, type DetailContext } from '../documents/documentCommon'
import { DocumentList, type Column } from '../documents/DocumentList'
import { ActionBar, Amount, BackLink, DetailList, DetailShell, Field, GuardedLink, Note, ResultNotice, StatusBadge } from '../documents/DocumentUi'
import { ErrorSummary, FormActions, FormField } from '../documents/FormKit'
import { summaryItems, useSubmission } from '../documents/formState'
import { ConfirmDialog } from '../gl/GlUi'
import { validateReceipt, type ReceiptLineForm } from './poForm'

const STATUS_FILTER = [
  { value: 'draft', label: 'Draft' },
  { value: 'pending_approval', label: 'Awaiting approval' },
  { value: 'approved', label: 'Approved' },
  { value: 'rejected', label: 'Rejected' },
  { value: 'cancelled', label: 'Cancelled' },
  { value: 'closed', label: 'Closed' },
]

export function PurchaseOrdersPage() {
  const company = useCompany()
  const can = useCan()
  const link = useDocLink()
  const columns: Column<PurchaseOrderSummary>[] = [
    {
      key: 'number',
      header: 'PO number',
      rowHeader: true,
      sort: (row) => row.po_number,
      cell: (row) => (
        <Link to={link(`/procurement/purchase-orders/${row.id}`)} className="code">
          {row.po_number}
        </Link>
      ),
    },
    {
      key: 'supplier',
      header: 'Supplier',
      sort: (row) => row.supplier.name,
      cell: (row) => (
        <>
          <span className="code">{row.supplier.code}</span> {row.supplier.name}
        </>
      ),
    },
    { key: 'date', header: 'Order date', sort: (row) => row.order_date, cell: (row) => <span className="num whitespace-nowrap">{formatDate(row.order_date)}</span> },
    { key: 'expected', header: 'Expected delivery', cell: (row) => (row.expected_delivery_date ? <span className="num whitespace-nowrap">{formatDate(row.expected_delivery_date)}</span> : '-') },
    { key: 'status', header: 'Status', sort: (row) => row.status, cell: (row) => <StatusBadge status={row.status} /> },
    { key: 'currency', header: 'Currency', cell: (row) => row.currency_code },
    { key: 'total', header: 'Order value', align: 'right', sort: (row) => row.total_minor, cell: (row) => <Amount minor={row.total_minor} code={row.currency_code} /> },
    { key: 'open', header: 'Open (uninvoiced)', align: 'right', sort: (row) => row.open_minor, cell: (row) => <Amount minor={row.open_minor} code={row.currency_code} /> },
    { key: 'prepared', header: 'Prepared by', cell: (row) => row.prepared_by.full_name },
  ]
  return (
    <>
      <PageHeader title="Purchase orders">
        Purchase orders for {company.legal_name}. A purchase order is approved by a second person; goods are then received against it and invoices are matched to it.
      </PageHeader>
      <RequirePermission permission={['ap.read', 'procurement.grn.record']} what="purchase orders">
        {can('procurement.po.prepare') ? (
          <p className="mb-3">
            <Link to={link('/procurement/purchase-orders/new')} className="btn-primary no-underline hover:text-white">
              <PlusIcon />
              New purchase order
            </Link>
          </p>
        ) : null}
        <DocumentList
          what="purchase orders"
          statuses={STATUS_FILTER}
          load={(params, signal) => apApi.purchaseOrders(params, signal)}
          columns={columns}
          rowKey={(row) => row.id}
          totals={[
            { label: 'Order value', read: (row) => ({ currency: row.currency_code, minor: row.total_minor }) },
            { label: 'Open (uninvoiced)', read: (row) => ({ currency: row.currency_code, minor: row.open_minor }) },
          ]}
          emptyHint="Purchase orders you prepare will be listed here."
          searchHint="PO number, supplier code or name."
        />
      </RequirePermission>
    </>
  )
}

// ---- Detail ---------------------------------------------------------------------------------

const ORDER: PoAction[] = ['submit', 'approve', 'reject', 'cancel']

function usePoSpecs(po: PurchaseOrder): Record<string, ActionSpec> {
  const currency = useCurrencyFor()(po.currency_code)
  const name = po.po_number
  return {
    submit: {
      label: 'Submit for approval',
      variant: 'primary',
      title: `Submit ${name} for approval?`,
      description: 'Once submitted the order cannot be edited. A second person approves it before anything can be received against it.',
      confirmLabel: 'Submit for approval',
      run: async () => {
        await apApi.poAction(po.id, 'submit')
        return { message: `Purchase order ${name} submitted for approval.` }
      },
    },
    approve: {
      label: 'Approve',
      variant: 'primary',
      title: `Approve ${name}?`,
      description: `You are approving an order for ${formatMoney(po.total_minor, currency)} with ${po.supplier.name}. You are confirming that you have reviewed it.`,
      confirmLabel: 'Approve order',
      run: async () => {
        await apApi.poAction(po.id, 'approve')
        return { message: `Purchase order ${name} approved.` }
      },
    },
    reject: {
      label: 'Reject',
      title: `Reject ${name}?`,
      description: 'The preparer will see your reason. A rejected order is closed.',
      confirmLabel: 'Reject order',
      fields: [{ key: 'reason', label: 'Reason', type: 'textarea', required: true, min: 3, max: 500, hint: '3 to 500 characters.' }],
      run: async (values) => {
        await apApi.rejectPurchaseOrder(po.id, values.reason ?? '')
        return { message: `Purchase order ${name} rejected.` }
      },
    },
    cancel: {
      label: 'Cancel order',
      title: `Cancel ${name}?`,
      description: 'A cancelled order is closed: nothing more can be received or invoiced against it.',
      confirmLabel: 'Cancel order',
      run: async () => {
        await apApi.poAction(po.id, 'cancel')
        return { message: `Purchase order ${name} cancelled.` }
      },
    },
  }
}

function GoodsReceiptForm({ po, onDone, onCancel }: { po: PurchaseOrder; onDone: (message: string) => void; onCancel: () => void }) {
  const base = useId()
  const submission = useSubmission()
  const { announce } = useAnnouncer()
  const [receiptDate, setReceiptDate] = useState('')
  const [reference, setReference] = useState('')
  const [grnNumber, setGrnNumber] = useState('')
  const [notes, setNotes] = useState('')
  const [quantities, setQuantities] = useState<Record<number, string>>({})
  const [confirming, setConfirming] = useState(false)
  const remaining = Object.fromEntries(po.lines.map((line) => [line.id, Math.max(0, line.ordered_centi - line.received_centi)]))
  const lines: ReceiptLineForm[] = po.lines.map((line) => ({ poLineId: line.id, quantity: quantities[line.id] ?? '' }))
  const validation = validateReceipt(lines, remaining, receiptDate)
  const errors = { ...(submission.tried ? validation.errors : {}), ...(submission.problem?.fields ?? {}) }
  const items = summaryItems(
    [
      { key: 'receipt_date', label: 'Date received', id: `${base}-date` },
      { key: 'number', label: 'GRN number', id: `${base}-number` },
      { key: 'lines', label: 'Lines', id: `${base}-lines` },
      ...po.lines.map((line, index) => ({ key: `lines.${index}.quantity_received_centi`, label: `Line ${line.line_number} quantity`, id: `${base}-q${line.id}` })),
    ],
    errors,
    submission.problem?.message ?? null,
  )

  function review(event: FormEvent) {
    event.preventDefault()
    if (!validation.input) {
      submission.stop()
      return
    }
    setConfirming(true)
  }

  async function record() {
    const input = validation.input
    if (!input) return
    const ok = await submission.run(async () => {
      const receipt = await apApi.recordGoodsReceipt(po.id, {
        ...input,
        ...(grnNumber.trim() !== '' ? { number: grnNumber.trim().toUpperCase() } : {}),
        ...(reference.trim() !== '' ? { delivery_reference: reference.trim() } : {}),
        ...(notes.trim() !== '' ? { notes: notes.trim() } : {}),
      })
      const message = `Goods receipt ${receipt.grn_number} recorded against ${po.po_number}.`
      announce(message)
      onDone(message)
    }, { codeToField: { invalid_number: 'number', number_in_use: 'number' } })
    if (!ok) setConfirming(false)
  }

  return (
    <>
    <form onSubmit={review} noValidate className="panel space-y-4 p-4 max-md:p-3" aria-label="Record goods receipt">
      <h2>Record goods receipt</h2>
      <ErrorSummary items={items} attempt={submission.attempt} />
      <div className="grid gap-4 md:grid-cols-2">
        <FormField id={`${base}-date`} label="Date received" required error={errors.receipt_date}>
          {(props) => <input {...props} type="date" className="field w-48" value={receiptDate} onChange={(event) => setReceiptDate(event.target.value)} />}
        </FormField>
        <FormField id={`${base}-number`} label="GRN number" required={false} error={errors.number} hint="Leave blank to assign the next number. Format GRN-UK-YYYY-NNNN.">
          {(props) => <input {...props} className="field w-56" maxLength={30} value={grnNumber} onChange={(event) => setGrnNumber(event.target.value)} />}
        </FormField>
        <FormField id={`${base}-ref`} label="Delivery reference" required={false} hint="For example the delivery note number.">
          {(props) => <input {...props} className="field" maxLength={50} value={reference} onChange={(event) => setReference(event.target.value)} />}
        </FormField>
        <FormField id={`${base}-notes`} label="Notes" required={false} className="md:col-span-2">
          {(props) => <textarea {...props} className="field min-h-16 py-1" rows={2} maxLength={500} value={notes} onChange={(event) => setNotes(event.target.value)} />}
        </FormField>
      </div>
      <fieldset className="space-y-3" id={`${base}-lines`} tabIndex={-1}>
        <legend className="font-semibold">Quantities received</legend>
        {errors.lines ? (
          <p role="alert" className="text-danger-700">
            {errors.lines}
          </p>
        ) : null}
        <p className="meta">Leave a line blank if nothing arrived for it. You cannot receive more than was ordered.</p>
        <ol className="space-y-3">
          {po.lines.map((line, index) => (
            <li key={line.id} className="panel grid gap-3 p-3 md:grid-cols-[2fr_1fr_1fr]">
              <p className="font-medium">
                Line {line.line_number}: {line.description}
                <span className="meta block">
                  Ordered {line.ordered_quantity} {UNIT_LABEL[line.unit] ?? line.unit}, received so far {line.received_quantity}
                </span>
              </p>
              <p className="meta md:self-center">
                Still to receive: <span className="num font-medium">{formatCenti(remaining[line.id] ?? 0)}</span>
              </p>
              <FormField id={`${base}-q${line.id}`} label={`Quantity received (${UNIT_LABEL[line.unit] ?? line.unit})`} required={false} error={errors[`lines.${index}.quantity_received_centi`]}>
                {(props) => (
                  <input
                    {...props}
                    className="field num"
                    inputMode="decimal"
                    value={quantities[line.id] ?? ''}
                    onChange={(event) => setQuantities((current) => ({ ...current, [line.id]: event.target.value }))}
                  />
                )}
              </FormField>
            </li>
          ))}
        </ol>
      </fieldset>
      <FormActions busy={submission.busy} saveLabel="Record goods receipt">
        <button type="button" className="btn-secondary" onClick={onCancel}>
          Cancel
        </button>
      </FormActions>
    </form>
      {confirming ? (
        <ConfirmDialog
          title={`Record this receipt against ${po.po_number}?`}
          description="A recorded goods receipt cannot be changed. The quantities become receivable for invoice matching."
          confirmLabel="Record goods receipt"
          onConfirm={record}
          onCancel={() => setConfirming(false)}
        />
      ) : null}
    </>
  )
}

function PoView({ po, context }: { po: PurchaseOrder; context: DetailContext }) {
  const me = useMe()
  const link = useDocLink()
  const specs = usePoSpecs(po)
  const [receiving, setReceiving] = useState(false)
  const preparedByMe = me.user.id === po.prepared_by.id
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-3">
        <h2 className="code text-lg" data-testid="po-number">
          {po.po_number}
        </h2>
        <StatusBadge status={po.status} />
      </div>
      <ResultNotice result={context.result} />
      {preparedByMe && po.status === 'pending_approval' ? <Note>You prepared this purchase order; another approver must approve it.</Note> : null}
      {po.status === 'rejected' ? (
        <section aria-labelledby="rejection-heading" className="panel border-danger-700 bg-danger-50 p-4 text-danger-700">
          <h2 id="rejection-heading">Rejected{po.rejected_by ? ` by ${po.rejected_by.full_name}` : ''}</h2>
          <p className="mt-1">{po.rejection_reason}</p>
        </section>
      ) : null}

      <ActionBar allowed={po.allowed_actions} order={ORDER} specs={specs} onDone={context.done}>
        {po.allowed_actions.includes('edit') ? (
          <Link to={link(`/procurement/purchase-orders/${po.id}/edit`)} className="btn-secondary no-underline">
            <PencilIcon />
            Edit draft
          </Link>
        ) : null}
        {po.allowed_actions.includes('record_goods_receipt') && !receiving ? (
          <button type="button" className="btn-primary" onClick={() => setReceiving(true)}>
            Record goods receipt
          </button>
        ) : null}
      </ActionBar>

      {receiving && po.allowed_actions.includes('record_goods_receipt') ? (
        <GoodsReceiptForm
          po={po}
          onCancel={() => setReceiving(false)}
          onDone={(message) => {
            setReceiving(false)
            context.done(message)
          }}
        />
      ) : null}

      <section aria-labelledby="po-details" className="panel p-4 max-md:p-3">
        <h2 id="po-details">Details</h2>
        <DetailList>
          <Field term="Supplier">
            <GuardedLink permission="ap.read" to={link(`/ap/suppliers/${po.supplier.id}`)}>
              <span className="code">{po.supplier.code}</span> {po.supplier.name}
            </GuardedLink>
          </Field>
          <Field term="Order date">
            <span className="num">{formatDate(po.order_date)}</span>
          </Field>
          <Field term="Expected delivery">{po.expected_delivery_date ? <span className="num">{formatDate(po.expected_delivery_date)}</span> : 'Not set'}</Field>
          {po.description ? <Field term="Description">{po.description}</Field> : null}
          <Field term="Currency">{po.currency_code}</Field>
          <Field term="Ordered value">
            <Amount minor={po.totals.ordered_minor} code={po.currency_code} />
          </Field>
          <Field term="Received value">
            <Amount minor={po.totals.received_minor} code={po.currency_code} />
          </Field>
          <Field term="Invoiced value">
            <Amount minor={po.totals.invoiced_minor} code={po.currency_code} />
          </Field>
          <Field term="Open (uninvoiced) value">
            <span data-testid="po-open">
              <Amount minor={po.totals.open_minor} code={po.currency_code} />
            </span>
          </Field>
          <Field term="Prepared by">
            {po.prepared_by.full_name}, {formatTimestamp(po.prepared_at)}
          </Field>
          {po.approved_by ? (
            <Field term="Approved by">
              {po.approved_by.full_name}
              {po.approved_at ? `, ${formatTimestamp(po.approved_at)}` : ''}
            </Field>
          ) : null}
        </DetailList>
      </section>

      <section aria-labelledby="po-lines" className="space-y-2">
        <h2 id="po-lines">Lines</h2>
        <div className="table-region" role="region" aria-label={`Lines of ${po.po_number}`} tabIndex={0}>
          <table className="table">
            <caption className="sr-only">Lines of {po.po_number}: ordered, received, invoiced and open quantities and values</caption>
            <thead>
              <tr>
                <th scope="col">#</th>
                <th scope="col">Description</th>
                <th scope="col">Account</th>
                <th scope="col">Project</th>
                <th scope="col">Unit</th>
                <th scope="col" className="text-right">Unit price</th>
                <th scope="col" className="text-right">Ordered</th>
                <th scope="col" className="text-right">Received</th>
                <th scope="col" className="text-right">Invoiced</th>
                <th scope="col" className="text-right">Open quantity</th>
                <th scope="col" className="text-right">Ordered value</th>
                <th scope="col" className="text-right">Open value</th>
              </tr>
            </thead>
            <tbody>
              {po.lines.map((line) => (
                <tr key={line.id}>
                  <th scope="row">{line.line_number}</th>
                  <td className="min-w-40">{line.description}</td>
                  <td>
                    <span className="code">{line.account.code}</span> {line.account.name}
                  </td>
                  <td>{line.project ? line.project.code : ''}</td>
                  <td>{UNIT_LABEL[line.unit] ?? line.unit}</td>
                  <td className="text-right">
                    <Amount minor={line.unit_price_minor} code={po.currency_code} />
                  </td>
                  <td className="num text-right">{line.ordered_quantity}</td>
                  <td className="num text-right">{line.received_quantity}</td>
                  <td className="num text-right">{line.invoiced_quantity}</td>
                  <td className="num text-right">{line.open_quantity}</td>
                  <td className="text-right">
                    <Amount minor={line.ordered_minor} code={po.currency_code} />
                  </td>
                  <td className="text-right">
                    <Amount minor={line.open_minor} code={po.currency_code} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <section aria-labelledby="po-receipts" className="space-y-2">
        <h2 id="po-receipts">Goods receipts</h2>
        {po.goods_receipts.length === 0 ? (
          <EmptyState title="No goods receipts">Nothing has been received against this order yet.</EmptyState>
        ) : (
          <div className="table-region" role="region" aria-label="Goods receipts" tabIndex={0}>
            <table className="table">
              <caption className="sr-only">Goods receipts against {po.po_number}</caption>
              <thead>
                <tr>
                  <th scope="col">Receipt</th>
                  <th scope="col">Date received</th>
                  <th scope="col">Received by</th>
                  <th scope="col">Delivery reference</th>
                  <th scope="col">Quantities</th>
                </tr>
              </thead>
              <tbody>
                {po.goods_receipts.map((receipt) => (
                  <tr key={receipt.id}>
                    <th scope="row" className="code">{receipt.grn_number}</th>
                    <td className="num whitespace-nowrap">{formatDate(receipt.received_date)}</td>
                    <td>{receipt.received_by.full_name}</td>
                    <td>{receipt.delivery_reference ?? ''}</td>
                    <td>
                      <ul>
                        {receipt.lines.map((line) => (
                          <li key={line.id} className="num">
                            Line {line.line_number}: {line.quantity_received}
                          </li>
                        ))}
                      </ul>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  )
}

export function PurchaseOrderDetailPage() {
  const params = useParams()
  const id = Number(params.id)
  const link = useDocLink()
  return (
    <>
      <PageHeader title="Purchase order">
        <BackLink to={link('/procurement/purchase-orders')}>Back to purchase orders</BackLink>
      </PageHeader>
      <RequirePermission permission={['ap.read', 'procurement.grn.record']} what="purchase orders">
        {Number.isInteger(id) && id > 0 ? (
          <DetailShell key={id} id={id} what="purchase order" load={(value, signal) => apApi.purchaseOrder(value, signal)}>
            {(po, context) => <PoView po={po} context={context} />}
          </DetailShell>
        ) : (
          <EmptyState title="Purchase order not found">There is no purchase order at this address.</EmptyState>
        )}
      </RequirePermission>
    </>
  )
}
