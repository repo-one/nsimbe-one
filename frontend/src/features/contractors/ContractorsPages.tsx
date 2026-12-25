import { useId, useMemo, useState, type FormEvent } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router'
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
import { glApi } from '../../services/glApi'
import type { Company } from '../../types/api'
import type { Contractor, ContractorSummary, ContractorSummary as Summary } from '../../types/ap'
import type { ProjectRef } from '../../types/gl'
import { ENGAGEMENT_LABEL, useCompany, useCurrencyFor, useDocLink, type DetailResult } from '../documents/documentCommon'
import { DocumentList, type Column } from '../documents/DocumentList'
import { Amount, BackLink, DetailList, DetailShell, Field, ResultNotice, StatusBadge } from '../documents/DocumentUi'
import { ErrorSummary, FormActions, FormField, ReadOnlyField } from '../documents/FormKit'
import { summaryItems, useSubmission } from '../documents/formState'
import {
  ASSIGNMENT_CODE_FIELDS,
  CONTRACTOR_CODE_FIELDS,
  ENGAGEMENT_TYPES,
  contractorFormFrom,
  emptyAssignmentForm,
  emptyContractorForm,
  validateAssignment,
  validateContractor,
  type AssignmentFormState,
  type ContractorFormState,
} from './contractorForm'

const ACTIVE_FILTER = [
  { value: 'active', label: 'Active' },
  { value: 'inactive', label: 'Inactive' },
]

export function ContractorsPage() {
  const company = useCompany()
  const can = useCan()
  const link = useDocLink()
  const columns: Column<ContractorSummary>[] = [
    {
      key: 'code',
      header: 'Code',
      rowHeader: true,
      sort: (row) => row.code,
      cell: (row) => (
        <Link to={link(`/ap/contractors/${row.id}`)} className="code">
          {row.code}
        </Link>
      ),
    },
    { key: 'name', header: 'Name', sort: (row) => row.name, cell: (row) => row.name },
    { key: 'engagement', header: 'Engagement', cell: (row) => ENGAGEMENT_LABEL[row.engagement_type] ?? row.engagement_type },
    { key: 'contact', header: 'Contact', cell: (row) => row.contact_name ?? '' },
    { key: 'currency', header: 'Currency', cell: (row) => row.currency_code },
    { key: 'terms', header: 'Payment terms', align: 'right', cell: (row) => `${row.payment_terms_days} days` },
    { key: 'status', header: 'Status', cell: (row) => <StatusBadge status={row.is_active ? 'active' : 'inactive'} /> },
  ]
  return (
    <>
      <PageHeader title="Contractors">Contractors engaged by {company.legal_name}. They are paid through self-billed invoices raised from approved timesheets.</PageHeader>
      <RequirePermission permission="contractors.read" what="contractors">
        {can('contractors.manage') ? (
          <p className="mb-3">
            <Link to={link('/ap/contractors/new')} className="btn-primary no-underline hover:text-white">
              <PlusIcon />
              New contractor
            </Link>
          </p>
        ) : null}
        <DocumentList
          what="contractors"
          statuses={ACTIVE_FILTER}
          load={(params, signal) => apApi.contractors(params, signal)}
          columns={columns}
          rowKey={(row) => row.id}
          emptyHint="Contractors you create will be listed here."
          searchHint="Contractor code or name."
        />
      </RequirePermission>
    </>
  )
}

function ContractorView({ contractor, result }: { contractor: Contractor; result: DetailResult }) {
  const company = useCompany()
  const can = useCan()
  const link = useDocLink()
  const functional = company.functional_currency.code
  const rateCurrency = useCurrencyFor()
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-3">
        <h2 className="code text-lg">{contractor.code}</h2>
        <StatusBadge status={contractor.is_active ? 'active' : 'inactive'} />
      </div>
      <ResultNotice result={result} />
      <section aria-label="Actions" className="flex flex-wrap items-center gap-2">
        {contractor.allowed_actions.includes('edit') ? (
          <Link to={link(`/ap/contractors/${contractor.id}/edit`)} className="btn-secondary no-underline">
            <PencilIcon />
            Edit contractor
          </Link>
        ) : null}
        {can('contractors.manage') && contractor.is_active ? (
          <Link to={link('/ap/contractors/assignments/new', { contractor: contractor.code })} className="btn-secondary no-underline">
            <PlusIcon />
            New assignment
          </Link>
        ) : null}
        <Link to={link('/ap/timesheets', { search: contractor.code })}>Timesheets of {contractor.code}</Link>
      </section>

      <section aria-labelledby="contractor-details" className="panel p-4 max-md:p-3">
        <h2 id="contractor-details">Details</h2>
        <DetailList>
          <Field term="Name">{contractor.name}</Field>
          <Field term="Engagement">{ENGAGEMENT_LABEL[contractor.engagement_type] ?? contractor.engagement_type}</Field>
          {contractor.contact_name ? <Field term="Contact">{contractor.contact_name}</Field> : null}
          <Field term="Currency">{contractor.currency_code}</Field>
          <Field term="Payment terms">{contractor.payment_terms_days} days</Field>
        </DetailList>
      </section>

      <section aria-labelledby="assignments-heading" className="space-y-2">
        <h2 id="assignments-heading">Assignments</h2>
        {contractor.assignments.length === 0 ? (
          <EmptyState title="No assignments">A contractor needs an assignment (project, hourly rate, dates and a named approver) before a timesheet can be recorded.</EmptyState>
        ) : (
          <div className="table-region" role="region" aria-label="Assignments" tabIndex={0}>
            <table className="table">
              <caption className="sr-only">Assignments of {contractor.code}</caption>
              <thead>
                <tr>
                  <th scope="col">Assignment</th>
                  <th scope="col">Project</th>
                  <th scope="col">Description</th>
                  <th scope="col">Dates</th>
                  <th scope="col" className="text-right">Hourly rate</th>
                  <th scope="col">Approver</th>
                  <th scope="col">Status</th>
                  <th scope="col">Timesheet</th>
                </tr>
              </thead>
              <tbody>
                {contractor.assignments.map((assignment) => (
                  <tr key={assignment.id}>
                    <th scope="row" className="code">{assignment.assignment_number}</th>
                    <td>
                      <span className="code">{assignment.project.code}</span> {assignment.project.name}
                    </td>
                    <td className="min-w-40">{assignment.description}</td>
                    <td className="num whitespace-nowrap">
                      {formatDate(assignment.start_date)} to {formatDate(assignment.end_date)}
                    </td>
                    <td className="text-right">
                      <Amount minor={assignment.hourly_rate_minor} code={assignment.currency_code} /> per hour
                    </td>
                    <td>{assignment.approver.full_name}</td>
                    <td>
                      <StatusBadge status={assignment.status} />
                    </td>
                    <td>
                      {can('timesheets.record') && assignment.status === 'active' ? (
                        <Link to={link('/ap/timesheets/new', { assignment: String(assignment.id) })}>Record timesheet</Link>
                      ) : null}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section aria-labelledby="contractor-balance" className="panel p-4 max-md:p-3">
        <h2 id="contractor-balance">Open balance</h2>
        {contractor.balances.length === 0 ? (
          <p className="mt-2">Nothing is owed to this contractor.</p>
        ) : (
          <ul className="mt-2 space-y-1">
            {contractor.balances.map((balance) => (
              <li key={balance.currency_code}>
                <Amount minor={balance.open_minor} code={balance.currency_code} />
                {balance.currency_code !== functional ? (
                  <span className="meta">
                    {' '}
                    (functional equivalent <Amount minor={balance.open_functional_minor} code={functional} />)
                  </span>
                ) : null}
              </li>
            ))}
          </ul>
        )}
      </section>

      <section aria-labelledby="contractor-docs" className="space-y-2">
        <h2 id="contractor-docs">Open documents</h2>
        {contractor.open_documents.length === 0 ? (
          <EmptyState title="No open documents">Approved self-billed invoices that still have an amount to pay appear here.</EmptyState>
        ) : (
          <div className="table-region" role="region" aria-label="Open documents" tabIndex={0}>
            <table className="table">
              <caption className="sr-only">Open documents of {contractor.code}</caption>
              <thead>
                <tr>
                  <th scope="col">Invoice</th>
                  <th scope="col">Status</th>
                  <th scope="col">Invoice date</th>
                  <th scope="col">Due date</th>
                  <th scope="col" className="text-right">Open amount</th>
                </tr>
              </thead>
              <tbody>
                {contractor.open_documents.map((doc) => (
                  <tr key={`${doc.type}-${doc.id}`}>
                    <th scope="row">
                      <Link to={link(`/ap/invoices/${doc.id}`)} className="code">{doc.number}</Link>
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
      <p className="meta">Hourly rates are in {rateCurrency(contractor.currency_code).code}.</p>
    </div>
  )
}

export function ContractorDetailPage() {
  const params = useParams()
  const id = Number(params.id)
  const link = useDocLink()
  return (
    <>
      <PageHeader title="Contractor">
        <BackLink to={link('/ap/contractors')}>Back to contractors</BackLink>
      </PageHeader>
      <RequirePermission permission="contractors.read" what="contractors">
        {Number.isInteger(id) && id > 0 ? (
          <DetailShell key={id} id={id} what="contractor" load={(value, signal) => apApi.contractor(value, signal)}>
            {(contractor, context) => <ContractorView contractor={contractor} result={context.result} />}
          </DetailShell>
        ) : (
          <EmptyState title="Contractor not found">There is no contractor at this address.</EmptyState>
        )}
      </RequirePermission>
    </>
  )
}

// ---- Contractor create and edit -------------------------------------------------------------

function ContractorForm({ company, existing, currencies }: { company: Company; existing: Contractor | null; currencies: { code: string; name: string }[] }) {
  const base = useId()
  const navigate = useNavigate()
  const link = useDocLink()
  const { announce } = useAnnouncer()
  const submission = useSubmission()
  const [form, setForm] = useState<ContractorFormState>(() => (existing ? contractorFormFrom(existing) : emptyContractorForm(company)))
  const validated = useMemo(() => validateContractor(form), [form])
  const set = <K extends keyof ContractorFormState>(key: K, value: ContractorFormState[K]) => setForm((current) => ({ ...current, [key]: value }))
  const errors = { ...(submission.tried ? validated.errors : {}), ...(submission.problem?.fields ?? {}) }
  const id = (name: string) => `${base}-${name}`
  const items = summaryItems(
    [
      { key: 'code', label: 'Contractor code', id: id('code') },
      { key: 'name', label: 'Name', id: id('name') },
      { key: 'contact_name', label: 'Contact name', id: id('contact') },
      { key: 'currency_code', label: 'Currency', id: id('currency') },
      { key: 'payment_terms_days', label: 'Payment terms', id: id('terms') },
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
        const saved = existing ? await apApi.updateContractor(existing.id, { ...input, code: undefined }) : await apApi.createContractor({ ...input, company_id: company.id })
        const message = `Contractor ${saved.code} ${existing ? 'saved' : 'created'}.`
        announce(message)
        await navigate(link(`/ap/contractors/${saved.id}`), { state: { notice: message } })
      },
      { codeToField: CONTRACTOR_CODE_FIELDS },
    )
  }

  return (
    <form onSubmit={onSubmit} noValidate className="space-y-4" aria-label={existing ? `Edit contractor ${existing.code}` : 'New contractor'}>
      <ErrorSummary items={items} attempt={submission.attempt} />
      <section className="panel grid gap-4 p-4 md:grid-cols-2">
        <FormField id={id('code')} label="Contractor code" required error={errors.code} hint={existing ? 'The code cannot be changed after the contractor is created.' : 'For example CON-UK-OKAFOR. Unique across the group.'}>
          {(props) => <input {...props} className="field code" value={form.code} readOnly={existing !== null} maxLength={20} onChange={(event) => set('code', event.target.value.toUpperCase())} />}
        </FormField>
        <FormField id={id('name')} label="Name" required error={errors.name}>
          {(props) => <input {...props} className="field" value={form.name} maxLength={200} onChange={(event) => set('name', event.target.value)} />}
        </FormField>
        <FormField id={id('contact')} label="Contact name" required={false} error={errors.contact_name}>
          {(props) => <input {...props} className="field" value={form.contact_name} maxLength={100} onChange={(event) => set('contact_name', event.target.value)} />}
        </FormField>
        <FormField id={id('engagement')} label="Engagement type" required error={errors.engagement_type}>
          {(props) => (
            <select {...props} className="field" value={form.engagement_type} onChange={(event) => set('engagement_type', event.target.value as ContractorFormState['engagement_type'])}>
              {ENGAGEMENT_TYPES.map((value) => (
                <option key={value} value={value}>
                  {ENGAGEMENT_LABEL[value]}
                </option>
              ))}
            </select>
          )}
        </FormField>
        <FormField id={id('currency')} label="Currency" required error={errors.currency_code} hint="The currency this contractor is paid in.">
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
        <FormField id={id('terms')} label="Payment terms (days)" required error={errors.payment_terms_days} hint="0 to 180.">
          {(props) => <input {...props} className="field w-28" inputMode="numeric" value={form.payment_terms_days} onChange={(event) => set('payment_terms_days', event.target.value)} />}
        </FormField>
        <div className="md:col-span-2">
          <label className="inline-flex min-h-8 items-center gap-2 max-md:min-h-11">
            <input type="checkbox" className="size-4" checked={form.is_active} onChange={(event) => set('is_active', event.target.checked)} />
            Active (an inactive contractor cannot be given new assignments)
          </label>
        </div>
      </section>
      <FormActions busy={submission.busy} saveLabel={existing ? 'Save contractor' : 'Create contractor'}>
        <Link to={link(existing ? `/ap/contractors/${existing.id}` : '/ap/contractors')} className="btn-secondary no-underline">
          Cancel
        </Link>
      </FormActions>
    </form>
  )
}

function ContractorFormLoader({ existingId }: { existingId: number | null }) {
  const company = useCompany()
  const currencies = useResource('currencies', (signal) => api.currencies(signal))
  const contractor = useResource(`contractor-edit:${existingId ?? 'new'}`, (signal) => (existingId === null ? Promise.resolve(null) : apApi.contractor(existingId, signal)))
  return (
    <ResourceView resource={currencies} what="currencies">
      {(list) => (
        <ResourceView resource={contractor} what="the contractor">
          {(existing) =>
            existing && existing.company_id !== company.id ? (
              <EmptyState title={`${existing.code} belongs to another entity`}>Switch to that entity to edit it.</EmptyState>
            ) : existing && !existing.allowed_actions.includes('edit') ? (
              <EmptyState title={`${existing.code} cannot be edited`}>You cannot edit this contractor.</EmptyState>
            ) : (
              <ContractorForm company={company} existing={existing} currencies={list} />
            )
          }
        </ResourceView>
      )}
    </ResourceView>
  )
}

export function ContractorNewPage() {
  const company = useCompany()
  return (
    <>
      <PageHeader title="New contractor">Create a contractor in {company.code}.</PageHeader>
      <RequirePermission permission="contractors.manage" what="contractor maintenance">
        <ContractorFormLoader existingId={null} />
      </RequirePermission>
    </>
  )
}

export function ContractorEditPage() {
  const params = useParams()
  const id = Number(params.id)
  return (
    <>
      <PageHeader title="Edit contractor">Change the contractor's details. Its code cannot change.</PageHeader>
      <RequirePermission permission="contractors.manage" what="contractor maintenance">
        {Number.isInteger(id) && id > 0 ? <ContractorFormLoader key={id} existingId={id} /> : <EmptyState title="Contractor not found">There is no contractor at this address.</EmptyState>}
      </RequirePermission>
    </>
  )
}

// ---- Assignment create ---------------------------------------------------------------------

function AssignmentForm({ company, contractors, projects, initialContractor }: { company: Company; contractors: Summary[]; projects: ProjectRef[]; initialContractor: string }) {
  const base = useId()
  const navigate = useNavigate()
  const link = useDocLink()
  const { announce } = useAnnouncer()
  const currencyFor = useCurrencyFor()
  const submission = useSubmission()
  const [form, setForm] = useState<AssignmentFormState>(() => emptyAssignmentForm(initialContractor))
  const contractor = contractors.find((item) => item.code === form.contractorCode) ?? null
  const currency = currencyFor(contractor?.currency_code ?? company.functional_currency.code)
  const validated = useMemo(() => validateAssignment(form, currency.minor_units, company.id), [form, currency.minor_units, company.id])
  const set = <K extends keyof AssignmentFormState>(key: K, value: AssignmentFormState[K]) => setForm((current) => ({ ...current, [key]: value }))
  const errors = { ...(submission.tried ? validated.errors : {}), ...(submission.problem?.fields ?? {}) }
  const id = (name: string) => `${base}-${name}`
  const items = summaryItems(
    [
      { key: 'contractor_code', label: 'Contractor', id: id('contractor') },
      { key: 'project_code', label: 'Project', id: id('project') },
      { key: 'description', label: 'Description', id: id('description') },
      { key: 'start_date', label: 'Start date', id: id('start') },
      { key: 'end_date', label: 'End date', id: id('end') },
      { key: 'hourly_rate_minor', label: 'Hourly rate', id: id('rate') },
      { key: 'approver_username', label: 'Approver', id: id('approver') },
      { key: 'assignment_number', label: 'Assignment number', id: id('number') },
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
        const saved = await apApi.createAssignment(input)
        const message = `Assignment ${saved.assignment_number} created for ${saved.contractor.code}.`
        announce(message)
        await navigate(link(`/ap/contractors/${saved.contractor.id}`), { state: { notice: message } })
      },
      { codeToField: ASSIGNMENT_CODE_FIELDS },
    )
  }

  return (
    <form onSubmit={onSubmit} noValidate className="space-y-4" aria-label="New assignment">
      <ErrorSummary items={items} attempt={submission.attempt} />
      <section className="panel grid gap-4 p-4 md:grid-cols-2">
        <FormField id={id('contractor')} label="Contractor" required error={errors.contractor_code}>
          {(props) => (
            <select {...props} className="field" value={form.contractorCode} onChange={(event) => set('contractorCode', event.target.value)}>
              <option value="">Choose a contractor</option>
              {contractors.map((item) => (
                <option key={item.id} value={item.code}>
                  {item.code} - {item.name} ({item.currency_code})
                </option>
              ))}
            </select>
          )}
        </FormField>
        <FormField id={id('project')} label="Project" required error={errors.project_code}>
          {(props) => (
            <select {...props} className="field" value={form.projectCode} onChange={(event) => set('projectCode', event.target.value)}>
              <option value="">Choose a project</option>
              {projects.map((project) => (
                <option key={project.id} value={project.code}>
                  {project.code} - {project.name}
                </option>
              ))}
            </select>
          )}
        </FormField>
        <FormField id={id('description')} label="Description" required error={errors.description} className="md:col-span-2">
          {(props) => <input {...props} className="field" value={form.description} maxLength={200} onChange={(event) => set('description', event.target.value)} />}
        </FormField>
        <FormField id={id('start')} label="Start date" required error={errors.start_date}>
          {(props) => <input {...props} type="date" className="field w-48" value={form.startDate} onChange={(event) => set('startDate', event.target.value)} />}
        </FormField>
        <FormField id={id('end')} label="End date" required error={errors.end_date}>
          {(props) => <input {...props} type="date" className="field w-48" value={form.endDate} onChange={(event) => set('endDate', event.target.value)} />}
        </FormField>
        <FormField id={id('rate')} label={`Hourly rate (${currency.code})`} required error={errors.hourly_rate_minor} hint="In the contractor's currency.">
          {(props) => <input {...props} className="field num w-48 text-right" inputMode="decimal" value={form.rate} onChange={(event) => set('rate', event.target.value)} />}
        </FormField>
        <FormField id={id('approver')} label="Approver's username" required error={errors.approver_username} hint="The person who approves this contractor's timesheets. They must hold the timesheet approval permission and cannot be the person who records the timesheet.">
          {(props) => <input {...props} className="field" value={form.approver} maxLength={100} onChange={(event) => set('approver', event.target.value)} />}
        </FormField>
        <FormField id={id('number')} label="Assignment number" required={false} error={errors.assignment_number} hint="Left blank, the next number in the series is assigned (ASG-UK-2026-031 form).">
          {(props) => <input {...props} className="field w-56" value={form.number} maxLength={30} onChange={(event) => set('number', event.target.value.toUpperCase())} />}
        </FormField>
        <ReadOnlyField label="Currency" hint="Taken from the contractor.">
          {contractor ? contractor.currency_code : <span className="meta">Choose a contractor first.</span>}
        </ReadOnlyField>
      </section>
      <FormActions busy={submission.busy} saveLabel="Create assignment">
        <Link to={link('/ap/contractors')} className="btn-secondary no-underline">
          Cancel
        </Link>
      </FormActions>
    </form>
  )
}

function AssignmentFormLoader() {
  const company = useCompany()
  const [params] = useSearchParams()
  const data = useResource(`assignment-form:${company.id}`, async (signal) => {
    const [contractors, projects] = await Promise.all([
      apApi.contractors({ companyId: company.id, status: 'active', limit: 200, offset: 0 }, signal),
      glApi.projects(company.id, signal),
    ])
    return { contractors: contractors.items, projects }
  })
  return (
    <ResourceView resource={data} what="the assignment form" rows={5}>
      {(loaded) => <AssignmentForm company={company} contractors={loaded.contractors} projects={loaded.projects} initialContractor={params.get('contractor') ?? ''} />}
    </ResourceView>
  )
}

export function AssignmentNewPage() {
  const company = useCompany()
  return (
    <>
      <PageHeader title="New assignment">Assign a contractor to a project in {company.code} with an hourly rate, dates and a named approver.</PageHeader>
      <RequirePermission permission="contractors.manage" what="assignment maintenance">
        <AssignmentFormLoader />
      </RequirePermission>
    </>
  )
}
