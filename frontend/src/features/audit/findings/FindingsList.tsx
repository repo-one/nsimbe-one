import { useId, useState } from 'react'
import { Link } from 'react-router'
import { useCan } from '../../../app/permissions'
import { EmptyState, ResourceView } from '../../../components/DataState'
import { useAnnouncement } from '../../../hooks/useAnnouncer'
import { useResource } from '../../../hooks/useResource'
import { auditApi } from '../../../services/auditApi'
import { formatDate, formatTimestamp, plural } from '../../../services/format'
import type { FindingFilters, FindingStatus, FindingSummary, Severity } from '../../../types/audit'
import { Chip } from '../../bank/bankUi'
import { useCompany, useDocLink } from '../../documents/documentCommon'
import { P_FINDINGS_RAISE } from '../auditCommon'
import { RowTable } from '../log/RowTable'
import { FINDING_STATUS_LABEL, FINDING_STATUS_TONE, SEVERITY_LABEL, SEVERITY_TONE } from './findingsCommon'

export function SeverityChip({ severity }: { severity: Severity }) {
  return <Chip label={SEVERITY_LABEL[severity]} tone={SEVERITY_TONE[severity]} />
}

export function FindingStatusChip({ reference, status }: { reference: string; status: FindingStatus }) {
  return (
    <span data-testid={`finding-${reference}-status`}>
      <Chip label={FINDING_STATUS_LABEL[status]} tone={FINDING_STATUS_TONE[status]} />
    </span>
  )
}

function Results({ filters }: { filters: FindingFilters }) {
  const company = useCompany()
  const link = useDocLink()
  const resource = useResource(`findings:${company.id}:${JSON.stringify(filters)}`, (signal) => auditApi.findings(company.id, filters, signal))
  useAnnouncement(resource.status === 'success' ? `${plural(resource.data?.total ?? 0, 'finding')} found` : null)
  const filtered = Object.values(filters).some((value) => value !== undefined && value !== false)
  return (
    <ResourceView resource={resource} what="the findings" rows={5}>
      {(page) =>
        page.items.length === 0 ? (
          <EmptyState title={filtered ? 'No findings match' : `No findings have been raised for ${company.code}`}>
            {filtered ? 'Clear a filter to see more.' : 'An auditor raises a finding from a control, a deficient control test or a close attempt. It then moves from open to closed with the owner responding and the auditor verifying.'}
          </EmptyState>
        ) : (
          <div className="space-y-2">
            <p className="meta" data-testid="findings-count">
              {plural(page.total, 'finding')}, newest first
            </p>
            <RowTable<FindingSummary>
              label={`${company.code} audit findings`}
              testId="findings-list"
              rows={page.items}
              rowKey={(finding) => finding.id}
              columns={[
                {
                  key: 'ref',
                  header: 'Reference',
                  rowHeader: true,
                  cell: (finding) => (
                    <Link to={link('/audit/findings', { finding: String(finding.id) })} aria-label={`Open finding ${finding.reference}`}>
                      {finding.reference}
                    </Link>
                  ),
                },
                { key: 'title', header: 'Title', cell: (finding) => finding.title },
                { key: 'severity', header: 'Severity', cell: (finding) => <SeverityChip severity={finding.severity} /> },
                { key: 'status', header: 'Status', cell: (finding) => <FindingStatusChip reference={finding.reference} status={finding.status} /> },
                { key: 'owner', header: 'Owner', cell: (finding) => finding.owner.full_name },
                { key: 'raised', header: 'Raised', cell: (finding) => `${finding.raised_by.full_name}, ${formatTimestamp(finding.raised_at)}` },
                {
                  key: 'actions',
                  header: 'Actions',
                  cell: (finding) => (
                    <>
                      {finding.action_count === 0 ? 'None yet' : `${finding.open_action_count} open of ${finding.action_count}`}
                      {finding.overdue ? (
                        <span className="block font-semibold" data-testid={`finding-${finding.reference}-overdue`}>
                          {plural(finding.overdue_action_count, 'overdue action')}
                        </span>
                      ) : null}
                    </>
                  ),
                },
                { key: 'closed', header: 'Closed', cell: (finding) => (finding.closed_at ? `${finding.closed_by?.full_name ?? 'Unknown'}, ${formatDate(finding.closed_at.slice(0, 10))}` : 'Not closed') },
              ]}
            />
          </div>
        )
      }
    </ResourceView>
  )
}

/** The findings of the entity with filters by status, severity and overdue actions. */
export function FindingsList() {
  const company = useCompany()
  const link = useDocLink()
  const can = useCan()
  const base = useId()
  const [status, setStatus] = useState<'' | FindingStatus>('')
  const [severity, setSeverity] = useState<'' | Severity>('')
  const [overdue, setOverdue] = useState(false)
  const filters: FindingFilters = { status: status || undefined, severity: severity || undefined, overdue: overdue || undefined }
  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="meta max-w-prose">
          Findings of {company.code}. Only the auditor raises and closes a finding; only its owner responds. The owner can never close their own finding (checked by the server and the database).
        </p>
        {can(P_FINDINGS_RAISE) ? (
          <Link to={link('/audit/findings', { raise: '1' })} className="btn-primary no-underline">
            Raise a finding
          </Link>
        ) : null}
      </div>
      <section aria-labelledby={`${base}-list`} className="space-y-3">
        <h2 id={`${base}-list`}>All findings</h2>
        <div className="flex flex-wrap items-end gap-3">
          <div>
            <label htmlFor={`${base}-status`} className="label">
              Status
            </label>
            <select id={`${base}-status`} className="field" value={status} onChange={(event) => setStatus(event.target.value as '' | FindingStatus)}>
              <option value="">Any status</option>
              {Object.entries(FINDING_STATUS_LABEL).map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label htmlFor={`${base}-severity`} className="label">
              Severity
            </label>
            <select id={`${base}-severity`} className="field" value={severity} onChange={(event) => setSeverity(event.target.value as '' | Severity)}>
              <option value="">Any severity</option>
              {Object.entries(SEVERITY_LABEL).map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </select>
          </div>
          <label className="flex min-h-9 items-center gap-2 max-md:min-h-11">
            <input type="checkbox" checked={overdue} onChange={(event) => setOverdue(event.target.checked)} />
            Only findings with an overdue action
          </label>
        </div>
        <Results filters={filters} />
      </section>
    </div>
  )
}
