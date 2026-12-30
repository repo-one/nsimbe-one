import { Link } from 'react-router'
import { EmptyState, ResourceView } from '../../../components/DataState'
import { useResource } from '../../../hooks/useResource'
import { auditApi } from '../../../services/auditApi'
import { formatTimestamp, plural } from '../../../services/format'
import type { ApprovalBand, ControlTestSummary, SodConflict, UserAccess } from '../../../types/audit'
import { Chip } from '../../bank/bankUi'
import { useCompany, useCurrencyFor, useDocLink } from '../../documents/documentCommon'
import { Note } from '../../documents/DocumentUi'
import { formatBracket } from '../../reporting/reportingCommon'
import { ACCESS_REVIEW_CODE } from '../auditCommon'
import { ResultChip, TestStatusChip } from '../auditUi'
import { RowTable } from '../log/RowTable'

// ---- Users -----------------------------------------------------------------------------------------------------------------------

export function UserAccessSection() {
  const company = useCompany()
  const resource = useResource(`access-users:${company.id}`, (signal) => auditApi.accessUsers(company.id, signal))
  return (
    <ResourceView resource={resource} what="user access" rows={5}>
      {(page) =>
        page.items.length === 0 ? (
          <EmptyState title={`No users have access to ${company.code}`} />
        ) : (
          <div className="space-y-2">
            <p className="meta" data-testid="access-users-count">
              {plural(page.total, 'user')} with access to {company.code}
            </p>
            <RowTable<UserAccess>
              label={`${company.code} user access`}
              testId="access-users"
              rows={page.items}
              rowKey={(user) => user.user_id}
              rowTestId={(user) => `access-user-${user.username}`}
              columns={[
                {
                  key: 'user',
                  header: 'Person',
                  rowHeader: true,
                  cell: (user) => (
                    <>
                      {user.full_name}
                      <span className="code code-wrap meta block font-normal">{user.username}</span>
                    </>
                  ),
                },
                { key: 'roles', header: 'Roles here', cell: (user) => (user.roles.length === 0 ? 'None' : user.roles.join(', ')) },
                {
                  key: 'permissions',
                  header: 'Permissions here',
                  cell: (user) => (
                    <details>
                      <summary className="cursor-pointer">{plural(user.permissions.length, 'permission')}</summary>
                      <ul className="mt-1 space-y-0.5">
                        {user.permissions.map((permission) => (
                          <li key={permission} className="code code-wrap">
                            {permission}
                          </li>
                        ))}
                      </ul>
                    </details>
                  ),
                },
              ]}
            />
          </div>
        )
      }
    </ResourceView>
  )
}

// ---- Segregation of duties -------------------------------------------------------------------------------------------------------

export function SodSection() {
  const company = useCompany()
  const resource = useResource(`access-sod:${company.id}`, (signal) => auditApi.sodConflicts(company.id, signal))
  return (
    <ResourceView resource={resource} what="the segregation-of-duties report" rows={4}>
      {(page) => (
        <div className="space-y-3">
          <p className="font-medium" data-testid="sod-summary">
            {page.total === 0 ? 'No conflicts found.' : `${plural(page.total, 'conflict')}: ${page.total - page.unmitigated_count} mitigated, ${page.unmitigated_count} unmitigated.`}
          </p>
          {page.unmitigated_count > 0 ? <Note testId="sod-unmitigated">{plural(page.unmitigated_count, 'conflict')} not covered by a per-document check. Review them in the access review.</Note> : null}
          {page.items.length === 0 ? (
            <EmptyState title="No segregation-of-duties conflicts">Nobody in {company.code} holds a pair of permissions that the rules treat as conflicting. The report is worked out live from the grants, not stored.</EmptyState>
          ) : (
            <RowTable<SodConflict>
              label={`${company.code} segregation-of-duties conflicts`}
              testId="sod-conflicts"
              rows={page.items}
              rowKey={(conflict) => `${conflict.user_id}-${conflict.rule_code}`}
              columns={[
                {
                  key: 'user',
                  header: 'Person',
                  rowHeader: true,
                  cell: (conflict) => (
                    <>
                      {conflict.username}
                      <span className="meta block font-normal">{conflict.company_code}</span>
                    </>
                  ),
                },
                {
                  key: 'rule',
                  header: 'Rule',
                  cell: (conflict) => (
                    <>
                      {conflict.rule_name}
                      <span className="code code-wrap meta block font-normal">{conflict.rule_code}</span>
                    </>
                  ),
                },
                {
                  key: 'pair',
                  header: 'Conflicting permissions',
                  cell: (conflict) => (
                    <>
                      <span className="code code-wrap">{conflict.permission_a}</span> via {conflict.roles_a.join(', ') || 'no role'}
                      <br />
                      <span className="code code-wrap">{conflict.permission_b}</span> via {conflict.roles_b.join(', ') || 'no role'}
                    </>
                  ),
                },
                { key: 'risk', header: 'Risk', cell: (conflict) => conflict.risk },
                {
                  key: 'status',
                  header: 'Status',
                  cell: (conflict) => (
                    <span data-testid={`sod-conflict-${conflict.username}-${conflict.rule_code}`}>
                      <Chip label={conflict.status === 'mitigated' ? 'Mitigated' : 'Unmitigated'} tone={conflict.status === 'mitigated' ? 'ok' : 'attention'} />
                    </span>
                  ),
                },
                { key: 'how', header: 'How it is controlled', cell: (conflict) => conflict.mitigation_text },
              ]}
            />
          )}
        </div>
      )}
    </ResourceView>
  )
}

// ---- Approval matrix -------------------------------------------------------------------------------------------------------------

function Band({ band }: { band: ApprovalBand }) {
  const currency = useCurrencyFor()(band.currency_code)
  const from = formatBracket(BigInt(band.min_amount_minor), currency)
  return <span data-testid={`approval-band-${band.id}`}>{band.max_amount_minor === null ? `${from} and above` : `${from} up to ${formatBracket(BigInt(band.max_amount_minor), currency)}`}</span>
}

export function ApprovalMatrixSection() {
  const company = useCompany()
  const resource = useResource(`approval-matrix:${company.id}`, (signal) => auditApi.approvalMatrix(company.id, signal))
  return (
    <ResourceView resource={resource} what="the approval matrix" rows={4}>
      {(page) => (
        <div className="space-y-3">
          {page.labels.length > 0 ? (
            <Note tone="info" testId="approval-labels">
              {page.labels.join(' ')} Read-only here: it is enforced by the server on every approval, and changed only by migration or seed.
            </Note>
          ) : null}
          {page.items.length === 0 ? (
            <EmptyState title="No approval bands are defined">The approvers of each document type follow the document's own permission.</EmptyState>
          ) : (
            <RowTable<ApprovalBand>
              label={`${company.code} approval matrix`}
              testId="approval-matrix"
              rows={page.items}
              rowKey={(band) => band.id}
              columns={[
                { key: 'type', header: 'Document', rowHeader: true, cell: (band) => band.label },
                { key: 'band', header: 'Amount band', cell: (band) => <Band band={band} /> },
                { key: 'roles', header: 'Who may approve', cell: (band) => band.approver_roles.join(', ') },
                { key: 'note', header: 'Note', cell: (band) => band.note ?? '' },
              ]}
            />
          )}
        </div>
      )}
    </ResourceView>
  )
}

// ---- Access review ---------------------------------------------------------------------------------------------------------------

function ReviewTests({ controlId }: { controlId: number }) {
  const company = useCompany()
  const link = useDocLink()
  const resource = useResource(`access-review-tests:${company.id}:${controlId}`, (signal) => auditApi.controlTests(company.id, { control_id: controlId }, signal))
  return (
    <ResourceView resource={resource} what="access review tests" rows={3}>
      {(page) =>
        page.items.length === 0 ? (
          <EmptyState title="No access review has been recorded yet">A review is recorded as a control test for a period, with the access report as evidence, and signed off by someone else.</EmptyState>
        ) : (
          <RowTable<ControlTestSummary>
            label={`${company.code} access reviews`}
            testId="access-review-tests"
            rows={page.items}
            rowKey={(test) => test.id}
            columns={[
              {
                key: 'test',
                header: 'Review',
                rowHeader: true,
                cell: (test) => (
                  <Link to={link(`/audit/controls/tests/${test.id}`)} aria-label={`Open access review test ${test.id}, ${test.period_name}`}>
                    {`Test ${test.id}, ${test.period_name}`}
                  </Link>
                ),
              },
              { key: 'result', header: 'Result', cell: (test) => <ResultChip result={test.result} /> },
              { key: 'status', header: 'Status', cell: (test) => <TestStatusChip status={test.status} /> },
              { key: 'by', header: 'Tested by', cell: (test) => `${test.tested_by.full_name}, ${formatTimestamp(test.tested_at)}` },
            ]}
          />
        )
      }
    </ResourceView>
  )
}

export function AccessReviewSection() {
  const company = useCompany()
  const link = useDocLink()
  const resource = useResource(`access-review-control:${company.id}`, (signal) => auditApi.controls(company.id, 'key', signal))
  return (
    <ResourceView resource={resource} what="the access review control" rows={3}>
      {(page) => {
        const control = page.items.find((item) => item.code === ACCESS_REVIEW_CODE)
        if (!control) return <EmptyState title="The access review control is not in the register">Key control {ACCESS_REVIEW_CODE} is not registered for {company.code}, so no access review can be recorded here.</EmptyState>
        return (
          <div className="space-y-3">
            <p data-testid="access-review-control">
              <span className="font-semibold">{`${control.code} ${control.name}`}</span>. {control.pass_condition} Frequency: {control.frequency}. Owner role: {control.owner_role_code}.
            </p>
            <p className="meta">
              The review is a manual control test: the reviewer reads this report, records the sample and the steps, and attaches the live access and segregation-of-duties report as evidence. Another person signs it off. It never blocks a period close.
            </p>
            {control.allowed_actions.includes('test') ? (
              <Link to={link(`/audit/controls/${control.id}/test/new`)} className="btn-primary no-underline">
                Record an access review
              </Link>
            ) : (
              <p className="meta">You cannot record a test of this control. You can read the reviews below.</p>
            )}
            <ReviewTests controlId={control.id} />
          </div>
        )
      }}
    </ResourceView>
  )
}
