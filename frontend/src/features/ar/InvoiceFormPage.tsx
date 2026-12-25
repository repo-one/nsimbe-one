import { useId, useMemo, useState, type FormEvent } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router'
import { EmptyState, ResourceView } from '../../components/DataState'
import { PlusIcon } from '../../components/icons'
import { PageHeader } from '../../components/PageHeader'
import { RequirePermission } from '../../components/RequirePermission'
import { useAnnouncer } from '../../hooks/useAnnouncer'
import { useResource } from '../../hooks/useResource'
import { arApi } from '../../services/arApi'
import { formatDate } from '../../services/format'
import { glApi } from '../../services/glApi'
import type { Company } from '../../types/api'
import type { CustomerInvoice, CustomerSummary } from '../../types/ar'
import type { ProjectRef } from '../../types/gl'
import { useCompany, useCurrencyFor, useDocLink } from '../documents/documentCommon'
import { Amount } from '../documents/DocumentUi'
import { ErrorSummary, FormActions, FormField, ReadOnlyField } from '../documents/FormKit'
import { summaryItems, useSubmission } from '../documents/formState'
import { ArRateField } from './ArRate'
import { MAX_RETENTION_PERCENT } from './arMath'
import { INVOICE_CODE_FIELDS, emptyInvoiceForm, emptyLine, invoiceFormFrom, validateInvoice, type InvoiceFormState, type InvoiceLineForm } from './invoiceForm'

interface FormData {
  customers: CustomerSummary[]
  projects: ProjectRef[]
  existing: CustomerInvoice | null
}

function InvoiceForm({ company, data, initialCustomer }: { company: Company; data: FormData; initialCustomer: string }) {
  const base = useId()
  const navigate = useNavigate()
  const link = useDocLink()
  const { announce } = useAnnouncer()
  const currencyFor = useCurrencyFor()
  const submission = useSubmission()
  const { existing } = data
  const functional = company.functional_currency.code

  const [form, setForm] = useState<InvoiceFormState>(() => {
    if (existing) return invoiceFormFrom(existing, currencyFor(existing.currency_code).minor_units)
    return emptyInvoiceForm(data.customers.some((item) => item.code === initialCustomer) ? initialCustomer : '')
  })

  const customer = data.customers.find((item) => item.code === form.customerCode) ?? null
  const currencyCode = customer?.currency_code ?? existing?.currency_code ?? ''
  const minorUnits = currencyFor(currencyCode || functional).minor_units
  const validation = useMemo(() => validateInvoice(form, company.id, minorUnits), [form, company.id, minorUnits])
  const preview = validation.preview

  const errors = { ...(submission.tried ? validation.errors : {}), ...(submission.problem?.fields ?? {}) }
  const id = (name: string) => `${base}-${name}`
  const fieldList = [
    { key: 'customer_code', label: 'Customer', id: id('customer') },
    { key: 'invoice_date', label: 'Invoice date', id: id('date') },
    { key: 'number', label: 'Invoice number', id: id('number') },
    { key: 'project_code', label: 'Project', id: id('project') },
    { key: 'contract_reference', label: 'Contract reference', id: id('contract') },
    { key: 'description', label: 'Description', id: id('description') },
    { key: 'retention_rate', label: 'Retention', id: id('retention') },
    { key: 'lines', label: 'Lines', id: id('lines') },
    ...form.lines.flatMap((line, index) =>
      [
        ['description', 'description'],
        ['project_code', 'project'],
        ['amount_minor', 'amount'],
      ].map(([key, text]) => ({ key: `lines.${index}.${key}`, label: `Line ${index + 1} ${text}`, id: `${base}-${line.key}-${key}` })),
    ),
  ]
  const items = summaryItems(fieldList, errors, submission.problem?.message ?? null)

  const set = <K extends keyof InvoiceFormState>(key: K, value: InvoiceFormState[K]) => setForm((current) => ({ ...current, [key]: value }))
  const setLine = (key: string, changes: Partial<InvoiceLineForm>) =>
    setForm((current) => ({ ...current, lines: current.lines.map((line) => (line.key === key ? { ...line, ...changes } : line)) }))

  async function onSubmit(event: FormEvent) {
    event.preventDefault()
    if (!validation.input) {
      submission.stop()
      return
    }
    const input = validation.input
    await submission.run(
      async () => {
        const saved = existing ? await arApi.updateInvoice(existing.id, input) : await arApi.createInvoice(input)
        const message = `Invoice ${saved.invoice_number} saved as a draft. It is due on ${formatDate(saved.due_date)}.`
        announce(message)
        await navigate(link(`/ar/invoices/${saved.id}`), { state: { notice: message } })
      },
      { codeToField: INVOICE_CODE_FIELDS },
    )
  }

  return (
    <form onSubmit={onSubmit} noValidate className="space-y-4" aria-label={existing ? `Edit invoice ${existing.invoice_number}` : 'New customer invoice'}>
      <ErrorSummary items={items} attempt={submission.attempt} />

      <section aria-labelledby={id('header')} className="panel grid gap-4 p-4 md:grid-cols-2">
        <h2 id={id('header')} className="md:col-span-2">
          Invoice
        </h2>
        <FormField
          id={id('customer')}
          label="Customer"
          required
          error={errors.customer_code}
          hint={customer ? `Invoiced in ${customer.currency_code}, ${customer.payment_terms_days} day payment terms.` : undefined}
        >
          {(props) => (
            <select
              {...props}
              className="field"
              value={form.customerCode}
              onChange={(event) => set('customerCode', event.target.value)}
            >
              <option value="">Choose a customer</option>
              {data.customers.map((item) => (
                <option key={item.id} value={item.code}>
                  {item.code} - {item.name} ({item.currency_code}, {item.payment_terms_days} days)
                </option>
              ))}
              {existing && !customer ? <option value={existing.customer.code}>{existing.customer.code}</option> : null}
            </select>
          )}
        </FormField>
        <FormField
          id={id('number')}
          label="Invoice number"
          required={false}
          error={errors.number}
          hint="Leave blank and the next number in the series is assigned when you save (for example INV-UK-0001)."
        >
          {(props) => <input {...props} className="field" value={form.number} maxLength={30} onChange={(event) => set('number', event.target.value)} />}
        </FormField>
        <FormField id={id('date')} label="Invoice date" required error={errors.invoice_date}>
          {(props) => <input {...props} type="date" className="field w-48" value={form.invoiceDate} onChange={(event) => set('invoiceDate', event.target.value)} />}
        </FormField>
        <ReadOnlyField
          label="Due date"
          hint={customer ? `The server computes it when you save: the invoice date plus ${customer.payment_terms_days} days. It is shown on the invoice.` : 'The server computes it when you save.'}
        >
          {existing ? <span className="num">{formatDate(existing.due_date)} (as last saved)</span> : <span className="meta">Calculated on save</span>}
        </ReadOnlyField>
        <ReadOnlyField label="Currency" hint="The customer's currency.">
          {currencyCode === '' ? <span className="meta">Choose a customer first.</span> : currencyCode}
        </ReadOnlyField>
        <ArRateField
          currency={currencyCode}
          functional={functional}
          date={form.invoiceDate}
          amounts={validation.lineAmounts}
          noun="invoice"
          equivalentLabel="Functional equivalent of the gross"
        />
        <FormField
          id={id('project')}
          label="Project"
          required={preview !== null && preview.retentionMinor > 0}
          error={errors.project_code}
          hint="The retention line carries this project, so it is needed when retention is above zero."
        >
          {(props) => (
            <select {...props} className="field" value={form.project} onChange={(event) => set('project', event.target.value)}>
              <option value="">No project</option>
              {data.projects.map((project) => (
                <option key={project.id} value={project.code}>
                  {project.code} - {project.name}
                </option>
              ))}
            </select>
          )}
        </FormField>
        <FormField id={id('contract')} label="Contract reference" required={false} error={errors.contract_reference} hint="Free text until contracts are built (Day 6).">
          {(props) => <input {...props} className="field" value={form.contractReference} maxLength={50} onChange={(event) => set('contractReference', event.target.value)} />}
        </FormField>
        <FormField id={id('description')} label="Description" required={false} error={errors.description} className="md:col-span-2">
          {(props) => <textarea {...props} className="field min-h-16 py-1" rows={2} maxLength={500} value={form.description} onChange={(event) => set('description', event.target.value)} />}
        </FormField>
      </section>

      <section aria-labelledby={id('lines')} className="space-y-3">
        <h2 id={id('lines')} tabIndex={-1}>
          Lines
        </h2>
        <p className="meta">Each line is credited to contract revenue (4000) against its project.</p>
        {errors.lines ? (
          <p role="alert" className="text-danger-700">
            {errors.lines}
          </p>
        ) : null}
        <ol className="space-y-3">
          {form.lines.map((line, index) => {
            const n = index + 1
            const fid = (name: string) => `${base}-${line.key}-${name}`
            const err = (name: string) => errors[`lines.${index}.${name}`]
            return (
              <li key={line.key}>
                <fieldset className="panel grid gap-3 p-3 md:grid-cols-[1.5fr_1fr_10rem]">
                  <legend className="px-1 text-sm font-semibold">Line {n}</legend>
                  <FormField id={fid('description')} label="Description" required error={err('description')}>
                    {(props) => <input {...props} className="field" value={line.description} maxLength={200} onChange={(event) => setLine(line.key, { description: event.target.value })} />}
                  </FormField>
                  <FormField id={fid('project_code')} label="Project" required error={err('project_code')}>
                    {(props) => (
                      <select {...props} className="field" value={line.project} onChange={(event) => setLine(line.key, { project: event.target.value })}>
                        <option value="">Choose a project</option>
                        {data.projects.map((project) => (
                          <option key={project.id} value={project.code}>
                            {project.code} - {project.name}
                          </option>
                        ))}
                      </select>
                    )}
                  </FormField>
                  <FormField id={fid('amount_minor')} label="Amount" required error={err('amount_minor')}>
                    {(props) => (
                      <input {...props} className="field num text-right" inputMode="decimal" value={line.amount} onChange={(event) => setLine(line.key, { amount: event.target.value })} />
                    )}
                  </FormField>
                  {form.lines.length > 1 ? (
                    <div className="md:col-span-3">
                      <button type="button" className="btn-quiet" onClick={() => setForm((current) => ({ ...current, lines: current.lines.filter((item) => item.key !== line.key) }))}>
                        Remove line {n}
                      </button>
                    </div>
                  ) : null}
                </fieldset>
              </li>
            )
          })}
        </ol>
        <button type="button" className="btn-secondary" onClick={() => setForm((current) => ({ ...current, lines: [...current.lines, emptyLine(current.project)] }))}>
          <PlusIcon />
          Add a line
        </button>
      </section>

      <section aria-labelledby={id('retention-heading')} className="panel space-y-3 p-4">
        <h2 id={id('retention-heading')}>Retention and amount due</h2>
        <FormField
          id={id('retention')}
          label="Retention (%)"
          required
          error={errors.retention_rate}
          hint={`0 to ${MAX_RETENTION_PERCENT}, at most 2 decimal places. Retention is held back until the certificate and is not part of the amount due.`}
          className="max-w-xs"
        >
          {(props) => <input {...props} className="field num w-28 text-right" inputMode="decimal" value={form.retentionRate} onChange={(event) => set('retentionRate', event.target.value)} />}
        </FormField>
        <div data-testid="retention-preview">
          <p className="meta">
            Preview while you type. Rounded half up to the minor unit, as the server does; the saved invoice carries the server's figures.
          </p>
          {currencyCode === '' ? (
            <p className="mt-2 meta">Choose a customer to see the amounts in their currency.</p>
          ) : (
            <dl className="mt-2 grid gap-x-6 gap-y-1 sm:grid-cols-[max-content_1fr]">
              <dt className="meta">Gross (preview)</dt>
              <dd className="font-medium" data-testid="preview-gross">
                <Amount minor={validation.grossMinor} code={currencyCode} />
              </dd>
              <dt className="meta">Retention held (preview)</dt>
              <dd className="font-medium" data-testid="preview-retention">
                {preview ? <Amount minor={preview.retentionMinor} code={currencyCode} /> : '-'}
              </dd>
              <dt className="meta">Amount due (preview)</dt>
              <dd className="font-semibold" data-testid="preview-amount-due">
                {preview ? <Amount minor={preview.amountDueMinor} code={currencyCode} /> : '-'}
              </dd>
            </dl>
          )}
        </div>
        <p className="meta">Nothing is posted until the invoice is submitted and a second person approves it.</p>
      </section>

      <FormActions busy={submission.busy} saveLabel={existing ? 'Save draft' : 'Save as draft'}>
        <Link to={link(existing ? `/ar/invoices/${existing.id}` : '/ar/invoices')} className="btn-secondary no-underline">
          Cancel
        </Link>
      </FormActions>
    </form>
  )
}

function InvoiceFormLoader({ existingId }: { existingId: number | null }) {
  const company = useCompany()
  const [params] = useSearchParams()
  const data = useResource(`ar-invoice-form:${company.id}:${existingId ?? 'new'}`, async (signal): Promise<FormData> => {
    const [customers, projects, existing] = await Promise.all([
      arApi.customers({ companyId: company.id, status: 'active', limit: 200, offset: 0 }, signal),
      glApi.projects(company.id, signal),
      existingId === null ? Promise.resolve(null) : arApi.invoice(existingId, signal),
    ])
    return { customers: customers.items, projects, existing }
  })
  return (
    <ResourceView resource={data} what="the invoice form" rows={6}>
      {(loaded) =>
        loaded.existing && loaded.existing.company_id !== company.id ? (
          <EmptyState title="This invoice belongs to another entity">Switch to that entity to edit it.</EmptyState>
        ) : loaded.existing && !loaded.existing.allowed_actions.includes('edit') ? (
          <EmptyState title={`${loaded.existing.invoice_number} cannot be edited`}>Only a draft you prepared can be edited. Open the invoice to see what you can do with it.</EmptyState>
        ) : (
          <InvoiceForm key={loaded.existing?.id ?? 'new'} company={company} data={loaded} initialCustomer={params.get('customer') ?? ''} />
        )
      }
    </ResourceView>
  )
}

export function CustomerInvoiceNewPage() {
  const company = useCompany()
  return (
    <>
      <PageHeader title="New customer invoice">
        Raise an invoice to a customer of {company.code}. It is saved as a draft; you then submit it and a second person approves it.
      </PageHeader>
      <RequirePermission permission="ar.invoices.prepare" what="invoice preparation">
        <InvoiceFormLoader existingId={null} />
      </RequirePermission>
    </>
  )
}

export function CustomerInvoiceEditPage() {
  const params = useParams()
  const id = Number(params.id)
  return (
    <>
      <PageHeader title="Edit draft invoice">Change the draft, then save it. Submit it from the invoice page.</PageHeader>
      <RequirePermission permission="ar.invoices.prepare" what="invoice preparation">
        {Number.isInteger(id) && id > 0 ? <InvoiceFormLoader key={id} existingId={id} /> : <EmptyState title="Invoice not found">There is no invoice at this address.</EmptyState>}
      </RequirePermission>
    </>
  )
}
