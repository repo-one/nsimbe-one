import { useId, useState, type FormEvent } from 'react'
import { useEntity } from '../../../app/entity-context'
import { useCan } from '../../../app/permissions'
import { EmptyState, ResourceView } from '../../../components/DataState'
import { PageHeader } from '../../../components/PageHeader'
import { RequirePermission } from '../../../components/RequirePermission'
import { useAnnouncement } from '../../../hooks/useAnnouncer'
import { useResource } from '../../../hooks/useResource'
import { auditApi, auditLogExportUrl } from '../../../services/auditApi'
import { formatTimestamp, plural } from '../../../services/format'
import type { AuditLogFilters, AuditRow } from '../../../types/audit'
import { useCompany } from '../../documents/documentCommon'
import { Note, Pager } from '../../documents/DocumentUi'
import { FormField } from '../../documents/FormKit'
import { P_ACCESS_READ, P_AUDIT_READ, measuredLabel } from '../auditCommon'
import { RowTable } from './RowTable'

const PAGE_SIZE = 50
const P_AUDIT_EXPORT = 'audit.export'

type Scope = 'entity' | 'all'

interface Draft {
  scope: Scope
  user: string
  action: string
  entityType: string
  entityId: string
  from: string
  to: string
}

const EMPTY: Draft = { scope: 'entity', user: '', action: '', entityType: '', entityId: '', from: '', to: '' }

function filtersOf(draft: Draft, companyId: number): AuditLogFilters {
  return {
    company_id: draft.scope === 'entity' ? companyId : undefined,
    user_id: /^[1-9][0-9]{0,9}$/.test(draft.user) ? Number(draft.user) : undefined,
    action: draft.action.trim() || undefined,
    entity_type: draft.entityType.trim() || undefined,
    entity_id: draft.entityId.trim() || undefined,
    date_from: draft.from || undefined,
    date_to: draft.to || undefined,
  }
}

function problemsOf(draft: Draft): Record<string, string> {
  const found: Record<string, string> = {}
  if (draft.user.trim() !== '' && !/^[1-9][0-9]{0,9}$/.test(draft.user.trim())) found.user = 'Enter the actor as a whole number, or choose one.'
  if (draft.from && draft.to && draft.from > draft.to) found.to = 'The end date is before the start date.'
  return found
}

/** The actor as a choice of the people who hold any access in this entity (needs access.read); a number when that list is not available. */
function ActorField({ value, onChange, error }: { value: string; onChange: (value: string) => void; error?: string }) {
  const id = useId()
  const company = useCompany()
  const can = useCan()
  const readable = can(P_ACCESS_READ)
  return readable ? <ActorSelect id={id} companyId={company.id} value={value} onChange={onChange} error={error} /> : <ActorNumber id={id} value={value} onChange={onChange} error={error} />
}

function ActorNumber({ id, value, onChange, error }: { id: string; value: string; onChange: (value: string) => void; error?: string }) {
  return (
    <FormField id={id} label="Actor" required={false} hint="The user id. The list of people needs the access.read permission." error={error}>
      {(props) => <input {...props} type="text" inputMode="numeric" className="field" value={value} onChange={(event) => onChange(event.target.value)} />}
    </FormField>
  )
}

function ActorSelect({ id, companyId, value, onChange, error }: { id: string; companyId: number; value: string; onChange: (value: string) => void; error?: string }) {
  const resource = useResource(`audit-actors:${companyId}`, (signal) => auditApi.accessUsers(companyId, signal))
  if (resource.status === 'error' || resource.status === 'restricted') return <ActorNumber id={id} value={value} onChange={onChange} error={error} />
  const users = resource.data?.items ?? []
  return (
    <FormField id={id} label="Actor" required={false} error={error}>
      {(props) => (
        <select {...props} className="field" value={value} disabled={resource.status === 'loading'} onChange={(event) => onChange(event.target.value)}>
          <option value="">{resource.status === 'loading' ? 'Loading people' : 'Anyone'}</option>
          {users.map((user) => (
            <option key={user.user_id} value={String(user.user_id)}>
              {`${user.full_name} (${user.username})`}
            </option>
          ))}
        </select>
      )}
    </FormField>
  )
}

function DetailText({ detail }: { detail: Record<string, unknown> | null }) {
  const entries = detail ? Object.entries(detail) : []
  if (entries.length === 0) return <span className="meta">None</span>
  return (
    <details>
      <summary className="cursor-pointer">Show detail</summary>
      <dl className="mt-1 grid gap-x-3 gap-y-0.5 sm:grid-cols-[max-content_1fr]">
        {entries.map(([key, value]) => (
          <div key={key} className="contents">
            <dt className="meta">{measuredLabel(key)}</dt>
            <dd className="min-w-0 break-words">{value === null || value === undefined ? 'None' : typeof value === 'object' ? JSON.stringify(value) : String(value)}</dd>
          </div>
        ))}
      </dl>
    </details>
  )
}

function Rows({ rows, first, onTrail }: { rows: readonly AuditRow[]; first: number; onTrail?: (row: AuditRow) => void }) {
  const { companies } = useEntity()
  const code = (companyId: number | null) => (companyId === null ? 'No entity' : (companies.find((company) => company.id === companyId)?.code ?? `Entity ${companyId}`))
  return (
    <RowTable<AuditRow>
      label="Audit trail rows"
      testId="trail-rows"
      rows={rows}
      rowKey={(row) => row.id}
      rowTestId={(_row, index) => `trail-row-${first + index}`}
      columns={[
        { key: 'n', header: 'No.', rowHeader: true, cell: (row) => `${first + rows.indexOf(row)}` },
        { key: 'when', header: 'When', cell: (row) => formatTimestamp(row.occurred_at) },
        { key: 'actor', header: 'Actor', cell: (row) => (row.actor ? `${row.actor.full_name}` : 'System (no user)') },
        { key: 'action', header: 'Action', cell: (row) => <span className="code code-wrap">{row.action}</span> },
        {
          key: 'record',
          header: 'Record',
          cell: (row) => (
            <>
              <span className="code code-wrap">{row.entity_type}</span>
              {row.entity_id ? <span className="code code-wrap"> {row.entity_id}</span> : null}
              {row.entity_id && onTrail ? (
                <>
                  {' '}
                  <button type="button" className="btn-quiet" onClick={() => onTrail(row)} aria-label={`Show trail of ${row.entity_type} ${row.entity_id}`}>
                    Show trail
                  </button>
                </>
              ) : null}
            </>
          ),
        },
        { key: 'entity', header: 'Entity', cell: (row) => code(row.company_id) },
        { key: 'detail', header: 'Detail', cell: (row) => <DetailText detail={row.detail} /> },
      ]}
    />
  )
}

function ExportLink({ filters }: { filters: AuditLogFilters }) {
  return (
    <a className="btn-secondary no-underline" href={auditLogExportUrl(filters)} download data-testid="audit-export">
      Export as CSV
    </a>
  )
}

function LogList({ filters, offset, onPage, onTrail }: { filters: AuditLogFilters; offset: number; onPage: (offset: number) => void; onTrail: (row: AuditRow) => void }) {
  const resource = useResource(`audit-log:${JSON.stringify(filters)}:${offset}`, async (signal) => {
    const page = await auditApi.auditLogs(filters, { limit: PAGE_SIZE, offset }, signal)
    return page
  })
  useAnnouncement(resource.status === 'success' ? `${plural(resource.data?.total ?? 0, 'audit row')} found` : null)
  return (
    <ResourceView resource={resource} what="the audit log" rows={6}>
      {(page) =>
        page.items.length === 0 ? (
          <EmptyState title="No audit rows match">Widen the dates or clear a filter. The audit log is insert-only: rows are never changed or removed.</EmptyState>
        ) : (
          <div className="space-y-3">
            <div className="flex flex-wrap items-center gap-3">
              <p className="meta" data-testid="audit-count">
                {plural(page.total, 'audit row')}, newest first
              </p>
              {page.allowed_actions.includes('export') ? <ExportLink filters={filters} /> : null}
            </div>
            <Rows rows={page.items} first={offset + 1} onTrail={onTrail} />
            <Pager total={page.total} offset={offset} limit={page.limit} shown={page.items.length} what="Audit log" onPage={onPage} />
          </div>
        )
      }
    </ResourceView>
  )
}

function TrailList({ entityType, entityId, companyId }: { entityType: string; entityId: string; companyId: number | undefined }) {
  const resource = useResource(`audit-trail:${entityType}:${entityId}:${companyId ?? 'all'}`, (signal) => auditApi.auditTrail(entityType, entityId, companyId, signal))
  useAnnouncement(resource.status === 'success' ? `${plural(resource.data?.total ?? 0, 'step')} in the trail` : null)
  return (
    <ResourceView resource={resource} what="the entity trail" rows={4}>
      {(page) =>
        page.items.length === 0 ? (
          <EmptyState title="Nothing is recorded for this record">No audit row names {page.entity_type} {page.entity_id}, or you cannot see the rows that do.</EmptyState>
        ) : (
          <div className="space-y-3">
            <p className="meta" data-testid="audit-count">
              {plural(page.total, 'step')}, oldest first, in the order the actions happened
            </p>
            <Rows rows={page.items} first={1} />
          </div>
        )
      }
    </ResourceView>
  )
}

/** `/audit/log`: filters, the rows, one record's trail and the CSV export. Read-only. */
export function AuditLogPage() {
  const company = useCompany()
  const base = useId()
  const [draft, setDraft] = useState<Draft>(EMPTY)
  const [applied, setApplied] = useState<Draft>(EMPTY)
  const [offset, setOffset] = useState(0)
  const [tried, setTried] = useState(false)
  const can = useCan()
  const problems = tried ? problemsOf(draft) : {}
  const set = (key: keyof Draft, value: string) => setDraft((current) => ({ ...current, [key]: value }))

  function apply(next: Draft) {
    setApplied(next)
    setOffset(0)
  }
  function onSubmit(event: FormEvent) {
    event.preventDefault()
    setTried(true)
    if (Object.keys(problemsOf(draft)).length > 0) return
    apply(draft)
  }
  function showTrail(row: AuditRow) {
    const next = { ...applied, entityType: row.entity_type, entityId: row.entity_id ?? '' }
    setDraft(next)
    apply(next)
  }
  function reset() {
    setDraft(EMPTY)
    setTried(false)
    apply(EMPTY)
  }

  const filters = filtersOf(applied, company.id)
  const trail = applied.entityType.trim() !== '' && applied.entityId.trim() !== ''

  return (
    <RequirePermission permission={P_AUDIT_READ} what="the audit log">
      <PageHeader title="Audit log">Who did what, when, to which record. Every approval, posting, sign-off, close and export writes a row here. The log is read-only and insert-only: the database refuses to change or delete a row.</PageHeader>
      <div className="space-y-5">
        <form onSubmit={onSubmit} noValidate aria-label="Audit log filters" className="panel space-y-3 p-4">
          <h2>Filters</h2>
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            <FormField id={`${base}-scope`} label="Entity" required={false}>
              {(props) => (
                <select {...props} className="field" value={draft.scope} onChange={(event) => set('scope', event.target.value)}>
                  <option value="entity">{`${company.code} only`}</option>
                  <option value="all">All entities I may audit, and rows with no entity</option>
                </select>
              )}
            </FormField>
            <ActorField value={draft.user} onChange={(value) => set('user', value)} error={problems.user} />
            <FormField id={`${base}-action`} label="Action" required={false} hint="The exact action name, for example period.closed.">
              {(props) => <input {...props} type="text" className="field" maxLength={60} value={draft.action} onChange={(event) => set('action', event.target.value)} />}
            </FormField>
            <FormField id={`${base}-type`} label="Entity type" required={false} hint="The exact record type, for example financial_period or journal_header.">
              {(props) => <input {...props} type="text" className="field" maxLength={60} value={draft.entityType} onChange={(event) => set('entityType', event.target.value)} />}
            </FormField>
            <FormField id={`${base}-id`} label="Record id" required={false} hint="With an entity type, shows that one record's trail, oldest first.">
              {(props) => <input {...props} type="text" className="field" maxLength={60} value={draft.entityId} onChange={(event) => set('entityId', event.target.value)} />}
            </FormField>
            <div className="grid grid-cols-2 gap-3">
              <FormField id={`${base}-from`} label="From date" required={false}>
                {(props) => <input {...props} type="date" className="field" value={draft.from} onChange={(event) => set('from', event.target.value)} />}
              </FormField>
              <FormField id={`${base}-to`} label="To date" required={false} error={problems.to}>
                {(props) => <input {...props} type="date" className="field" value={draft.to} onChange={(event) => set('to', event.target.value)} />}
              </FormField>
            </div>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <button type="submit" className="btn-primary">
              Apply filters
            </button>
            <button type="button" className="btn-secondary" onClick={reset}>
              Clear filters
            </button>
          </div>
        </form>

        {trail ? (
          <section aria-labelledby={`${base}-trail`} className="space-y-3">
            <h2 id={`${base}-trail`} data-testid="trail-heading">
              {`Trail of ${applied.entityType.trim()} ${applied.entityId.trim()}`}
            </h2>
            <Note tone="info">The trail shows every row for this one record. The actor, action and date filters do not apply to it; the entity filter does.</Note>
            <div className="flex flex-wrap items-center gap-2">
              <button type="button" className="btn-secondary" onClick={() => apply({ ...applied, entityType: '', entityId: '' })}>
                Back to the whole log
              </button>
              {can(P_AUDIT_EXPORT) ? <ExportLink filters={filters} /> : null}
            </div>
            <TrailList entityType={applied.entityType.trim()} entityId={applied.entityId.trim()} companyId={filters.company_id} />
          </section>
        ) : (
          <section aria-labelledby={`${base}-rows`} className="space-y-3">
            <h2 id={`${base}-rows`}>Audit rows</h2>
            <LogList filters={filters} offset={offset} onPage={setOffset} onTrail={showTrail} />
          </section>
        )}
      </div>
    </RequirePermission>
  )
}
