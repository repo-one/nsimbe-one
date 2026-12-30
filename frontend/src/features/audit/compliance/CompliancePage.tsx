import { useId, useState } from 'react'
import { EmptyState, ResourceView } from '../../../components/DataState'
import { PageHeader } from '../../../components/PageHeader'
import { RequirePermission } from '../../../components/RequirePermission'
import { useAnnouncer, useAnnouncement } from '../../../hooks/useAnnouncer'
import { useResource } from '../../../hooks/useResource'
import { attachmentDownloadUrl, auditApi } from '../../../services/auditApi'
import { formatDate, formatTimestamp, plural } from '../../../services/format'
import type { ComplianceFilters, ComplianceItem, ComplianceStatus } from '../../../types/audit'
import { Chip } from '../../bank/bankUi'
import type { ChipTone } from '../../bank/bankMath'
import { useCompany } from '../../documents/documentCommon'
import { Note, ResultNotice } from '../../documents/DocumentUi'
import { FormField } from '../../documents/FormKit'
import { P_COMPLIANCE_READ } from '../auditCommon'
import { NoteFileDialog } from '../findings/evidenceFile'
import { RowTable } from '../log/RowTable'

const MAX_REFERENCE = 100

const STATUS_LABEL: Record<ComplianceStatus, string> = { upcoming: 'Upcoming', due: 'Due soon', overdue: 'Overdue', completed: 'Completed' }
const STATUS_TONE: Record<ComplianceStatus, ChipTone> = { upcoming: 'closed', due: 'proposed', overdue: 'attention', completed: 'ok' }

const MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December']

/** "2026-11-30" -> "November 2026". Calendar dates are never shifted by a time zone. */
function monthName(isoDate: string): string {
  const [year, month] = isoDate.split('-')
  const name = MONTHS[Number(month) - 1]
  return name && year ? `${name} ${year}` : isoDate
}

function groupByMonth(items: readonly ComplianceItem[]): { key: string; title: string; items: ComplianceItem[] }[] {
  const groups = new Map<string, ComplianceItem[]>()
  for (const item of items) {
    const key = item.due_date.slice(0, 7)
    groups.set(key, [...(groups.get(key) ?? []), item])
  }
  return Array.from(groups, ([key, list]) => ({ key, title: monthName(`${key}-01`), items: list }))
}

function dueWords(item: ComplianceItem): string {
  if (item.status === 'completed') return ''
  const days = item.days_until_due
  if (days === 0) return 'Due on the demo date'
  return days > 0 ? `Due in ${plural(days, 'day')}` : `${plural(-days, 'day')} past the due date`
}

function Occurrences({ filters, demoNotice }: { filters: ComplianceFilters; demoNotice: (message: string) => void }) {
  const company = useCompany()
  const { announce } = useAnnouncer()
  const [completing, setCompleting] = useState<ComplianceItem | null>(null)
  const resource = useResource(`compliance:${company.id}:${JSON.stringify(filters)}`, (signal) => auditApi.complianceCalendar(company.id, filters, signal))
  useAnnouncement(resource.status === 'success' ? `${plural(resource.data?.total ?? 0, 'obligation')} loaded` : null)
  return (
    <ResourceView resource={resource} what="the compliance calendar" rows={6}>
      {(page) => (
        <div className="space-y-4">
          <Note tone="info" testId="compliance-labels">
            {page.labels.join(' ')} Statuses are worked out against the demo date, {formatDate(page.demo_date)}.
          </Note>
          {page.items.length === 0 ? (
            <EmptyState title="No obligations match">No filing date falls in this range for {company.code}. Widen the dates or clear the status.</EmptyState>
          ) : (
            <>
              <p className="meta" data-testid="compliance-count">
                {plural(page.total, 'obligation occurrence')}, oldest due date first
              </p>
              {groupByMonth(page.items).map((group) => (
                <section key={group.key} aria-labelledby={`compliance-${group.key}`} className="space-y-2">
                  <h2 id={`compliance-${group.key}`}>{group.title}</h2>
                  <RowTable<ComplianceItem>
                    label={`${company.code} compliance obligations due in ${group.title}`}
                    rows={group.items}
                    rowKey={(item) => item.id}
                    columns={[
                      {
                        key: 'obligation',
                        header: 'Obligation',
                        rowHeader: true,
                        cell: (item) => (
                          <>
                            {item.name}
                            <span className="meta block font-normal">
                              {item.authority ? `${item.authority}. ` : ''}
                              {item.frequency}, period {item.period_label}
                            </span>
                          </>
                        ),
                      },
                      {
                        key: 'due',
                        header: 'Due',
                        cell: (item) => (
                          <>
                            {formatDate(item.due_date)}
                            <span className="meta block">{dueWords(item)}</span>
                            {item.due_rule ? <span className="meta block">{item.due_rule}</span> : null}
                          </>
                        ),
                      },
                      {
                        key: 'status',
                        header: 'Status',
                        cell: (item) => (
                          <span data-testid={`compliance-${item.obligation_code}-${item.period_label}-status`}>
                            <Chip label={STATUS_LABEL[item.status]} tone={STATUS_TONE[item.status]} />
                            {item.read_live_from_period ? <span className="meta block">Read live from the period: {item.period_status ?? 'unknown'}</span> : null}
                          </span>
                        ),
                      },
                      { key: 'owner', header: 'Owner role', cell: (item) => item.owner_role_code ?? 'Not set' },
                      {
                        key: 'done',
                        header: 'Completion',
                        cell: (item) =>
                          item.status === 'completed' ? (
                            <>
                              {item.completed_by ? `${item.completed_by.full_name}, ` : ''}
                              {item.completed_at ? formatTimestamp(item.completed_at) : 'Completed with the period close'}
                              {item.reference ? <span className="meta block">Reference {item.reference}</span> : null}
                              {item.attachment_id !== null ? (
                                <span className="block">
                                  <a href={attachmentDownloadUrl(item.attachment_id)} download>
                                    {`Download the evidence for ${item.name}`}
                                  </a>
                                </span>
                              ) : null}
                            </>
                          ) : (
                            <span className="meta">Not completed</span>
                          ),
                      },
                      {
                        key: 'do',
                        header: 'Next',
                        cell: (item) =>
                          item.allowed_actions.includes('complete') ? (
                            <button type="button" className="btn-secondary" onClick={() => setCompleting(item)} aria-label={`Complete ${item.name} for ${item.period_label}`}>
                              Complete
                            </button>
                          ) : item.read_live_from_period ? (
                            <span className="meta">Completes itself when the period closes</span>
                          ) : (
                            <span className="meta">No action</span>
                          ),
                      },
                    ]}
                  />
                </section>
              ))}
            </>
          )}
          {completing ? (
            <NoteFileDialog
              title={`Complete ${completing.name}, ${completing.period_label}?`}
              description="Record the submission reference, or attach the evidence, or both. This records that the filing was made; it does not file anything for you."
              confirmLabel="Mark as completed"
              noteLabel="Reference"
              noteHint="For example the submission receipt number."
              multiline={false}
              maxLength={MAX_REFERENCE}
              fileCountsAsNote
              companyId={completing.company_id}
              onCancel={() => setCompleting(null)}
              onSubmit={async (reference, attachmentId) => {
                await auditApi.completeComplianceItem(completing.id, { reference: reference === '' ? null : reference, attachment_id: attachmentId ?? null })
                const message = `${completing.name} for ${completing.period_label} was marked completed.`
                setCompleting(null)
                announce(message)
                demoNotice(message)
                resource.retry()
              }}
            />
          ) : null}
        </div>
      )}
    </ResourceView>
  )
}

/** `/audit/compliance`: the obligations of the entity by month, with status in words and completion with a reference or evidence. */
export function CompliancePage() {
  const base = useId()
  const [status, setStatus] = useState<'' | ComplianceStatus>('')
  const [from, setFrom] = useState('')
  const [to, setTo] = useState('')
  const [notice, setNotice] = useState<string | null>(null)
  const rangeError = from && to && from > to ? 'The end date is before the start date.' : undefined
  const filters: ComplianceFilters = { status: status || undefined, date_from: from && !rangeError ? from : undefined, date_to: to && !rangeError ? to : undefined }
  return (
    <RequirePermission permission={P_COMPLIANCE_READ} what="the compliance calendar">
      <PageHeader title="Compliance calendar">The filing dates this entity has to meet. The deadlines are illustrative, not legal advice; only dates are listed, never the tax figures.</PageHeader>
      <div className="space-y-5">
        <ResultNotice key={notice ?? 'none'} result={notice ? { tone: 'ok', message: notice, focus: true } : null} />
        <section aria-labelledby={`${base}-filters`} className="space-y-3">
          <h2 id={`${base}-filters`} className="sr-only">
            Filters
          </h2>
          <div className="flex flex-wrap items-start gap-3">
            <div>
              <label htmlFor={`${base}-status`} className="label">
                Status
              </label>
              <select id={`${base}-status`} className="field" value={status} onChange={(event) => setStatus(event.target.value as '' | ComplianceStatus)}>
                <option value="">Any status</option>
                {Object.entries(STATUS_LABEL).map(([value, label]) => (
                  <option key={value} value={value}>
                    {label}
                  </option>
                ))}
              </select>
            </div>
            <FormField id={`${base}-from`} label="Due from" required={false}>
              {(props) => <input {...props} type="date" className="field" value={from} onChange={(event) => setFrom(event.target.value)} />}
            </FormField>
            <FormField id={`${base}-to`} label="Due to" required={false} error={rangeError}>
              {(props) => <input {...props} type="date" className="field" value={to} onChange={(event) => setTo(event.target.value)} />}
            </FormField>
          </div>
        </section>
        <Occurrences filters={filters} demoNotice={setNotice} />
      </div>
    </RequirePermission>
  )
}
