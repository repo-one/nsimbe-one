import { useId, useState, type FormEvent } from 'react'
import { PageHeader } from '../../components/PageHeader'
import { EmptyState, ResourceView } from '../../components/DataState'
import { RequirePermission } from '../../components/RequirePermission'
import { useCan } from '../../app/permissions'
import { useResource } from '../../hooks/useResource'
import { formatDate } from '../../services/format'
import { projectsApi } from '../../services/projectsApi'
import type { ProjectVariation, ProjectVariations } from '../../types/projects'
import { Figure } from '../bank/bankUi'
import { useCompany } from '../documents/documentCommon'
import { Amount, Field, DetailList, StatusBadge } from '../documents/DocumentUi'
import { ErrorSummary, FormActions, FormField } from '../documents/FormKit'
import { summaryItems, useSubmission } from '../documents/formState'
import { useMoneyText } from '../treasury/treasuryCommon'
import { DateInput } from '../treasury/treasuryUi'
import { NOT_APPROVED_LABEL, reportingCurrencyStatement, useAsAt, useProject } from './projectsCommon'
import { changeWords, checkVariation, type VariationDraft } from './projectsMath'
import { RecordActions, Statement, WorkflowMeta, NoticeLine } from './projectsUi'
import { useNotice } from './useNotice'

function effectText(variation: ProjectVariation): string {
  if (variation.status === 'pending_approval') return NOT_APPROVED_LABEL
  if (variation.status === 'rejected') return 'Rejected: it changes nothing'
  return variation.effect === 'included' ? 'Included in the revised contract value and the current budget' : 'Approved: it takes effect after the as-at date'
}

function VariationCard({ variation, code, onDone }: { variation: ProjectVariation; code: string; onDone: (message: string) => void }) {
  const text = useMoneyText()
  const money = (minor: number) => text(minor, code)
  return (
    <article className="panel space-y-3 p-4 max-md:p-3" aria-label={`Variation ${variation.variation_number}`} data-testid={`variation-${variation.variation_number}`}>
      <div className="flex flex-wrap items-center gap-3">
        <h3 className="code text-base">{variation.variation_number}</h3>
        <StatusBadge status={variation.status} />
      </div>
      <p>{variation.description}</p>
      <DetailList>
        <Field term="Revenue change">
          <Amount minor={variation.revenue_change_minor} code={code} /> <span className="meta font-normal">{changeWords(variation.revenue_change_minor, money, 'revenue')}</span>
        </Field>
        <Field term="Cost change">
          <Amount minor={variation.cost_change_minor} code={code} /> <span className="meta font-normal">{changeWords(variation.cost_change_minor, money, 'cost')}</span>
        </Field>
        <Field term="Effective">
          <span className="num">{formatDate(variation.effective_on)}</span>
        </Field>
        <Field term="Effect at the as-at date">
          <span data-testid={`variation-effect-${variation.variation_number}`}>{effectText(variation)}</span>
        </Field>
      </DetailList>
      <WorkflowMeta record={variation} />
      <RecordActions
        noun={`variation ${variation.variation_number}`}
        status={variation.status}
        allowed={variation.allowed_actions}
        preparedBy={variation.prepared_by}
        onApprove={() => projectsApi.approveVariation(variation.id)}
        onReject={(reason) => projectsApi.rejectVariation(variation.id, reason)}
        onDone={onDone}
      />
    </article>
  )
}

function VariationForm({ onDone, onCancel }: { onDone: (message: string) => void; onCancel: () => void }) {
  const base = useId()
  const company = useCompany()
  const project = useProject()
  const submission = useSubmission()
  const units = company.functional_currency.minor_units
  const code = company.functional_currency.code
  const [draft, setDraft] = useState<VariationDraft>({ description: '', revenue: '', cost: '', effectiveOn: '' })
  const [errors, setErrors] = useState<Record<string, string>>({})
  const set = (change: Partial<VariationDraft>) => setDraft((current) => ({ ...current, ...change }))
  const ids = { description: `${base}-description`, revenue: `${base}-revenue`, cost: `${base}-cost`, effective: `${base}-effective` }

  async function save(event: FormEvent) {
    event.preventDefault()
    const check = checkVariation(draft, units)
    setErrors(check.errors)
    if (Object.keys(check.errors).length > 0) {
      submission.stop()
      return
    }
    await submission.run(
      async () => {
        const created = await projectsApi.createVariation(project.id, {
          description: draft.description.trim(),
          revenue_change_minor: check.revenueMinor,
          cost_change_minor: check.costMinor,
          effective_on: draft.effectiveOn,
        })
        onDone(`Variation ${created.variation_number} was prepared. It is not approved, so it changes nothing yet.`)
      },
      { codeToField: { variation_empty: 'revenue' }, locToField: (loc) => ({ description: 'description', revenue_change_minor: 'revenue', cost_change_minor: 'cost', effective_on: 'effective' })[String(loc[0])] ?? '' },
    )
  }
  const shown = { ...errors, ...(submission.problem?.fields ?? {}) }
  const show = (key: string) => (submission.tried ? shown[key] : undefined)
  const items = summaryItems(
    [
      { key: 'description', label: 'Description', id: ids.description },
      { key: 'revenue', label: 'Revenue change', id: ids.revenue },
      { key: 'cost', label: 'Cost change', id: ids.cost },
      { key: 'effective', label: 'Effective on', id: ids.effective },
    ],
    submission.tried ? shown : {},
    submission.problem?.message ?? null,
  )
  return (
    <form onSubmit={save} noValidate className="panel space-y-3 p-4" aria-label="New variation">
      <h3 className="text-base font-semibold">New variation</h3>
      <ErrorSummary items={items} attempt={submission.attempt} />
      <div className="grid gap-3 sm:grid-cols-2">
        <FormField id={ids.description} label="Description" required className="sm:col-span-2" error={show('description')}>
          {(props) => <input {...props} className="field" maxLength={300} value={draft.description} onChange={(event) => set({ description: event.target.value })} />}
        </FormField>
        <FormField id={ids.revenue} label={`Revenue change (${code})`} required={false} hint="Negative for a reduction, for example -12,500.00." error={show('revenue')}>
          {(props) => <input {...props} className="field" inputMode="decimal" value={draft.revenue} onChange={(event) => set({ revenue: event.target.value })} />}
        </FormField>
        <FormField id={ids.cost} label={`Cost change (${code})`} required={false} hint="At least one of the two changes must not be 0." error={show('cost')}>
          {(props) => <input {...props} className="field" inputMode="decimal" value={draft.cost} onChange={(event) => set({ cost: event.target.value })} />}
        </FormField>
        <FormField id={ids.effective} label="Effective on" required error={show('effective')}>
          {(props) => <input {...props} type="date" className="field w-44" value={draft.effectiveOn} onChange={(event) => set({ effectiveOn: event.target.value })} />}
        </FormField>
      </div>
      <FormActions busy={submission.busy} saveLabel="Prepare variation">
        <button type="button" className="btn-secondary" onClick={onCancel}>
          Cancel
        </button>
      </FormActions>
    </form>
  )
}

function VariationTotals({ data }: { data: ProjectVariations }) {
  const code = data.currency_code
  return (
    <dl aria-label="Effect of variations" className="panel p-4">
      <Figure term="Approved: change in contract value" testId="var-approved-revenue">
        <Amount minor={data.approved_revenue_change_minor} code={code} />
      </Figure>
      <Figure term="Approved: change in the current budget" testId="var-approved-cost">
        <Amount minor={data.approved_cost_change_minor} code={code} />
      </Figure>
      <Figure term="Approved: change in forecast margin" testId="var-approved-margin">
        <Amount minor={data.impact.forecast_margin_change_minor} code={code} />
      </Figure>
      <Figure term={`Pending revenue change (${NOT_APPROVED_LABEL})`} testId="var-pending-revenue">
        <Amount minor={data.pending_revenue_change_minor} code={code} />
      </Figure>
      <Figure term={`Pending cost change (${NOT_APPROVED_LABEL})`} testId="var-pending-cost">
        <Amount minor={data.pending_cost_change_minor} code={code} />
      </Figure>
    </dl>
  )
}

function VariationsBody({ asAt }: { asAt: string }) {
  const company = useCompany()
  const project = useProject()
  const can = useCan()
  const notice = useNotice()
  const [adding, setAdding] = useState(false)
  const resource = useResource(`pf-variations:${company.id}:${project.id}:${asAt}`, (signal) => projectsApi.variations(project.id, asAt, signal))
  const done = (message: string) => {
    notice.show(message)
    setAdding(false)
    resource.retry()
  }
  return (
    <div className="space-y-4">
      <NoticeLine notice={notice} />
      {can('projects.variations.prepare') && !adding ? (
        <p>
          <button type="button" className="btn-primary" onClick={() => setAdding(true)}>
            New variation
          </button>
        </p>
      ) : null}
      {adding ? <VariationForm onDone={done} onCancel={() => setAdding(false)} /> : null}
      <ResourceView resource={resource} what="variations" rows={4}>
        {(data) => (
          <div className="space-y-4">
            <p className="meta">
              As at {formatDate(data.as_at)}. {reportingCurrencyStatement(data.currency_code)}
            </p>
            <VariationTotals data={data} />
            <Statement testId="variation-note">{`A variation changes the revised contract value and the current budget only when it is approved and its effective date has arrived. ${data.note}`}</Statement>
            {data.total === 0 ? (
              <EmptyState title="No variations yet">A variation records a change to the contract value or the cost budget. It waits for a different user to approve it.</EmptyState>
            ) : (
              <div className="space-y-3">
                {data.items.map((variation) => (
                  <VariationCard key={variation.id} variation={variation} code={data.currency_code} onDone={done} />
                ))}
              </div>
            )}
          </div>
        )}
      </ResourceView>
    </div>
  )
}

export function VariationsPage() {
  const project = useProject()
  const asAt = useAsAt()
  return (
    <>
      <PageHeader title={`${project.label}: Variations`}>Changes to the contract value and cost budget. A pending variation changes nothing until a different user approves it.</PageHeader>
      <RequirePermission permission="projects.finance.read" what="project variations">
        <div className="space-y-4">
          <DateInput label="As at" field={asAt} />
          <VariationsBody asAt={asAt.valid} />
        </div>
      </RequirePermission>
    </>
  )
}
