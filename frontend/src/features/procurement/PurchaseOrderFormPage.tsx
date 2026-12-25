import { useId, useMemo, useState, type FormEvent } from 'react'
import { Link, useNavigate, useParams } from 'react-router'
import { EmptyState, ResourceView } from '../../components/DataState'
import { PlusIcon } from '../../components/icons'
import { PageHeader } from '../../components/PageHeader'
import { RequirePermission } from '../../components/RequirePermission'
import { useAnnouncer } from '../../hooks/useAnnouncer'
import { useResource } from '../../hooks/useResource'
import { apApi } from '../../services/apApi'
import { glApi } from '../../services/glApi'
import { formatMoney } from '../../services/money'
import type { Company } from '../../types/api'
import type { PurchaseOrder, SupplierSummary } from '../../types/ap'
import type { Account, ProjectRef } from '../../types/gl'
import { UNIT_LABEL, useCompany, useCurrencyFor, useDocLink } from '../documents/documentCommon'
import { ReadOnlyField, ErrorSummary, FormActions, FormField } from '../documents/FormKit'
import { summaryItems, useSubmission } from '../documents/formState'
import { PO_CODE_FIELDS, PO_UNITS, emptyPoForm, newPoLine, poFormFrom, validatePo, type PoFormState, type PoLineForm } from './poForm'

interface FormData {
  suppliers: SupplierSummary[]
  accounts: Account[]
  projects: ProjectRef[]
  existing: PurchaseOrder | null
}

function PurchaseOrderForm({ company, data }: { company: Company; data: FormData }) {
  const base = useId()
  const navigate = useNavigate()
  const link = useDocLink()
  const { announce } = useAnnouncer()
  const currencyFor = useCurrencyFor()
  const submission = useSubmission()
  const { existing } = data
  const [form, setForm] = useState<PoFormState>(() => {
    if (!existing) return emptyPoForm()
    const code = existing.supplier.code
    return poFormFrom(existing, code, currencyFor(existing.currency_code).minor_units)
  })
  const supplier = data.suppliers.find((item) => item.code === form.supplierCode) ?? null
  const currencyCode = supplier?.currency_code ?? existing?.currency_code ?? ''
  const currency = currencyFor(currencyCode || company.functional_currency.code)
  const validation = useMemo(() => validatePo(form, company.id, currency.minor_units, existing !== null), [form, company.id, currency.minor_units, existing])
  const errors = { ...(submission.tried ? validation.errors : {}), ...(submission.problem?.fields ?? {}) }
  const id = (name: string) => `${base}-${name}`
  const items = summaryItems(
    [
      { key: 'supplier_code', label: 'Supplier', id: id('supplier') },
      { key: 'order_date', label: 'Order date', id: id('date') },
      { key: 'expected_delivery_date', label: 'Expected delivery', id: id('expected') },
      { key: 'description', label: 'Description', id: id('description') },
      { key: 'number', label: 'PO number', id: id('number') },
      { key: 'lines', label: 'Lines', id: id('lines') },
      ...form.lines.flatMap((line, index) =>
        [
          ['account_code', 'account'],
          ['description', 'description'],
          ['quantity_centi', 'quantity'],
          ['unit_price_minor', 'unit price'],
        ].map(([key, text]) => ({ key: `lines.${index}.${key}`, label: `Line ${index + 1} ${text}`, id: `${base}-${line.key}-${key}` })),
      ),
    ],
    errors,
    submission.problem?.message ?? null,
  )
  const accounts = data.accounts.filter((account) => account.is_active && (account.account_type === 'cost_of_sales' || account.account_type === 'expense'))
  const set = <K extends keyof PoFormState>(key: K, value: PoFormState[K]) => setForm((current) => ({ ...current, [key]: value }))
  const setLine = (key: string, changes: Partial<PoLineForm>) => setForm((current) => ({ ...current, lines: current.lines.map((line) => (line.key === key ? { ...line, ...changes } : line)) }))

  async function onSubmit(event: FormEvent) {
    event.preventDefault()
    if (!validation.input) {
      submission.stop()
      return
    }
    const input = validation.input
    await submission.run(
      async () => {
        const saved = existing ? await apApi.updatePurchaseOrder(existing.id, input) : await apApi.createPurchaseOrder(input)
        const message = `Purchase order ${saved.po_number} saved as a draft.`
        announce(message)
        await navigate(link(`/procurement/purchase-orders/${saved.id}`), { state: { notice: message } })
      },
      { codeToField: PO_CODE_FIELDS },
    )
  }

  return (
    <form onSubmit={onSubmit} noValidate className="space-y-4" aria-label={existing ? `Edit purchase order ${existing.po_number}` : 'New purchase order'}>
      <ErrorSummary items={items} attempt={submission.attempt} />
      <section className="panel grid gap-4 p-4 md:grid-cols-2">
        <FormField id={id('supplier')} label="Supplier" required error={errors.supplier_code} hint={supplier ? `Orders in ${supplier.currency_code}.` : undefined}>
          {(props) => (
            <select {...props} className="field" value={form.supplierCode} onChange={(event) => set('supplierCode', event.target.value)}>
              <option value="">Choose a supplier</option>
              {data.suppliers.map((item) => (
                <option key={item.id} value={item.code}>
                  {item.code} - {item.name} ({item.currency_code})
                </option>
              ))}
            </select>
          )}
        </FormField>
        <ReadOnlyField label="Currency" hint="The supplier's currency.">
          {currencyCode === '' ? <span className="meta">Choose a supplier first.</span> : currencyCode}
        </ReadOnlyField>
        <FormField id={id('date')} label="Order date" required error={errors.order_date}>
          {(props) => <input {...props} type="date" className="field w-48" value={form.orderDate} onChange={(event) => set('orderDate', event.target.value)} />}
        </FormField>
        <FormField id={id('expected')} label="Expected delivery" required={false} error={errors.expected_delivery_date}>
          {(props) => <input {...props} type="date" className="field w-48" value={form.expectedDate} onChange={(event) => set('expectedDate', event.target.value)} />}
        </FormField>
        <FormField id={id('description')} label="Description" required={false} error={errors.description} className="md:col-span-2">
          {(props) => <textarea {...props} className="field min-h-16 py-1" rows={2} maxLength={500} value={form.description} onChange={(event) => set('description', event.target.value)} />}
        </FormField>
        {existing ? null : (
          <FormField id={id('number')} label="PO number" required={false} error={errors.number} hint="Left blank, the next number in the series is assigned (PO-UK-2026-0001 form).">
            {(props) => <input {...props} className="field w-56" maxLength={30} value={form.number} onChange={(event) => set('number', event.target.value)} />}
          </FormField>
        )}
      </section>

      <section aria-labelledby={id('lines')} className="space-y-3">
        <h2 id={id('lines')} tabIndex={-1}>
          Lines
        </h2>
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
            const value = validation.lineValues[index]
            return (
              <li key={line.key}>
                <fieldset className="panel grid gap-3 p-3 md:grid-cols-3">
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
                        {data.projects.map((project) => (
                          <option key={project.id} value={project.code}>
                            {project.code} - {project.name}
                          </option>
                        ))}
                      </select>
                    )}
                  </FormField>
                  <FormField id={fid('description')} label="Description" required error={err('description')}>
                    {(props) => <input {...props} className="field" maxLength={200} value={line.description} onChange={(event) => setLine(line.key, { description: event.target.value })} />}
                  </FormField>
                  <FormField id={fid('quantity_centi')} label="Quantity" required error={err('quantity_centi')} hint="Up to 2 decimal places.">
                    {(props) => <input {...props} className="field num" inputMode="decimal" value={line.quantity} onChange={(event) => setLine(line.key, { quantity: event.target.value })} />}
                  </FormField>
                  <FormField id={fid('unit')} label="Unit" required>
                    {(props) => (
                      <select {...props} className="field" value={line.unit} onChange={(event) => setLine(line.key, { unit: event.target.value as PoLineForm['unit'] })}>
                        {PO_UNITS.map((unit) => (
                          <option key={unit} value={unit}>
                            {UNIT_LABEL[unit]}
                          </option>
                        ))}
                      </select>
                    )}
                  </FormField>
                  <FormField id={fid('unit_price_minor')} label={`Unit price${currencyCode ? ` (${currencyCode})` : ''}`} required error={err('unit_price_minor')}>
                    {(props) => <input {...props} className="field num" inputMode="decimal" value={line.unitPrice} onChange={(event) => setLine(line.key, { unitPrice: event.target.value })} />}
                  </FormField>
                  <p className="md:col-span-3" data-testid={`line-value-${n}`}>
                    Line value: {value !== null && value !== undefined ? <span className="num font-medium">{formatMoney(value, currency)}</span> : <span className="meta">enter quantity and unit price</span>}
                  </p>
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
        <button type="button" className="btn-secondary" onClick={() => setForm((current) => ({ ...current, lines: [...current.lines, newPoLine()] }))}>
          <PlusIcon />
          Add a line
        </button>
      </section>

      <section className="panel p-4" aria-label="Order total">
        <p className="font-semibold" data-testid="po-total">
          Order total: <span className="num">{formatMoney(validation.totalMinor, currency)}</span>
        </p>
        <p className="meta mt-1">Each line value is quantity times unit price, rounded half up to the minor unit.</p>
      </section>

      <FormActions busy={submission.busy} saveLabel="Save as draft">
        <Link to={link(existing ? `/procurement/purchase-orders/${existing.id}` : '/procurement/purchase-orders')} className="btn-secondary no-underline">
          Cancel
        </Link>
      </FormActions>
    </form>
  )
}

function PoFormLoader({ existingId }: { existingId: number | null }) {
  const company = useCompany()
  const data = useResource(`po-form:${company.id}:${existingId ?? 'new'}`, async (signal): Promise<FormData> => {
    const [suppliers, accounts, projects, existing] = await Promise.all([
      apApi.suppliers({ companyId: company.id, status: 'active', limit: 200, offset: 0 }, signal),
      glApi.accounts(false, signal),
      glApi.projects(company.id, signal),
      existingId === null ? Promise.resolve(null) : apApi.purchaseOrder(existingId, signal),
    ])
    return { suppliers: suppliers.items, accounts, projects, existing }
  })
  return (
    <ResourceView resource={data} what="the purchase order form" rows={6}>
      {(loaded) =>
        loaded.existing && loaded.existing.company_id !== company.id ? (
          <EmptyState title="This purchase order belongs to another entity">Switch to that entity to edit it.</EmptyState>
        ) : loaded.existing && !loaded.existing.allowed_actions.includes('edit') ? (
          <EmptyState title={`${loaded.existing.po_number} cannot be edited`}>Only a draft you prepared can be edited. Open the order to see what you can do with it.</EmptyState>
        ) : (
          <PurchaseOrderForm company={company} data={loaded} />
        )
      }
    </ResourceView>
  )
}

export function PurchaseOrderNewPage() {
  const company = useCompany()
  return (
    <>
      <PageHeader title="New purchase order">Prepare a purchase order in {company.code}. It is saved as a draft; you then submit it and a second person approves it.</PageHeader>
      <RequirePermission permission="procurement.po.prepare" what="purchase order preparation">
        <PoFormLoader existingId={null} />
      </RequirePermission>
    </>
  )
}

export function PurchaseOrderEditPage() {
  const params = useParams()
  const id = Number(params.id)
  return (
    <>
      <PageHeader title="Edit draft purchase order">Change the draft, then save it. Submit it from the purchase order page.</PageHeader>
      <RequirePermission permission="procurement.po.prepare" what="purchase order preparation">
        {Number.isInteger(id) && id > 0 ? <PoFormLoader key={id} existingId={id} /> : <EmptyState title="Purchase order not found">There is no purchase order at this address.</EmptyState>}
      </RequirePermission>
    </>
  )
}
