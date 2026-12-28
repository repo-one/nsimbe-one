import { useEffect, useId, useState, type FormEvent } from 'react'
import { useLocation } from 'react-router'
import { PageHeader } from '../../components/PageHeader'
import { EmptyState, ResourceView } from '../../components/DataState'
import { RequirePermission } from '../../components/RequirePermission'
import { useCan } from '../../app/permissions'
import { useResource } from '../../hooks/useResource'
import { isIsoDate } from '../../services/dates'
import { formatDate } from '../../services/format'
import { projectsApi } from '../../services/projectsApi'
import type { ProjectBudget, ProjectTakeOn } from '../../types/projects'
import { Figure } from '../bank/bankUi'
import { useCompany } from '../documents/documentCommon'
import { Amount, Field, DetailList, StatusBadge } from '../documents/DocumentUi'
import { ErrorSummary, FormActions, FormField } from '../documents/FormKit'
import { summaryItems, useSubmission } from '../documents/formState'
import { TAKE_ON_LABEL, takeOnLabel, useProject } from './projectsCommon'
import { BUDGET_CATEGORY_ORDER, CATEGORY_LABEL, COST_CATEGORY_ORDER, parseCategoryDrafts, parseOptionalAmount, type CategoryDrafts } from './projectsMath'
import { CategoryAmountFields, RecordActions, Statement, WorkflowMeta, NoticeLine } from './projectsUi'
import { useNotice } from './useNotice'

// ---- Original budget -------------------------------------------------------------------------------------------

function BudgetCard({ budget, code, onDone }: { budget: ProjectBudget; code: string; onDone: (message: string) => void }) {
  return (
    <article className="panel space-y-3 p-4 max-md:p-3" aria-label={`Original budget ${budget.status}`} data-testid={`budget-${budget.id}`}>
      <div className="flex flex-wrap items-center gap-3">
        <h3 className="text-base font-semibold">Original budget</h3>
        <StatusBadge status={budget.status} />
      </div>
      <dl aria-label="Budget by category">
        {budget.lines.map((line) => (
          <Figure key={line.category} term={CATEGORY_LABEL[line.category]} testId={`budget-${budget.id}-${line.category}`}>
            <Amount minor={line.amount_minor} code={code} />
          </Figure>
        ))}
        <Figure term="Total" testId={`budget-total-${budget.id}`} strong>
          <Amount minor={budget.total_minor} code={code} />
        </Figure>
      </dl>
      {budget.notes ? <p className="meta">{budget.notes}</p> : null}
      <WorkflowMeta record={budget} />
      {budget.status === 'approved' ? <p className="meta">An approved budget cannot be changed. Variations change the current budget instead.</p> : null}
      <RecordActions
        noun="original budget"
        status={budget.status}
        allowed={budget.allowed_actions}
        preparedBy={budget.prepared_by}
        onApprove={() => projectsApi.approveBudget(budget.id)}
        onReject={(reason) => projectsApi.rejectBudget(budget.id, reason)}
        onDone={onDone}
      />
    </article>
  )
}

function BudgetForm({ onDone, onCancel }: { onDone: (message: string) => void; onCancel: () => void }) {
  const base = useId()
  const company = useCompany()
  const project = useProject()
  const submission = useSubmission()
  const units = company.functional_currency.minor_units
  const code = company.functional_currency.code
  const [notes, setNotes] = useState('')
  const [drafts, setDrafts] = useState<CategoryDrafts>({})
  const [errors, setErrors] = useState<Record<string, string>>({})
  const parsed = parseCategoryDrafts(drafts, BUDGET_CATEGORY_ORDER, units)
  const ids = { lines: `${base}-materials`, notes: `${base}-notes` }

  async function save(event: FormEvent) {
    event.preventDefault()
    const found: Record<string, string> = {}
    if (Object.keys(parsed.errors).length > 0) found.lines = 'Correct the amounts marked below.'
    else if (parsed.totalMinor <= 0) found.lines = 'The budget total must be above 0: enter an amount for at least one category.'
    setErrors(found)
    if (Object.keys(found).length > 0) {
      submission.stop()
      return
    }
    await submission.run(
      async () => {
        await projectsApi.createBudget(project.id, { lines: parsed.lines, ...(notes.trim() ? { notes: notes.trim() } : {}) })
        onDone('The original budget was prepared and now waits for approval by a different user.')
      },
      { codeToField: { budget_exists: 'lines', invalid_amount: 'lines' } },
    )
  }
  const shown = { ...errors, ...(submission.problem?.fields ?? {}) }
  const show = (key: string) => (submission.tried ? shown[key] : undefined)
  const items = summaryItems([{ key: 'lines', label: 'Budget', id: ids.lines }], submission.tried ? shown : {}, submission.problem?.message ?? null)
  return (
    <form onSubmit={save} noValidate className="panel space-y-3 p-4" aria-label="Create the original budget">
      <h3 className="text-base font-semibold">Create the original budget</h3>
      <ErrorSummary items={items} attempt={submission.attempt} />
      <CategoryAmountFields
        idBase={base}
        legend="Budget by category"
        categories={BUDGET_CATEGORY_ORDER}
        drafts={drafts}
        errors={parsed.errors}
        currency={code}
        onChange={(category, text) => setDrafts((current) => ({ ...current, [category]: text }))}
      />
      {show('lines') ? <p className="text-[0.8125rem] font-medium text-danger-700">{show('lines')}</p> : null}
      <p className="meta" data-testid="budget-form-total">
        Budget total: <Amount minor={parsed.totalMinor} code={code} />
      </p>
      <FormField id={ids.notes} label="Notes" required={false}>
        {(props) => <textarea {...props} className="field min-h-20 py-1" rows={2} maxLength={1000} value={notes} onChange={(event) => setNotes(event.target.value)} />}
      </FormField>
      <FormActions busy={submission.busy} saveLabel="Prepare budget">
        <button type="button" className="btn-secondary" onClick={onCancel}>
          Cancel
        </button>
      </FormActions>
    </form>
  )
}

function BudgetSection() {
  const company = useCompany()
  const project = useProject()
  const can = useCan()
  const notice = useNotice()
  const [adding, setAdding] = useState(false)
  const resource = useResource(`pf-budgets:${company.id}:${project.id}`, (signal) => projectsApi.budgets(project.id, signal))
  const code = company.functional_currency.code
  const done = (message: string) => {
    notice.show(message)
    setAdding(false)
    resource.retry()
  }
  return (
    <section aria-labelledby="budget-heading" className="space-y-3">
      <h2 id="budget-heading">Original budget</h2>
      <p className="meta">One original budget per project, by cost category. It is prepared by one user and approved by another; once approved it cannot be changed.</p>
      <NoticeLine notice={notice} />
      <ResourceView resource={resource} what="budgets" rows={3}>
        {(page) => {
          const live = page.items.some((budget) => budget.status !== 'rejected')
          return (
            <div className="space-y-3">
              {can('projects.budgets.prepare') ? (
                live ? (
                  <p className="meta" data-testid="budget-exists-note">
                    This project already has an original budget that is awaiting approval or approved, so another cannot be created. A rejected budget can be replaced.
                  </p>
                ) : adding ? (
                  <BudgetForm onDone={done} onCancel={() => setAdding(false)} />
                ) : (
                  <p>
                    <button type="button" className="btn-primary" onClick={() => setAdding(true)}>
                      Create the original budget
                    </button>
                  </p>
                )
              ) : null}
              {page.total === 0 ? (
                <EmptyState title="No budget yet">Without an approved original budget the original budget is 0 and the margin figures start from 0.</EmptyState>
              ) : (
                page.items.map((budget) => <BudgetCard key={budget.id} budget={budget} code={code} onDone={done} />)
              )}
            </div>
          )
        }}
      </ResourceView>
    </section>
  )
}

// ---- Take-on ------------------------------------------------------------------------------------------------------

function TakeOnCard({ takeOn, code, onDone }: { takeOn: ProjectTakeOn; code: string; onDone: (message: string) => void }) {
  return (
    <article id={`take-on-${takeOn.id}`} className="panel space-y-3 p-4 max-md:p-3" aria-label={`Take-on ${takeOn.reference}`} data-testid={`take-on-${takeOn.id}`}>
      <div className="flex flex-wrap items-center gap-3">
        <h3 className="text-base font-semibold">Take-on {takeOn.reference}</h3>
        <StatusBadge status={takeOn.status} />
      </div>
      <Statement testId={`take-on-label-${takeOn.id}`}>{takeOnLabel(takeOn.label)}</Statement>
      <DetailList>
        <Field term="Take-on date">
          <span className="num">{formatDate(takeOn.take_on_date)}</span>
        </Field>
      </DetailList>
      <dl aria-label="Cost brought forward by category">
        {takeOn.costs.map((cost) => (
          <Figure key={cost.category} term={CATEGORY_LABEL[cost.category]}>
            <Amount minor={cost.amount_minor} code={code} />
          </Figure>
        ))}
        <Figure term="Cost brought forward, total" testId={`take-on-cost-${takeOn.id}`} strong>
          <Amount minor={takeOn.total_cost_minor} code={code} />
        </Figure>
        <Figure term="Billed to date, brought forward" testId={`take-on-billed-${takeOn.id}`} strong>
          <Amount minor={takeOn.billed_minor} code={code} />
        </Figure>
      </dl>
      {takeOn.notes ? <p className="meta">{takeOn.notes}</p> : null}
      <WorkflowMeta record={takeOn} />
      <RecordActions
        noun={`take-on ${takeOn.reference}`}
        status={takeOn.status}
        allowed={takeOn.allowed_actions}
        preparedBy={takeOn.prepared_by}
        onApprove={() => projectsApi.approveTakeOn(takeOn.id)}
        onReject={(reason) => projectsApi.rejectTakeOn(takeOn.id, reason)}
        onDone={onDone}
      />
    </article>
  )
}

function TakeOnForm({ onDone, onCancel }: { onDone: (message: string) => void; onCancel: () => void }) {
  const base = useId()
  const company = useCompany()
  const project = useProject()
  const submission = useSubmission()
  const units = company.functional_currency.minor_units
  const code = company.functional_currency.code
  const [date, setDate] = useState('')
  const [reference, setReference] = useState('')
  const [notes, setNotes] = useState('')
  const [billed, setBilled] = useState('')
  const [drafts, setDrafts] = useState<CategoryDrafts>({})
  const [errors, setErrors] = useState<Record<string, string>>({})
  const parsed = parseCategoryDrafts(drafts, COST_CATEGORY_ORDER, units)
  const billedParsed = parseOptionalAmount(billed, units)
  const ids = { date: `${base}-date`, reference: `${base}-reference`, lines: `${base}-materials`, billed: `${base}-billed` }

  async function save(event: FormEvent) {
    event.preventDefault()
    const found: Record<string, string> = {}
    if (!isIsoDate(date)) found.date = 'Enter the take-on date.'
    if (reference.trim() === '') found.reference = 'Enter a reference.'
    else if (reference.trim().length > 50) found.reference = 'Use at most 50 characters.'
    if (Object.keys(parsed.errors).length > 0) found.lines = 'Correct the amounts marked below.'
    if (!billedParsed.ok) found.billed = billedParsed.error
    if (!found.lines && !found.billed && parsed.totalMinor === 0 && billedParsed.ok && billedParsed.value === 0) found.lines = 'Enter cost or billing above 0: a take-on of nothing is not recorded.'
    setErrors(found)
    if (Object.keys(found).length > 0 || !billedParsed.ok) {
      submission.stop()
      return
    }
    await submission.run(
      async () => {
        await projectsApi.createTakeOn(project.id, { take_on_date: date, reference: reference.trim(), ...(notes.trim() ? { notes: notes.trim() } : {}), costs: parsed.lines, billed_minor: billedParsed.value })
        onDone('The take-on was prepared and now waits for approval by a different user. It is a sub-ledger record: nothing is posted.')
      },
      { codeToField: { take_on_period_not_closed: 'date', take_on_exists: 'date', empty_take_on: 'lines' } },
    )
  }
  const shown = { ...errors, ...(submission.problem?.fields ?? {}) }
  const show = (key: string) => (submission.tried ? shown[key] : undefined)
  const items = summaryItems(
    [
      { key: 'date', label: 'Take-on date', id: ids.date },
      { key: 'reference', label: 'Reference', id: ids.reference },
      { key: 'lines', label: 'Cost brought forward', id: ids.lines },
      { key: 'billed', label: 'Billed to date', id: ids.billed },
    ],
    submission.tried ? shown : {},
    submission.problem?.message ?? null,
  )
  return (
    <form onSubmit={save} noValidate className="panel space-y-3 p-4" aria-label="Record a take-on">
      <h3 className="text-base font-semibold">Record a take-on</h3>
      <ErrorSummary items={items} attempt={submission.attempt} />
      <div className="grid gap-3 sm:grid-cols-2">
        <FormField id={ids.date} label="Take-on date" required hint="Must fall in a closed period, before the ledger started." error={show('date')}>
          {(props) => <input {...props} type="date" className="field w-44" value={date} onChange={(event) => setDate(event.target.value)} />}
        </FormField>
        <FormField id={ids.reference} label="Reference" required error={show('reference')}>
          {(props) => <input {...props} className="field" maxLength={50} value={reference} onChange={(event) => setReference(event.target.value)} />}
        </FormField>
      </div>
      <CategoryAmountFields
        idBase={base}
        legend="Cost brought forward, by category"
        categories={COST_CATEGORY_ORDER}
        drafts={drafts}
        errors={parsed.errors}
        currency={code}
        onChange={(category, text) => setDrafts((current) => ({ ...current, [category]: text }))}
      />
      {show('lines') ? <p className="text-[0.8125rem] font-medium text-danger-700">{show('lines')}</p> : null}
      <div className="grid gap-3 sm:grid-cols-2">
        <FormField id={ids.billed} label={`Billed to date (${code})`} required={false} hint="Gross applications billed before go-live." error={show('billed')}>
          {(props) => <input {...props} className="field" inputMode="decimal" value={billed} onChange={(event) => setBilled(event.target.value)} />}
        </FormField>
        <FormField id={`${base}-notes`} label="Notes" required={false}>
          {(props) => <textarea {...props} className="field min-h-20 py-1" rows={2} maxLength={1000} value={notes} onChange={(event) => setNotes(event.target.value)} />}
        </FormField>
      </div>
      <FormActions busy={submission.busy} saveLabel="Prepare take-on">
        <button type="button" className="btn-secondary" onClick={onCancel}>
          Cancel
        </button>
      </FormActions>
    </form>
  )
}

function TakeOnSection() {
  const company = useCompany()
  const project = useProject()
  const can = useCan()
  const notice = useNotice()
  const [adding, setAdding] = useState(false)
  const resource = useResource(`pf-take-ons:${company.id}:${project.id}`, (signal) => projectsApi.takeOns(project.id, signal))
  const code = company.functional_currency.code
  const { hash } = useLocation()
  // A link from a cost or billing line arrives with #take-on-{id}: bring that record into view once it is on the page.
  const loaded = resource.status === 'success'
  useEffect(() => {
    if (loaded && hash.startsWith('#take-on-')) document.getElementById(hash.slice(1))?.scrollIntoView?.()
  }, [loaded, hash])
  const done = (message: string) => {
    notice.show(message)
    setAdding(false)
    resource.retry()
  }
  return (
    <section aria-labelledby="take-on-heading" className="space-y-3">
      <h2 id="take-on-heading">Take-on: brought forward at go-live</h2>
      <Statement testId="take-on-explainer">{TAKE_ON_LABEL}. It is the job-cost history of a project that started before this ledger did: cost to date by category and billed to date. It is a sub-ledger record, not a journal, and each project has one.</Statement>
      <NoticeLine notice={notice} />
      <ResourceView resource={resource} what="take-ons" rows={3}>
        {(page) => {
          const live = page.items.some((takeOn) => takeOn.status !== 'rejected')
          return (
            <div className="space-y-3">
              {can('projects.take_on.prepare') ? (
                live ? (
                  <p className="meta" data-testid="take-on-exists-note">
                    This project already has a take-on that is awaiting approval or approved. A rejected take-on can be replaced.
                  </p>
                ) : adding ? (
                  <TakeOnForm onDone={done} onCancel={() => setAdding(false)} />
                ) : (
                  <p>
                    <button type="button" className="btn-primary" onClick={() => setAdding(true)}>
                      Record a take-on
                    </button>
                  </p>
                )
              ) : null}
              {page.total === 0 ? <EmptyState title="No take-on">A project that started before go-live has its earlier cost and billing entered here. A project that began in this ledger needs none.</EmptyState> : page.items.map((takeOn) => <TakeOnCard key={takeOn.id} takeOn={takeOn} code={code} onDone={done} />)}
            </div>
          )
        }}
      </ResourceView>
    </section>
  )
}

export function BudgetPage() {
  const project = useProject()
  return (
    <>
      <PageHeader title={`${project.label}: Budget`}>The original cost budget and the cost and billing history brought forward at go-live. Each is prepared by one user and approved by another.</PageHeader>
      <RequirePermission permission="projects.finance.read" what="project budgets">
        <div className="space-y-8">
          <BudgetSection />
          <TakeOnSection />
        </div>
      </RequirePermission>
    </>
  )
}
