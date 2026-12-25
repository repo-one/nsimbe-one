import { useId, useMemo, useState, type Dispatch, type FormEvent, type ReactNode, type SetStateAction } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router'
import { EmptyState, ResourceView } from '../../components/DataState'
import { PlusIcon } from '../../components/icons'
import { PageHeader } from '../../components/PageHeader'
import { RequirePermission } from '../../components/RequirePermission'
import { useAnnouncer } from '../../hooks/useAnnouncer'
import { useResource } from '../../hooks/useResource'
import { apApi } from '../../services/apApi'
import { isIsoDate } from '../../services/dates'
import { formatDate } from '../../services/format'
import { glApi } from '../../services/glApi'
import { formatMoney, parseMoney } from '../../services/money'
import { formatCenti, parseCenti } from '../../services/quantity'
import type { Company } from '../../types/api'
import type { PurchaseOrder, PurchaseOrderSummary, SupplierInvoice, SupplierSummary } from '../../types/ap'
import type { Account, ProjectRef } from '../../types/gl'
import { useCompany, useCurrencyFor, useDocLink } from '../documents/documentCommon'
import { Amount } from '../documents/DocumentUi'
import { ErrorSummary, FormActions, FormField, ReadOnlyField } from '../documents/FormKit'
import { summaryItems, useSubmission } from '../documents/formState'
import {
  INVOICE_CODE_FIELDS,
  computedDueDate,
  emptyFreeLine,
  emptyInvoiceForm,
  functionalEquivalent,
  invoiceFormFrom,
  poLinesAsForm,
  previewMatch,
  validateInvoice,
  type InvoiceFormState,
  type InvoiceLineForm,
} from './invoiceForm'

interface FormData {
  suppliers: SupplierSummary[]
  accounts: Account[]
  projects: ProjectRef[]
  pos: PurchaseOrderSummary[]
  existing: SupplierInvoice | null
  existingPo: PurchaseOrder | null
}

function RateField({ currency, functional, date, total }: { currency: string; functional: string; date: string; total: number | null }) {
  const needed = currency !== '' && currency !== functional && isIsoDate(date)
  const rate = useResource(`rate:${currency}:${functional}:${needed ? date : 'none'}`, (signal) =>
    needed ? apApi.exchangeRate(currency, functional, date, signal) : Promise.resolve(null),
  )
  const found = rate.status === 'success' ? (rate.data?.items[0] ?? null) : null
  const functionalCurrency = useCurrencyFor()(functional)
  const converted = found && total !== null ? functionalEquivalent([total], found.rate) : null

  let body: ReactNode
  if (currency === '') body = <span className="meta">Choose a supplier first.</span>
  else if (currency === functional) body = <span className="num">1.0000 (same currency, no conversion)</span>
  else if (!isIsoDate(date)) body = <span className="meta">Enter the invoice date to see the rate.</span>
  else if (rate.status === 'loading') body = <span className="meta">Looking up the rate...</span>
  else if (rate.status === 'error' || rate.status === 'restricted') {
    body = (
      <span role="alert" className="text-danger-700">
        {rate.status === 'restricted' ? 'You cannot see exchange rates, so the rate for this date is not shown. The server still applies it when you save.' : rate.message}
      </span>
    )
  } else if (!found) {
    body = (
      <span role="alert" className="text-danger-700" data-testid="rate-not-found">
        No exchange rate for {currency} to {functional} on {date}. The invoice cannot be saved on this date.
      </span>
    )
  } else {
    body = (
      <span data-testid="synthetic-rate">
        <span className="num">{found.rate}</span> {functional} per 1 {currency} on {formatDate(found.rate_date)}
      </span>
    )
  }
  return (
    <>
      <ReadOnlyField label="Synthetic rate" hint="The rate for the invoice date, from the synthetic rate table. You cannot change it.">
        {body}
      </ReadOnlyField>
      {found && total !== null ? (
        <ReadOnlyField label={`Functional equivalent (${functional})`} hint="Each line is converted separately; the saved invoice carries the final figure.">
          <span data-testid="functional-equivalent">{converted !== null ? formatMoney(converted, functionalCurrency) : '-'}</span>
        </ReadOnlyField>
      ) : null}
    </>
  )
}

function InvoiceForm({ company, data, initialSupplier }: { company: Company; data: FormData; initialSupplier: string }) {
  const base = useId()
  const navigate = useNavigate()
  const link = useDocLink()
  const { announce } = useAnnouncer()
  const currencyFor = useCurrencyFor()
  const submission = useSubmission()
  const { existing } = data
  const functional = company.functional_currency.code

  const [form, setForm] = useState<InvoiceFormState>(() => {
    if (existing) {
      const supplier = data.suppliers.find((item) => item.code === existing.counterparty.code)
      return invoiceFormFrom(existing, data.existingPo, currencyFor(supplier?.currency_code ?? existing.currency_code).minor_units)
    }
    return emptyInvoiceForm(initialSupplier)
  })
  const [po, setPo] = useState<PurchaseOrder | null>(data.existingPo)
  const [poState, setPoState] = useState<{ loading: boolean; error: string | null }>({ loading: false, error: null })

  const supplier = data.suppliers.find((item) => item.code === form.supplierCode) ?? null
  const currencyCode = supplier?.currency_code ?? existing?.currency_code ?? ''
  const minorUnits = currencyFor(currencyCode || functional).minor_units
  const dueValue = form.dueEdited ? form.dueDate : supplier ? computedDueDate(form.invoiceDate, supplier.payment_terms_days) : ''
  const validation = useMemo(
    () => validateInvoice({ ...form, dueDate: dueValue }, company.id, minorUnits),
    [form, dueValue, company.id, minorUnits],
  )
  const poMode = form.poId !== ''
  const offeredPos = data.pos.filter((item) => supplier !== null && item.supplier.code === supplier.code && item.currency_code === supplier.currency_code)

  const errors = { ...(submission.tried ? validation.errors : {}), ...(submission.problem?.fields ?? {}) }
  const id = (name: string) => `${base}-${name}`
  const fieldList = [
    { key: 'counterparty_code', label: 'Supplier', id: id('supplier') },
    { key: 'supplier_invoice_number', label: 'Invoice number', id: id('number') },
    { key: 'invoice_date', label: 'Invoice date', id: id('date') },
    { key: 'due_date', label: 'Due date', id: id('due') },
    { key: 'description', label: 'Description', id: id('description') },
    { key: 'purchase_order_id', label: 'Purchase order', id: id('po') },
    { key: 'lines', label: 'Lines', id: id('lines') },
    ...form.lines.flatMap((line, index) =>
      [
        ['account_code', 'account'],
        ['description', 'description'],
        ['quantity_centi', 'quantity'],
        ['unit_price_minor', 'unit price'],
        ['amount_minor', 'amount'],
      ].map(([key, text]) => ({ key: `lines.${index}.${key}`, label: `Line ${index + 1} ${text}`, id: `${base}-${line.key}-${key}` })),
    ),
  ]
  const items = summaryItems(fieldList, errors, submission.problem?.message ?? null)
  const existingInvoiceId = submission.problem && (submission.problem.code === 'duplicate_invoice' || submission.problem.code === 'number_in_use') ? submission.problem.detail?.existing_invoice_id : undefined

  const set = <K extends keyof InvoiceFormState>(key: K, value: InvoiceFormState[K]) => setForm((current) => ({ ...current, [key]: value }))
  const setLine = (key: string, changes: Partial<InvoiceLineForm>) =>
    setForm((current) => ({ ...current, lines: current.lines.map((line) => (line.key === key ? { ...line, ...changes } : line)) }))

  function chooseSupplier(code: string) {
    // A different supplier has different purchase orders: drop a chosen PO rather than keep a mismatch.
    setForm((current) => ({ ...current, supplierCode: code, poId: '', lines: current.poId !== '' ? [emptyFreeLine()] : current.lines }))
    setPo(null)
    setPoState({ loading: false, error: null })
  }

  async function choosePo(value: string) {
    if (value === '') {
      setPo(null)
      setPoState({ loading: false, error: null })
      setForm((current) => ({ ...current, poId: '', lines: [emptyFreeLine()] }))
      return
    }
    setPoState({ loading: true, error: null })
    try {
      const loaded = await apApi.purchaseOrder(Number(value))
      setPo(loaded)
      setPoState({ loading: false, error: null })
      setForm((current) => ({ ...current, poId: value, lines: poLinesAsForm(loaded, minorUnits) }))
    } catch (error) {
      setPoState({ loading: false, error: error instanceof Error ? error.message : 'The purchase order could not be loaded.' })
    }
  }

  async function onSubmit(event: FormEvent) {
    event.preventDefault()
    if (!validation.input) {
      submission.stop()
      return
    }
    // A due date the user did not set is left to the server (invoice date plus the supplier's terms).
    const { due_date: dueDate, ...rest } = validation.input
    const input = form.dueEdited && dueDate !== undefined ? { ...rest, due_date: dueDate } : rest
    await submission.run(
      async () => {
        const saved = existing ? await apApi.updateInvoice(existing.id, input) : await apApi.createInvoice(input)
        const message = `Invoice ${saved.supplier_invoice_number} saved as a draft.${saved.possible_duplicate_of ? ` Possible duplicate of ${saved.possible_duplicate_of.number}: check before submitting.` : ''}`
        announce(message)
        await navigate(link(`/ap/invoices/${saved.id}`), { state: { notice: message } })
      },
      { codeToField: INVOICE_CODE_FIELDS },
    )
  }

  const accountOptions = data.accounts.filter((account) => account.is_active && (account.account_type === 'cost_of_sales' || account.account_type === 'expense'))
  const total = supplier || existing ? validation.totalMinor : null

  return (
    <form onSubmit={onSubmit} noValidate className="space-y-4" aria-label={existing ? `Edit invoice ${existing.supplier_invoice_number}` : 'New supplier invoice'}>
      <ErrorSummary items={items} attempt={submission.attempt} />
      {typeof existingInvoiceId === 'number' ? (
        <p>
          <Link to={link(`/ap/invoices/${existingInvoiceId}`)}>Open the existing invoice</Link>
        </p>
      ) : null}

      <section aria-labelledby={id('header')} className="panel grid gap-4 p-4 md:grid-cols-2">
        <h2 id={id('header')} className="md:col-span-2">
          Invoice
        </h2>
        <FormField id={id('supplier')} label="Supplier" required error={errors.counterparty_code} hint={supplier ? `Invoices in ${supplier.currency_code}, ${supplier.payment_terms_days} day payment terms.` : undefined}>
          {(props) => (
            <select {...props} className="field" value={form.supplierCode} onChange={(event) => chooseSupplier(event.target.value)}>
              <option value="">Choose a supplier</option>
              {data.suppliers.map((item) => (
                <option key={item.id} value={item.code}>
                  {item.code} - {item.name} ({item.currency_code}, {item.payment_terms_days} days)
                </option>
              ))}
            </select>
          )}
        </FormField>
        <FormField id={id('number')} label="Supplier's invoice number" required error={errors.supplier_invoice_number} hint="Exactly as printed on the invoice. The same supplier cannot use a number twice.">
          {(props) => <input {...props} className="field" value={form.number} maxLength={40} onChange={(event) => set('number', event.target.value)} />}
        </FormField>
        <FormField id={id('date')} label="Invoice date" required error={errors.invoice_date}>
          {(props) => <input {...props} type="date" className="field w-48" value={form.invoiceDate} onChange={(event) => set('invoiceDate', event.target.value)} />}
        </FormField>
        <div>
          <FormField
            id={id('due')}
            label="Due date"
            required={false}
            error={errors.due_date}
            hint={form.dueEdited ? 'You set this date.' : 'Computed from the invoice date and the supplier’s payment terms. Change it if the invoice says otherwise.'}
          >
            {(props) => (
              <input
                {...props}
                type="date"
                className="field w-48"
                value={dueValue}
                onChange={(event) => setForm((current) => ({ ...current, dueDate: event.target.value, dueEdited: true }))}
              />
            )}
          </FormField>
          {form.dueEdited && supplier ? (
            <button type="button" className="btn-quiet mt-1" onClick={() => setForm((current) => ({ ...current, dueEdited: false, dueDate: '' }))}>
              Use the computed due date
            </button>
          ) : null}
        </div>
        <ReadOnlyField label="Currency" hint="The supplier's currency.">
          {currencyCode === '' ? <span className="meta">Choose a supplier first.</span> : currencyCode}
        </ReadOnlyField>
        <RateField currency={currencyCode} functional={functional} date={form.invoiceDate} total={total} />
        <FormField id={id('description')} label="Description" required={false} error={errors.description} className="md:col-span-2">
          {(props) => <textarea {...props} className="field min-h-16 py-1" rows={2} maxLength={500} value={form.description} onChange={(event) => set('description', event.target.value)} />}
        </FormField>
        <div className="md:col-span-2">
          <FormField
            id={id('po')}
            label="Purchase order"
            required={false}
            error={errors.purchase_order_id}
            hint={
              supplier
                ? offeredPos.length === 0
                  ? `No approved purchase orders in ${supplier.currency_code} for ${supplier.code}. Enter the lines yourself.`
                  : 'Choose a purchase order to match this invoice to its lines and goods receipts.'
                : 'Choose a supplier to see its purchase orders.'
            }
          >
            {(props) => (
              <select {...props} className="field" value={form.poId} disabled={!supplier || poState.loading} onChange={(event) => void choosePo(event.target.value)}>
                <option value="">No purchase order</option>
                {offeredPos.map((item) => (
                  <option key={item.id} value={String(item.id)}>
                    {item.po_number} (open {formatMoney(item.open_minor, currencyFor(item.currency_code))})
                  </option>
                ))}
                {existing && po && !offeredPos.some((item) => item.id === po.id) ? <option value={String(po.id)}>{po.po_number}</option> : null}
              </select>
            )}
          </FormField>
          {poState.loading ? <p role="status" className="meta mt-1">Loading the purchase order...</p> : null}
          {poState.error ? <p role="alert" className="mt-1 text-danger-700">{poState.error}</p> : null}
        </div>
      </section>

      <section aria-labelledby={id('lines')} className="space-y-3">
        <h2 id={id('lines')} tabIndex={-1}>
          {poMode ? 'Purchase order lines' : 'Lines'}
        </h2>
        {errors.lines ? (
          <p role="alert" className="text-danger-700">
            {errors.lines}
          </p>
        ) : null}
        {poMode && po ? (
          <PoLines po={po} form={form} accounts={accountOptions} baseId={base} errors={errors} minorUnits={minorUnits} currency={currencyCode} setLine={setLine} />
        ) : (
          <FreeLines form={form} accounts={accountOptions} projects={data.projects} baseId={base} errors={errors} minorUnits={minorUnits} currency={currencyCode} setLine={setLine} setForm={setForm} />
        )}
      </section>

      <section className="panel p-4" aria-label="Invoice total">
        <p className="font-semibold">
          Invoice total:{' '}
          {currencyCode ? <Amount minor={validation.totalMinor} code={currencyCode} /> : <span className="meta">choose a supplier</span>}
        </p>
        <p className="meta mt-1">Nothing is posted until the invoice is submitted and a second person approves it.</p>
      </section>

      <FormActions busy={submission.busy} saveLabel={existing ? 'Save draft' : 'Save as draft'}>
        <Link to={link(existing ? `/ap/invoices/${existing.id}` : '/ap/invoices')} className="btn-secondary no-underline">
          Cancel
        </Link>
      </FormActions>
    </form>
  )
}

interface LinesProps {
  form: InvoiceFormState
  accounts: Account[]
  baseId: string
  errors: Record<string, string>
  minorUnits: number
  currency: string
  setLine: (key: string, changes: Partial<InvoiceLineForm>) => void
}

function FreeLines({
  form,
  accounts,
  projects,
  baseId,
  errors,
  setLine,
  setForm,
}: LinesProps & { projects: ProjectRef[]; setForm: Dispatch<SetStateAction<InvoiceFormState>> }) {
  return (
    <>
      <ol className="space-y-3">
        {form.lines.map((line, index) => {
          const n = index + 1
          const fid = (name: string) => `${baseId}-${line.key}-${name}`
          const err = (name: string) => errors[`lines.${index}.${name}`]
          return (
            <li key={line.key}>
              <fieldset className="panel grid gap-3 p-3 md:grid-cols-[1fr_1fr_1.5fr_10rem]">
                <legend className="px-1 text-sm font-semibold">Line {n}</legend>
                <FormField id={fid('account_code')} label="Account" required error={err('account_code')}>
                  {(props) => (
                    <select {...props} className="field" value={line.account} onChange={(event) => setLine(line.key, { account: event.target.value })}>
                      <option value="">Choose an account</option>
                      {accounts.map((account) => (
                        <option key={account.id} value={account.code}>
                          {account.code} - {account.name}
                        </option>
                      ))}
                    </select>
                  )}
                </FormField>
                <FormField id={fid('project')} label="Project" required={false}>
                  {(props) => (
                    <select {...props} className="field" value={line.project} onChange={(event) => setLine(line.key, { project: event.target.value })}>
                      <option value="">No project</option>
                      {projects.map((project) => (
                        <option key={project.id} value={project.code}>
                          {project.code} - {project.name}
                        </option>
                      ))}
                    </select>
                  )}
                </FormField>
                <FormField id={fid('description')} label="Description" required error={err('description')}>
                  {(props) => <input {...props} className="field" value={line.description} maxLength={200} onChange={(event) => setLine(line.key, { description: event.target.value })} />}
                </FormField>
                <FormField id={fid('amount_minor')} label="Amount" required error={err('amount_minor')}>
                  {(props) => <input {...props} className="field text-right num" inputMode="decimal" value={line.amount} onChange={(event) => setLine(line.key, { amount: event.target.value })} />}
                </FormField>
                {form.lines.length > 1 ? (
                  <div className="md:col-span-4">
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
      <button type="button" className="btn-secondary" onClick={() => setForm((current) => ({ ...current, lines: [...current.lines, emptyFreeLine()] }))}>
        <PlusIcon />
        Add a line
      </button>
    </>
  )
}

function PoLines({ po, form, baseId, errors, minorUnits, currency, setLine }: LinesProps & { po: PurchaseOrder }) {
  const money = useCurrencyFor()(currency)
  return (
    <ol className="space-y-3">
      {po.lines.map((poLine) => {
        const index = form.lines.findIndex((item) => item.poLineId === poLine.id)
        const line = form.lines[index]
        if (!line) return null
        const fid = (name: string) => `${baseId}-${line.key}-${name}`
        const err = (name: string) => errors[`lines.${index}.${name}`]
        const quantity = parseCenti(line.quantity, 'quantity')
        const parsedPrice = parseMoney(line.unitPrice, minorUnits)
        const price = parsedPrice.ok ? parsedPrice.minor : null
        const match = line.include && quantity.ok && price !== null ? previewMatch(poLine, quantity.centi, price) : null
        return (
          <li key={line.key}>
            <fieldset className="panel space-y-3 p-3">
              <legend className="px-1 text-sm font-semibold">
                PO line {poLine.line_number}: {poLine.description}
              </legend>
              <label className="inline-flex min-h-8 items-center gap-2 max-md:min-h-11">
                <input type="checkbox" className="size-4" checked={line.include} onChange={(event) => setLine(line.key, { include: event.target.checked })} />
                Invoice this line
              </label>
              <dl className="grid grid-cols-2 gap-x-4 gap-y-1 md:grid-cols-4">
                <Quantity term="Ordered" value={poLine.ordered_centi} unit={poLine.unit} />
                <Quantity term="Received" value={poLine.received_centi} unit={poLine.unit} />
                <Quantity term="Already invoiced" value={poLine.invoiced_centi} unit={poLine.unit} />
                <div>
                  <dt className="meta">PO unit price</dt>
                  <dd className="num font-medium">{formatMoney(poLine.unit_price_minor, money)}</dd>
                </div>
              </dl>
              {line.include ? (
                <div className="grid gap-3 md:grid-cols-3">
                  <FormField id={fid('quantity_centi')} label={`Quantity invoiced (${poLine.unit})`} required error={err('quantity_centi')}>
                    {(props) => <input {...props} className="field num" inputMode="decimal" value={line.quantity} onChange={(event) => setLine(line.key, { quantity: event.target.value })} />}
                  </FormField>
                  <FormField id={fid('unit_price_minor')} label="Unit price invoiced" required error={err('unit_price_minor')}>
                    {(props) => <input {...props} className="field num" inputMode="decimal" value={line.unitPrice} onChange={(event) => setLine(line.key, { unitPrice: event.target.value })} />}
                  </FormField>
                  <FormField id={fid('description')} label="Description" required error={err('description')}>
                    {(props) => <input {...props} className="field" value={line.description} maxLength={200} onChange={(event) => setLine(line.key, { description: event.target.value })} />}
                  </FormField>
                </div>
              ) : null}
              {match ? (
                <p data-testid={`match-preview-${poLine.line_number}`} className="font-medium">
                  Match: {match.matched ? 'Matched' : 'Variance'}
                  {!match.matched
                    ? ` (quantity ${signedCenti(match.quantityVarianceCenti)}, price ${signedMinor(match.priceVarianceMinor, minorUnits)})`
                    : ''}
                </p>
              ) : null}
            </fieldset>
          </li>
        )
      })}
    </ol>
  )
}

function Quantity({ term, value, unit }: { term: string; value: number; unit: string }) {
  return (
    <div>
      <dt className="meta">{term}</dt>
      <dd className="num font-medium">
        {formatCenti(value)} {unit}
      </dd>
    </div>
  )
}

function signedCenti(value: number): string {
  return value === 0 ? 'none' : `${value > 0 ? 'over by' : 'under by'} ${formatCenti(Math.abs(value))}`
}

function signedMinor(value: number, minorUnits: number): string {
  if (value === 0) return 'none'
  const digits = String(Math.abs(value)).padStart(minorUnits + 1, '0')
  const text = minorUnits === 0 ? digits : `${digits.slice(0, -minorUnits)}.${digits.slice(-minorUnits)}`
  return `${value > 0 ? 'over by' : 'under by'} ${text}`
}

function InvoiceFormLoader({ existingId }: { existingId: number | null }) {
  const company = useCompany()
  const [params] = useSearchParams()
  const data = useResource(`invoice-form:${company.id}:${existingId ?? 'new'}`, async (signal): Promise<FormData> => {
    const [suppliers, accounts, projects, pos, existing] = await Promise.all([
      apApi.suppliers({ companyId: company.id, status: 'active', limit: 200, offset: 0 }, signal),
      glApi.accounts(false, signal),
      glApi.projects(company.id, signal),
      apApi.purchaseOrders({ companyId: company.id, status: 'approved', limit: 200, offset: 0 }, signal),
      existingId === null ? Promise.resolve(null) : apApi.invoice(existingId, signal),
    ])
    const existingPo = existing?.purchase_order ? await apApi.purchaseOrder(existing.purchase_order.id, signal) : null
    return { suppliers: suppliers.items, accounts, projects, pos: pos.items, existing, existingPo }
  })
  return (
    <ResourceView resource={data} what="the invoice form" rows={6}>
      {(loaded) =>
        loaded.existing && loaded.existing.company_id !== company.id ? (
          <EmptyState title="This invoice belongs to another entity">Switch to that entity to edit it.</EmptyState>
        ) : loaded.existing && !loaded.existing.allowed_actions.includes('edit') ? (
          <EmptyState title={`${loaded.existing.supplier_invoice_number} cannot be edited`}>Only a draft you prepared can be edited. Open the invoice to see what you can do with it.</EmptyState>
        ) : (
          <InvoiceForm company={company} data={loaded} initialSupplier={params.get('supplier') ?? ''} />
        )
      }
    </ResourceView>
  )
}

export function InvoiceNewPage() {
  const company = useCompany()
  return (
    <>
      <PageHeader title="New supplier invoice">
        Capture an invoice from a supplier in {company.code}. It is saved as a draft; you then submit it and a second person approves it.
      </PageHeader>
      <RequirePermission permission="ap.invoices.prepare" what="invoice preparation">
        <InvoiceFormLoader existingId={null} />
      </RequirePermission>
    </>
  )
}

export function InvoiceEditPage() {
  const params = useParams()
  const id = Number(params.id)
  return (
    <>
      <PageHeader title="Edit draft invoice">Change the draft, then save it. Submit it from the invoice page.</PageHeader>
      <RequirePermission permission="ap.invoices.prepare" what="invoice preparation">
        {Number.isInteger(id) && id > 0 ? <InvoiceFormLoader key={id} existingId={id} /> : <EmptyState title="Invoice not found">There is no invoice at this address.</EmptyState>}
      </RequirePermission>
    </>
  )
}
