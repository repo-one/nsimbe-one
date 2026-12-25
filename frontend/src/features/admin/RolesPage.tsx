import { RequirePermission } from '../../components/RequirePermission'
import { EmptyState, ResourceView } from '../../components/DataState'
import { CheckIcon } from '../../components/icons'
import { PageHeader } from '../../components/PageHeader'
import { useAnnouncement } from '../../hooks/useAnnouncer'
import { useResource } from '../../hooks/useResource'
import { api } from '../../services/api'
import { plural } from '../../services/format'

function RolesData() {
  const resource = useResource('roles', (signal) => api.roles(signal))
  useAnnouncement(resource.status === 'success' ? `${plural(resource.data?.length ?? 0, 'role')} loaded` : null)
  return (
    <ResourceView resource={resource} what="roles">
      {(roles) =>
        roles.length === 0 ? (
          <EmptyState title="No roles are defined" />
        ) : (
          <div className="space-y-2">
            <p role="status" className="meta">
              {plural(roles.length, 'role')}
            </p>
            <div className="table-region" role="region" aria-label="Roles" tabIndex={0}>
              <table className="table">
                <caption className="sr-only">Roles, their permissions and assigned users</caption>
                <thead>
                  <tr>
                    <th scope="col">Role</th>
                    <th scope="col">Description</th>
                    <th scope="col">Permissions</th>
                    <th scope="col">Users</th>
                    <th scope="col">Group scope</th>
                  </tr>
                </thead>
                <tbody>
                  {roles.map((role) => (
                    <tr key={role.code}>
                      <th scope="row" className="sticky-col">
                        {role.name}
                        <span className="code meta block font-normal">{role.code}</span>
                      </th>
                      <td className="max-w-md">{role.description}</td>
                      <td>
                        {role.permissions.length > 0 ? (
                          <ul className="space-y-0.5">
                            {role.permissions.map((permission) => (
                              <li key={permission} className="code">
                                {permission}
                              </li>
                            ))}
                          </ul>
                        ) : (
                          <span className="meta">None</span>
                        )}
                      </td>
                      <td className="num">{role.user_count}</td>
                      <td>
                        {role.allows_group_scope ? (
                          <span className="inline-flex items-center gap-1">
                            <CheckIcon />
                            Allowed
                          </span>
                        ) : (
                          <span className="meta">Not allowed</span>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )
      }
    </ResourceView>
  )
}

export function RolesPage() {
  return (
    <>
      <PageHeader title="Roles">What each role may do, how many users hold it, and whether it can be assigned at group scope.</PageHeader>
      <RequirePermission permission="roles.read" what="roles" scope="global">
        <RolesData />
      </RequirePermission>
    </>
  )
}
