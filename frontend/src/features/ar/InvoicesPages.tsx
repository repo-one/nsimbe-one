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
import type { CustomerInvoice, CustomerInvoiceAction, CustomerInvoiceSummary } from '../../types/ar'
import { useCompany, useCurrencyFor, useDocLink, type ActionSpec, type DetailContext } from '../documents/documentCommon'
import { CarryingSection } from '../ap/CarryingSection'
import { DocumentList, type Column } from '../documents/DocumentList'
import { ActionBar, Amount, BackLink, DetailList, DetailShell, Field, JournalLinkText, Note, ResultNotice, StatusBadge } from '../documents/DocumentUi'

const STATUS_FILTER = [
  { value: 'draft', label: 'Draft' },
  { value: 'pending_approval', label: 'Awaiting approval' },
  { value: 'approved', label: 'Approved' },
  { value: 'rejected', label: 'Rejected' },
  { value: 'cancelled', label: 'Cancelled' },
]

export function CustomerInvoicesPage() {
  const company = useCompany()
  const can = useCan()
  const link = useDocLink()
  const columns: Column<CustomerInvoiceSummary>[] = [
    {
      key: 'number',
      header: 'Invoice number',
      rowHeader: true,
      sort: (row) => row.invoice_number,
      cell: (row) => (
        <Link to={link(`/ar/invoices/${row.id}`)} className="code">
          {row.invoice_number}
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
    { key: 'date', header: 'Invoice date', sort: (row) => row.invoice_date, cell: (row) => <span className="num whitespace-nowrap">{formatDate(row.invoice_date)}</span> },
    { key: 'due', header: 'Due date', sort: (row) => row.due_date, cell: (row) => <span className="num whitespace-nowrap">{formatDate(row.due_date)}</span> },
    { key: 'status', header: 'Status', sort: (row) => row.status, cell: (row) => <StatusBadge status={row.status} /> },
    { key: 'currency', header: 'Currency', cell: (row) => row.currency_code },
    { key: 'gross', header: 'Gross', align: 'right', sort: (row) => row.gross_minor, cell: (row) => <Amount minor={row.gross_minor} code={row.currency_code} /> },
    {
      key: 'retention',
      header: 'Retention',
      align: 'right',
      sort: (row) => row.retention_minor,
      cell: (row) => <Amount minor={row.retention_minor} code={row.currency_code} />,
    },
    {
      key: 'due_amount',
      header: 'Amount due',
      align: 'right',
      sort: (row) => row.amount_due_minor,
      cell: (row) => <Amount minor={row.amount_due_minor} code={row.currency_code} />,
    },
    { key: 'received', header: 'Received', align: 'right', sort: (row) => row.received_minor, cell: (row) => <Amount minor={row.received_minor} code={row.currency_code} /> },
    {
      key: 'outstanding',
      header: 'Outstanding',
      align: 'right',
      sort: (row) => row.outstanding_minor,
      cell: (row) => <Amount minor={row.outstanding_minor} code={row.currency_code} />,
    },
  ]
  return (
    <>
      <PageHeader title="Customer invoices">
        Invoices to customers of {company.legal_name}, with retention held back. An invoice is approved by a second person, which posts its journal.
      </PageHeader>
      <RequirePermission permission="ar.read" what="customer invoices">
        {can('ar.invoices.prepare') ? (
          <p className="mb-3">
            <Link to={link('/ar/invoices/new')} className="btn-primary no-underline hover:text-white">
              <PlusIcon />
              New invoice
            </Link>
          </p>
        ) : null}
        <DocumentList
          what="customer invoices"
          statuses={STATUS_FILTER}
          load={(params, signal) => arApi.invoices(params, signal)}
          columns={columns}
          rowKey={(row) => row.id}
          totals={[
            { label: 'Gross', read: (row) => ({ currency: row.currency_code, minor: row.gross_minor }) },
            { label: 'Retention', read: (row) => ({ currency: row.currency_code, minor: row.retention_minor }) },
            { label: 'Amount due', read: (row) => ({ currency: row.currency_code, minor: row.amount_due_minor }) },
            { label: 'Outstanding', read: (row) => ({ currency: row.currency_code, minor: row.outstanding_minor }) },
          ]}
          emptyHint="Invoices you raise will be listed here."
          searchHint="Invoice number, customer code or name."
        />
      </RequirePermission>
    </>
  )
}

// ---- Detail ---------------------------------------------------------------------------------

function useInvoiceSpecs(invoice: CustomerInvoice): Record<string, ActionSpec> {
  const currency = useCurrencyFor()(invoice.currency_code)
  const name = invoice.invoice_number
  return {
    submit: {
      label: 'Submit for approval',
      variant: 'primary',
      title: `Submit invoice ${name} for approval?`,
      description: 'The server checks the period and the rate. Once submitted the invoice cannot be edited.',
      confirmLabel: 'Submit for approval',
      run: async () => {
        const updated = await arApi.invoiceAction(invoice.id, 'submit')
        return { message: `Invoice ${updated.invoice_number} submitted for approval.` }
      },
    },
    approve: {
      label: 'Approve',
      variant: 'primary',
      title: `Approve invoice ${name}?`,
      description: `Approving posts the invoice journal to the ledger: ${formatMoney(invoice.amount_due_minor, currency)} due from ${invoice.customer.code}${
        invoice.retention_minor > 0 ? ` and ${formatMoney(invoice.retention_minor, currency)} retention held` : ''
      }, against contract revenue. You are confirming that you have reviewed it.`,
      confirmLabel: 'Approve and post',
      run: async () => {
        const updated = await arApi.invoiceAction(invoice.id, 'approve')
        return { message: `Invoice ${updated.invoice_number} approved and posted${updated.journal?.journal_number ? ` as ${updated.journal.journal_number}` : ''}.` }
      },
    },
    reject: {
      label: 'Reject',
      title: `Reject invoice ${name}?`,
      description: 'The preparer will see your reason. A rejected invoice is closed.',
      confirmLabel: 'Reject invoice',
      fields: [{ key: 'reason', label: 'Reason', type: 'textarea', required: true, min: 3, max: 500, hint: '3 to 500 characters.' }],
      run: async (values) => {
        await arApi.rejectInvoice(invoice.id, values.reason ?? '')
        return { message: `Invoice ${name} rejected.` }
      },
    },
    cancel: {
      label: 'Cancel invoice',
      title: `Cancel invoice ${name}?`,
      description: 'A cancelled invoice is closed and its number is not reused.',
      confirmLabel: 'Cancel invoice',
      run: async () => {
        await arApi.invoiceAction(invoice.id, 'cancel')
        return { message: `Invoice ${name} cancelled.` }
      },
    },
  }
}

const ACTION_ORDER: CustomerInvoiceAction[] = ['submit', 'approve', 'reject', 'cancel']

function InvoiceView({ invoice, context }: { invoice: CustomerInvoice; context: DetailContext }) {
  const me = useMe()
  const company = useCompany()
  const link = useDocLink()
  const specs = useInvoiceSpecs(invoice)
  const functional = company.functional_currency.code
  const foreign = invoice.currency_code !== functional
  const preparedByMe = me.user.id === invoice.prepared_by.id
  const code = invoice.currency_code
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-3">
        <h2 className="code text-lg" data-testid="invoice-number">
          {invoice.invoice_number}
        </h2>
        <StatusBadge status={invoice.status} />
      </div>

      <ResultNotice result={context.result} />

      {preparedByMe && invoice.status === 'pending_approval' ? <Note>You prepared this invoice; another approver must approve it.</Note> : null}
      {invoice.status === 'rejected' ? (
        <section aria-labelledby="rejection-heading" className="panel border-danger-700 bg-danger-50 p-4 text-danger-700">
          <h2 id="rejection-heading">Rejected{invoice.rejected_by ? ` by ${invoice.rejected_by.full_name}` : ''}</h2>
          <p className="mt-1">{invoice.rejection_reason}</p>
        </section>
      ) : null}

      <ActionBar allowed={invoice.allowed_actions} order={ACTION_ORDER} specs={specs} onDone={context.done}>
        {invoice.allowed_actions.includes('edit') ? (
          <Link to={link(`/ar/invoices/${invoice.id}/edit`)} className="btn-secondary no-underline">
            <PencilIcon />
            Edit draft
          </Link>
        ) : null}
      </ActionBar>

      <section aria-labelledby="invoice-amounts" className="panel p-4 max-md:p-3">
        <h2 id="invoice-amounts">Amounts</h2>
        <DetailList>
          <Field term="Gross">
            <span data-testid="gross">
              <Amount minor={invoice.gross_minor} code={code} />
            </span>
          </Field>
          <Field term={`Retention (${invoice.retention_rate}%)`}>
            <span data-testid="retention">
              <Amount minor={invoice.retention_minor} code={code} />
            </span>
          </Field>
          <Field term="Amount due (gross less retention)">
            <span data-testid="amount-due">
              <Amount minor={invoice.amount_due_minor} code={code} />
            </span>
          </Field>
          <Field term="Received">
            <span data-testid="received">
              <Amount minor={invoice.received_minor} code={code} />
            </span>
          </Field>
          <Field term="Outstanding (amount due less received)">
            <span data-testid="outstanding">
              <Amount minor={invoice.outstanding_minor} code={code} />
            </span>
          </Field>
          <Field term="Retention held in the ledger">
            <span data-testid="retention-held">
              <Amount minor={invoice.retention_held_minor} code={code} />
            </span>
          </Field>
          {foreign ? (
            <>
              <Field term={`Gross in ${functional}`}>
                <Amount minor={invoice.functional_gross_minor} code={functional} />
              </Field>
              <Field term={`Retention in ${functional}`}>
                <Amount minor={invoice.functional_retention_minor} code={functional} />
              </Field>
              <Field term={`Amount due in ${functional}`}>
                <Amount minor={invoice.functional_amount_due_minor} code={functional} />
              </Field>
              <Field term={`Outstanding in ${functional}`}>
                <Amount minor={invoice.outstanding_functional_minor} code={functional} />
              </Field>
            </>
          ) : null}
        </DetailList>
        <p className="meta mt-2">
          Retention is held back and falls due on the certificate. It is posted when the invoice is approved, so it shows as held in the ledger only from then.
        </p>
      </section>

      {foreign ? <CarryingSection carrying={invoice} heading="Carrying amount of the outstanding balance and revaluation" /> : null}

      <section aria-labelledby="invoice-details" className="panel p-4 max-md:p-3">
        <h2 id="invoice-details">Details</h2>
        <DetailList>
          <Field term="Customer">
            <Link to={link(`/ar/customers/${invoice.customer.id}`)}>
              <span className="code">{invoice.customer.code}</span> {invoice.customer.name}
            </Link>
          </Field>
          <Field term="Invoice date">
            <span className="num">{formatDate(invoice.invoice_date)}</span>
          </Field>
          <Field term="Due date (calculated by the server)">
            <span className="num" data-testid="due-date">
              {formatDate(invoice.due_date)}
            </span>
          </Field>
          {invoice.project ? (
            <Field term="Project">
              {invoice.project.code} {invoice.project.name}
            </Field>
          ) : null}
          {invoice.contract_reference ? <Field term="Contract reference">{invoice.contract_reference}</Field> : null}
          {invoice.description ? <Field term="Description">{invoice.description}</Field> : null}
          <Field term="Currency">{code}</Field>
          {foreign ? (
            <Field term="Synthetic rate">
              <span className="num">{invoice.exchange_rate}</span> {functional} per 1 {code} (rate for the invoice date)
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
        <div className="table-region" role="region" aria-label={`Lines of ${invoice.invoice_number}`} tabIndex={0}>
          <table className="table">
            <caption className="sr-only">Lines of {invoice.invoice_number}</caption>
            <thead>
              <tr>
                <th scope="col">#</th>
                <th scope="col">Description</th>
                <th scope="col">Account</th>
                <th scope="col">Project</th>
                <th scope="col" className="text-right">
                  Amount
                </th>
                {foreign ? (
                  <th scope="col" className="text-right">
                    {`In ${functional}`}
                  </th>
                ) : null}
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
                  <td>
                    {line.project.code} {line.project.name}
                  </td>
                  <td className="text-right">
                    <Amount minor={line.amount_minor} code={code} />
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

      <section aria-labelledby="receipts-heading" className="space-y-2">
        <h2 id="receipts-heading">Receipts</h2>
        {invoice.receipts.length === 0 ? (
          <EmptyState title="No receipts">No approved receipt has been allocated to this invoice.</EmptyState>
        ) : (
          <div className="table-region" role="region" aria-label="Receipts" tabIndex={0}>
            <table className="table">
              <caption className="sr-only">Receipts allocated to {invoice.invoice_number}</caption>
              <thead>
                <tr>
                  <th scope="col">Receipt</th>
                  <th scope="col">Receipt date</th>
                  <th scope="col" className="text-right">
                    Allocated
                  </th>
                </tr>
              </thead>
              <tbody>
                {invoice.receipts.map((receipt) => (
                  <tr key={receipt.receipt_id}>
                    <th scope="row">
                      <Link to={link(`/ar/receipts/${receipt.receipt_id}`)} className="code">
                        {receipt.receipt_number}
                      </Link>
                    </th>
                    <td className="num whitespace-nowrap">{formatDate(receipt.receipt_date)}</td>
                    <td className="text-right">
                      <Amount minor={receipt.amount_minor} code={code} />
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

export function CustomerInvoiceDetailPage() {
  const params = useParams()
  const id = Number(params.id)
  const link = useDocLink()
  return (
    <>
      <PageHeader title="Customer invoice">
        <BackLink to={link('/ar/invoices')}>Back to invoices</BackLink>
      </PageHeader>
      <RequirePermission permission="ar.read" what="customer invoices">
        {Number.isInteger(id) && id > 0 ? (
          <DetailShell key={id} id={id} what="customer invoice" load={(value, signal) => arApi.invoice(value, signal)}>
            {(invoice, context) => <InvoiceView invoice={invoice} context={context} />}
          </DetailShell>
        ) : (
          <EmptyState title="Invoice not found">There is no invoice at this address.</EmptyState>
        )}
      </RequirePermission>
    </>
  )
}
