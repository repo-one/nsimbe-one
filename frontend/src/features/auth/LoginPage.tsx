import { useId, useRef, useState, type FormEvent } from 'react'
import { Navigate, useSearchParams } from 'react-router'
import { useSession } from '../../app/session-context'
import { AlertIcon } from '../../components/icons'
import { usePageTitle } from '../../hooks/usePageTitle'

/** Only same-site paths are accepted, so a crafted ?next= cannot send people elsewhere. */
function safeNext(value: string | null): string {
  return value && value.startsWith('/') && !value.startsWith('//') && !value.startsWith('/login') ? value : '/'
}

export function LoginPage() {
  usePageTitle('Sign in')
  const session = useSession()
  const [params] = useSearchParams()
  const next = safeNext(params.get('next'))
  const usernameId = useId()
  const passwordId = useId()
  const usernameErrorId = useId()
  const passwordErrorId = useId()
  const formErrorId = useId()

  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [pending, setPending] = useState(false)
  const [formError, setFormError] = useState<string | null>(null)
  const [missing, setMissing] = useState<{ username: boolean; password: boolean }>({ username: false, password: false })
  const usernameInput = useRef<HTMLInputElement>(null)
  const passwordInput = useRef<HTMLInputElement>(null)

  if (session.status === 'authenticated') return <Navigate to={next} replace />

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const trimmed = username.trim()
    const nextMissing = { username: trimmed === '', password: password === '' }
    setMissing(nextMissing)
    setFormError(null)
    if (nextMissing.username) return usernameInput.current?.focus()
    if (nextMissing.password) return passwordInput.current?.focus()

    setPending(true)
    try {
      // On success the session turns authenticated and the redirect to `next` renders above.
      await session.signIn(trimmed, password)
    } catch (error) {
      setFormError(error instanceof Error ? error.message : 'Sign in failed. Try again.')
      setPassword('')
      setPending(false)
      passwordInput.current?.focus()
    }
  }

  return (
    <main className="grid min-h-screen place-items-center px-3 py-8">
      <div className="w-full max-w-md">
        <p className="mb-3 rounded-md bg-ink-900 px-3 py-1 text-center text-[0.8125rem] font-medium text-white">
          Synthetic demonstration data
        </p>
        <div className="panel p-6 max-md:p-4">
          <h1>Sign in to Nsimbe One</h1>
          <p className="meta mt-1">Finance operations for Marrenby Construction Group.</p>

          <form onSubmit={onSubmit} noValidate className="mt-5 space-y-4" aria-describedby={formError ? formErrorId : undefined}>
            <p className="meta">Fields marked * are required.</p>

            {formError ? (
              <p id={formErrorId} role="alert" className="flex items-start gap-2 rounded-md border border-danger-700 bg-danger-50 p-3 text-danger-700">
                <AlertIcon className="mt-0.5 size-5" />
                {formError}
              </p>
            ) : null}

            <div>
              <label htmlFor={usernameId} className="label">
                Username <span aria-hidden="true">*</span>
              </label>
              <input
                ref={usernameInput}
                id={usernameId}
                name="username"
                type="text"
                autoComplete="username"
                autoCapitalize="none"
                spellCheck={false}
                className="field"
                value={username}
                onChange={(event) => setUsername(event.target.value)}
                aria-required="true"
                aria-invalid={missing.username}
                aria-describedby={missing.username ? usernameErrorId : undefined}
              />
              {missing.username ? (
                <p id={usernameErrorId} className="mt-1 text-sm text-danger-700">
                  Enter your username.
                </p>
              ) : null}
            </div>

            <div>
              <label htmlFor={passwordId} className="label">
                Password <span aria-hidden="true">*</span>
              </label>
              <input
                ref={passwordInput}
                id={passwordId}
                name="password"
                type="password"
                autoComplete="current-password"
                className="field"
                value={password}
                onChange={(event) => setPassword(event.target.value)}
                aria-required="true"
                aria-invalid={missing.password}
                aria-describedby={missing.password ? passwordErrorId : undefined}
              />
              {missing.password ? (
                <p id={passwordErrorId} className="mt-1 text-sm text-danger-700">
                  Enter your password.
                </p>
              ) : null}
            </div>

            <button type="submit" className="btn-primary w-full" disabled={pending}>
              {pending ? 'Signing in' : 'Sign in'}
            </button>
          </form>
        </div>
      </div>
    </main>
  )
}
