import { useId, useMemo, useState, type FormEvent, type ReactNode } from 'react'
import { Link, useNavigate, useParams } from 'react-router'
import { EmptyState, ResourceView } from '../../components/DataState'
import { PlusIcon } from '../../components/icons'
import { PageHeader } from '../../components/PageHeader'
import { RequirePermission } from '../../components/RequirePermission'
import { useAnnouncer } from '../../hooks/useAnnouncer'
import { useResource } from '../../hooks/useResource'
import { ApiError } from '../../services/api'
import { apApi } from '../../services/apApi'
import { glApi } from '../../services/glApi'
import { formatMoney } from '../../services/money'
import { requisitionsApi } from '../../services/requisitionsApi'
import type { Company } from '../../types/api'
import type { SupplierSummary } from '../../types/ap'
import type { Account, ProjectRef } from '../../types/gl'
import { UNIT_LABEL, useCompany, useCurrencyFor, useDocLink } from '../documents/documentCommon'
import { ErrorSummary, FormActions, FormField, type ControlProps } from '../documents/FormKit'
import { summaryItems, useSubmission } from '../documents/formState'
import type { Requisition } from '../../types/workforce'
import { emptyRequisitionForm, newRequisitionLine, REQUISITION_UNITS, requisitionFormFrom, validateRequisition, type RequisitionFormState, type RequisitionLineForm } from './requisitionForm'

interface FormData {
  /** null: the caller may not read the list, so the code is typed instead. */
  accounts: Account[] | null
  projects: ProjectRef[] | null
  suppliers: SupplierSummary[] | null
  existing: Requisition | null
}

/** A list the caller may not read is absent (null) rather than an error: any employee can raise a requisition. */
async function soft<T>(load: Promise<T>): Promise<T | null> {
  try {
    return await load
  } catch (error) {
    if (error instanceof ApiError && (error.status === 403 || error.status === 404)) return null
    throw error
  }
}

/** A choice from a list, or the code typed when the caller cannot read the list. */
function CodeChoice({
  props,
  options,
  value,
  empty,
  onChange,
}: {
  props: ControlProps
  options: { code: string; label: string }[] | null
  value: string
  empty: string
  onChange: (code: string) => void
}): ReactNode {
  if (options === null) return <input {...props} className="field" maxLength={30} value={value} onChange={(event) => onChange(event.target.value)} />
  return (
    <select {...props} className="field" value={value} onChange={(event) => onChange(event.target.value)}>
      <option value="">{empty}</option>
      {options.map((option) => (
        <option key={option.code} value={option.code}>
          {option.label}
        </option>
      ))}
    </select>
  )
}

function RequisitionForm({ company, data }: { company: Company; data: FormData }) {
  const base = useId()
  const navigate = useNavigate()
  const link = useDocLink()
  const { announce } = useAnnouncer()
  const currency = useCurrencyFor()(company.functional_currency.code)
  const submission = useSubmission()
  const { existing } = data
  const [form, setForm] = useState<RequisitionFormState>(() => (existing ? requisitionFormFrom(existing, currency.minor_units) : emptyRequisitionForm()))
  const validation = useMemo(() => validateRequisition(form, company.id, currency.minor_units), [form, company.id, currency.minor_units])
  const errors = { ...(submission.tried ? validation.errors : {}), ...(submission.problem?.fields ?? {}) }
  const id = (name: string) => `${base}-${name}`
  const items = summaryItems(
    [
      { key: 'needed_by', label: 'Needed by', id: id('needed') },
      { key: 'description', label: 'Description', id: id('description') },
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
  const accounts = data.accounts ? data.accounts.filter((account) => account.is_active && (account.account_type === 'cost_of_sales' || account.account_type === 'expense')).map((account) => ({ code: account.code, label: `${account.code} - ${account.name}` })) : null
  const projects = data.projects ? data.projects.map((project) => ({ code: project.code, label: `${project.code} - ${project.name}` })) : null
  const suppliers = data.suppliers ? data.suppliers.map((supplier) => ({ code: supplier.code, label: `${supplier.code} - ${supplier.name}` })) : null
  const set = <K extends keyof RequisitionFormState>(key: K, value: RequisitionFormState[K]) => setForm((current) => ({ ...current, [key]: value }))
  const setLine = (key: string, changes: Partial<RequisitionLineForm>) => setForm((current) => ({ ...current, lines: current.lines.map((line) => (line.key === key ? { ...line, ...changes } : line)) }))

  async function onSubmit(event: FormEvent) {
    event.preventDefault()
    if (!validation.input) {
      submission.stop()
      return
    }
    const input = validation.input
    await submission.run(async () => {
      const saved = existing ? await requisitionsApi.update(existing.id, { needed_by: input.needed_by, description: input.description, lines: input.lines }) : await requisitionsApi.create(input)
      const message = `Requisition ${saved.requisition_number} saved as a draft.`
      announce(message)
      await navigate(link(`/procurement/requisitions/${saved.id}`), { state: { notice: message } })
    })
  }

  return (
    <form onSubmit={onSubmit} noValidate className="space-y-4" aria-label={existing ? `Edit requisition ${existing.requisition_number}` : 'New requisition'}>
      <ErrorSummary items={items} attempt={submission.attempt} />
      <section className="panel grid gap-4 p-4 max-md:p-3 sm:grid-cols-2">
        <FormField id={id('needed')} label="Needed by" required={false} error={errors.needed_by}>
          {(props) => <input {...props} type="date" className="field" value={form.neededBy} onChange={(event) => set('neededBy', event.target.value)} />}
        </FormField>
        <FormField id={id('description')} label="Description" required={false} error={errors.description} className="sm:col-span-2">
          {(props) => <textarea {...props} className="field min-h-16 py-1" rows={2} maxLength={500} value={form.description} onChange={(event) => set('description', event.target.value)} />}
        </FormField>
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
                <fieldset className="panel grid gap-3 p-3 sm:grid-cols-2">
                  <legend className="px-1 text-sm font-semibold">Line {n}</legend>
                  <FormField id={fid('description')} label="Description" required error={err('description')} className="sm:col-span-2">
                    {(props) => <input {...props} className="field" maxLength={200} value={line.description} onChange={(event) => setLine(line.key, { description: event.target.value })} />}
                  </FormField>
                  <FormField id={fid('account_code')} label="Account" required error={err('account_code')} hint={accounts === null ? 'Type the account code.' : undefined}>
                    {(props) => <CodeChoice props={props} options={accounts} value={line.account} empty="Choose an account" onChange={(account) => setLine(line.key, { account })} />}
                  </FormField>
                  <FormField id={fid('project')} label="Project" required={false} hint={projects === null ? 'Type the project code, or leave blank.' : undefined}>
                    {(props) => <CodeChoice props={props} options={projects} value={line.project} empty="No project" onChange={(project) => setLine(line.key, { project })} />}
                  </FormField>
                  <FormField id={fid('quantity_centi')} label="Quantity" required error={err('quantity_centi')} hint="Up to 2 decimal places.">
                    {(props) => <input {...props} className="field num" inputMode="decimal" value={line.quantity} onChange={(event) => setLine(line.key, { quantity: event.target.value })} />}
                  </FormField>
                  <FormField id={fid('unit')} label="Unit" required>
                    {(props) => (
                      <select {...props} className="field" value={line.unit} onChange={(event) => setLine(line.key, { unit: event.target.value })}>
                        {REQUISITION_UNITS.map((unit) => (
                          <option key={unit} value={unit}>
                            {UNIT_LABEL[unit]}
                          </option>
                        ))}
                      </select>
                    )}
                  </FormField>
                  <FormField id={fid('unit_price_minor')} label={`Unit price (${currency.code})`} required error={err('unit_price_minor')}>
                    {(props) => <input {...props} className="field num" inputMode="decimal" value={line.unitPrice} onChange={(event) => setLine(line.key, { unitPrice: event.target.value })} />}
                  </FormField>
                  <FormField id={fid('supplier')} label="Suggested supplier" required={false} hint={suppliers === null ? 'Type the supplier code, or leave blank.' : 'Procurement chooses the supplier when the order is made.'}>
                    {(props) => <CodeChoice props={props} options={suppliers} value={line.supplier} empty="No suggestion" onChange={(supplier) => setLine(line.key, { supplier })} />}
                  </FormField>
                  <p className="sm:col-span-2" data-testid={`line-value-${n}`}>
                    Line value: {value !== null && value !== undefined ? <span className="num font-medium">{formatMoney(value, currency)}</span> : <span className="meta">enter quantity and unit price</span>}
                  </p>
                  {form.lines.length > 1 ? (
                    <div className="sm:col-span-2">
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
        <button type="button" className="btn-secondary" onClick={() => setForm((current) => ({ ...current, lines: [...current.lines, newRequisitionLine()] }))}>
          <PlusIcon />
          Add a line
        </button>
      </section>

      <section className="panel p-4 max-md:p-3" aria-label="Requisition total">
        <p className="font-semibold" data-testid="req-total">
          Requisition total: <span className="num">{formatMoney(validation.totalMinor, currency)}</span>
        </p>
        <p className="meta mt-1">A requisition posts nothing and is not a commitment. Each line value is quantity times unit price, rounded half up to the minor unit.</p>
      </section>

      <FormActions busy={submission.busy} saveLabel="Save as draft">
        <Link to={link(existing ? `/procurement/requisitions/${existing.id}` : '/procurement/requisitions')} className="btn-secondary no-underline">
          Cancel
        </Link>
      </FormActions>
    </form>
  )
}

function RequisitionFormLoader({ existingId }: { existingId: number | null }) {
  const company = useCompany()
  const data = useResource(`req-form:${company.id}:${existingId ?? 'new'}`, async (signal): Promise<FormData> => {
    const [accounts, projects, suppliers, existing] = await Promise.all([
      soft(glApi.accounts(false, signal)),
      soft(glApi.projects(company.id, signal)),
      soft(apApi.suppliers({ companyId: company.id, status: 'active', limit: 200, offset: 0 }, signal).then((page) => page.items)),
      existingId === null ? Promise.resolve(null) : requisitionsApi.get(existingId, signal),
    ])
    return { accounts, projects, suppliers, existing }
  })
  return (
    <ResourceView resource={data} what="the requisition form" rows={6}>
      {(loaded) =>
        loaded.existing && loaded.existing.company_id !== company.id ? (
          <EmptyState title="This requisition belongs to another entity">Switch to that entity to edit it.</EmptyState>
        ) : loaded.existing && !loaded.existing.allowed_actions.includes('edit') ? (
          <EmptyState title={`${loaded.existing.requisition_number} cannot be edited`}>Only a draft you raised can be edited. Open the requisition to see what you can do with it.</EmptyState>
        ) : (
          <RequisitionForm key={existingId ?? 'new'} company={company} data={loaded} />
        )
      }
    </ResourceView>
  )
}

export function RequisitionNewPage() {
  const company = useCompany()
  return (
    <>
      <PageHeader title="New requisition">Ask for something to be bought in {company.code}. Save it as a draft, submit it, and a budget holder approves it before procurement turns it into a purchase order.</PageHeader>
      <RequirePermission permission="procurement.requisitions.create" what="requisition entry">
        <RequisitionFormLoader existingId={null} />
      </RequirePermission>
    </>
  )
}

export function RequisitionEditPage() {
  const params = useParams()
  const id = Number(params.id)
  return (
    <>
      <PageHeader title="Edit draft requisition">Change the draft, then save it. Submit it from the requisition page.</PageHeader>
      <RequirePermission permission="procurement.requisitions.create" what="requisition entry">
        {Number.isInteger(id) && id > 0 ? <RequisitionFormLoader key={id} existingId={id} /> : <EmptyState title="Requisition not found">There is no requisition at this address.</EmptyState>}
      </RequirePermission>
    </>
  )
}
