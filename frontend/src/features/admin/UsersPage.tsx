import { useId, useMemo, useState } from 'react'
import { useEntity } from '../../app/entity-context'
import { EmptyState, ResourceView } from '../../components/DataState'
import { PageHeader } from '../../components/PageHeader'
import { RequirePermission } from '../../components/RequirePermission'
import { SortHeader } from '../../components/SortHeader'
import { useAnnouncement } from '../../hooks/useAnnouncer'
import { useResource } from '../../hooks/useResource'
import { sortRows, useSort } from '../../hooks/useSort'
import { api } from '../../services/api'
import { formatTimestamp, plural } from '../../services/format'
import type { UserSummary } from '../../types/api'

const PAGE_SIZE = 25
const GROUP_SCOPE = 'GROUP'

type SortKey = 'name' | 'username' | 'jobTitle' | 'home' | 'department' | 'lastLogin'

const SORT_VALUE: Record<SortKey, (user: UserSummary) => string> = {
  name: (user) => user.full_name,
  username: (user) => user.username,
  jobTitle: (user) => user.job_title,
  home: (user) => user.home_company.code,
  department: (user) => user.department.name,
  lastLogin: (user) => user.last_login_at ?? '',
}

function matchesQuery(user: UserSummary, query: string): boolean {
  const needle = query.trim().toLowerCase()
  if (needle === '') return true
  return [user.full_name, user.username, user.email, user.job_title, user.department.name]
    .join(' ')
    .toLowerCase()
    .includes(needle)
}

function inEntity(user: UserSummary, entity: string): boolean {
  if (entity === '') return true
  if (entity === GROUP_SCOPE) return user.roles.some((role) => role.company_code === null)
  return user.home_company.code === entity || user.roles.some((role) => role.company_code === entity)
}

function UsersTable({ users }: { users: UserSummary[] }) {
  const { companies } = useEntity()
  const searchId = useId()
  const entityId = useId()
  const roleId = useId()
  const [query, setQuery] = useState('')
  const [entity, setEntity] = useState('')
  const [role, setRole] = useState('')
  const [page, setPage] = useState(1)
  const sort = useSort<SortKey>('name')

  const roleNames = useMemo(
    () => Array.from(new Set(users.flatMap((user) => user.roles.map((entry) => entry.role_name)))).sort(),
    [users],
  )
  const hasGroupRoles = users.some((user) => user.roles.some((entry) => entry.company_code === null))

  const filtered = useMemo(() => {
    const rows = users.filter(
      (user) => matchesQuery(user, query) && inEntity(user, entity) && (role === '' || user.roles.some((entry) => entry.role_name === role)),
    )
    return sortRows(rows, SORT_VALUE[sort.key], sort.direction)
  }, [users, query, entity, role, sort.key, sort.direction])

  const pageCount = Math.max(1, Math.ceil(filtered.length / PAGE_SIZE))
  const currentPage = Math.min(page, pageCount)
  const start = (currentPage - 1) * PAGE_SIZE
  const pageRows = filtered.slice(start, start + PAGE_SIZE)
  const filtering = query.trim() !== '' || entity !== '' || role !== ''

  const sortWithReset = {
    ...sort,
    toggle: (key: SortKey) => {
      sort.toggle(key)
      setPage(1)
    },
  }

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-end gap-3">
        <div className="min-w-[min(12rem,100%)] flex-1 md:max-w-xs">
          <label htmlFor={searchId} className="label">
            Search users
          </label>
          <input
            id={searchId}
            type="search"
            className="field"
            autoComplete="off"
            value={query}
            onChange={(event) => {
              setQuery(event.target.value)
              setPage(1)
            }}
          />
        </div>
        <div className="min-w-[min(11rem,100%)]">
          <label htmlFor={entityId} className="label">
            Entity
          </label>
          <select
            id={entityId}
            className="field"
            value={entity}
            onChange={(event) => {
              setEntity(event.target.value)
              setPage(1)
            }}
          >
            <option value="">All entities</option>
            {companies.map((company) => (
              <option key={company.id} value={company.code}>
                {company.code} - {company.short_name}
              </option>
            ))}
            {hasGroupRoles ? <option value={GROUP_SCOPE}>Group scope</option> : null}
          </select>
        </div>
        <div className="min-w-[min(14rem,100%)]">
          <label htmlFor={roleId} className="label">
            Role
          </label>
          <select
            id={roleId}
            className="field"
            value={role}
            onChange={(event) => {
              setRole(event.target.value)
              setPage(1)
            }}
          >
            <option value="">All roles</option>
            {roleNames.map((name) => (
              <option key={name} value={name}>
                {name}
              </option>
            ))}
          </select>
        </div>
        {filtering ? (
          <button
            type="button"
            className="btn-quiet"
            onClick={() => {
              setQuery('')
              setEntity('')
              setRole('')
              setPage(1)
            }}
          >
            Clear filters
          </button>
        ) : null}
      </div>

      <p role="status" className="meta">
        {filtered.length === 0
          ? `Showing 0 of ${plural(users.length, 'user')}`
          : `Showing ${start + 1} to ${start + pageRows.length} of ${plural(filtered.length, 'user')}${filtering ? ` (${users.length} in total)` : ''}`}
      </p>

      {filtered.length === 0 ? (
        <EmptyState title="No users match these filters">Clear the search or choose another entity or role.</EmptyState>
      ) : (
        <div className="table-region" role="region" aria-label="Users" tabIndex={0}>
          <table className="table">
            <caption className="sr-only">User accounts with home entity, department, roles and last sign in</caption>
            <thead>
              <tr>
                <SortHeader label="Name" column="name" sort={sortWithReset} />
                <SortHeader label="Username" column="username" sort={sortWithReset} />
                <SortHeader label="Job title" column="jobTitle" sort={sortWithReset} />
                <SortHeader label="Home entity" column="home" sort={sortWithReset} />
                <SortHeader label="Department" column="department" sort={sortWithReset} />
                <th scope="col">Roles</th>
                <SortHeader label="Last sign in" column="lastLogin" sort={sortWithReset} />
              </tr>
            </thead>
            <tbody>
              {pageRows.map((user) => (
                <tr key={user.id}>
                  <th scope="row" className="sticky-col">
                    {user.full_name}
                    {user.is_active ? null : <span className="meta font-normal"> (inactive)</span>}
                  </th>
                  <td className="code">{user.username}</td>
                  <td>{user.job_title}</td>
                  <td className="code">{user.home_company.code}</td>
                  <td>{user.department.name}</td>
                  <td>
                    <ul className="space-y-0.5">
                      {user.roles.map((entry) => (
                        <li key={`${entry.role_code}-${entry.company_code ?? 'group'}`}>
                          {entry.role_name}{' '}
                          <span className="meta">({entry.company_code ?? 'group scope'})</span>
                        </li>
                      ))}
                    </ul>
                  </td>
                  <td className="num whitespace-nowrap">
                    {user.last_login_at ? formatTimestamp(user.last_login_at) : <span className="meta">Never signed in</span>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {pageCount > 1 ? (
        <nav aria-label="Pagination" className="flex items-center gap-3">
          <button type="button" className="btn-secondary" disabled={currentPage === 1} onClick={() => setPage(currentPage - 1)}>
            Previous page
          </button>
          <span className="meta num">
            Page {currentPage} of {pageCount}
          </span>
          <button type="button" className="btn-secondary" disabled={currentPage === pageCount} onClick={() => setPage(currentPage + 1)}>
            Next page
          </button>
        </nav>
      ) : null}
    </div>
  )
}

function UsersData() {
  const resource = useResource('users', (signal) => api.users(signal))
  useAnnouncement(resource.status === 'success' ? `${plural(resource.data?.length ?? 0, 'user')} loaded` : null)
  return (
    <ResourceView resource={resource} what="users">
      {(users) => (users.length === 0 ? <EmptyState title="No users are visible to your account" /> : <UsersTable users={users} />)}
    </ResourceView>
  )
}

export function UsersPage() {
  return (
    <>
      <PageHeader title="Users">Accounts you can see, with their home entity and roles. Users are shown 25 to a page.</PageHeader>
      <RequirePermission permission="users.read" what="user accounts" scope="global">
        <UsersData />
      </RequirePermission>
    </>
  )
}
