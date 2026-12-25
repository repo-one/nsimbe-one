import { useId, useMemo, useState, type FormEvent, type ReactNode } from 'react'
import { useSearchParams } from 'react-router'
import { EmptyState, ResourceView } from '../../components/DataState'
import { SortHeader } from '../../components/SortHeader'
import { useAnnouncement } from '../../hooks/useAnnouncer'
import { useIsNarrow } from '../../hooks/useIsNarrow'
import { useResource } from '../../hooks/useResource'
import { sortRows, useSort } from '../../hooks/useSort'
import type { ListParams } from '../../services/apApi'
import type { Page } from '../../types/ap'
import { PAGE_SIZE, totalsByCurrency, useCompany } from './documentCommon'
import { Amount, Pager } from './DocumentUi'

export interface Column<T> {
  key: string
  header: string
  align?: 'right'
  /** Makes the column sortable (within the loaded page: the API orders by newest document date). */
  sort?: (row: T) => string | number
  cell: (row: T) => ReactNode
  /** The row's identity (a link to its page). It is the row header, and the title of the card on small screens. */
  rowHeader?: boolean
}

export interface TotalLine<T> {
  label: string
  read: (row: T) => { currency: string; minor: number }
}

interface DocumentListProps<T> {
  /** Plural noun: "supplier invoices". */
  what: string
  statuses?: { value: string; label: string }[]
  statusLabel?: string
  load: (params: ListParams, signal: AbortSignal) => Promise<Page<T>>
  /** Extra key for the loaded data (a counterparty filter), so a change reloads. */
  loadKey?: string
  columns: Column<T>[]
  rowKey: (row: T) => number
  /** Totals of the rows shown, one line each, grouped by currency. */
  totals?: TotalLine<T>[]
  /** Shown under the empty heading when nothing exists yet. */
  emptyHint: string
  searchHint?: string
}

function SearchForm({
  what,
  search,
  status,
  statuses,
  statusLabel,
  searchHint,
  onApply,
}: {
  what: string
  search: string
  status: string
  statuses?: { value: string; label: string }[]
  statusLabel: string
  searchHint: string
  onApply: (search: string, status: string) => void
}) {
  const searchId = useId()
  const statusId = useId()
  const [draft, setDraft] = useState(search)
  function submit(event: FormEvent) {
    event.preventDefault()
    onApply(draft.trim(), status)
  }
  const filtered = search !== '' || status !== ''
  return (
    <form role="search" aria-label={`Search ${what}`} onSubmit={submit} className="flex flex-wrap items-end gap-3">
      <div className="min-w-48 flex-1 md:max-w-sm">
        <label htmlFor={searchId} className="label">
          Search
        </label>
        <input id={searchId} type="search" className="field" value={draft} maxLength={100} onChange={(event) => setDraft(event.target.value)} />
        <p className="meta mt-1">{searchHint}</p>
      </div>
      {statuses ? (
        <div>
          <label htmlFor={statusId} className="label">
            {statusLabel}
          </label>
          <select id={statusId} className="field w-52" value={status} onChange={(event) => onApply(draft.trim(), event.target.value)}>
            <option value="">All</option>
            {statuses.map((item) => (
              <option key={item.value} value={item.value}>
                {item.label}
              </option>
            ))}
          </select>
        </div>
      ) : null}
      <button type="submit" className="btn-secondary">
        Search
      </button>
      {filtered ? (
        <button type="button" className="btn-quiet" onClick={() => onApply('', '')}>
          Clear search and filters
        </button>
      ) : null}
    </form>
  )
}

function ListBody<T>({
  page,
  props,
  offset,
  filtered,
  entity,
  onPage,
}: {
  page: Page<T>
  props: DocumentListProps<T>
  offset: number
  filtered: boolean
  entity: string
  onPage: (offset: number) => void
}) {
  const { what, columns, rowKey, totals, emptyHint } = props
  const sort = useSort<string>('')
  const narrow = useIsNarrow()
  const active = columns.find((column) => column.key === sort.key)
  const rows = useMemo(
    () => (active?.sort ? sortRows(page.items, active.sort, sort.direction) : page.items),
    [page.items, active, sort.direction],
  )
  const summary = page.total === 0 ? `No ${what} found.` : `Showing ${offset + 1} to ${offset + rows.length} of ${page.total} ${what}.`
  useAnnouncement(summary)

  if (page.total === 0) {
    return (
      <EmptyState title={filtered ? `No ${what} match this search` : `No ${what} in ${entity} yet`}>
        {filtered ? 'Change the search or the filter, or clear them to see everything.' : emptyHint}
      </EmptyState>
    )
  }
  const titleColumn = columns.find((column) => column.rowHeader) ?? columns[0]
  return (
    <div className="space-y-3">
      {narrow ? (
        <ul className="space-y-2" aria-label={`${entity} ${what}`}>
          {rows.map((row) => (
            <li key={rowKey(row)} className="panel p-3" data-testid="list-card">
              <p className="font-semibold">{titleColumn?.cell(row)}</p>
              <dl className="mt-2 grid grid-cols-[max-content_1fr] gap-x-3 gap-y-1">
                {columns
                  .filter((column) => column !== titleColumn)
                  .map((column) => (
                    <div key={column.key} className="contents">
                      <dt className="meta">{column.header}</dt>
                      <dd className={column.align === 'right' ? 'text-right' : undefined}>{column.cell(row)}</dd>
                    </div>
                  ))}
              </dl>
            </li>
          ))}
        </ul>
      ) : (
        <div className="table-region" role="region" aria-label={`${entity} ${what}`} tabIndex={0}>
          <table className="table">
            <caption className="sr-only">{`${entity} ${what}, newest document date first${active ? ', then sorted within this page' : ''}`}</caption>
            <thead>
              <tr>
                {columns.map((column) =>
                  column.sort ? (
                    <SortHeader key={column.key} label={column.header} column={column.key} sort={sort} />
                  ) : (
                    <th key={column.key} scope="col" className={column.align === 'right' ? 'text-right' : undefined}>
                      {column.header}
                    </th>
                  ),
                )}
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => (
                <tr key={rowKey(row)}>
                  {columns.map((column) =>
                    column === titleColumn ? (
                      <th key={column.key} scope="row" className="sticky-col">
                        {column.cell(row)}
                      </th>
                    ) : (
                      <td key={column.key} className={column.align === 'right' ? 'text-right' : undefined}>
                        {column.cell(row)}
                      </td>
                    ),
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {totals && totals.length > 0 ? (
        <section aria-label="Totals of the rows shown" className="panel p-3" data-testid="visible-totals">
          <h2 className="text-base">Totals of the {rows.length} rows shown</h2>
          <dl className="mt-2 grid gap-x-6 gap-y-1 sm:grid-cols-[max-content_1fr]">
            {totals.map((line) => (
              <div key={line.label} className="contents">
                <dt className="meta">{line.label}</dt>
                <dd className="flex flex-wrap gap-x-4 font-medium">
                  {totalsByCurrency(rows, line.read).map((sum) => (
                    <span key={sum.currency} data-testid={`total-${sum.currency}`}>
                      <Amount minor={sum.minor} code={sum.currency} />
                    </span>
                  ))}
                </dd>
              </div>
            ))}
          </dl>
          <p className="meta mt-1">Amounts in different currencies are never added together.</p>
        </section>
      ) : null}
      <Pager total={page.total} offset={offset} limit={PAGE_SIZE} shown={rows.length} what={what} onPage={onPage} />
    </div>
  )
}

/**
 * A document list: search, status filter, server pagination (`limit`/`offset`/`total`), sort within the page, totals
 * of the visible rows by currency, and cards instead of a table below 768 px. Filters live in the URL, so a link such as
 * `?search=PAY-UK-3310` always shows what it says.
 */
export function DocumentList<T>(props: DocumentListProps<T>) {
  const company = useCompany()
  const [params, setParams] = useSearchParams()
  const search = params.get('search') ?? ''
  const status = params.get('status') ?? ''
  const offset = Math.max(0, Number(params.get('offset') ?? '0') || 0)

  function update(changes: Record<string, string | null>) {
    setParams((previous) => {
      const next = new URLSearchParams(previous)
      for (const [key, value] of Object.entries(changes)) {
        if (value === null || value === '') next.delete(key)
        else next.set(key, value)
      }
      return next
    })
  }

  const resource = useResource(`list:${props.what}:${company.id}:${props.loadKey ?? ''}:${search}:${status}:${offset}`, (signal) =>
    props.load({ companyId: company.id, status: status || undefined, search: search || undefined, limit: PAGE_SIZE, offset }, signal),
  )

  return (
    <div className="space-y-3">
      <SearchForm
        key={search}
        what={props.what}
        search={search}
        status={status}
        statuses={props.statuses}
        statusLabel={props.statusLabel ?? 'Status'}
        searchHint={props.searchHint ?? 'Number, party code or name.'}
        onApply={(nextSearch, nextStatus) => update({ search: nextSearch, status: nextStatus, offset: null })}
      />
      <ResourceView resource={resource} what={props.what}>
        {(page) => (
          <ListBody
            page={page}
            props={props}
            offset={offset}
            filtered={search !== '' || status !== ''}
            entity={company.code}
            onPage={(next) => update({ offset: next === 0 ? null : String(next) })}
          />
        )}
      </ResourceView>
    </div>
  )
}
