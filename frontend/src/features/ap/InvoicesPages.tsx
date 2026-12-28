import { Link, useParams } from 'react-router'
import { useCan } from '../../app/permissions'
import { useMe } from '../../app/session-context'
import { EmptyState } from '../../components/DataState'
import { PencilIcon, PlusIcon } from '../../components/icons'
import { PageHeader } from '../../components/PageHeader'
import { RequirePermission } from '../../components/RequirePermission'
import { apApi } from '../../services/apApi'
import { formatDate, formatTimestamp } from '../../services/format'
import { formatMinorPlain, formatMoney } from '../../services/money'
import { formatCenti } from '../../services/quantity'
import type { InvoiceAction, MatchLine, SupplierInvoice, SupplierInvoiceSummary } from '../../types/ap'
import {
  MATCH_STATUS_LABEL,
  PAYMENT_STATUS_LABEL,
  useCompany,
  useCurrencyFor,
  useDocLink,
  type ActionSpec,
  type DetailContext,
} from '../documents/documentCommon'
import { DocumentList, type Column } from '../documents/DocumentList'
import { CarryingSection } from './CarryingSection'
import {
  ActionBar,
  Amount,
  BackLink,
  DetailList,
  DetailShell,
  Field,
  FxText,
  GuardedLink,
  JournalLinkText,
  Note,
  PartyLink,
  ResultNotice,
  StatusBadge,
} from '../documents/DocumentUi'

const STATUS_FILTER = [
  { value: 'draft', label: 'Draft' },
  { value: 'pending_approval', label: 'Awaiting approval' },
  { value: 'approved', label: 'Approved' },
  { value: 'rejected', label: 'Rejected' },
  { value: 'cancelled', label: 'Cancelled' },
]

function MatchBadge({ status }: { status: SupplierInvoiceSummary['match_status'] }) {
  return <span className="whitespace-nowrap">{MATCH_STATUS_LABEL[status] ?? status}</span>
}

export function InvoicesPage() {
  const company = useCompany()
  const can = useCan()
  const link = useDocLink()
  const functional = company.functional_currency.code
  const columns: Column<SupplierInvoiceSummary>[] = [
    {
      key: 'number',
      header: 'Invoice number',
      rowHeader: true,
      sort: (row) => row.supplier_invoice_number,
      cell: (row) => (
        <Link to={link(`/ap/invoices/${row.id}`)} className="code">
          {row.supplier_invoice_number}
        </Link>
      ),
    },
    {
      key: 'supplier',
      header: 'Supplier',
      sort: (row) => row.counterparty.name,
      cell: (row) => (
        <>
          <span className="code">{row.counterparty.code}</span> {row.counterparty.name}
          {row.invoice_type === 'self_billed' ? <span className="meta"> (self-billed)</span> : null}
        </>
      ),
    },
    { key: 'date', header: 'Invoice date', sort: (row) => row.invoice_date, cell: (row) => <span className="num whitespace-nowrap">{formatDate(row.invoice_date)}</span> },
    { key: 'due', header: 'Due date', sort: (row) => row.due_date, cell: (row) => <span className="num whitespace-nowrap">{formatDate(row.due_date)}</span> },
    { key: 'status', header: 'Status', sort: (row) => row.status, cell: (row) => <StatusBadge status={row.status} /> },
    { key: 'match', header: 'Match', cell: (row) => <MatchBadge status={row.match_status} /> },
    { key: 'payment', header: 'Payment', cell: (row) => PAYMENT_STATUS_LABEL[row.payment_status] ?? row.payment_status },
    { key: 'currency', header: 'Currency', cell: (row) => row.currency_code },
    { key: 'total', header: 'Total', align: 'right', sort: (row) => row.total_minor, cell: (row) => <Amount minor={row.total_minor} code={row.currency_code} /> },
    {
      key: 'functional',
      header: `In ${functional}`,
      align: 'right',
      sort: (row) => row.functional_total_minor,
      cell: (row) => (row.currency_code === functional ? <span className="meta">same currency</span> : <Amount minor={row.functional_total_minor} code={functional} />),
    },
    { key: 'open', header: 'Open amount', align: 'right', sort: (row) => row.open_minor, cell: (row) => <Amount minor={row.open_minor} code={row.currency_code} /> },
  ]
  return (
    <>
      <PageHeader title="Supplier invoices">
        Invoices from suppliers and self-billed contractors in {company.legal_name}. An invoice is approved by a second person, which posts its journal.
      </PageHeader>
      <RequirePermission permission="ap.read" what="supplier invoices">
        {can('ap.invoices.prepare') ? (
          <p className="mb-3">
            <Link to={link('/ap/invoices/new')} className="btn-primary no-underline hover:text-white">
              <PlusIcon />
              New invoice
            </Link>
          </p>
        ) : null}
        <DocumentList
          what="supplier invoices"
          statuses={STATUS_FILTER}
          load={(params, signal) => apApi.invoices(params, signal)}
          columns={columns}
          rowKey={(row) => row.id}
          totals={[
            { label: 'Invoice total', read: (row) => ({ currency: row.currency_code, minor: row.total_minor }) },
            { label: 'Open amount', read: (row) => ({ currency: row.currency_code, minor: row.open_minor }) },
            { label: `Functional equivalent (${functional})`, read: (row) => ({ currency: functional, minor: row.functional_total_minor }) },
          ]}
          emptyHint="Invoices you capture will be listed here."
          searchHint="Invoice number, supplier code or name."
        />
      </RequirePermission>
    </>
  )
}

// ---- Detail ---------------------------------------------------------------------------------

function variance(value: number | null | undefined, format: (n: number) => string): string {
  if (value === null || value === undefined) return '-'
  if (value === 0) return 'None'
  return `${value > 0 ? 'Over by' : 'Under by'} ${format(Math.abs(value))}`
}

function MatchTable({ invoice }: { invoice: SupplierInvoice }) {
  const currency = useCurrencyFor()(invoice.currency_code)
  const unitPrice = (minor: number | null | undefined) => (minor === null || minor === undefined ? '-' : formatMinorPlain(minor, currency.minor_units))
  const lines: MatchLine[] = invoice.match.lines
  return (
    <section aria-labelledby="match-heading" className="space-y-2">
      <h2 id="match-heading">Three-way match</h2>
      <p className="meta">
        Result: <strong data-testid="match-status">{MATCH_STATUS_LABEL[invoice.match.status] ?? invoice.match.status}</strong>
        {invoice.match.status === 'variance' ? '. An invoice with a quantity or price variance cannot be submitted.' : '.'} The invoice quantity is checked against what was received and not yet invoiced; the price against the purchase order.
      </p>
      <div className="table-region" role="region" aria-label="Three-way match" tabIndex={0}>
        <table className="table">
          <caption className="sr-only">Three-way match of {invoice.supplier_invoice_number} against {invoice.purchase_order?.number ?? 'its purchase order'}</caption>
          <thead>
            <tr>
              <th scope="col">Invoice line</th>
              <th scope="col">PO line</th>
              <th scope="col" className="text-right">Ordered</th>
              <th scope="col" className="text-right">Received</th>
              <th scope="col" className="text-right">Already invoiced</th>
              <th scope="col" className="text-right">Invoiced now</th>
              <th scope="col">Quantity variance</th>
              <th scope="col" className="text-right">PO unit price</th>
              <th scope="col" className="text-right">Invoice unit price</th>
              <th scope="col">Price variance</th>
              <th scope="col">Result</th>
            </tr>
          </thead>
          <tbody>
            {lines.map((line) => (
              <tr key={line.line_number}>
                <th scope="row">{line.line_number}</th>
                <td className="num">{line.po_line_number ?? '-'}</td>
                <td className="num text-right">{line.ordered_centi != null ? formatCenti(line.ordered_centi) : '-'}</td>
                <td className="num text-right">{line.received_centi != null ? formatCenti(line.received_centi) : '-'}</td>
                <td className="num text-right">{line.already_invoiced_centi != null ? formatCenti(line.already_invoiced_centi) : '-'}</td>
                <td className="num text-right">{line.invoiced_centi != null ? formatCenti(line.invoiced_centi) : '-'}</td>
                <td className="num">{variance(line.quantity_variance_centi, formatCenti)}</td>
                <td className="num text-right">{unitPrice(line.po_unit_price_minor)}</td>
                <td className="num text-right">{unitPrice(line.invoice_unit_price_minor)}</td>
                <td className="num">{variance(line.price_variance_minor, (n) => formatMinorPlain(n, currency.minor_units))}</td>
                <td>{line.variance ? `Variance${line.reason ? `: ${line.reason}` : ''}` : 'Matched'}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  )
}

function useInvoiceSpecs(invoice: SupplierInvoice): Record<string, ActionSpec> {
  const currency = useCurrencyFor()(invoice.currency_code)
  const name = invoice.supplier_invoice_number
  return {
    submit: {
      label: 'Submit for approval',
      variant: 'primary',
      title: `Submit invoice ${name} for approval?`,
      description:
        invoice.match_status === 'variance'
          ? 'This invoice has a three-way match variance. The server will refuse the submission until the variance is fixed.'
          : 'The server checks the period, the rate and the three-way match. Once submitted the invoice cannot be edited.',
      confirmLabel: 'Submit for approval',
      run: async () => {
        const updated = await apApi.invoiceAction(invoice.id, 'submit')
        return { message: `Invoice ${updated.supplier_invoice_number} submitted for approval.` }
      },
    },
    approve: {
      label: 'Approve',
      variant: 'primary',
      title: `Approve invoice ${name}?`,
      description: `Approving posts the invoice journal to the ledger: ${formatMoney(invoice.total_minor, currency)} owed to ${invoice.counterparty.code}. You are confirming that you have reviewed it.`,
      confirmLabel: 'Approve and post',
      run: async () => {
        const updated = await apApi.invoiceAction(invoice.id, 'approve')
        return { message: `Invoice ${updated.supplier_invoice_number} approved and posted${updated.journal?.journal_number ? ` as ${updated.journal.journal_number}` : ''}.` }
      },
    },
    reject: {
      label: 'Reject',
      title: `Reject invoice ${name}?`,
      description: 'The preparer will see your reason. A rejected invoice is closed.',
      confirmLabel: 'Reject invoice',
      fields: [{ key: 'reason', label: 'Reason', type: 'textarea', required: true, min: 3, max: 500, hint: '3 to 500 characters.' }],
      run: async (values) => {
        await apApi.rejectInvoice(invoice.id, values.reason ?? '')
        return { message: `Invoice ${name} rejected.` }
      },
    },
    cancel: {
      label: 'Cancel invoice',
      title: `Cancel invoice ${name}?`,
      description: 'A cancelled invoice is closed and its number cannot be reused for this supplier.',
      confirmLabel: 'Cancel invoice',
      run: async () => {
        await apApi.invoiceAction(invoice.id, 'cancel')
        return { message: `Invoice ${name} cancelled.` }
      },
    },
  }
}

const ACTION_ORDER: InvoiceAction[] = ['submit', 'approve', 'reject', 'cancel']

function InvoiceView({ invoice, context }: { invoice: SupplierInvoice; context: DetailContext }) {
  const me = useMe()
  const company = useCompany()
  const link = useDocLink()
  const specs = useInvoiceSpecs(invoice)
  const functional = company.functional_currency.code
  const foreign = invoice.currency_code !== functional
  const preparedByMe = me.user.id === invoice.prepared_by.id
  const balance = invoice.balance
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-3">
        <h2 className="code text-lg" data-testid="invoice-number">
          {invoice.supplier_invoice_number}
        </h2>
        <StatusBadge status={invoice.status} />
        {invoice.status === 'approved' ? <span className="status status-closed">{PAYMENT_STATUS_LABEL[invoice.payment_status] ?? invoice.payment_status}</span> : null}
      </div>

      <ResultNotice result={context.result} />

      {preparedByMe && invoice.status === 'pending_approval' ? <Note>You prepared this invoice; another approver must approve it.</Note> : null}
      {invoice.possible_duplicate_of ? (
        <Note testId="duplicate-warning">
          Possible duplicate: {invoice.possible_duplicate_of.number} ({invoice.possible_duplicate_of.status}) is from the same supplier with the same amount and date.{' '}
          <Link to={link(`/ap/invoices/${invoice.possible_duplicate_of.id}`)}>Open it</Link> and check before submitting this one.
        </Note>
      ) : null}
      {invoice.status === 'draft' && invoice.match_status === 'variance' ? (
        <Note>This invoice does not match its purchase order and goods receipts. It cannot be submitted until the variances below are resolved.</Note>
      ) : null}
      {invoice.invoice_type === 'self_billed' && invoice.timesheet ? (
        <Note tone="info">
          Self-billed from approved timesheet{' '}
          <GuardedLink permission="contractors.read" to={link(`/ap/timesheets/${invoice.timesheet.id}`)}>
            {invoice.timesheet.number}
          </GuardedLink>. Only approved hours are billed; disputed hours are not payable.
        </Note>
      ) : null}
      {invoice.status === 'rejected' ? (
        <section aria-labelledby="rejection-heading" className="panel border-danger-700 bg-danger-50 p-4 text-danger-700">
          <h2 id="rejection-heading">Rejected{invoice.rejected_by ? ` by ${invoice.rejected_by.full_name}` : ''}</h2>
          <p className="mt-1">{invoice.rejection_reason}</p>
        </section>
      ) : null}

      <ActionBar allowed={invoice.allowed_actions} order={ACTION_ORDER} specs={specs} onDone={context.done}>
        {invoice.allowed_actions.includes('edit') ? (
          <Link to={link(`/ap/invoices/${invoice.id}/edit`)} className="btn-secondary no-underline">
            <PencilIcon />
            Edit draft
          </Link>
        ) : null}
        {invoice.allowed_actions.includes('create_credit_note') ? (
          <Link to={link('/ap/credit-notes/new', { invoice: String(invoice.id) })} className="btn-secondary no-underline">
            <PlusIcon />
            Create credit note
          </Link>
        ) : null}
      </ActionBar>

      <section aria-labelledby="invoice-details" className="panel p-4 max-md:p-3">
        <h2 id="invoice-details">Details</h2>
        <DetailList>
          <Field term={invoice.counterparty.type === 'contractor' ? 'Contractor' : 'Supplier'}>
            <PartyLink party={invoice.counterparty}>
              <span className="code">{invoice.counterparty.code}</span> {invoice.counterparty.name}
            </PartyLink>
          </Field>
          <Field term="Type">{invoice.invoice_type === 'self_billed' ? 'Self-billed' : 'Standard'}</Field>
          <Field term="Invoice date">
            <span className="num">{formatDate(invoice.invoice_date)}</span>
          </Field>
          <Field term="Due date">
            <span className="num">{formatDate(invoice.due_date)}</span>
          </Field>
          {invoice.purchase_order ? (
            <Field term="Purchase order">
              <Link to={link(`/procurement/purchase-orders/${invoice.purchase_order.id}`)} className="code">
                {invoice.purchase_order.number}
              </Link>
            </Field>
          ) : null}
          {invoice.description ? <Field term="Description">{invoice.description}</Field> : null}
          <Field term="Currency">{invoice.currency_code}</Field>
          {foreign ? (
            <Field term="Synthetic rate">
              <span className="num">{invoice.exchange_rate}</span> {functional} per 1 {invoice.currency_code} (rate for the invoice date)
            </Field>
          ) : null}
          <Field term="Total">
            <Amount minor={invoice.total_minor} code={invoice.currency_code} />
          </Field>
          {foreign ? (
            <Field term={`Functional equivalent (${functional})`}>
              <Amount minor={invoice.functional_total_minor} code={functional} />
            </Field>
          ) : null}
          <Field term="Prepared by">
            {invoice.prepared_by.full_name}, {formatTimestamp(invoice.prepared_at)}
          </Field>
          {invoice.submitted_at ? <Field term="Submitted">{formatTimestamp(invoice.submitted_at)}</Field> : null}
          {invoice.approved_by ? (
            <Field term="Approved by">
              {invoice.approved_by.full_name}
              {invoice.approved_at ? `, ${formatTimestamp(invoice.approved_at)}` : ''}
            </Field>
          ) : null}
          <Field term="Journal">
            <JournalLinkText journal={invoice.journal} />
          </Field>
        </DetailList>
      </section>

      <section aria-labelledby="invoice-lines" className="space-y-2">
        <h2 id="invoice-lines">Lines</h2>
        <div className="table-region" role="region" aria-label={`Lines of ${invoice.supplier_invoice_number}`} tabIndex={0}>
          <table className="table">
            <caption className="sr-only">Lines of {invoice.supplier_invoice_number}</caption>
            <thead>
              <tr>
                <th scope="col">#</th>
                <th scope="col">Description</th>
                <th scope="col">Account</th>
                <th scope="col">Project</th>
                <th scope="col" className="text-right">Quantity</th>
                <th scope="col" className="text-right">Unit price</th>
                <th scope="col" className="text-right">Amount</th>
                {foreign ? <th scope="col" className="text-right">{`In ${functional}`}</th> : null}
              </tr>
            </thead>
            <tbody>
              {invoice.lines.map((line) => (
                <tr key={line.id}>
                  <th scope="row">{line.line_number}</th>
                  <td className="min-w-40">{line.description}</td>
                  <td>
                    <span className="code">{line.account.code}</span> {line.account.name}
                  </td>
                  <td>{line.project ? `${line.project.code} ${line.project.name}` : ''}</td>
                  <td className="num text-right">{line.quantity ?? ''}</td>
                  <td className="text-right">{line.unit_price_minor !== null ? <Amount minor={line.unit_price_minor} code={invoice.currency_code} /> : ''}</td>
                  <td className="text-right">
                    <Amount minor={line.amount_minor} code={invoice.currency_code} />
                  </td>
                  {foreign ? (
                    <td className="text-right">
                      <Amount minor={line.functional_amount_minor} code={functional} />
                    </td>
                  ) : null}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      {invoice.match.status !== 'not_required' ? <MatchTable invoice={invoice} /> : null}

      <section aria-labelledby="settlement" className="panel p-4 max-md:p-3">
        <h2 id="settlement">Settlement</h2>
        <DetailList>
          <Field term="Invoice total">
            <Amount minor={balance.total_minor} code={balance.currency_code} />
          </Field>
          <Field term="Credited">
            <Amount minor={balance.credited_minor} code={balance.currency_code} />
          </Field>
          <Field term="Paid">
            <Amount minor={balance.paid_minor} code={balance.currency_code} />
          </Field>
          <Field term="Open amount">
            <span data-testid="open-amount">
              <Amount minor={balance.open_minor} code={balance.currency_code} />
            </span>
          </Field>
          <Field term="Payment status">{PAYMENT_STATUS_LABEL[balance.payment_status] ?? balance.payment_status}</Field>
        </DetailList>
      </section>

      {foreign ? <CarryingSection carrying={balance} heading="Carrying amount and revaluation" /> : null}

      <section aria-labelledby="credit-notes-heading" className="space-y-2">
        <h2 id="credit-notes-heading">Credit notes</h2>
        {invoice.credit_notes.length === 0 ? (
          <EmptyState title="No credit notes">No credit note has been raised against this invoice.</EmptyState>
        ) : (
          <div className="table-region" role="region" aria-label="Credit notes" tabIndex={0}>
            <table className="table">
              <caption className="sr-only">Credit notes against {invoice.supplier_invoice_number}</caption>
              <thead>
                <tr>
                  <th scope="col">Credit note</th>
                  <th scope="col">Date</th>
                  <th scope="col">Status</th>
                  <th scope="col" className="text-right">Amount</th>
                </tr>
              </thead>
              <tbody>
                {invoice.credit_notes.map((note) => (
                  <tr key={note.id}>
                    <th scope="row">
                      <Link to={link(`/ap/credit-notes/${note.id}`)} className="code">
                        {note.credit_note_number}
                      </Link>
                    </th>
                    <td className="num whitespace-nowrap">{formatDate(note.credit_note_date)}</td>
                    <td>
                      <StatusBadge status={note.status} />
                    </td>
                    <td className="text-right">
                      <Amount minor={note.amount_minor} code={invoice.currency_code} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section aria-labelledby="payments-heading" className="space-y-2">
        <h2 id="payments-heading">Payments</h2>
        {invoice.payments.length === 0 ? (
          <EmptyState title="No payments">This invoice has not been in a payment batch.</EmptyState>
        ) : (
          <div className="table-region" role="region" aria-label="Payments" tabIndex={0}>
            <table className="table">
              <caption className="sr-only">Payments of {invoice.supplier_invoice_number}</caption>
              <thead>
                <tr>
                  <th scope="col">Payment</th>
                  <th scope="col">Batch</th>
                  <th scope="col">Batch status</th>
                  <th scope="col">Payment date</th>
                  <th scope="col" className="text-right">Cleared</th>
                  <th scope="col">Realised FX</th>
                  <th scope="col">Journal</th>
                </tr>
              </thead>
              <tbody>
                {invoice.payments.map((payment) => (
                  <tr key={payment.payment_id}>
                    <th scope="row" className="code">{payment.payment_number}</th>
                    <td>
                      <Link to={link(`/ap/payment-batches/${payment.payment_batch_id}`)} className="code">
                        {payment.batch_number}
                      </Link>
                    </td>
                    <td>
                      <StatusBadge status={payment.batch_status} />
                    </td>
                    <td className="num whitespace-nowrap">{formatDate(payment.payment_date)}</td>
                    <td className="text-right">
                      <Amount minor={payment.amount_cleared_minor} code={invoice.currency_code} />
                    </td>
                    <td>{payment.batch_status === 'released' ? <FxText minor={payment.realised_fx_minor} code={functional} /> : <span className="meta">Not yet released</span>}</td>
                    <td>
                      <JournalLinkText journal={payment.journal} />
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

export function InvoiceDetailPage() {
  const params = useParams()
  const id = Number(params.id)
  const link = useDocLink()
  return (
    <>
      <PageHeader title="Supplier invoice">
        <BackLink to={link('/ap/invoices')}>Back to invoices</BackLink>
      </PageHeader>
      <RequirePermission permission="ap.read" what="supplier invoices">
        {Number.isInteger(id) && id > 0 ? (
          <DetailShell key={id} id={id} what="supplier invoice" load={(value, signal) => apApi.invoice(value, signal)}>
            {(invoice, context) => <InvoiceView invoice={invoice} context={context} />}
          </DetailShell>
        ) : (
          <EmptyState title="Invoice not found">There is no invoice at this address.</EmptyState>
        )}
      </RequirePermission>
    </>
  )
}
