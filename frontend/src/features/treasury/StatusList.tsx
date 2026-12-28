import { useId, type ReactNode } from 'react'
import { useSearchParams } from 'react-router'
import { EmptyState, ResourceView } from '../../components/DataState'
import { useAnnouncement } from '../../hooks/useAnnouncer'
import { useResource } from '../../hooks/useResource'
import { plural } from '../../services/format'
import type { Page } from '../../types/treasury'
import { Pager } from '../documents/DocumentUi'
import { PAGE_SIZE } from './treasuryCommon'

/** A server-paged list with a status filter held in the URL (`?status=`, `?offset=`). */
export function StatusList<T>({
  keyPrefix,
  what,
  singular,
  statuses,
  load,
  emptyText,
  children,
}: {
  keyPrefix: string
  /** Plural noun for messages, e.g. "revaluations". */
  what: string
  singular: string
  statuses: { value: string; label: string }[]
  load: (status: string | undefined, offset: number, signal: AbortSignal) => Promise<Page<T>>
  emptyText: string
  children: (items: T[]) => ReactNode
}) {
  const statusId = useId()
  const [params, setParams] = useSearchParams()
  const status = statuses.some((entry) => entry.value === params.get('status')) ? (params.get('status') as string) : undefined
  const offset = Math.max(0, Number(params.get('offset') ?? '0') || 0)
  const resource = useResource(`${keyPrefix}:${status ?? ''}:${offset}`, (signal) => load(status, offset, signal))
  const update = (changes: Record<string, string | null>) =>
    setParams((previous) => {
      const next = new URLSearchParams(previous)
      for (const [key, value] of Object.entries(changes)) {
        if (value === null || value === '') next.delete(key)
        else next.set(key, value)
      }
      return next
    })
  const summary = resource.data ? (resource.data.total === 0 ? `No ${what} found.` : `${plural(resource.data.total, singular)}.`) : null
  useAnnouncement(summary)
  return (
    <div className="space-y-3">
      {statuses.length > 0 ? (
        <div>
          <label htmlFor={statusId} className="label">
            Status
          </label>
          <select id={statusId} className="field w-64" value={status ?? ''} onChange={(event) => update({ status: event.target.value, offset: null })}>
            <option value="">All</option>
            {statuses.map((entry) => (
              <option key={entry.value} value={entry.value}>
                {entry.label}
              </option>
            ))}
          </select>
        </div>
      ) : null}
      <ResourceView resource={resource} what={what}>
        {(page) =>
          page.total === 0 ? (
            <EmptyState title={status ? `No ${what} with this status` : `No ${what} yet`}>{status ? 'Choose another status to see more.' : emptyText}</EmptyState>
          ) : (
            <div className="space-y-3">
              {children(page.items)}
              <Pager total={page.total} offset={offset} limit={PAGE_SIZE} shown={page.items.length} what={what} onPage={(next) => update({ offset: next === 0 ? null : String(next) })} />
            </div>
          )
        }
      </ResourceView>
    </div>
  )
}
