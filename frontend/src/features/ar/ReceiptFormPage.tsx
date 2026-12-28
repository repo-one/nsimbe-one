import { useId, useMemo, useState, type FormEvent } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router'
import { EmptyState, ResourceView } from '../../components/DataState'
import { PageHeader } from '../../components/PageHeader'
import { RequirePermission } from '../../components/RequirePermission'
import { useAnnouncer } from '../../hooks/useAnnouncer'
import { useIsNarrow } from '../../hooks/useIsNarrow'
import { useResource } from '../../hooks/useResource'
import { arApi } from '../../services/arApi'
import { apApi } from '../../services/apApi'
import { formatDate } from '../../services/format'
import { minorToInputText } from '../../services/money'
import type { Company } from '../../types/api'
import type { CustomerReceipt, CustomerSummary } from '../../types/ar'
import { useCompany, useCurrencyFor, useDocLink } from '../documents/documentCommon'
import { Amount } from '../documents/DocumentUi'
import { ErrorSummary, FormActions, FormField, ReadOnlyField } from '../documents/FormKit'
import { summaryItems, useSubmission } from '../documents/formState'
import { BankAccountSelect } from '../ap/BankAccountSelect'
import { BANK_CODE_FIELDS, allowedBankAccounts, effectiveBankAccount } from '../ap/bankChoice'
import { ArRateField } from './ArRate'
import { RECEIPT_CODE_FIELDS, emptyReceiptForm, receiptFormFrom, validateReceipt, type AllocationRow, type ReceiptFormState } from './receiptForm'

interface FormData {
  customers: CustomerSummary[]
  existing: CustomerReceipt | null
}

/** The amount typed against one invoice: any amount up to what is outstanding, in a foreign currency too. */
function AllocationControl({
  row,
  id,
  minorUnits,
  describedBy,
  onChange,
}: {
  row: AllocationRow
  id: string
  minorUnits: number
  describedBy?: string
  onChange: (text: string) => void
}) {
  const full = minorToInputText(row.invoice.open_minor, minorUnits)
  return (
    <div className="flex flex-wrap items-center gap-2">
      <input
        id={id}
        className="field num w-36 text-right"
        inputMode="decimal"
        value={row.text}
        aria-describedby={describedBy}
        aria-invalid={row.error ? true : undefined}
        onChange={(event) => onChange(event.target.value)}
      />
      <button type="button" className="btn-quiet" aria-label={`Allocate in full for ${row.invoice.number}`} onClick={() => onChange(full)}>
        Allocate in full
      </button>
    </div>
  )
}

function AllocationTable({
  rows,
  baseId,
  minorUnits,
  onChange,
}: {
  rows: AllocationRow[]
  baseId: string
  minorUnits: number
  onChange: (invoiceId: number, text: string) => void
}) {
  const narrow = useIsNarrow()
  const controlId = (row: AllocationRow) => `${baseId}-alloc-${row.invoice.id}`
  const errorId = (row: AllocationRow) => `${controlId(row)}-error`
  const errorText = (row: AllocationRow) =>
    row.error ? (
      <p id={errorId(row)} className="mt-1 text-[0.8125rem] font-medium text-danger-700">
        {row.error}
      </p>
    ) : null
  if (narrow) {
    return (
      <ul className="space-y-3" aria-label="Open invoices to allocate to">
        {rows.map((row) => (
          <li key={row.invoice.id}>
            <fieldset className="panel space-y-2 p-3">
              <legend className="px-1 text-sm font-semibold">Invoice {row.invoice.number}</legend>
              <dl className="grid grid-cols-[max-content_1fr] gap-x-3 gap-y-1">
                <dt className="meta">Due date</dt>
                <dd className="num">{row.invoice.due_date ? formatDate(row.invoice.due_date) : '-'}</dd>
                <dt className="meta">Outstanding</dt>
                <dd>
                  <Amount minor={row.invoice.open_minor} code={row.invoice.currency_code} />
                </dd>
              </dl>
              <label htmlFor={controlId(row)} className="label">
                Allocate to {row.invoice.number}
              </label>
              <AllocationControl row={row} id={controlId(row)} minorUnits={minorUnits} describedBy={row.error ? errorId(row) : undefined} onChange={(text) => onChange(row.invoice.id, text)} />
              {errorText(row)}
            </fieldset>
          </li>
        ))}
      </ul>
    )
  }
  return (
    <div className="table-region" role="region" aria-label="Open invoices to allocate to" tabIndex={0}>
      <table className="table">
        <caption className="sr-only">Open invoices of the customer: the amount outstanding and the amount to allocate</caption>
        <thead>
          <tr>
            <th scope="col">Invoice</th>
            <th scope="col">Invoice date</th>
            <th scope="col">Due date</th>
            <th scope="col" className="text-right">
              Outstanding (amount due less received)
            </th>
            <th scope="col">Allocate</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.invoice.id}>
              <th scope="row" className="code">
                <label htmlFor={controlId(row)}>
                  <span className="sr-only">Allocate to invoice </span>
                  {row.invoice.number}
                </label>
              </th>
              <td className="num whitespace-nowrap">{formatDate(row.invoice.document_date)}</td>
              <td className="num whitespace-nowrap">{row.invoice.due_date ? formatDate(row.invoice.due_date) : '-'}</td>
              <td className="text-right">
                <Amount minor={row.invoice.open_minor} code={row.invoice.currency_code} />
              </td>
              <td>
                <AllocationControl row={row} id={controlId(row)} minorUnits={minorUnits} describedBy={row.error ? errorId(row) : undefined} onChange={(text) => onChange(row.invoice.id, text)} />
                {errorText(row)}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function ReceiptForm({ company, data, initialCustomer }: { company: Company; data: FormData; initialCustomer: string }) {
  const base = useId()
  const navigate = useNavigate()
  const link = useDocLink()
  const { announce } = useAnnouncer()
  const currencyFor = useCurrencyFor()
  const submission = useSubmission()
  const { existing } = data
  const functional = company.functional_currency.code

  const [form, setForm] = useState<ReceiptFormState>(() => {
    if (existing) return receiptFormFrom(existing, currencyFor(existing.currency_code).minor_units)
    return emptyReceiptForm(data.customers.some((item) => item.code === initialCustomer) ? initialCustomer : '')
  })

  const customer = data.customers.find((item) => item.code === form.customerCode) ?? null
  const customerId = customer?.id ?? (existing && existing.customer.code === form.customerCode ? existing.customer.id : null)
  const currencyCode = customer?.currency_code ?? existing?.currency_code ?? ''
  const currency = currencyFor(currencyCode || functional)
  const open = useResource(`ar-open-invoices:${customerId ?? 'none'}`, (signal) =>
    customerId === null ? Promise.resolve(null) : arApi.customer(customerId, signal),
  )
  const openInvoices = useMemo(() => (open.status === 'success' ? (open.data?.open_documents ?? []) : []), [open.status, open.data])
  const [chosenBank, setChosenBank] = useState<number | null>(existing?.bank_account_id ?? null)
  const bankCurrencies = useMemo(() => (currencyCode === '' ? [] : [currencyCode]), [currencyCode])
  const banks = useResource(`settlement-banks:ar:${company.id}:${currencyCode}`, (signal) => apApi.settlementBankAccounts(company.id, 'ar_receipt', bankCurrencies, signal))
  const allBanks = useMemo(() => banks.data?.items ?? [], [banks.data])
  const allowedBanks = useMemo(() => allowedBankAccounts(allBanks, functional, bankCurrencies), [allBanks, functional, bankCurrencies])
  const selection = useMemo(
    () => effectiveBankAccount(allowedBanks, allBanks, chosenBank, functional, bankCurrencies, 'receipt'),
    [allowedBanks, allBanks, chosenBank, functional, bankCurrencies],
  )
  const bank = banks.status === 'success' ? selection.account : null
  const bankProblem = banks.status === 'success' && bank === null ? 'No active bank account can be used for this receipt.' : null
  const validation = useMemo(
    () => validateReceipt(form, company.id, currencyCode, currency, functional, openInvoices, { id: bank?.id ?? null, problem: bankProblem }),
    [form, company.id, currencyCode, currency, functional, openInvoices, bank, bankProblem],
  )

  const errors = { ...(submission.tried ? validation.errors : {}), ...(submission.problem?.fields ?? {}) }
  const id = (name: string) => `${base}-${name}`
  const items = summaryItems(
    [
      { key: 'customer_code', label: 'Customer', id: id('customer') },
      { key: 'receipt_date', label: 'Receipt date', id: id('date') },
      { key: 'amount_minor', label: 'Amount', id: id('amount') },
      { key: 'payer_reference', label: 'Payer reference', id: id('reference') },
      { key: 'bank_account_id', label: 'Bank account', id: id('bank') },
      { key: 'number', label: 'Receipt number', id: id('number') },
      { key: 'allocations', label: 'Allocation', id: id('allocations') },
      ...validation.rows.filter((row) => row.error).map((row) => ({ key: `allocation.${row.invoice.id}`, label: `Invoice ${row.invoice.number}`, id: `${base}-alloc-${row.invoice.id}` })),
    ],
    errors,
    submission.problem?.message ?? null,
  )

  const set = <K extends keyof ReceiptFormState>(key: K, value: ReceiptFormState[K]) => setForm((current) => ({ ...current, [key]: value }))

  async function onSubmit(event: FormEvent) {
    event.preventDefault()
    if (!validation.input) {
      submission.stop()
      return
    }
    const input = validation.input
    await submission.run(
      async () => {
        const saved = existing ? await arApi.updateReceipt(existing.id, input) : await arApi.createReceipt(input)
        const message = `Receipt ${saved.receipt_number} saved as a draft.`
        announce(message)
        await navigate(link(`/ar/receipts/${saved.id}`), { state: { notice: message } })
      },
      { codeToField: { ...RECEIPT_CODE_FIELDS, ...BANK_CODE_FIELDS } },
    )
  }

  const unallocated = validation.unallocatedMinor
  const allocationState =
    validation.amountMinor === null
      ? 'Enter the receipt amount to see what is left to allocate.'
      : unallocated === 0 && validation.allocatedMinor > 0
        ? 'Fully allocated.'
        : unallocated !== null && unallocated < 0
          ? 'Over-allocated: reduce the allocations.'
          : 'Not fully allocated: the receipt must be allocated in full.'

  return (
    <form onSubmit={onSubmit} noValidate className="space-y-4" aria-label={existing ? `Edit receipt ${existing.receipt_number}` : 'New customer receipt'}>
      <ErrorSummary items={items} attempt={submission.attempt} />

      <section aria-labelledby={id('header')} className="panel grid gap-4 p-4 md:grid-cols-2">
        <h2 id={id('header')} className="md:col-span-2">
          Receipt
        </h2>
        <FormField
          id={id('customer')}
          label="Customer"
          required
          error={errors.customer_code}
          hint={customer ? `Pays in ${customer.currency_code}.` : undefined}
        >
          {(props) => (
            <select
              {...props}
              className="field"
              value={form.customerCode}
              onChange={(event) => setForm((current) => ({ ...current, customerCode: event.target.value, allocations: {} }))}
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
        <FormField id={id('date')} label="Receipt date" required error={errors.receipt_date}>
          {(props) => <input {...props} type="date" className="field w-48" value={form.receiptDate} onChange={(event) => set('receiptDate', event.target.value)} />}
        </FormField>
        <FormField id={id('amount')} label={`Amount received${currencyCode ? ` (${currencyCode})` : ''}`} required error={errors.amount_minor}>
          {(props) => <input {...props} className="field num w-48 text-right" inputMode="decimal" value={form.amount} onChange={(event) => set('amount', event.target.value)} />}
        </FormField>
        <ReadOnlyField label="Currency" hint="The customer's currency. A receipt is in the currency of the invoices it clears.">
          {currencyCode === '' ? <span className="meta">Choose a customer first.</span> : currencyCode}
        </ReadOnlyField>
        <BankAccountSelect id={id('bank')} resource={banks} allowed={allowedBanks} value={bank?.id ?? null} onChange={setChosenBank} error={errors.bank_account_id} noun="receipt" functional={functional} reason={banks.status === 'success' ? selection.reason : null} />
        <FormField id={id('reference')} label="Payer reference" required error={errors.payer_reference} hint="The reference on the remittance or bank credit.">
          {(props) => <input {...props} className="field" value={form.payerReference} maxLength={50} onChange={(event) => set('payerReference', event.target.value)} />}
        </FormField>
        <FormField
          id={id('number')}
          label="Receipt number"
          required={false}
          error={errors.number}
          hint="Leave blank and the next number in the series is assigned when you save (for example RCT-UK-0001)."
        >
          {(props) => <input {...props} className="field" value={form.number} maxLength={30} onChange={(event) => set('number', event.target.value)} />}
        </FormField>
        <ArRateField
          currency={currencyCode}
          functional={functional}
          date={form.receiptDate}
          amounts={validation.amountMinor !== null ? [validation.amountMinor] : []}
          noun="receipt"
          equivalentLabel="Functional equivalent of the receipt"
        />
      </section>

      <section aria-labelledby={id('allocations-heading')} className="space-y-3">
        <h2 id={id('allocations-heading')} tabIndex={-1}>
          Allocation to open invoices
        </h2>
        <p className="meta">
          Allocate the receipt to this customer's open invoices. It must be allocated exactly in full: there is no cash on account on Day 3. You may allocate part of
          an invoice, in a foreign currency too; the server works out the realised exchange difference on the part you settle.
        </p>
        <div id={id('allocations')} tabIndex={-1}>
          {errors.allocations ? (
            <p role="alert" className="mb-2 text-danger-700" data-testid="allocation-error">
              {errors.allocations}
            </p>
          ) : null}
          {customerId === null ? (
            <EmptyState title="Choose a customer">Their open invoices are listed here.</EmptyState>
          ) : (
            <ResourceView resource={open} what="the customer's open invoices" rows={3}>
              {() =>
                validation.rows.length === 0 ? (
                  <EmptyState title="No open invoices">This customer has no approved invoice with an amount outstanding, so there is nothing to allocate a receipt to.</EmptyState>
                ) : (
                  <AllocationTable
                    rows={validation.rows}
                    baseId={base}
                    minorUnits={currency.minor_units}
                    onChange={(invoiceId, text) => setForm((current) => ({ ...current, allocations: { ...current.allocations, [String(invoiceId)]: text } }))}
                  />
                )
              }
            </ResourceView>
          )}
        </div>
        <section aria-label="Allocated and unallocated" className="panel p-4" data-testid="allocation-totals">
          <dl className="grid gap-x-6 gap-y-1 sm:grid-cols-[max-content_1fr]">
            <dt className="meta">Receipt amount</dt>
            <dd className="font-medium">{validation.amountMinor !== null && currencyCode ? <Amount minor={validation.amountMinor} code={currencyCode} /> : '-'}</dd>
            <dt className="meta">Allocated</dt>
            <dd className="font-medium" data-testid="allocated">
              {currencyCode ? <Amount minor={validation.allocatedMinor} code={currencyCode} /> : '-'}
            </dd>
            <dt className="meta">Unallocated</dt>
            <dd className="font-semibold" data-testid="unallocated">
              {unallocated !== null && currencyCode ? <Amount minor={unallocated} code={currencyCode} /> : '-'}
            </dd>
          </dl>
          <p className="mt-2 font-medium" data-testid="allocation-state">
            {allocationState}
          </p>
          {bank && bank.currency_code !== functional ? (
            <p className="meta mt-1" data-testid="bank-foreign-note">
              {bank.code} is a {bank.currency_code} account: its bank line is posted in {bank.currency_code} at the synthetic rate of the receipt date.
            </p>
          ) : null}
          <p className="meta mt-1">Nothing is posted until the receipt is submitted and a second person approves it.</p>
        </section>
      </section>

      <FormActions busy={submission.busy} saveLabel={existing ? 'Save draft' : 'Save as draft'}>
        <Link to={link(existing ? `/ar/receipts/${existing.id}` : '/ar/receipts')} className="btn-secondary no-underline">
          Cancel
        </Link>
      </FormActions>
    </form>
  )
}

function ReceiptFormLoader({ existingId }: { existingId: number | null }) {
  const company = useCompany()
  const [params] = useSearchParams()
  const data = useResource(`ar-receipt-form:${company.id}:${existingId ?? 'new'}`, async (signal): Promise<FormData> => {
    const [customers, existing] = await Promise.all([
      arApi.customers({ companyId: company.id, status: 'active', limit: 200, offset: 0 }, signal),
      existingId === null ? Promise.resolve(null) : arApi.receipt(existingId, signal),
    ])
    return { customers: customers.items, existing }
  })
  return (
    <ResourceView resource={data} what="the receipt form" rows={6}>
      {(loaded) =>
        loaded.existing && loaded.existing.company_id !== company.id ? (
          <EmptyState title="This receipt belongs to another entity">Switch to that entity to edit it.</EmptyState>
        ) : loaded.existing && !loaded.existing.allowed_actions.includes('edit') ? (
          <EmptyState title={`${loaded.existing.receipt_number} cannot be edited`}>Only a draft you recorded can be edited. Open the receipt to see what you can do with it.</EmptyState>
        ) : (
          <ReceiptForm key={loaded.existing?.id ?? 'new'} company={company} data={loaded} initialCustomer={params.get('customer') ?? ''} />
        )
      }
    </ResourceView>
  )
}

export function ReceiptNewPage() {
  const company = useCompany()
  return (
    <>
      <PageHeader title="Record a customer receipt">
        Record money received from a customer of {company.code} and allocate it to their invoices. It is saved as a draft; you then submit it and a second person approves it.
      </PageHeader>
      <RequirePermission permission="ar.receipts.record" what="receipt recording">
        <ReceiptFormLoader existingId={null} />
      </RequirePermission>
    </>
  )
}

export function ReceiptEditPage() {
  const params = useParams()
  const id = Number(params.id)
  return (
    <>
      <PageHeader title="Edit draft receipt">Change the draft, then save it. Submit it from the receipt page.</PageHeader>
      <RequirePermission permission="ar.receipts.record" what="receipt recording">
        {Number.isInteger(id) && id > 0 ? <ReceiptFormLoader key={id} existingId={id} /> : <EmptyState title="Receipt not found">There is no receipt at this address.</EmptyState>}
      </RequirePermission>
    </>
  )
}
