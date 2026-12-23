import { useCallback, useEffect, useRef, useState } from 'react'
import { ApiError } from '../services/api'

export type ResourceStatus = 'loading' | 'success' | 'error' | 'restricted'

export interface Resource<T> {
  status: ResourceStatus
  data: T | undefined
  message: string | undefined
  /** Refetches for real: starts a new request and shows the loading state again. */
  retry: () => void
}

interface Settled<T> {
  token: string
  status: 'success' | 'error' | 'restricted'
  data?: T
  message?: string
}

/**
 * Loads one resource. `key` identifies what is being loaded; when it changes the old
 * response is discarded (an older response can never replace a newer selection).
 */
export function useResource<T>(key: string, load: (signal: AbortSignal) => Promise<T>): Resource<T> {
  const [attempt, setAttempt] = useState(0)
  const [settled, setSettled] = useState<Settled<T> | null>(null)
  const loadRef = useRef(load)
  const token = `${key}#${attempt}`

  useEffect(() => {
    loadRef.current = load
  })

  useEffect(() => {
    const controller = new AbortController()
    loadRef.current(controller.signal).then(
      (data) => {
        if (!controller.signal.aborted) setSettled({ token, status: 'success', data })
      },
      (error: unknown) => {
        if (controller.signal.aborted) return
        if (error instanceof ApiError && error.status === 403) {
          setSettled({ token, status: 'restricted', message: error.message })
        } else {
          const message = error instanceof Error ? error.message : 'Something went wrong while loading this data.'
          setSettled({ token, status: 'error', message })
        }
      },
    )
    return () => controller.abort()
  }, [token])

  const retry = useCallback(() => setAttempt((value) => value + 1), [])
  const current = settled !== null && settled.token === token ? settled : null
  return { status: current?.status ?? 'loading', data: current?.data, message: current?.message, retry }
}
