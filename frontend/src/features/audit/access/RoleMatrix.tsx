import { useId, useMemo, useState } from 'react'
import { EmptyState, ResourceView } from '../../../components/DataState'
import { CheckIcon } from '../../../components/icons'
import { useIsNarrow } from '../../../hooks/useIsNarrow'
import { useResource } from '../../../hooks/useResource'
import { auditApi } from '../../../services/auditApi'
import type { AccessPermission, AccessRole } from '../../../types/audit'

function Cell({ granted }: { granted: boolean }) {
  return granted ? (
    <span className="relative inline-flex">
      <CheckIcon aria-hidden="true" />
      <span className="sr-only">Granted</span>
    </span>
  ) : (
    <span className="relative inline-flex">
      <span aria-hidden="true">-</span>
      <span className="sr-only">Not granted</span>
    </span>
  )
}

function Grid({ roles, permissions }: { roles: AccessRole[]; permissions: AccessPermission[] }) {
  const narrow = useIsNarrow()
  if (narrow) {
    return (
      <ul className="space-y-2" aria-label="Permissions and the roles that hold them" data-testid="role-matrix">
        {permissions.map((permission) => (
          <li key={permission.code} className="panel min-w-0 p-3" data-testid={`role-matrix-${permission.code}`}>
            <p className="code break-all font-semibold" style={{ whiteSpace: 'normal', overflowWrap: 'anywhere' }}>
              {permission.code}
            </p>
            <p className="meta">Module: {permission.module}</p>
            <p className="mt-1 break-words">{permission.roles.length === 0 ? 'No role holds it' : `Held by ${permission.roles.join(', ')}`}</p>
          </li>
        ))}
      </ul>
    )
  }
  return (
    <div className="table-region" role="region" aria-label="Role and permission matrix" tabIndex={0} data-testid="role-matrix">
      <table className="table">
        <caption className="sr-only">Which roles hold which permissions</caption>
        <thead>
          <tr>
            <th scope="col">Permission</th>
            {roles.map((role) => (
              <th key={role.code} scope="col" title={role.name}>
                <span className="relative">
                  {role.code}
                  <span className="sr-only"> ({role.name})</span>
                </span>
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {permissions.map((permission) => (
            <tr key={permission.code} data-testid={`role-matrix-${permission.code}`}>
              <th scope="row" className="sticky-col">
                <span className="code code-wrap">{permission.code}</span>
              </th>
              {roles.map((role) => (
                <td key={role.code} className="text-center">
                  <Cell granted={permission.roles.includes(role.code)} />
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

/** Role by permission matrix, read-only: filter by text or module. */
export function RoleMatrix() {
  const base = useId()
  const [text, setText] = useState('')
  const [module, setModule] = useState('')
  const resource = useResource('access-role-permissions', (signal) => auditApi.rolePermissions(signal))
  const modules = useMemo(() => Array.from(new Set((resource.data?.permissions ?? []).map((permission) => permission.module))).sort(), [resource.data])
  return (
    <ResourceView resource={resource} what="the role and permission matrix" rows={6}>
      {(matrix) => {
        const needle = text.trim().toLowerCase()
        const shown = matrix.permissions.filter((permission) => (module === '' || permission.module === module) && (needle === '' || permission.code.toLowerCase().includes(needle)))
        return (
          <div className="space-y-3">
            <div className="flex flex-wrap items-end gap-3">
              <div>
                <label htmlFor={`${base}-text`} className="label">
                  Filter permissions
                </label>
                <input id={`${base}-text`} type="search" className="field" value={text} onChange={(event) => setText(event.target.value)} />
              </div>
              <div>
                <label htmlFor={`${base}-module`} className="label">
                  Module
                </label>
                <select id={`${base}-module`} className="field" value={module} onChange={(event) => setModule(event.target.value)}>
                  <option value="">All modules</option>
                  {modules.map((name) => (
                    <option key={name} value={name}>
                      {name}
                    </option>
                  ))}
                </select>
              </div>
            </div>
            <p className="meta" data-testid="role-matrix-count">
              {shown.length} of {matrix.permissions.length} permissions, {matrix.roles.length} roles
            </p>
            {shown.length === 0 ? <EmptyState title="No permission matches">Change the filter to see more.</EmptyState> : <Grid roles={matrix.roles} permissions={shown} />}
            <details>
              <summary className="cursor-pointer">The roles</summary>
              <ul className="mt-2 grid gap-1 sm:grid-cols-2">
                {matrix.roles.map((role) => (
                  <li key={role.code}>
                    <span className="code code-wrap">{role.code}</span> {role.name}, {role.permissions.length} permissions
                  </li>
                ))}
              </ul>
            </details>
          </div>
        )
      }}
    </ResourceView>
  )
}
