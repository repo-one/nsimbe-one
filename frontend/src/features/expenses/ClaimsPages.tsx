import { useState } from 'react'
import { Link, useParams } from 'react-router'
import { useCan } from '../../app/permissions'
import { useMe } from '../../app/session-context'
import { EmptyState, ResourceView } from '../../components/DataState'
import { AlertIcon, CheckIcon, ClockIcon, PencilIcon, PlusIcon } from '../../components/icons'
import { PageHeader } from '../../components/PageHeader'
import { RequirePermission } from '../../components/RequirePermission'
import { useResource } from '../../hooks/useResource'
import { expensesApi } from '../../services/expensesApi'
import { formatDate } from '../../services/format'
import { formatMoney, type CurrencyFormat } from '../../services/money'
import { formatCenti } from '../../services/quantity'
import { useCompany, useCurrencyFor, useDocLink, type ActionSpec, type DetailContext } from '../documents/documentCommon'
import { ActionBar, Amount, BackLink, DetailList, DetailShell, Field, Note, ResultNotice } from '../documents/DocumentUi'
import type { RowColumn } from '../bank/bankUi'
import { DrCr, JournalRef, RowList } from '../projects/projectsUi'
import type { Claim, ClaimLine, ClaimStatus, ClaimSummary, ProjectActualLine } from '../../types/workforce'
import { CLAIM_STATUS_LABEL, claimSteps, STATE_WORD, type StepState } from './expensesLogic'
import { ClaimStatusBadge, ILLUSTRATIVE_STATEMENT, NOT_BUILT_STATEMENT, POSTING_STATEMENT } from './expensesCommon'

const CLAIM_READ = ['expenses.claim', 'expenses.read', 'expenses.manager.approve', 'expenses.finance.approve', 'expenses.reimburse.prepare', 'expenses.reimburse.approve']

const STATUS_FILTER: ClaimStatus[] = ['draft', 'submitted', 'manager_approved', 'approved', 'rejected', 'paid']

// ---- My claims -----------------------------------------------------------------------------------------------------

/** The columns shared by the my-claims list and the approval views. */
function claimColumns(link: (path: string) => string, showClaimant: boolean): RowColumn<ClaimSummary>[] {
  return [
    {
      key: 'number',
      header: 'Claim',
      rowHeader: true,
      cell: (row) => (
        <Link to={link(`/expenses/claims/${row.id}`)} className="code">
          {row.claim_number}
        </Link>
      ),
    },
    ...(showClaimant ? [{ key: 'employee', header: 'Employee', cell: (row: ClaimSummary) => <>{row.employee.full_name}</> }] : []),
    { key: 'purpose', header: 'Purpose', cell: (row) => row.purpose },
    { key: 'status', header: 'Status', cell: (row) => <ClaimStatusBadge status={row.status} /> },
    { key: 'lines', header: 'Lines', align: 'right', cell: (row) => <span className="num">{row.line_count}</span> },
    {
      key: 'policy',
      header: 'Policy flags',
      cell: (row) => (row.over_policy_lines > 0 ? `${row.over_policy_lines} over the illustrative limit` : 'None'),
    },
    { key: 'total', header: 'Total', align: 'right', cell: (row) => <Amount minor={row.total_minor} code={row.currency_code} /> },
  ]
}

/** The list itself: it loads only inside the permission gate. */
function ClaimsList({ mine, status }: { mine: boolean; status: string }) {
  const company = useCompany()
  const link = useDocLink()
  const resource = useResource(`exp-claims:${company.id}:${mine}:${status}`, (signal) => expensesApi.claims({ companyId: company.id, mine, status }, signal))
  return (
    <ResourceView resource={resource} what="expense claims">
      {(page) =>
        page.total === 0 ? (
          <EmptyState title={status !== '' ? 'No claims with this status' : `No expense claims in ${company.code} yet`}>
            {status !== '' ? 'Choose another status to see more.' : 'Claims you create will be listed here.'}
          </EmptyState>
        ) : (
          <RowList label={`${company.code} expense claims`} rows={page.items} columns={claimColumns(link, !mine)} rowKey={(row) => row.id} testId="claims-list" />
        )
      }
    </ResourceView>
  )
}

export function ClaimsPage() {
  const company = useCompany()
  const can = useCan()
  const link = useDocLink()
  const [scope, setScope] = useState<'mine' | 'all'>('mine')
  const [status, setStatus] = useState('')
  const canAll = can('expenses.read')
  const mine = scope === 'mine' || !canAll
  return (
    <>
      <PageHeader title="Expense claims">
        {mine ? `Your expense claims in ${company.code}.` : `Every expense claim in ${company.code}.`} A claim is approved by your line manager, then by finance, which posts it; a reimbursement batch then pays it.
      </PageHeader>
      <RequirePermission permission={CLAIM_READ} what="expense claims">
        <div className="space-y-4">
          <div className="flex flex-wrap items-end gap-3">
            {can('expenses.claim') ? (
              <Link to={link('/expenses/claims/new')} className="btn-primary no-underline hover:text-white">
                <PlusIcon />
                New claim
              </Link>
            ) : null}
            {canAll ? (
              <div>
                <label htmlFor="claims-scope" className="label">
                  Show
                </label>
                <select id="claims-scope" className="field w-56" value={scope} onChange={(event) => setScope(event.target.value as 'mine' | 'all')}>
                  <option value="mine">My claims</option>
                  <option value="all">All claims in {company.code}</option>
                </select>
              </div>
            ) : null}
            <div>
              <label htmlFor="claims-status" className="label">
                Status
              </label>
              <select id="claims-status" className="field w-64" value={status} onChange={(event) => setStatus(event.target.value)}>
                <option value="">All</option>
                {STATUS_FILTER.map((item) => (
                  <option key={item} value={item}>
                    {CLAIM_STATUS_LABEL[item]}
                  </option>
                ))}
              </select>
            </div>
          </div>
          <ClaimsList mine={mine} status={status} />
          <p className="meta" data-testid="expenses-illustrative">
            {ILLUSTRATIVE_STATEMENT} {NOT_BUILT_STATEMENT}
          </p>
        </div>
      </RequirePermission>
    </>
  )
}

// ---- Detail --------------------------------------------------------------------------------------------------------

const STEP_ICON: Record<StepState, typeof CheckIcon> = { done: CheckIcon, current: ClockIcon, waiting: PencilIcon, rejected: AlertIcon }

function StatusChain({ claim }: { claim: Claim }) {
  return (
    <section aria-labelledby="claim-chain" className="panel p-4 max-md:p-3">
      <h2 id="claim-chain">Where this claim is</h2>
      <ol className="mt-3 space-y-2" aria-label="Claim status chain" data-testid="status-chain">
        {claimSteps(claim).map((step) => {
          const Icon = STEP_ICON[step.state]
          return (
            <li key={step.key} className="flex items-start gap-2" data-testid={`chain-${step.key}`} data-state={step.state}>
              <Icon className="mt-0.5 size-5 shrink-0" />
              <span className="min-w-0 break-words">
                <span className="font-semibold">{step.label}</span> <span className="meta">({STATE_WORD[step.state]})</span>
                <span className="meta block">{step.detail}</span>
              </span>
            </li>
          )
        })}
      </ol>
    </section>
  )
}

function useClaimSpecs(claim: Claim): Record<string, ActionSpec> {
  const currency = useCurrencyFor()(claim.currency_code)
  const name = claim.claim_number
  const total = formatMoney(claim.total_minor, currency)
  const stage = claim.status === 'manager_approved' ? 'finance' : 'manager'
  return {
    submit: {
      label: 'Submit for approval',
      variant: 'primary',
      title: `Submit ${name} for approval?`,
      description: `The claim for ${total} goes to your line manager, then to finance. Once submitted you cannot edit it.`,
      confirmLabel: 'Submit claim',
      run: async () => {
        await expensesApi.submitClaim(claim.id)
        return { message: `Claim ${name} submitted for manager approval.` }
      },
    },
    manager_approve: {
      label: 'Approve as manager',
      variant: 'primary',
      title: `Approve ${name} as manager?`,
      description: `You are approving ${claim.line_count} line${claim.line_count === 1 ? '' : 's'} totalling ${total} for ${claim.employee.full_name}. Finance approves it next; nothing is posted yet.`,
      confirmLabel: 'Approve claim',
      run: async () => {
        await expensesApi.managerApprove(claim.id)
        return { message: `Claim ${name} approved by you as manager. It now awaits finance approval.` }
      },
    },
    finance_approve: {
      label: 'Approve and post',
      variant: 'primary',
      title: `Approve ${name} and post it?`,
      description: `You are approving ${total} for ${claim.employee.full_name}. Approval posts the claim: Dr each line's expense account, Cr 2240 Employee expenses payable. It cannot be undone here.`,
      confirmLabel: 'Approve and post',
      fields: [{ key: 'gl_date', label: 'GL date', type: 'date', required: false, hint: 'Optional. Left blank, the default posting date is used.' }],
      run: async (values) => {
        await expensesApi.financeApprove(claim.id, values.gl_date || undefined)
        return { message: `Claim ${name} approved and posted to the ledger.` }
      },
    },
    reject: {
      label: stage === 'finance' ? 'Reject as finance' : 'Reject as manager',
      title: `Reject ${name}?`,
      description: 'The claimant sees your reason, can change the claim and submit it again.',
      confirmLabel: 'Reject claim',
      fields: [{ key: 'reason', label: 'Reason', type: 'textarea', required: true, min: 3, max: 500, hint: '3 to 500 characters.' }],
      run: async (values) => {
        await expensesApi.rejectClaim(claim.id, stage, values.reason ?? '')
        return { message: `Claim ${name} rejected.` }
      },
    },
  }
}

function lineColumns(claim: Claim, currency: CurrencyFormat): RowColumn<ClaimLine>[] {
  const code = claim.currency_code
  return [
    { key: 'line', header: 'Line', rowHeader: true, cell: (row) => <span className="num">{row.line_number}</span> },
    { key: 'date', header: 'Date', cell: (row) => <span className="num whitespace-nowrap">{formatDate(row.expense_date)}</span> },
    { key: 'category', header: 'Category', cell: (row) => row.category.name },
    { key: 'description', header: 'Description', cell: (row) => row.description },
    {
      key: 'amount',
      header: 'Amount',
      align: 'right',
      cell: (row) => (
        <>
          <Amount minor={row.amount_minor} code={code} />
          {row.category_per === 'mile' && row.miles_centi !== null ? <span className="meta block">{formatCenti(row.miles_centi)} miles, illustrative rate</span> : null}
        </>
      ),
    },
    { key: 'project', header: 'Project', cell: (row) => (row.project ? row.project.code : <span className="meta">None</span>) },
    { key: 'costcentre', header: 'Cost centre', cell: (row) => row.cost_centre.code },
    { key: 'receipt', header: 'Receipt reference', cell: (row) => row.receipt_reference ?? <span className="meta">None</span> },
    {
      key: 'policy',
      header: 'Policy',
      cell: (row) =>
        row.over_policy ? (
          <span data-testid={`policy-flag-${row.line_number}`}>
            Over the illustrative limit{row.policy_limit_minor !== null ? ` of ${formatMoney(row.policy_limit_minor, currency)}` : ''}
            <span className="meta block">Justification: {row.justification ?? 'none given'}</span>
          </span>
        ) : (
          'Within the illustrative limit'
        ),
    },
  ]
}

function actualColumns(code: string): RowColumn<ProjectActualLine>[] {
  return [
    {
      key: 'source',
      header: 'Journal',
      rowHeader: true,
      cell: (row) => (
        <>
          {row.journal_id !== null ? <JournalRef id={row.journal_id} number={row.journal_number} /> : <span className="code">{row.journal_number}</span>}
          {row.line_number !== null ? <span className="meta"> line {row.line_number}</span> : null}
        </>
      ),
    },
    { key: 'date', header: 'GL date', cell: (row) => (row.gl_date ? <span className="num whitespace-nowrap">{formatDate(row.gl_date)}</span> : '') },
    { key: 'project', header: 'Project', cell: (row) => row.project_code },
    { key: 'account', header: 'Account', cell: (row) => (row.account_code ? <span className="code">{row.account_code}</span> : '') },
    { key: 'category', header: 'Project cost category', cell: (row) => row.category },
    { key: 'amount', header: 'Amount', align: 'right', cell: (row) => <DrCr minor={row.amount_minor} code={code} /> },
  ]
}

function ClaimView({ claim, context }: { claim: Claim; context: DetailContext }) {
  const me = useMe()
  const link = useDocLink()
  const specs = useClaimSpecs(claim)
  const code = claim.currency_code
  const currency = useCurrencyFor()(code)
  const own = claim.claimant?.id === me.user.id
  const pending = claim.status === 'submitted' || claim.status === 'manager_approved'
  const canDecide = claim.allowed_actions.some((action) => action === 'manager_approve' || action === 'finance_approve' || action === 'reject')
  const projects = Array.from(new Set(claim.lines.flatMap((line) => (line.project ? [line.project.code] : []))))
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-3">
        <h2 className="code text-lg" data-testid="claim-number">
          {claim.claim_number}
        </h2>
        <ClaimStatusBadge status={claim.status} />
      </div>
      <ResultNotice result={context.result} />
      {pending && own && !canDecide ? <Note testId="sod-note">You are the claimant, so someone else must approve or reject this claim (segregation of duties).</Note> : null}
      {pending && !own && !canDecide ? <p className="meta">Waiting for a user who may approve it. You cannot act on it.</p> : null}
      {claim.status === 'rejected' ? (
        <section aria-labelledby="claim-rejection" className="panel border-danger-700 bg-danger-50 p-4 text-danger-700">
          <h2 id="claim-rejection">Rejected{claim.rejected_by ? ` by ${claim.rejected_by.full_name}` : ''}</h2>
          <p className="mt-1" data-testid="rejection-reason">
            {claim.rejection_reason}
          </p>
        </section>
      ) : null}

      <ActionBar allowed={claim.allowed_actions} order={['submit', 'manager_approve', 'finance_approve', 'reject']} specs={specs} onDone={context.done} emptyText="No actions are available to you on this claim right now.">
        {claim.allowed_actions.includes('edit') ? (
          <Link to={link(`/expenses/claims/${claim.id}/edit`)} className="btn-secondary no-underline">
            <PencilIcon />
            {claim.status === 'rejected' ? 'Edit and reopen' : 'Edit claim'}
          </Link>
        ) : null}
      </ActionBar>

      <StatusChain claim={claim} />

      <section aria-labelledby="claim-details" className="panel p-4 max-md:p-3">
        <h2 id="claim-details">Details</h2>
        <DetailList>
          <Field term="Employee">
            <span className="code">{claim.employee.employee_number}</span> {claim.employee.full_name}, {claim.employee.job_title}
          </Field>
          <Field term="Purpose">{claim.purpose}</Field>
          <Field term="Line manager">{claim.line_manager ? claim.line_manager.full_name : 'None recorded'}</Field>
          <Field term="Total">
            <span data-testid="claim-total">
              <Amount minor={claim.total_minor} code={code} />
            </span>
          </Field>
          <Field term="Created by">{claim.created_by.full_name}</Field>
          <Field term="Posted journal">
            {claim.journal ? (
              <span data-testid="claim-journal">
                <JournalRef id={claim.journal.id} number={claim.journal.journal_number} />
              </span>
            ) : (
              <span className="meta">Not posted yet</span>
            )}
          </Field>
          {claim.reimbursement_batch ? (
            <Field term="Reimbursement batch">
              <Link to={link(`/expenses/reimbursements/${claim.reimbursement_batch.id}`)} className="code">
                {claim.reimbursement_batch.batch_number}
              </Link>
            </Field>
          ) : null}
        </DetailList>
      </section>

      <section aria-labelledby="claim-lines" className="space-y-2">
        <h2 id="claim-lines">Lines</h2>
        <RowList label={`Lines of ${claim.claim_number}`} rows={claim.lines} columns={lineColumns(claim, currency)} rowKey={(row) => row.line_number} testId="claim-lines" />
        <p className="meta" data-testid="claim-policy-label">
          {claim.policy_label || ILLUSTRATIVE_STATEMENT} Mileage lines are miles times the category's illustrative rate.
        </p>
      </section>

      <section aria-labelledby="claim-ledger" className="space-y-2">
        <h2 id="claim-ledger">Ledger and project cost</h2>
        <p className="meta" data-testid="claim-posting">
          {POSTING_STATEMENT}
        </p>
        {claim.journal ? (
          <p>
            Posted as <JournalRef id={claim.journal.id} number={claim.journal.journal_number} />.
          </p>
        ) : (
          <p className="meta">Nothing is posted until finance approves the claim.</p>
        )}
        {claim.project_actual_lines.length > 0 ? (
          <>
            <RowList label="Project actual cost lines from this claim" rows={claim.project_actual_lines} columns={actualColumns(code)} rowKey={(row) => `${row.journal_id}:${row.line_number}`} testId="claim-project-actuals" />
            <p className="meta">These lines are in the actual cost of {projects.length > 0 ? projects.join(', ') : 'the project'}; the project's Costs page in Project Finance lists them.</p>
          </>
        ) : (
          <p className="meta" data-testid="claim-no-project-actuals">
            No line of this claim reaches a project's actual cost{claim.journal ? '' : ' yet'}: a line carries a project only when you choose one.
          </p>
        )}
      </section>
      <p className="meta">{NOT_BUILT_STATEMENT}</p>
    </div>
  )
}

export function ClaimDetailPage() {
  const params = useParams()
  const id = Number(params.id)
  const link = useDocLink()
  return (
    <>
      <PageHeader title="Expense claim">
        <BackLink to={link('/expenses/claims')}>Back to expense claims</BackLink>
      </PageHeader>
      <RequirePermission permission={CLAIM_READ} what="expense claims">
        {Number.isInteger(id) && id > 0 ? (
          <DetailShell key={id} id={id} what="expense claim" load={(value, signal) => expensesApi.claim(value, signal)}>
            {(claim, context) => <ClaimView claim={claim} context={context} />}
          </DetailShell>
        ) : (
          <EmptyState title="Claim not found">There is no claim at this address.</EmptyState>
        )}
      </RequirePermission>
    </>
  )
}
