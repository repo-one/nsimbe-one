import { createContext, useContext } from 'react'
import type { Company } from '../types/api'

export const GROUP = 'GROUP'

export interface EntityContextValue {
  /** Entity code (e.g. "MCUK") or "GROUP". Held in the URL query ?entity=. */
  selection: string
  /** The selected legal entity; null in the group view. */
  company: Company | null
  isGroup: boolean
  companies: Company[]
  select: (selection: string) => void
  /** Set when the entity in the URL was unknown or not accessible and we fell back. */
  notice: string | null
}

export const EntityContext = createContext<EntityContextValue | null>(null)

export function useEntity(): EntityContextValue {
  const value = useContext(EntityContext)
  if (!value) throw new Error('useEntity must be used inside EntityProvider')
  return value
}

/** Returns a function that appends the current entity to an in-app path, so context survives navigation. */
export function useEntityPath(): (path: string) => string {
  const value = useContext(EntityContext)
  return (path: string) => (value && value.selection !== '' ? `${path}?entity=${encodeURIComponent(value.selection)}` : path)
}
