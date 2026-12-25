import type { ReactNode } from 'react'
import { useCan } from '../app/permissions'
import { useMe } from '../app/session-context'
import { RestrictedState } from './DataState'

interface RequirePermissionProps {
  /** One permission code, or several where holding any one is enough. */
  permission: string | string[]
  what: string
  /**
   * `entity` (default): judged in the selected entity (`permissions_by_company`).
   * `global`: judged on the caller's overall permission list, for system-wide areas such as Administration.
   */
  scope?: 'entity' | 'global'
  children: ReactNode
}

/** Renders the restricted state, and never fires the child's requests, when the caller lacks `permission`. */
export function RequirePermission({ permission, what, scope = 'entity', children }: RequirePermissionProps) {
  const me = useMe()
  const can = useCan()
  const codes = Array.isArray(permission) ? permission : [permission]
  const allowed = codes.some((code) => (scope === 'global' ? me.permissions.includes(code) : can(code)))
  if (!allowed) return <RestrictedState what={what} permission={codes.join(' or ')} />
  return <>{children}</>
}
