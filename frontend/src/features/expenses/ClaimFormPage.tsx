import { useId, useMemo, useState, type FormEvent } from 'react'
import { Link, useNavigate, useParams } from 'react-router'
import { AlertIcon, PlusIcon } from '../../components/icons'
import { EmptyState, ResourceView } from '../../components/DataState'
import { PageHeader } from '../../components/PageHeader'
import { RequirePermission } from '../../components/RequirePermission'
import { useAnnouncer } from '../../hooks/useAnnouncer'
import { useResource } from '../../hooks/useResource'
import { ApiError } from '../../services/api'
import { expensesApi } from '../../services/expensesApi'
import { glApi } from '../../services/glApi'
import { formatMoney, type CurrencyFormat } from '../../services/money'
import { formatCenti, parseCenti } from '../../services/quantity'
import type { Company, CostCentre } from '../../types/api'
import type { ProjectRef } from '../../types/gl'
import { useCompany, useCurrencyFor, useDocLink } from '../documents/documentCommon'
import { ErrorSummary, FormActions, FormField } from '../documents/FormKit'
import { summaryItems, useSubmission } from '../documents/formState'
import { claimFormFrom, CLAIM_CODE_FIELDS, emptyClaimForm, isMileage, newClaimLine, validateClaim, type ClaimFormState, type ClaimLineForm } from './claimForm'
import type { CategoryPage, Claim, ExpenseCategory } from '../../types/workforce'
import { ILLUSTRATIVE_STATEMENT, NOT_BUILT_STATEMENT } from './expensesCommon'

interface FormData {
  categories: CategoryPage
  /** null when the caller may not read projects (an employee holds no `projects.read`): the code is typed instead. */
  projects: ProjectRef[] | null
  /** null when the cost centre list could not be read: the code is typed instead. */
  costCentres: CostCentre[] | null
  existing: Claim | null
}

/** What the category's illustrative limit or rate is, in words, for the hint under the category box. */
function categoryHint(category: ExpenseCategory | undefined, currency: CurrencyFormat): string | undefined {
  if (!category) return undefined
  if (category.per === 'mile') {
    return category.mileage_rate_minor === null ? 'No mileage rate is set for this category.' : `Illustrative rate: ${formatMoney(category.mileage_rate_minor, currency)} per mile.`
  }
  if (category.policy_limit_minor === null) return 'No illustrative limit for this category.'
  return `Illustrative limit: ${formatMoney(category.policy_limit_minor, currency)} per ${category.per}.`
}

/** A list the caller may not read is absent (null) rather than an error: an employee can still claim. */
async function soft<T>(load: Promise<T>): Promise<T | null> {
  try {
    return await load
  } catch (error) {
    if (error instanceof ApiError && (error.status === 403 || error.status === 404)) return null
    throw error
  }
}

function ClaimForm({ company, data }: { company: Company; data: FormData }) {
  const base = useId()
  const navigate = useNavigate()
  const link = useDocLink()
  const { announce } = useAnnouncer()
  const currency = useCurrencyFor()(company.functional_currency.code)
  const submission = useSubmission()
  const { existing } = data
  const categories = data.categories.items
  const [form, setForm] = useState<ClaimFormState>(() => (existing ? claimFormFrom(existing, currency.minor_units) : emptyClaimForm()))
  const validation = useMemo(() => validateClaim(form, categories, company.id, currency.minor_units), [form, categories, company.id, currency.minor_units])
  const errors = { ...(submission.tried ? validation.errors : {}), ...(submission.problem?.fields ?? {}) }
  const id = (name: string) => `${base}-${name}`
  const items = summaryItems(
    [
      { key: 'purpose', label: 'Purpose', id: id('purpose') },
      { key: 'lines', label: 'Lines', id: id('lines') },
      ...form.lines.flatMap((line, index) =>
        [
          ['expense_date', 'date', 'date'],
          ['category_code', 'category', 'category'],
          ['amount_minor', 'amount', 'amount'],
          ['miles_centi', 'miles', 'miles'],
          ['description', 'description', 'description'],
          ['receipt_reference', 'receipt reference', 'receipt'],
          ['justification', 'justification', 'justification'],
        ].map(([key, text, field]) => ({ key: `lines.${index}.${key}`, label: `Line ${index + 1} ${text}`, id: `${base}-${line.key}-${field}` })),
      ),
    ],
    errors,
    submission.problem?.message ?? null,
  )
  const activeCategories = categories.filter((category) => category.is_active || form.lines.some((line) => line.category === category.code))
  const set = <K extends keyof ClaimFormState>(key: K, value: ClaimFormState[K]) => setForm((current) => ({ ...current, [key]: value }))
  const setLine = (key: string, changes: Partial<ClaimLineForm>) => setForm((current) => ({ ...current, lines: current.lines.map((line) => (line.key === key ? { ...line, ...changes } : line)) }))

  async function save(thenSubmit: boolean) {
    if (!validation.input) {
      submission.stop()
      return
    }
    const input = validation.input
    await submission.run(
      async () => {
        const saved = existing ? await expensesApi.updateClaim(existing.id, { purpose: input.purpose, lines: input.lines }) : await expensesApi.createClaim(input)
        let message = `Claim ${saved.claim_number} saved as a draft.`
        if (thenSubmit) {
          try {
            await expensesApi.submitClaim(saved.id)
            message = `Claim ${saved.claim_number} submitted for manager approval.`
          } catch (error) {
            message = `Claim ${saved.claim_number} saved as a draft but not submitted: ${error instanceof ApiError || error instanceof Error ? error.message : 'try again from the claim page.'}`
          }
        }
        announce(message)
        await navigate(link(`/expenses/claims/${saved.id}`), { state: { notice: message } })
      },
      { codeToField: CLAIM_CODE_FIELDS },
    )
  }

  function onSubmit(event: FormEvent) {
    event.preventDefault()
    void save(false)
  }

  return (
    <form onSubmit={onSubmit} noValidate className="space-y-4" aria-label={existing ? `Edit expense claim ${existing.claim_number}` : 'New expense claim'}>
      <ErrorSummary items={items} attempt={submission.attempt} />
      {existing?.status === 'rejected' ? (
        <p role="note" className="panel p-3" data-testid="reopen-note">
          This claim was rejected{existing.rejection_reason ? `: ${existing.rejection_reason}` : ''}. Saving your changes reopens it as a draft; you then submit it again.
        </p>
      ) : null}
      <section className="panel p-4 max-md:p-3">
        <FormField id={id('purpose')} label="Purpose of the claim" required error={errors.purpose} hint="For example: site visit, client meeting, training.">
          {(props) => <input {...props} className="field" maxLength={200} value={form.purpose} onChange={(event) => set('purpose', event.target.value)} />}
        </FormField>
        <p className="meta mt-2" data-testid="claim-currency">
          Every amount is in {currency.code}, the currency of {company.code}. Claims in other currencies are not built.
        </p>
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
        <p className="meta" data-testid="claim-illustrative">
          {data.categories.policy_label || ILLUSTRATIVE_STATEMENT}
        </p>
        <ol className="space-y-3">
          {form.lines.map((line, index) => {
            const n = index + 1
            const fid = (name: string) => `${base}-${line.key}-${name}`
            const err = (name: string) => errors[`lines.${index}.${name}`]
            const category = categories.find((item) => item.code === line.category)
            const mileage = isMileage(category)
            const computed = validation.lines[index]
            const amount = computed?.amountMinor ?? null
            return (
              <li key={line.key}>
                <fieldset className="panel grid gap-3 p-3 sm:grid-cols-2">
                  <legend className="px-1 text-sm font-semibold">Line {n}</legend>
                  <FormField id={fid('date')} label="Date of expense" required error={err('expense_date')}>
                    {(props) => <input {...props} type="date" className="field" value={line.date} onChange={(event) => setLine(line.key, { date: event.target.value })} />}
                  </FormField>
                  <FormField id={fid('category')} label="Category" required error={err('category_code')} hint={categoryHint(category, currency)}>
                    {(props) => (
                      <select {...props} className="field" value={line.category} onChange={(event) => setLine(line.key, { category: event.target.value })}>
                        <option value="">Choose a category</option>
                        {activeCategories.map((item) => (
                          <option key={item.id} value={item.code}>
                            {item.name} ({item.account_code})
                          </option>
                        ))}
                      </select>
                    )}
                  </FormField>
                  <FormField id={fid('description')} label="Description" required error={err('description')} className="sm:col-span-2">
                    {(props) => <input {...props} className="field" maxLength={200} value={line.description} onChange={(event) => setLine(line.key, { description: event.target.value })} />}
                  </FormField>
                  {mileage ? (
                    <FormField id={fid('miles')} label="Miles" required error={err('miles_centi')} hint="Up to 2 decimal places. The amount is miles times the illustrative rate.">
                      {(props) => <input {...props} className="field num" inputMode="decimal" value={line.miles} onChange={(event) => setLine(line.key, { miles: event.target.value })} />}
                    </FormField>
                  ) : (
                    <FormField id={fid('amount')} label={`Amount (${currency.code})`} required error={err('amount_minor')}>
                      {(props) => <input {...props} className="field num" inputMode="decimal" value={line.amount} onChange={(event) => setLine(line.key, { amount: event.target.value })} />}
                    </FormField>
                  )}
                  <p className="self-end pb-1" data-testid={`claim-line-amount-${n}`}>
                    {amount !== null ? (
                      mileage && category?.mileage_rate_minor != null ? (
                        <>
                          {formatCenti(milesCenti(line.miles))} miles at {formatMoney(category.mileage_rate_minor, currency)} per mile (illustrative rate) ={' '}
                          <span className="num font-semibold">{formatMoney(amount, currency)}</span>
                        </>
                      ) : (
                        <>
                          Line amount: <span className="num font-semibold">{formatMoney(amount, currency)}</span>
                        </>
                      )
                    ) : (
                      <span className="meta">{mileage ? 'Enter the miles to see the amount.' : 'Enter the amount.'}</span>
                    )}
                  </p>
                  <FormField
                    id={fid('project')}
                    label="Project"
                    required={false}
                    hint={data.projects === null ? 'You cannot browse projects. Type the project code (for example MRD), or leave it empty for no project. It is checked when you save.' : undefined}
                  >
                    {(props) =>
                      data.projects === null ? (
                        <input {...props} className="field" maxLength={30} value={line.project} onChange={(event) => setLine(line.key, { project: event.target.value.trim() })} />
                      ) : (
                        <select {...props} className="field" value={line.project} onChange={(event) => setLine(line.key, { project: event.target.value })}>
                          <option value="">No project</option>
                          {data.projects.map((project) => (
                            <option key={project.id} value={project.code}>
                              {project.code} - {project.name}
                            </option>
                          ))}
                        </select>
                      )
                    }
                  </FormField>
                  <FormField
                    id={fid('costcentre')}
                    label="Cost centre"
                    required={false}
                    hint={data.costCentres === null ? 'You cannot browse cost centres. Type a cost centre code, or leave it empty to use your own.' : 'Left as is, your own cost centre is used.'}
                  >
                    {(props) =>
                      data.costCentres === null ? (
                        <input {...props} className="field" maxLength={30} value={line.costCentre} onChange={(event) => setLine(line.key, { costCentre: event.target.value.trim() })} />
                      ) : (
                        <select {...props} className="field" value={line.costCentre} onChange={(event) => setLine(line.key, { costCentre: event.target.value })}>
                          <option value="">My own cost centre</option>
                          {data.costCentres.map((centre) => (
                            <option key={centre.id} value={centre.code}>
                              {centre.code} - {centre.name}
                            </option>
                          ))}
                        </select>
                      )
                    }
                  </FormField>
                  <FormField id={fid('receipt')} label="Receipt reference" required={false} error={err('receipt_reference')} hint="A reference you keep (a till receipt number). Receipt images are not stored." className="sm:col-span-2">
                    {(props) => <input {...props} className="field" maxLength={100} value={line.receipt} onChange={(event) => setLine(line.key, { receipt: event.target.value })} />}
                  </FormField>
                  {computed?.over ? (
                    <div className="space-y-2 sm:col-span-2">
                      <p role="note" className="flex items-start gap-2 rounded-md border border-warn-700 bg-warn-50 p-3 text-warn-700" data-testid={`claim-line-flag-${n}`}>
                        <AlertIcon className="mt-0.5 size-5" />
                        <span>
                          Over the illustrative limit of {formatMoney(category?.policy_limit_minor ?? 0, currency)} per {category?.per}: a justification is required.
                        </span>
                      </p>
                      <FormField id={fid('justification')} label="Justification" required error={err('justification')}>
                        {(props) => <textarea {...props} className="field min-h-16 py-1" rows={2} maxLength={500} value={line.justification} onChange={(event) => setLine(line.key, { justification: event.target.value })} />}
                      </FormField>
                    </div>
                  ) : null}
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
        <button type="button" className="btn-secondary" onClick={() => setForm((current) => ({ ...current, lines: [...current.lines, newClaimLine()] }))}>
          <PlusIcon />
          Add a line
        </button>
      </section>

      <section className="panel p-4 max-md:p-3" aria-label="Claim total">
        <p className="font-semibold" data-testid="claim-total">
          Claim total: <span className="num">{formatMoney(validation.totalMinor, currency)}</span>
        </p>
        <p className="meta mt-1">{NOT_BUILT_STATEMENT}</p>
      </section>

      <FormActions busy={submission.busy} saveLabel="Save as draft">
        <button type="button" className="btn-secondary" disabled={submission.busy} onClick={() => void save(true)}>
          Save and submit for approval
        </button>
        <Link to={link(existing ? `/expenses/claims/${existing.id}` : '/expenses/claims')} className="btn-secondary no-underline">
          Cancel
        </Link>
      </FormActions>
    </form>
  )
}

/** Miles text -> hundredths, for the sentence under a mileage line (the amount itself comes from `validateClaim`). */
function milesCenti(text: string): number {
  const parsed = parseCenti(text, 'miles')
  return parsed.ok ? parsed.centi : 0
}

function ClaimFormLoader({ existingId }: { existingId: number | null }) {
  const company = useCompany()
  const data = useResource(`claim-form:${company.id}:${existingId ?? 'new'}`, async (signal): Promise<FormData> => {
    const [categories, projects, costCentres, existing] = await Promise.all([
      expensesApi.categories(company.id, signal),
      soft(glApi.projects(company.id, signal)),
      soft(glApi.costCentres(company.id, signal)),
      existingId === null ? Promise.resolve(null) : expensesApi.claim(existingId, signal),
    ])
    return { categories, projects, costCentres, existing }
  })
  return (
    <ResourceView resource={data} what="the claim form" rows={6}>
      {(loaded) =>
        loaded.existing && loaded.existing.company_id !== company.id ? (
          <EmptyState title="This claim belongs to another entity">Switch to that entity to edit it.</EmptyState>
        ) : loaded.existing && !loaded.existing.allowed_actions.includes('edit') ? (
          <EmptyState title={`${loaded.existing.claim_number} cannot be edited`}>Only a draft or rejected claim of your own can be edited. Open the claim to see what you can do with it.</EmptyState>
        ) : (
          <ClaimForm key={existingId ?? 'new'} company={company} data={loaded} />
        )
      }
    </ResourceView>
  )
}

export function ClaimNewPage() {
  const company = useCompany()
  return (
    <>
      <PageHeader title="New expense claim">Claim expenses in {company.code}. Save it as a draft, or submit it straight to your line manager for approval.</PageHeader>
      <RequirePermission permission="expenses.claim" what="expense claims">
        <ClaimFormLoader existingId={null} />
      </RequirePermission>
    </>
  )
}

export function ClaimEditPage() {
  const params = useParams()
  const id = Number(params.id)
  return (
    <>
      <PageHeader title="Edit expense claim">Change the claim, then save it. A rejected claim becomes a draft again when you save.</PageHeader>
      <RequirePermission permission="expenses.claim" what="expense claims">
        {Number.isInteger(id) && id > 0 ? <ClaimFormLoader key={id} existingId={id} /> : <EmptyState title="Claim not found">There is no claim at this address.</EmptyState>}
      </RequirePermission>
    </>
  )
}
