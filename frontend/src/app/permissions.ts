import type { Company, Me } from '../types/api'
import { useEntity } from './entity-context'
import { useMe } from './session-context'

/** Permission codes `me` holds in `company`. Empty when there is no company or the server sent no entry (fail closed). */
export function permissionsIn(me: Me, company: Pick<Company, 'id'> | null): string[] {
  if (!company) return []
  return me.permissions_by_company?.[String(company.id)] ?? []
}

/** True when `me` holds `permission` in `company`. Never true for the group view (no company). */
export function canIn(me: Me, company: Pick<Company, 'id'> | null, permission: string): boolean {
  return permissionsIn(me, company).includes(permission)
}

/**
 * `can(permission)` for the SELECTED entity. Permissions are judged per company: holding a permission in
 * MCUK says nothing about MIEG. In the group view nothing is allowed (the pages ask for an entity first).
 */
export function useCan(): (permission: string) => boolean {
  const me = useMe()
  const { company } = useEntity()
  return (permission) => canIn(me, company, permission)
}
