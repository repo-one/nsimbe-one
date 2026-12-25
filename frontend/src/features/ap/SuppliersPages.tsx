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
import { apApi } from '../../services/apApi'
import { formatDate } from '../../services/format'
import type { Company } from '../../types/api'
import type { Supplier, SupplierSummary } from '../../types/ap'
import { SUPPLIER_TYPE_LABEL, useCompany, useDocLink, type DetailResult } from '../documents/documentCommon'
import { DocumentList, type Column } from '../documents/DocumentList'
import { Amount, BackLink, DetailList, DetailShell, Field, ResultNotice, StatusBadge } from '../documents/DocumentUi'
import { ErrorSummary, FormActions, FormField } from '../documents/FormKit'
import { summaryItems, useSubmission } from '../documents/formState'
import {
  SUPPLIER_CODE_FIELDS,
  SUPPLIER_TYPES,
  emptySupplierForm,
  supplierFormFrom,
  validateSupplier,
  type SupplierFormState,
} from './supplierForm'

const ACTIVE_FILTER = [
  { value: 'active', label: 'Active' },
  { value: 'inactive', label: 'Inactive' },
]

export function SuppliersPage() {
  const company = useCompany()
  const can = useCan()
  const link = useDocLink()
  const columns: Column<SupplierSummary>[] = [
    {
      key: 'code',
      header: 'Code',
      rowHeader: true,
      sort: (row) => row.code,
      cell: (row) => (
        <Link to={link(`/ap/suppliers/${row.id}`)} className="code">
          {row.code}
        </Link>
      ),
    },
    { key: 'name', header: 'Name', sort: (row) => row.name, cell: (row) => row.name },
    { key: 'type', header: 'Type', cell: (row) => SUPPLIER_TYPE_LABEL[row.supplier_type] ?? row.supplier_type },
    { key: 'country', header: 'Country', cell: (row) => row.country_code },
    { key: 'currency', header: 'Currency', cell: (row) => row.currency_code },
    { key: 'terms', header: 'Payment terms', align: 'right', sort: (row) => row.payment_terms_days, cell: (row) => `${row.payment_terms_days} days` },
    { key: 'status', header: 'Status', cell: (row) => <StatusBadge status={row.is_active ? 'active' : 'inactive'} /> },
  ]
  return (
    <>
      <PageHeader title="Suppliers">Suppliers of {company.legal_name}. Each invoices in one currency and has its own payment terms.</PageHeader>
      <RequirePermission permission="ap.read" what="suppliers">
        {can('ap.suppliers.manage') ? (
          <p className="mb-3">
            <Link to={link('/ap/suppliers/new')} className="btn-primary no-underline hover:text-white">
              <PlusIcon />
              New supplier
            </Link>
          </p>
        ) : null}
        <DocumentList
          what="suppliers"
          statuses={ACTIVE_FILTER}
          load={(params, signal) => apApi.suppliers(params, signal)}
          columns={columns}
          rowKey={(row) => row.id}
          emptyHint="Suppliers you create will be listed here."
          searchHint="Supplier code or name."
        />
      </RequirePermission>
    </>
  )
}

function SupplierView({ supplier, result }: { supplier: Supplier; result: DetailResult }) {
  const company = useCompany()
  const can = useCan()
  const link = useDocLink()
  const functional = company.functional_currency.code
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-3">
        <h2 className="code text-lg">{supplier.code}</h2>
        <StatusBadge status={supplier.is_active ? 'active' : 'inactive'} />
      </div>
      <ResultNotice result={result} />
      <section aria-label="Actions" className="flex flex-wrap items-center gap-2">
        {supplier.allowed_actions.includes('edit') ? (
          <Link to={link(`/ap/suppliers/${supplier.id}/edit`)} className="btn-secondary no-underline">
            <PencilIcon />
            Edit supplier
          </Link>
        ) : null}
        {can('ap.invoices.prepare') && supplier.is_active ? (
          <Link to={link('/ap/invoices/new', { supplier: supplier.code })} className="btn-secondary no-underline">
            <PlusIcon />
            New invoice
          </Link>
        ) : null}
        <Link to={link('/ap/invoices', { search: supplier.code })}>All invoices from {supplier.code}</Link>
      </section>

      <section aria-labelledby="supplier-details" className="panel p-4 max-md:p-3">
        <h2 id="supplier-details">Details</h2>
        <DetailList>
          <Field term="Name">{supplier.name}</Field>
          <Field term="Type">{SUPPLIER_TYPE_LABEL[supplier.supplier_type] ?? supplier.supplier_type}</Field>
          <Field term="Country">{supplier.country_code}</Field>
          <Field term="Currency">{supplier.currency_code}</Field>
          <Field term="Payment terms">{supplier.payment_terms_days} days</Field>
        </DetailList>
      </section>

      <section aria-labelledby="supplier-balance" className="panel p-4 max-md:p-3">
        <h2 id="supplier-balance">Open balance</h2>
        <p className="meta mt-1">Approved invoices less approved credit notes and released payments. Currencies are never added together.</p>
        {supplier.balances.length === 0 ? (
          <p className="mt-3" data-testid="no-balance">
            Nothing is owed to this supplier.
          </p>
        ) : (
          <div className="table-region mt-3" role="region" aria-label="Open balance by currency" tabIndex={0}>
            <table className="table">
              <caption className="sr-only">Open balance by currency</caption>
              <thead>
                <tr>
                  <th scope="col">Currency</th>
                  <th scope="col" className="text-right">
                    Open amount
                  </th>
                  <th scope="col" className="text-right">
                    {`Functional equivalent (${functional})`}
                  </th>
                </tr>
              </thead>
              <tbody>
                {supplier.balances.map((balance) => (
                  <tr key={balance.currency_code}>
                    <th scope="row">{balance.currency_code}</th>
                    <td className="text-right">
                      <Amount minor={balance.open_minor} code={balance.currency_code} />
                    </td>
                    <td className="text-right">
                      <Amount minor={balance.open_functional_minor} code={functional} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section aria-labelledby="supplier-open-docs" className="space-y-2">
        <h2 id="supplier-open-docs">Open documents</h2>
        {supplier.open_documents.length === 0 ? (
          <EmptyState title="No open documents">Approved invoices that still have an amount to pay appear here.</EmptyState>
        ) : (
          <div className="table-region" role="region" aria-label="Open documents" tabIndex={0}>
            <table className="table">
              <caption className="sr-only">Open documents of {supplier.code}</caption>
              <thead>
                <tr>
                  <th scope="col">Invoice</th>
                  <th scope="col">Status</th>
                  <th scope="col">Invoice date</th>
                  <th scope="col">Due date</th>
                  <th scope="col" className="text-right">
                    Open amount
                  </th>
                </tr>
              </thead>
              <tbody>
                {supplier.open_documents.map((doc) => (
                  <tr key={`${doc.type}-${doc.id}`}>
                    <th scope="row">
                      <Link to={link(`/ap/invoices/${doc.id}`)} className="code">
                        {doc.number}
                      </Link>
                    </th>
                    <td>
                      <StatusBadge status={doc.status} />
                    </td>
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

export function SupplierDetailPage() {
  const params = useParams()
  const id = Number(params.id)
  const link = useDocLink()
  return (
    <>
      <PageHeader title="Supplier">
        <BackLink to={link('/ap/suppliers')}>Back to suppliers</BackLink>
      </PageHeader>
      <RequirePermission permission="ap.read" what="suppliers">
        {Number.isInteger(id) && id > 0 ? (
          <DetailShell key={id} id={id} what="supplier" load={(value, signal) => apApi.supplier(value, signal)}>
            {(supplier, context) => <SupplierView supplier={supplier} result={context.result} />}
          </DetailShell>
        ) : (
          <EmptyState title="Supplier not found">There is no supplier at this address.</EmptyState>
        )}
      </RequirePermission>
    </>
  )
}

// ---- Create and edit ------------------------------------------------------------------------

function SupplierForm({ company, existing, currencies }: { company: Company; existing: Supplier | null; currencies: { code: string; name: string }[] }) {
  const base = useId()
  const navigate = useNavigate()
  const link = useDocLink()
  const { announce } = useAnnouncer()
  const submission = useSubmission()
  const [form, setForm] = useState<SupplierFormState>(() => (existing ? supplierFormFrom(existing) : emptySupplierForm(company)))
  const validated = useMemo(() => validateSupplier(form), [form])
  const set = <K extends keyof SupplierFormState>(key: K, value: SupplierFormState[K]) => setForm((current) => ({ ...current, [key]: value }))

  const errors = { ...(submission.tried ? validated.errors : {}), ...(submission.problem?.fields ?? {}) }
  const ids = {
    code: `${base}-code`,
    name: `${base}-name`,
    country_code: `${base}-country`,
    currency_code: `${base}-currency`,
    payment_terms_days: `${base}-terms`,
    supplier_type: `${base}-type`,
  }
  const items = summaryItems(
    [
      { key: 'code', label: 'Supplier code', id: ids.code },
      { key: 'name', label: 'Name', id: ids.name },
      { key: 'country_code', label: 'Country', id: ids.country_code },
      { key: 'currency_code', label: 'Currency', id: ids.currency_code },
      { key: 'payment_terms_days', label: 'Payment terms', id: ids.payment_terms_days },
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
          ? await apApi.updateSupplier(existing.id, { ...input, code: undefined })
          : await apApi.createSupplier({ ...input, company_id: company.id })
        const message = `Supplier ${saved.code} ${existing ? 'saved' : 'created'}.`
        announce(message)
        await navigate(link(`/ap/suppliers/${saved.id}`), { state: { notice: message } })
      },
      { codeToField: SUPPLIER_CODE_FIELDS },
    )
  }

  return (
    <form onSubmit={onSubmit} noValidate className="space-y-4" aria-label={existing ? `Edit supplier ${existing.code}` : 'New supplier'}>
      <ErrorSummary items={items} attempt={submission.attempt} />
      <section className="panel grid gap-4 p-4 md:grid-cols-2">
        <FormField id={ids.code} label="Supplier code" required hint={existing ? 'The code cannot be changed after the supplier is created.' : 'For example SUP-GB-STEEL. Unique across the group.'} error={errors.code}>
          {(props) => (
            <input
              {...props}
              className="field code"
              value={form.code}
              readOnly={existing !== null}
              maxLength={20}
              onChange={(event) => set('code', event.target.value.toUpperCase())}
            />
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
        <FormField id={ids.currency_code} label="Currency" required hint="The currency this supplier invoices in." error={errors.currency_code}>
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
        <FormField id={ids.supplier_type} label="Supplier type" required error={errors.supplier_type}>
          {(props) => (
            <select {...props} className="field" value={form.supplier_type} onChange={(event) => set('supplier_type', event.target.value as SupplierFormState['supplier_type'])}>
              {SUPPLIER_TYPES.map((value) => (
                <option key={value} value={value}>
                  {SUPPLIER_TYPE_LABEL[value]}
                </option>
              ))}
            </select>
          )}
        </FormField>
        <div className="md:col-span-2">
          <label className="inline-flex min-h-8 items-center gap-2 max-md:min-h-11">
            <input type="checkbox" className="size-4" checked={form.is_active} onChange={(event) => set('is_active', event.target.checked)} />
            Active (an inactive supplier cannot be used on new documents)
          </label>
        </div>
      </section>
      <FormActions busy={submission.busy} saveLabel={existing ? 'Save supplier' : 'Create supplier'}>
        <Link to={link(existing ? `/ap/suppliers/${existing.id}` : '/ap/suppliers')} className="btn-secondary no-underline">
          Cancel
        </Link>
      </FormActions>
    </form>
  )
}

function SupplierFormLoader({ existingId }: { existingId: number | null }) {
  const company = useCompany()
  const currencies = useResource('currencies', (signal) => api.currencies(signal))
  const supplier = useResource(`supplier-edit:${existingId ?? 'new'}`, (signal) =>
    existingId === null ? Promise.resolve(null) : apApi.supplier(existingId, signal),
  )
  return (
    <ResourceView resource={currencies} what="currencies">
      {(list) => (
        <ResourceView resource={supplier} what="the supplier">
          {(existing) =>
            existing && existing.company_id !== company.id ? (
              <EmptyState title={`${existing.code} belongs to another entity`}>Switch to that entity to edit it.</EmptyState>
            ) : existing && !existing.allowed_actions.includes('edit') ? (
              <EmptyState title={`${existing.code} cannot be edited`}>You cannot edit this supplier.</EmptyState>
            ) : (
              <SupplierForm company={company} existing={existing} currencies={list} />
            )
          }
        </ResourceView>
      )}
    </ResourceView>
  )
}

export function SupplierNewPage() {
  const company = useCompany()
  return (
    <>
      <PageHeader title="New supplier">Create a supplier in {company.code}.</PageHeader>
      <RequirePermission permission="ap.suppliers.manage" what="supplier maintenance">
        <SupplierFormLoader existingId={null} />
      </RequirePermission>
    </>
  )
}

export function SupplierEditPage() {
  const params = useParams()
  const id = Number(params.id)
  return (
    <>
      <PageHeader title="Edit supplier">Change the supplier's details. Its code cannot change.</PageHeader>
      <RequirePermission permission="ap.suppliers.manage" what="supplier maintenance">
        {Number.isInteger(id) && id > 0 ? (
          <SupplierFormLoader key={id} existingId={id} />
        ) : (
          <EmptyState title="Supplier not found">There is no supplier at this address.</EmptyState>
        )}
      </RequirePermission>
    </>
  )
}
