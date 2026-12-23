import { createContext, useContext } from 'react'
import type { Me } from '../types/api'

export type SessionStatus = 'loading' | 'anonymous' | 'authenticated' | 'error'

export interface Session {
  status: SessionStatus
  me: Me | null
  /** Set when the session check itself failed (network or server error), as opposed to "not signed in". */
  message: string | null
  /** True after an explicit sign out, so /login is not given a ?next= to come back to. */
  signedOut: boolean
  signIn: (username: string, password: string) => Promise<void>
  signOut: () => Promise<void>
  retry: () => void
}

export const SessionContext = createContext<Session | null>(null)

export function useSession(): Session {
  const session = useContext(SessionContext)
  if (!session) throw new Error('useSession must be used inside SessionProvider')
  return session
}

/** For screens that only render when signed in. */
export function useMe(): Me {
  const { me } = useSession()
  if (!me) throw new Error('useMe called while not signed in')
  return me
}
