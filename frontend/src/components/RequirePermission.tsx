import type { ReactNode } from 'react'
import { useMe } from '../app/session-context'
import { RestrictedState } from './DataState'

/** Renders the restricted state, and never fires the child's requests, when the caller lacks `permission`. */
export function RequirePermission({
  permission,
  what,
  children,
}: {
  permission: string
  what: string
  children: ReactNode
}) {
  const me = useMe()
  if (!me.permissions.includes(permission)) return <RestrictedState what={what} permission={permission} />
  return <>{children}</>
}
