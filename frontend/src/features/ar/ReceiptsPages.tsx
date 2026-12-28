import { Link, useParams } from 'react-router'
import { useCan } from '../../app/permissions'
import { useMe } from '../../app/session-context'
import { EmptyState } from '../../components/DataState'
import { PencilIcon, PlusIcon } from '../../components/icons'
import { PageHeader } from '../../components/PageHeader'
import { RequirePermission } from '../../components/RequirePermission'
import { arApi } from '../../services/arApi'
import { formatDate, formatTimestamp } from '../../services/format'
import { formatMoney } from '../../services/money'
import type { CustomerReceipt, CustomerReceiptSummary, ReceiptAction } from '../../types/ar'
import { useCompany, useCurrencyFor, useDocLink, type ActionSpec, type DetailContext } from '../documents/documentCommon'
import { DocumentList, type Column } from '../documents/DocumentList'
import { ActionBar, Amount, BackLink, DetailList, DetailShell, Field, FxText, JournalLinkText, Note, ResultNotice, StatusBadge } from '../documents/DocumentUi'

const STATUS_FILTER = [
  { value: 'draft', label: 'Draft' },
  { value: 'pending_approval', label: 'Awaiting approval' },
  { value: 'approved', label: 'Approved' },
  { value: 'rejected', label: 'Rejected' },
]

export function ReceiptsPage() {
  const company = useCompany()
  const can = useCan()
  const link = useDocLink()
  const columns: Column<CustomerReceiptSummary>[] = [
    {
      key: 'number',
      header: 'Receipt number',
      rowHeader: true,
      sort: (row) => row.receipt_number,
      cell: (row) => (
        <Link to={link(`/ar/receipts/${row.id}`)} className="code">
          {row.receipt_number}
        </Link>
      ),
    },
    {
      key: 'customer',
      header: 'Customer',
      sort: (row) => row.customer.name,
      cell: (row) => (
        <>
          <span className="code">{row.customer.code}</span> {row.customer.name}
        </>
      ),
    },
    { key: 'date', header: 'Receipt date', sort: (row) => row.receipt_date, cell: (row) => <span className="num whitespace-nowrap">{formatDate(row.receipt_date)}</span> },
    { key: 'reference', header: 'Payer reference', cell: (row) => row.payer_reference },
    { key: 'status', header: 'Status', sort: (row) => row.status, cell: (row) => <StatusBadge status={row.status} /> },
    { key: 'currency', header: 'Currency', cell: (row) => row.currency_code },
    { key: 'amount', header: 'Amount', align: 'right', sort: (row) => row.amount_minor, cell: (row) => <Amount minor={row.amount_minor} code={row.currency_code} /> },
  ]
  return (
    <>
      <PageHeader title="Customer receipts">
        Money received from customers of {company.legal_name}, allocated to their open invoices. A receipt is approved by a second person, which posts its journal.
      </PageHeader>
      <RequirePermission permission="ar.read" what="customer receipts">
        {can('ar.receipts.record') ? (
          <p className="mb-3">
            <Link to={link('/ar/receipts/new')} className="btn-primary no-underline hover:text-white">
              <PlusIcon />
              Record a receipt
            </Link>
          </p>
        ) : null}
        <DocumentList
          what="customer receipts"
          statuses={STATUS_FILTER}
          load={(params, signal) => arApi.receipts(params, signal)}
          columns={columns}
          rowKey={(row) => row.id}
          totals={[{ label: 'Receipt amount', read: (row) => ({ currency: row.currency_code, minor: row.amount_minor }) }]}
          emptyHint="Receipts you record will be listed here."
          searchHint="Receipt number, payer reference, customer code or name."
        />
      </RequirePermission>
    </>
  )
}

// ---- Detail ---------------------------------------------------------------------------------

function useReceiptSpecs(receipt: CustomerReceipt): Record<string, ActionSpec> {
  const currency = useCurrencyFor()(receipt.currency_code)
  const name = receipt.receipt_number
  return {
    submit: {
      label: 'Submit for approval',
      variant: 'primary',
      title: `Submit receipt ${name} for approval?`,
      description: 'The server checks the period and that every allocation is still open. Once submitted the receipt cannot be edited.',
      confirmLabel: 'Submit for approval',
      run: async () => {
        const updated = await arApi.receiptAction(receipt.id, 'submit')
        return { message: `Receipt ${updated.receipt_number} submitted for approval.` }
      },
    },
    approve: {
      label: 'Approve',
      variant: 'primary',
      title: `Approve receipt ${name}?`,
      description: `Approving posts the receipt journal to the ledger: ${formatMoney(receipt.amount_minor, currency)} received from ${receipt.customer.code}, cleared against the allocated invoices. Any exchange difference on a foreign-currency invoice is posted with it.`,
      confirmLabel: 'Approve and post',
      run: async () => {
        const updated = await arApi.receiptAction(receipt.id, 'approve')
        return { message: `Receipt ${updated.receipt_number} approved and posted${updated.journal?.journal_number ? ` as ${updated.journal.journal_number}` : ''}.` }
      },
    },
    reject: {
      label: 'Reject',
      title: `Reject receipt ${name}?`,
      description: 'The recorder will see your reason. A rejected receipt is closed.',
      confirmLabel: 'Reject receipt',
      fields: [{ key: 'reason', label: 'Reason', type: 'textarea', required: true, min: 3, max: 500, hint: '3 to 500 characters.' }],
      run: async (values) => {
        await arApi.rejectReceipt(receipt.id, values.reason ?? '')
        return { message: `Receipt ${name} rejected.` }
      },
    },
  }
}

const ACTION_ORDER: ReceiptAction[] = ['submit', 'approve', 'reject']

function ReceiptView({ receipt, context }: { receipt: CustomerReceipt; context: DetailContext }) {
  const me = useMe()
  const company = useCompany()
  const link = useDocLink()
  const specs = useReceiptSpecs(receipt)
  const functional = company.functional_currency.code
  const foreign = receipt.currency_code !== functional
  const recordedByMe = me.user.id === receipt.recorded_by.id
  const code = receipt.currency_code
  const posted = receipt.status === 'approved'
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-3">
        <h2 className="code text-lg" data-testid="receipt-number">
          {receipt.receipt_number}
        </h2>
        <StatusBadge status={receipt.status} />
      </div>

      <ResultNotice result={context.result} />

      {recordedByMe && receipt.status === 'pending_approval' ? <Note>You recorded this receipt; another approver must approve it.</Note> : null}
      {receipt.status === 'rejected' ? (
        <section aria-labelledby="rejection-heading" className="panel border-danger-700 bg-danger-50 p-4 text-danger-700">
          <h2 id="rejection-heading">Rejected{receipt.rejected_by ? ` by ${receipt.rejected_by.full_name}` : ''}</h2>
          <p className="mt-1">{receipt.rejection_reason}</p>
        </section>
      ) : null}

      <ActionBar allowed={receipt.allowed_actions} order={ACTION_ORDER} specs={specs} onDone={context.done}>
        {receipt.allowed_actions.includes('edit') ? (
          <Link to={link(`/ar/receipts/${receipt.id}/edit`)} className="btn-secondary no-underline">
            <PencilIcon />
            Edit draft
          </Link>
        ) : null}
      </ActionBar>

      <section aria-labelledby="receipt-details" className="panel p-4 max-md:p-3">
        <h2 id="receipt-details">Details</h2>
        <DetailList>
          <Field term="Customer">
            <Link to={link(`/ar/customers/${receipt.customer.id}`)}>
              <span className="code">{receipt.customer.code}</span> {receipt.customer.name}
            </Link>
          </Field>
          <Field term="Receipt date">
            <span className="num">{formatDate(receipt.receipt_date)}</span>
          </Field>
          <Field term="Payer reference">{receipt.payer_reference}</Field>
          <Field term="Amount received">
            <span data-testid="receipt-amount">
              <Amount minor={receipt.amount_minor} code={code} />
            </span>
          </Field>
          {foreign ? (
            <>
              <Field term="Synthetic rate">
                <span className="num">{receipt.receipt_rate}</span> {functional} per 1 {code} (rate for the receipt date)
              </Field>
              <Field term={`Received in ${functional}`}>
                <span data-testid="functional-received">
                  <Amount minor={receipt.functional_amount_minor} code={functional} />
                </span>
              </Field>
            </>
          ) : null}
          <Field term="Paid into">
            <span data-testid="receipt-bank">
              Bank account <span className="code">{receipt.bank_account_code}</span> {receipt.bank_account_name} ({receipt.bank_account_currency}), GL account{' '}
              <span className="code">{receipt.bank_gl_account_code}</span>
            </span>
          </Field>
          <Field term="Recorded by">
            {receipt.recorded_by.full_name}, {formatTimestamp(receipt.recorded_at)}
          </Field>
          {receipt.submitted_at ? <Field term="Submitted">{formatTimestamp(receipt.submitted_at)}</Field> : null}
          {receipt.approved_by ? (
            <Field term="Approved by">
              {receipt.approved_by.full_name}
              {receipt.approved_at ? `, ${formatTimestamp(receipt.approved_at)}` : ''}
            </Field>
          ) : null}
          <Field term="Journal">
            <JournalLinkText journal={receipt.journal} />
          </Field>
        </DetailList>
      </section>

      <section aria-labelledby="allocations-heading" className="space-y-2">
        <h2 id="allocations-heading">Allocations</h2>
        <div className="table-region" role="region" aria-label="Allocations" tabIndex={0}>
          <table className="table">
            <caption className="sr-only">Invoices cleared by {receipt.receipt_number}</caption>
            <thead>
              <tr>
                <th scope="col">Invoice</th>
                <th scope="col" className="text-right">
                  Allocated
                </th>
                <th scope="col" className="text-right">
                  {`Carrying amount cleared (${functional})`}
                </th>
              </tr>
            </thead>
            <tbody>
              {receipt.allocations.map((allocation) => (
                <tr key={allocation.invoice_id}>
                  <th scope="row">
                    <Link to={link(`/ar/invoices/${allocation.invoice_id}`)} className="code">
                      {allocation.invoice_number}
                    </Link>
                  </th>
                  <td className="text-right">
                    <Amount minor={allocation.amount_minor} code={code} />
                  </td>
                  <td className="text-right">
                    <Amount minor={allocation.carrying_minor} code={functional} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <section aria-labelledby="settlement-heading" className="panel p-4 max-md:p-3">
        <h2 id="settlement-heading">Exchange difference</h2>
        <DetailList>
          <Field term={`Carrying amount cleared (${functional})`}>
            <Amount minor={receipt.carrying_amount_minor} code={functional} />
          </Field>
          <Field term={`Received (${functional})`}>
            <Amount minor={receipt.functional_amount_minor} code={functional} />
          </Field>
          <Field term="Realised exchange difference">
            <span data-testid="realised-fx">
              <FxText minor={receipt.realised_fx_minor} code={functional} direction={receipt.realised_fx_direction} />
              {posted ? null : <span className="meta"> (as calculated now; it is recalculated and posted when the receipt is approved)</span>}
            </span>
          </Field>
        </DetailList>
        <p className="meta mt-2">
          Received in {functional} less the carrying amount of the invoices cleared. A positive difference is a gain, a negative one a loss.
        </p>
      </section>
    </div>
  )
}

export function ReceiptDetailPage() {
  const params = useParams()
  const id = Number(params.id)
  const link = useDocLink()
  return (
    <>
      <PageHeader title="Customer receipt">
        <BackLink to={link('/ar/receipts')}>Back to receipts</BackLink>
      </PageHeader>
      <RequirePermission permission="ar.read" what="customer receipts">
        {Number.isInteger(id) && id > 0 ? (
          <DetailShell key={id} id={id} what="customer receipt" load={(value, signal) => arApi.receipt(value, signal)}>
            {(receipt, context) => <ReceiptView receipt={receipt} context={context} />}
          </DetailShell>
        ) : (
          <EmptyState title="Receipt not found">There is no receipt at this address.</EmptyState>
        )}
      </RequirePermission>
    </>
  )
}
