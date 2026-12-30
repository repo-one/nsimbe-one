import { NavLink, Outlet } from 'react-router'
import { useEntityPath } from '../../app/entity-context'
import { useMe } from '../../app/session-context'
import { ShieldIcon } from '../../components/icons'

const SECTIONS = [
  { path: '/admin/users', label: 'Users', permission: 'users.read' },
  { path: '/admin/roles', label: 'Roles', permission: 'roles.read' },
  { path: '/admin/organisation', label: 'Organisation', permission: null },
  { path: '/admin/calendar', label: 'Calendar and currencies', permission: null },
  { path: '/admin/backups', label: 'Backups', permission: 'backups.read' },
] as const

export function AdminLayout() {
  const me = useMe()
  const withEntity = useEntityPath()
  return (
    <div className="space-y-4">
      <nav aria-label="Administration sections">
        <ul className="flex flex-wrap gap-x-1 border-b border-line">
          {SECTIONS.map((section) => {
            const restricted = section.permission !== null && !me.permissions.includes(section.permission)
            return (
              <li key={section.path}>
                <NavLink
                  to={withEntity(section.path)}
                  className={({ isActive }) =>
                    `-mb-px flex min-h-9 items-center gap-1.5 border-b-2 px-3 text-sm no-underline max-md:min-h-11 ${
                      isActive
                        ? 'border-accent-600 font-semibold text-ink-900'
                        : 'border-transparent text-ink-700 hover:border-line-strong'
                    }`
                  }
                >
                  {section.label}
                  {restricted ? (
                    <span className="meta inline-flex items-center gap-1">
                      <ShieldIcon />
                      Restricted
                    </span>
                  ) : null}
                </NavLink>
              </li>
            )
          })}
        </ul>
      </nav>
      <Outlet />
    </div>
  )
}
