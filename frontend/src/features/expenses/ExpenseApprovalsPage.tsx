import { useState } from 'react'
import { Link } from 'react-router'
import { EmptyState, ResourceView } from '../../components/DataState'
import { PageHeader } from '../../components/PageHeader'
import { RequirePermission } from '../../components/RequirePermission'
import { useResource } from '../../hooks/useResource'
import { expensesApi } from '../../services/expensesApi'
import { formatMoney } from '../../services/money'
import { useCompany, useCurrencyFor, useDocLink } from '../documents/documentCommon'
import { Amount } from '../documents/DocumentUi'
import { ConfirmDialog } from '../gl/GlUi'
import { ReasonDialog, type RowColumn } from '../bank/bankUi'
import { NoticeLine, RowList } from '../projects/projectsUi'
import { useNotice } from '../projects/useNotice'
import type { ClaimAction, ClaimSummary } from '../../types/workforce'
import { ClaimStatusBadge } from './expensesCommon'

const APPROVE_PERMISSIONS = ['expenses.manager.approve', 'expenses.finance.approve', 'expenses.claim', 'expenses.read']

type Dialog = 'approve' | 'reject' | null

/** Approve and reject for one claim in a queue. A button exists only when the server lists the action in `allowed_actions`. */
function Decision({ claim, approveAction, stage, onDone }: { claim: ClaimSummary; approveAction: ClaimAction; stage: 'manager' | 'finance'; onDone: (message: string) => void }) {
  const [dialog, setDialog] = useState<Dialog>(null)
  const currency = useCurrencyFor()(claim.currency_code)
  const canApprove = claim.allowed_actions.includes(approveAction)
  const canReject = claim.allowed_actions.includes('reject')
  const name = claim.claim_number
  return (
    <div className="flex flex-wrap gap-2">
      {canApprove ? (
        <button type="button" className="btn-primary" aria-label={`${stage === 'finance' ? 'Approve and post' : 'Approve'} ${name}`} onClick={() => setDialog('approve')}>
          {stage === 'finance' ? 'Approve and post' : 'Approve'}
        </button>
      ) : null}
      {canReject ? (
        <button type="button" className="btn-secondary" aria-label={`Reject ${name}`} onClick={() => setDialog('reject')}>
          Reject
        </button>
      ) : null}
      {dialog === 'approve' ? (
        <ConfirmDialog
          title={stage === 'finance' ? `Approve ${name} and post it?` : `Approve ${name} as manager?`}
          description={`${claim.employee.full_name}, ${claim.line_count} line${claim.line_count === 1 ? '' : 's'}, ${formatMoney(claim.total_minor, currency)}. ${
            stage === 'finance' ? 'Approval posts the claim: Dr each expense account, Cr 2240 Employee expenses payable.' : 'Finance approves it next; nothing is posted yet.'
          }`}
          confirmLabel={stage === 'finance' ? 'Approve and post' : 'Approve claim'}
          onCancel={() => setDialog(null)}
          onConfirm={async () => {
            if (stage === 'finance') await expensesApi.financeApprove(claim.id)
            else await expensesApi.managerApprove(claim.id)
            setDialog(null)
            onDone(stage === 'finance' ? `Claim ${name} approved and posted to the ledger.` : `Claim ${name} approved as manager. It now awaits finance approval.`)
          }}
        />
      ) : null}
      {dialog === 'reject' ? (
        <ReasonDialog
          title={`Reject ${name}?`}
          description="The claimant sees your reason, can change the claim and submit it again."
          confirmLabel="Reject claim"
          min={3}
          onCancel={() => setDialog(null)}
          onSubmit={async (reason) => {
            await expensesApi.rejectClaim(claim.id, stage, reason)
            setDialog(null)
            onDone(`Claim ${name} rejected.`)
          }}
        />
      ) : null}
    </div>
  )
}

function Queue({ title, intro, status, stage, approveAction, notice }: { title: string; intro: string; status: 'submitted' | 'manager_approved'; stage: 'manager' | 'finance'; approveAction: ClaimAction; notice: (message: string) => void }) {
  const company = useCompany()
  const link = useDocLink()
  const slug = stage
  const resource = useResource(`exp-approvals:${company.id}:${status}`, (signal) => expensesApi.claims({ companyId: company.id, status }, signal))
  return (
    <section aria-labelledby={`queue-${slug}`} className="space-y-3" data-testid={`queue-${slug}`}>
      <h2 id={`queue-${slug}`}>{title}</h2>
      <p className="meta">{intro}</p>
      <ResourceView resource={resource} what={`claims awaiting ${stage} approval`} rows={3}>
        {(page) => {
          const mine = page.items.filter((claim) => claim.allowed_actions.includes(approveAction) || claim.allowed_actions.includes('reject'))
          const others = page.items.length - mine.length
          const columns: RowColumn<ClaimSummary>[] = [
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
            { key: 'employee', header: 'Employee', cell: (row) => row.employee.full_name },
            { key: 'purpose', header: 'Purpose', cell: (row) => row.purpose },
            { key: 'status', header: 'Status', cell: (row) => <ClaimStatusBadge status={row.status} /> },
            { key: 'policy', header: 'Policy flags', cell: (row) => (row.over_policy_lines > 0 ? `${row.over_policy_lines} over the illustrative limit` : 'None') },
            { key: 'total', header: 'Total', align: 'right', cell: (row) => <Amount minor={row.total_minor} code={row.currency_code} /> },
            {
              key: 'decide',
              header: 'Decision',
              cell: (row) => (
                <Decision
                  claim={row}
                  approveAction={approveAction}
                  stage={stage}
                  onDone={(message) => {
                    notice(message)
                    resource.retry()
                  }}
                />
              ),
            },
          ]
          return (
            <>
              {mine.length === 0 ? (
                <EmptyState title={`Nothing is waiting for your ${stage} decision`}>Claims you may decide appear here. Your own claims are never offered to you.</EmptyState>
              ) : (
                <RowList label={`Claims awaiting your ${stage} decision`} rows={mine} columns={columns} rowKey={(row) => row.id} testId={`queue-list-${slug}`} />
              )}
              {others > 0 ? (
                <p className="meta" data-testid={`queue-others-${slug}`}>
                  {others} further claim{others === 1 ? ' is' : 's are'} awaiting {stage} approval from someone else, so no action is offered to you.
                </p>
              ) : null}
            </>
          )
        }}
      </ResourceView>
    </section>
  )
}

export function ExpenseApprovalsPage() {
  const company = useCompany()
  const notice = useNotice()
  return (
    <>
      <PageHeader title="Expense approvals">Claims in {company.code} waiting for a decision from you. A claim goes to the manager of the claimant first, then to finance, which posts it.</PageHeader>
      <RequirePermission permission={APPROVE_PERMISSIONS} what="expense approvals">
        <div className="space-y-6">
          <NoticeLine notice={notice} />
          <Queue
            title="Waiting for manager approval"
            intro="Submitted claims of the people you manage. Approving here posts nothing."
            status="submitted"
            stage="manager"
            approveAction="manager_approve"
            notice={notice.show}
          />
          <Queue
            title="Waiting for finance approval"
            intro="Manager-approved claims. Finance approval posts the claim to the ledger and, where a line has a project, to the project's actual cost."
            status="manager_approved"
            stage="finance"
            approveAction="finance_approve"
            notice={notice.show}
          />
        </div>
      </RequirePermission>
    </>
  )
}
