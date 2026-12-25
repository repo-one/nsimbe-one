import { useId, useMemo, useState, type FormEvent } from 'react'
import { Link, useNavigate, useParams } from 'react-router'
import { useCan } from '../../app/permissions'
import { EmptyState, ResourceView } from '../../components/DataState'
import { PencilIcon, PlusIcon } from '../../components/icons'
import { PageHeader } from '../../components/PageHeader'
import { RequirePermission } from '../../components/RequirePermission'
import { useAnnouncer } from '../../hooks/useAnnouncer'
import { useResource } from '../../hooks/useResource'
import { api } from '../../services/api'
import { arApi } from '../../services/arApi'
import { formatDate } from '../../services/format'
import type { Company } from '../../types/api'
import type { Customer, CustomerSummary } from '../../types/ar'
import { useCompany, useCurrencyFor, useDocLink, type DetailResult } from '../documents/documentCommon'
import { DocumentList, type Column } from '../documents/DocumentList'
import { Amount, BackLink, DetailList, DetailShell, Field, ResultNotice, StatusBadge } from '../documents/DocumentUi'
import { ErrorSummary, FormActions, FormField } from '../documents/FormKit'
import { summaryItems, useSubmission } from '../documents/formState'
import { CUSTOMER_CODE_FIELDS, customerFormFrom, emptyCustomerForm, validateCustomer, type CustomerFormState } from './customerForm'

const ACTIVE_FILTER = [
  { value: 'active', label: 'Active' },
  { value: 'inactive', label: 'Inactive' },
]

export function CustomersPage() {
  const company = useCompany()
  const can = useCan()
  const link = useDocLink()
  const columns: Column<CustomerSummary>[] = [
    {
      key: 'code',
      header: 'Code',
      rowHeader: true,
      sort: (row) => row.code,
      cell: (row) => (
        <Link to={link(`/ar/customers/${row.id}`)} className="code">
          {row.code}
        </Link>
      ),
    },
    { key: 'name', header: 'Name', sort: (row) => row.name, cell: (row) => row.name },
    { key: 'country', header: 'Country', cell: (row) => row.country_code },
    { key: 'currency', header: 'Currency', cell: (row) => row.currency_code },
    { key: 'terms', header: 'Payment terms', align: 'right', sort: (row) => row.payment_terms_days, cell: (row) => `${row.payment_terms_days} days` },
    {
      key: 'limit',
      header: 'Credit limit',
      align: 'right',
      cell: (row) => (row.credit_limit_minor === null ? <span className="meta">No limit</span> : <Amount minor={row.credit_limit_minor} code={row.currency_code} />),
    },
    { key: 'status', header: 'Status', cell: (row) => <StatusBadge status={row.is_active ? 'active' : 'inactive'} /> },
  ]
  return (
    <>
      <PageHeader title="Customers">Customers of {company.legal_name}. Each is invoiced in one currency and has its own payment terms.</PageHeader>
      <RequirePermission permission="ar.read" what="customers">
        {can('ar.customers.manage') ? (
          <p className="mb-3">
            <Link to={link('/ar/customers/new')} className="btn-primary no-underline hover:text-white">
              <PlusIcon />
              New customer
            </Link>
          </p>
        ) : null}
        <DocumentList
          what="customers"
          statuses={ACTIVE_FILTER}
          load={(params, signal) => arApi.customers(params, signal)}
          columns={columns}
          rowKey={(row) => row.id}
          emptyHint="Customers you create will be listed here."
          searchHint="Customer code or name."
        />
      </RequirePermission>
    </>
  )
}

function CustomerView({ customer, result }: { customer: Customer; result: DetailResult }) {
  const company = useCompany()
  const can = useCan()
  const link = useDocLink()
  const functional = company.functional_currency.code
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-3">
        <h2 className="code text-lg">{customer.code}</h2>
        <StatusBadge status={customer.is_active ? 'active' : 'inactive'} />
      </div>
      <ResultNotice result={result} />
      <section aria-label="Actions" className="flex flex-wrap items-center gap-2">
        {customer.allowed_actions.includes('edit') ? (
          <Link to={link(`/ar/customers/${customer.id}/edit`)} className="btn-secondary no-underline">
            <PencilIcon />
            Edit customer
          </Link>
        ) : null}
        {can('ar.invoices.prepare') && customer.is_active ? (
          <Link to={link('/ar/invoices/new', { customer: customer.code })} className="btn-secondary no-underline">
            <PlusIcon />
            New invoice
          </Link>
        ) : null}
        {can('ar.receipts.record') && customer.is_active ? (
          <Link to={link('/ar/receipts/new', { customer: customer.code })} className="btn-secondary no-underline">
            <PlusIcon />
            Record a receipt
          </Link>
        ) : null}
        <Link to={link(`/ar/customers/${customer.id}/statement`)}>Statement for {customer.code}</Link>
        <Link to={link('/ar/invoices', { search: customer.code })}>All invoices to {customer.code}</Link>
      </section>

      <section aria-labelledby="customer-details" className="panel p-4 max-md:p-3">
        <h2 id="customer-details">Details</h2>
        <DetailList>
          <Field term="Name">{customer.name}</Field>
          <Field term="Country">{customer.country_code}</Field>
          <Field term="Currency">{customer.currency_code}</Field>
          <Field term="Payment terms">{customer.payment_terms_days} days</Field>
          <Field term="Credit limit">
            {customer.credit_limit_minor === null ? 'No limit' : <Amount minor={customer.credit_limit_minor} code={customer.currency_code} />}
          </Field>
        </DetailList>
      </section>

      <section aria-labelledby="customer-balance" className="panel p-4 max-md:p-3">
        <h2 id="customer-balance">Outstanding and retention held</h2>
        <p className="meta mt-1">
          Outstanding is the amount due on approved invoices less receipts. Retention held is not part of it: it falls due on the certificate. Currencies are
          never added together.
        </p>
        {customer.balances.length === 0 ? (
          <p className="mt-3" data-testid="no-balance">
            Nothing is outstanding from this customer.
          </p>
        ) : (
          <div className="table-region mt-3" role="region" aria-label="Outstanding by currency" tabIndex={0}>
            <table className="table">
              <caption className="sr-only">Outstanding and retention held by currency</caption>
              <thead>
                <tr>
                  <th scope="col">Currency</th>
                  <th scope="col" className="text-right">
                    Outstanding
                  </th>
                  <th scope="col" className="text-right">
                    {`Outstanding in ${functional}`}
                  </th>
                  <th scope="col" className="text-right">
                    Retention held
                  </th>
                </tr>
              </thead>
              <tbody>
                {customer.balances.map((balance) => (
                  <tr key={balance.currency_code}>
                    <th scope="row">{balance.currency_code}</th>
                    <td className="text-right">
                      <Amount minor={balance.open_minor} code={balance.currency_code} />
                    </td>
                    <td className="text-right">
                      <Amount minor={balance.open_functional_minor} code={functional} />
                    </td>
                    <td className="text-right">
                      <Amount minor={balance.retention_held_minor ?? 0} code={balance.currency_code} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section aria-labelledby="customer-open-docs" className="space-y-2">
        <h2 id="customer-open-docs">Open invoices</h2>
        {customer.open_documents.length === 0 ? (
          <EmptyState title="No open invoices">Approved invoices that still have an amount to collect appear here.</EmptyState>
        ) : (
          <div className="table-region" role="region" aria-label="Open invoices" tabIndex={0}>
            <table className="table">
              <caption className="sr-only">Open invoices of {customer.code}</caption>
              <thead>
                <tr>
                  <th scope="col">Invoice</th>
                  <th scope="col">Invoice date</th>
                  <th scope="col">Due date</th>
                  <th scope="col" className="text-right">
                    Outstanding
                  </th>
                </tr>
              </thead>
              <tbody>
                {customer.open_documents.map((doc) => (
                  <tr key={`${doc.type}-${doc.id}`}>
                    <th scope="row">
                      <Link to={link(`/ar/invoices/${doc.id}`)} className="code">
                        {doc.number}
                      </Link>
                    </th>
                    <td className="num whitespace-nowrap">{formatDate(doc.document_date)}</td>
                    <td className="num whitespace-nowrap">{doc.due_date ? formatDate(doc.due_date) : '-'}</td>
                    <td className="text-right">
                      <Amount minor={doc.open_minor} code={doc.currency_code} />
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

export function CustomerDetailPage() {
  const params = useParams()
  const id = Number(params.id)
  const link = useDocLink()
  return (
    <>
      <PageHeader title="Customer">
        <BackLink to={link('/ar/customers')}>Back to customers</BackLink>
      </PageHeader>
      <RequirePermission permission="ar.read" what="customers">
        {Number.isInteger(id) && id > 0 ? (
          <DetailShell key={id} id={id} what="customer" load={(value, signal) => arApi.customer(value, signal)}>
            {(customer, context) => <CustomerView customer={customer} result={context.result} />}
          </DetailShell>
        ) : (
          <EmptyState title="Customer not found">There is no customer at this address.</EmptyState>
        )}
      </RequirePermission>
    </>
  )
}

// ---- Create and edit ------------------------------------------------------------------------

function CustomerForm({ company, existing, currencies }: { company: Company; existing: Customer | null; currencies: { code: string; name: string }[] }) {
  const base = useId()
  const navigate = useNavigate()
  const link = useDocLink()
  const { announce } = useAnnouncer()
  const currencyFor = useCurrencyFor()
  const submission = useSubmission()
  const [form, setForm] = useState<CustomerFormState>(() =>
    existing ? customerFormFrom(existing, currencyFor(existing.currency_code).minor_units) : emptyCustomerForm(company),
  )
  const minorUnits = currencyFor(form.currency_code || company.functional_currency.code).minor_units
  const validated = useMemo(
    () => validateCustomer(form, minorUnits, existing?.credit_limit_minor != null),
    [form, minorUnits, existing],
  )
  const set = <K extends keyof CustomerFormState>(key: K, value: CustomerFormState[K]) => setForm((current) => ({ ...current, [key]: value }))

  const errors = { ...(submission.tried ? validated.errors : {}), ...(submission.problem?.fields ?? {}) }
  const ids = {
    code: `${base}-code`,
    name: `${base}-name`,
    country_code: `${base}-country`,
    currency_code: `${base}-currency`,
    payment_terms_days: `${base}-terms`,
    credit_limit_minor: `${base}-limit`,
  }
  const items = summaryItems(
    [
      { key: 'code', label: 'Customer code', id: ids.code },
      { key: 'name', label: 'Name', id: ids.name },
      { key: 'country_code', label: 'Country', id: ids.country_code },
      { key: 'currency_code', label: 'Currency', id: ids.currency_code },
      { key: 'payment_terms_days', label: 'Payment terms', id: ids.payment_terms_days },
      { key: 'credit_limit_minor', label: 'Credit limit', id: ids.credit_limit_minor },
    ],
    errors,
    submission.problem?.message ?? null,
  )

  async function onSubmit(event: FormEvent) {
    event.preventDefault()
    if (!validated.input) {
      submission.stop()
      return
    }
    const input = validated.input
    await submission.run(
      async () => {
        const saved = existing
          ? await arApi.updateCustomer(existing.id, { ...input, code: undefined })
          : await arApi.createCustomer({ ...input, company_id: company.id })
        const message = `Customer ${saved.code} ${existing ? 'saved' : 'created'}.`
        announce(message)
        await navigate(link(`/ar/customers/${saved.id}`), { state: { notice: message } })
      },
      { codeToField: CUSTOMER_CODE_FIELDS },
    )
  }

  return (
    <form onSubmit={onSubmit} noValidate className="space-y-4" aria-label={existing ? `Edit customer ${existing.code}` : 'New customer'}>
      <ErrorSummary items={items} attempt={submission.attempt} />
      <section className="panel grid gap-4 p-4 md:grid-cols-2">
        <FormField
          id={ids.code}
          label="Customer code"
          required
          hint={existing ? 'The code cannot be changed after the customer is created.' : 'For example CUS-GB-THAMES. Unique across the group.'}
          error={errors.code}
        >
          {(props) => (
            <input {...props} className="field code" value={form.code} readOnly={existing !== null} maxLength={20} onChange={(event) => set('code', event.target.value.toUpperCase())} />
          )}
        </FormField>
        <FormField id={ids.name} label="Name" required error={errors.name}>
          {(props) => <input {...props} className="field" value={form.name} maxLength={200} onChange={(event) => set('name', event.target.value)} />}
        </FormField>
        <FormField id={ids.country_code} label="Country code" required hint="Two letters, for example GB or DE." error={errors.country_code}>
          {(props) => (
            <input {...props} className="field w-24" value={form.country_code} maxLength={2} onChange={(event) => set('country_code', event.target.value.toUpperCase())} />
          )}
        </FormField>
        <FormField id={ids.currency_code} label="Currency" required hint="The currency this customer is invoiced and pays in." error={errors.currency_code}>
          {(props) => (
            <select {...props} className="field" value={form.currency_code} onChange={(event) => set('currency_code', event.target.value)}>
              <option value="">Choose a currency</option>
              {currencies.map((currency) => (
                <option key={currency.code} value={currency.code}>
                  {currency.code} - {currency.name}
                </option>
              ))}
            </select>
          )}
        </FormField>
        <FormField id={ids.payment_terms_days} label="Payment terms (days)" required hint="0 to 180. The due date of an invoice is its date plus this." error={errors.payment_terms_days}>
          {(props) => (
            <input {...props} className="field w-28" inputMode="numeric" value={form.payment_terms_days} onChange={(event) => set('payment_terms_days', event.target.value)} />
          )}
        </FormField>
        <FormField
          id={ids.credit_limit_minor}
          label={`Credit limit${form.currency_code ? ` (${form.currency_code})` : ''}`}
          required={false}
          hint="Leave blank for no limit."
          error={errors.credit_limit_minor}
        >
          {(props) => (
            <input {...props} className="field num w-48 text-right" inputMode="decimal" value={form.credit_limit} onChange={(event) => set('credit_limit', event.target.value)} />
          )}
        </FormField>
        <div className="md:col-span-2">
          <label className="inline-flex min-h-8 items-center gap-2 max-md:min-h-11">
            <input type="checkbox" className="size-4" checked={form.is_active} onChange={(event) => set('is_active', event.target.checked)} />
            Active (an inactive customer cannot be used on new documents)
          </label>
        </div>
      </section>
      <FormActions busy={submission.busy} saveLabel={existing ? 'Save customer' : 'Create customer'}>
        <Link to={link(existing ? `/ar/customers/${existing.id}` : '/ar/customers')} className="btn-secondary no-underline">
          Cancel
        </Link>
      </FormActions>
    </form>
  )
}

function CustomerFormLoader({ existingId }: { existingId: number | null }) {
  const company = useCompany()
  const currencies = useResource('currencies', (signal) => api.currencies(signal))
  const customer = useResource(`customer-edit:${existingId ?? 'new'}`, (signal) =>
    existingId === null ? Promise.resolve(null) : arApi.customer(existingId, signal),
  )
  return (
    <ResourceView resource={currencies} what="currencies">
      {(list) => (
        <ResourceView resource={customer} what="the customer">
          {(existing) =>
            existing && existing.company_id !== company.id ? (
              <EmptyState title={`${existing.code} belongs to another entity`}>Switch to that entity to edit it.</EmptyState>
            ) : existing && !existing.allowed_actions.includes('edit') ? (
              <EmptyState title={`${existing.code} cannot be edited`}>You cannot edit this customer.</EmptyState>
            ) : (
              <CustomerForm company={company} existing={existing} currencies={list} />
            )
          }
        </ResourceView>
      )}
    </ResourceView>
  )
}

export function CustomerNewPage() {
  const company = useCompany()
  return (
    <>
      <PageHeader title="New customer">Create a customer in {company.code}.</PageHeader>
      <RequirePermission permission="ar.customers.manage" what="customer maintenance">
        <CustomerFormLoader existingId={null} />
      </RequirePermission>
    </>
  )
}

export function CustomerEditPage() {
  const params = useParams()
  const id = Number(params.id)
  return (
    <>
      <PageHeader title="Edit customer">Change the customer's details. Its code cannot change.</PageHeader>
      <RequirePermission permission="ar.customers.manage" what="customer maintenance">
        {Number.isInteger(id) && id > 0 ? (
          <CustomerFormLoader key={id} existingId={id} />
        ) : (
          <EmptyState title="Customer not found">There is no customer at this address.</EmptyState>
        )}
      </RequirePermission>
    </>
  )
}
