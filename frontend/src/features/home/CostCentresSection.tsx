import { useId, useMemo, useState } from 'react'
import { EmptyState, ResourceView } from '../../components/DataState'
import { SortHeader } from '../../components/SortHeader'
import { useAnnouncement } from '../../hooks/useAnnouncer'
import { useResource } from '../../hooks/useResource'
import { sortRows, useSort } from '../../hooks/useSort'
import { api } from '../../services/api'
import { plural } from '../../services/format'
import type { Company, CostCentre } from '../../types/api'

type SortKey = 'code' | 'name' | 'department' | 'owner'

const SORT_VALUE: Record<SortKey, (row: CostCentre) => string> = {
  code: (row) => row.code,
  name: (row) => row.name,
  department: (row) => row.department.name,
  owner: (row) => row.owner?.full_name ?? '',
}

function matches(row: CostCentre, query: string): boolean {
  const needle = query.trim().toLowerCase()
  if (needle === '') return true
  return [row.code, row.name, row.department.name, row.department.code, row.owner?.full_name ?? '']
    .join(' ')
    .toLowerCase()
    .includes(needle)
}

function OwnerCell({ owner }: { owner: CostCentre['owner'] }) {
  if (!owner) return <span className="meta">No owner assigned</span>
  return (
    <>
      {owner.full_name}
      <span className="meta block">{owner.job_title}</span>
    </>
  )
}

function CostCentresTable({ rows, company }: { rows: CostCentre[]; company: Company }) {
  const searchId = useId()
  const departmentId = useId()
  const [query, setQuery] = useState('')
  const [department, setDepartment] = useState('')
  const [grouped, setGrouped] = useState(true)
  const sort = useSort<SortKey>('code')

  const departments = useMemo(() => {
    const byCode = new Map<string, string>()
    for (const row of rows) byCode.set(row.department.code, row.department.name)
    return Array.from(byCode, ([code, name]) => ({ code, name })).sort((a, b) => a.name.localeCompare(b.name))
  }, [rows])

  const visible = useMemo(() => {
    const filtered = rows.filter((row) => (department === '' || row.department.code === department) && matches(row, query))
    return sortRows(filtered, SORT_VALUE[sort.key], sort.direction)
  }, [rows, department, query, sort.key, sort.direction])

  const groups = useMemo(() => {
    const byDepartment = new Map<string, { name: string; code: string; rows: CostCentre[] }>()
    for (const row of visible) {
      const entry = byDepartment.get(row.department.code) ?? { name: row.department.name, code: row.department.code, rows: [] }
      entry.rows.push(row)
      byDepartment.set(row.department.code, entry)
    }
    return Array.from(byDepartment.values()).sort((a, b) => a.name.localeCompare(b.name))
  }, [visible])

  const filtering = query.trim() !== '' || department !== ''
  const columns = grouped ? 3 : 4

  function renderRow(row: CostCentre) {
    return (
      <tr key={row.id}>
        <th scope="row" className="code sticky-col">
          {row.code}
        </th>
        <td>
          {row.name}
          {row.is_active ? null : <span className="meta"> (inactive)</span>}
        </td>
        {grouped ? null : <td>{row.department.name}</td>}
        <td>
          <OwnerCell owner={row.owner} />
        </td>
      </tr>
    )
  }

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-end gap-3">
        <div className="min-w-[min(12rem,100%)] flex-1 md:max-w-xs">
          <label htmlFor={searchId} className="label">
            Search cost centres
          </label>
          <input
            id={searchId}
            type="search"
            className="field"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            autoComplete="off"
          />
        </div>
        <div className="min-w-[min(12rem,100%)]">
          <label htmlFor={departmentId} className="label">
            Department
          </label>
          <select id={departmentId} className="field" value={department} onChange={(event) => setDepartment(event.target.value)}>
            <option value="">All departments</option>
            {departments.map((entry) => (
              <option key={entry.code} value={entry.code}>
                {entry.name}
              </option>
            ))}
          </select>
        </div>
        <label className="flex min-h-8 items-center gap-2 text-sm max-md:min-h-11">
          <input type="checkbox" className="size-4" checked={grouped} onChange={(event) => setGrouped(event.target.checked)} />
          Group by department
        </label>
        {filtering ? (
          <button
            type="button"
            className="btn-quiet"
            onClick={() => {
              setQuery('')
              setDepartment('')
            }}
          >
            Clear filters
          </button>
        ) : null}
      </div>

      <p role="status" className="meta">
        {`Showing ${visible.length} of ${plural(rows.length, 'cost centre')}`}
      </p>

      {visible.length === 0 ? (
        <EmptyState title="No cost centres match these filters">Clear the search or choose another department.</EmptyState>
      ) : (
        <div className="table-region" role="region" aria-label={`${company.code} cost centres`} tabIndex={0}>
          <table className="table">
            <caption className="sr-only">{`${company.code} cost centres with budget owner`}</caption>
            <thead>
              <tr>
                <SortHeader label="Code" column="code" sort={sort} />
                <SortHeader label="Name" column="name" sort={sort} />
                {grouped ? null : <SortHeader label="Department" column="department" sort={sort} />}
                <SortHeader label="Owner" column="owner" sort={sort} />
              </tr>
            </thead>
            {grouped ? (
              groups.map((group) => (
                <tbody key={group.code}>
                  <tr>
                    <th scope="rowgroup" colSpan={columns}>
                      {group.name} <span className="code font-normal">({group.code})</span>
                      <span className="meta ml-2 font-normal">{plural(group.rows.length, 'cost centre')}</span>
                    </th>
                  </tr>
                  {group.rows.map(renderRow)}
                </tbody>
              ))
            ) : (
              <tbody>{visible.map(renderRow)}</tbody>
            )}
          </table>
        </div>
      )}
    </div>
  )
}

export function CostCentresSection({ company }: { company: Company }) {
  const resource = useResource(`cost-centres:${company.id}`, (signal) => api.costCentres(company.id, signal))
  useAnnouncement(resource.status === 'success' ? `${plural(resource.data?.length ?? 0, 'cost centre')} loaded` : null)
  return (
    <section aria-labelledby="cost-centres" className="space-y-3">
      <h2 id="cost-centres">Cost centres</h2>
      <ResourceView resource={resource} what="cost centres">
        {(rows) =>
          rows.length === 0 ? (
            <EmptyState title="No cost centres are defined for this entity" />
          ) : (
            <CostCentresTable rows={rows} company={company} />
          )
        }
      </ResourceView>
    </section>
  )
}
