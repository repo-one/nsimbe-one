import { useCallback, useEffect, useMemo, useState, type ReactNode } from 'react'
import { ApiError, api, setUnauthorizedHandler } from '../services/api'
import type { Me } from '../types/api'
import { SessionContext, type Session } from './session-context'

type State =
  | { status: 'loading' }
  | { status: 'anonymous'; signedOut: boolean }
  | { status: 'authenticated'; me: Me }
  | { status: 'error'; message: string }

export function SessionProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState<State>({ status: 'loading' })
  const [attempt, setAttempt] = useState(0)

  // Any 401 from any request ends the session in the UI; RequireAuth then redirects to /login.
  useEffect(() => {
    setUnauthorizedHandler(() => setState({ status: 'anonymous', signedOut: false }))
    return () => setUnauthorizedHandler(null)
  }, [])

  useEffect(() => {
    const controller = new AbortController()
    api.me(controller.signal).then(
      (me) => {
        if (!controller.signal.aborted) setState({ status: 'authenticated', me })
      },
      (error: unknown) => {
        if (controller.signal.aborted) return
        if (error instanceof ApiError && error.status === 401) {
          setState({ status: 'anonymous', signedOut: false })
        } else {
          setState({
            status: 'error',
            message: error instanceof Error ? error.message : 'Could not check your session.',
          })
        }
      },
    )
    return () => controller.abort()
  }, [attempt])

  const signIn = useCallback(async (username: string, password: string) => {
    const me = await api.login(username, password)
    setState({ status: 'authenticated', me })
  }, [])

  const signOut = useCallback(async () => {
    await api.logout()
    setState({ status: 'anonymous', signedOut: true })
  }, [])

  const retry = useCallback(() => {
    setState({ status: 'loading' })
    setAttempt((value) => value + 1)
  }, [])

  const value = useMemo<Session>(
    () => ({
      status: state.status,
      me: state.status === 'authenticated' ? state.me : null,
      message: state.status === 'error' ? state.message : null,
      signedOut: state.status === 'anonymous' && state.signedOut,
      signIn,
      signOut,
      retry,
    }),
    [state, signIn, signOut, retry],
  )

  return <SessionContext value={value}>{children}</SessionContext>
}
