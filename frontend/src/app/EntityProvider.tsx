import { useEffect, useMemo, type ReactNode } from 'react'
import { useLocation, useSearchParams } from 'react-router'
import type { Company } from '../types/api'
import { EntityContext, GROUP, type EntityContextValue } from './entity-context'
import { useMe } from './session-context'

const STORAGE_KEY = 'nsimbe.entity'

function readStored(): string | null {
  try {
    return window.localStorage.getItem(STORAGE_KEY)
  } catch {
    return null
  }
}

function writeStored(value: string): void {
  try {
    window.localStorage.setItem(STORAGE_KEY, value)
  } catch {
    // Storage can be unavailable (private mode); the URL still holds the selection.
  }
}

interface RejectedEntityState {
  rejectedEntity?: string
}

/**
 * Owns the selected entity. The URL query is the source of truth; localStorage mirrors it
 * so a fresh visit to "/" reopens the last entity. While `companies` is empty (loading, failed or
 * none accessible) the selection is empty and nothing is written to the URL or storage.
 */
export function EntityProvider({ companies, children }: { companies: Company[]; children: ReactNode }) {
  const me = useMe()
  const [params, setParams] = useSearchParams()
  const location = useLocation()

  const isValid = (code: string | null): code is string =>
    code !== null && (code === GROUP ? me.has_group_scope : companies.some((company) => company.code === code))

  const requested = params.get('entity')
  const stored = readStored()
  const firstEntity = companies[0]?.code ?? ''
  const selection = isValid(requested) ? requested : requested === null && isValid(stored) ? stored : firstEntity

  // Keep URL and storage in step with the resolved selection.
  useEffect(() => {
    if (selection === '') return
    writeStored(selection)
    if (params.get('entity') === selection) return
    const rejected = params.get('entity')
    const state: RejectedEntityState | undefined = rejected !== null ? { rejectedEntity: rejected } : undefined
    setParams(
      (previous) => {
        const next = new URLSearchParams(previous)
        next.set('entity', selection)
        return next
      },
      { replace: true, state },
    )
  }, [selection, params, setParams])

  const rejected = (location.state as RejectedEntityState | null)?.rejectedEntity
  const notice = rejected
    ? `"${rejected}" is not an entity you can open. Showing ${selection === GROUP ? 'the group view' : selection} instead.`
    : null

  const value = useMemo<EntityContextValue>(
    () => ({
      selection,
      company: companies.find((company) => company.code === selection) ?? null,
      isGroup: selection === GROUP,
      companies,
      notice,
      select: (next: string) =>
        setParams((previous) => {
          const updated = new URLSearchParams(previous)
          updated.set('entity', next)
          return updated
        }),
    }),
    [selection, companies, notice, setParams],
  )

  return <EntityContext value={value}>{children}</EntityContext>
}
