import type { ReactNode } from 'react'
import { Navigate, useLocation } from 'react-router'
import { useSession } from './session-context'

export function RequireAuth({ children }: { children: ReactNode }) {
  const session = useSession()
  const location = useLocation()

  if (session.status === 'loading') {
    return (
      <main className="grid min-h-screen place-items-center p-6">
        <p role="status" className="meta">
          Checking your session
        </p>
      </main>
    )
  }
  if (session.status === 'error') {
    return (
      <main className="grid min-h-screen place-items-center p-6">
        <div role="alert" className="panel max-w-md border-danger-700 bg-danger-50 p-4 text-danger-700">
          <h1 className="text-lg">Could not check your session</h1>
          <p className="mt-1">{session.message}</p>
          <button type="button" className="btn-secondary mt-3" onClick={session.retry}>
            Retry
          </button>
        </div>
      </main>
    )
  }
  if (session.status === 'anonymous') {
    if (session.signedOut) return <Navigate to="/login" replace />
    const next = encodeURIComponent(`${location.pathname}${location.search}`)
    return <Navigate to={`/login?next=${next}`} replace />
  }
  return <>{children}</>
}
