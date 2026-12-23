import { useRef, useState, type ReactNode } from 'react'
import { Outlet } from 'react-router'
import { EntityProvider } from '../app/EntityProvider'
import { useEntity } from '../app/entity-context'
import { useMe, useSession } from '../app/session-context'
import { CompanySelect } from '../components/CompanySelect'
import { EmptyState, ResourceView } from '../components/DataState'
import { AlertIcon, MenuIcon, SignOutIcon } from '../components/icons'
import { useResource } from '../hooks/useResource'
import { api } from '../services/api'
import { MobileDrawer } from './MobileDrawer'
import { NavList } from './NavList'

function roleSummary(roleNames: string[]): string {
  const unique = Array.from(new Set(roleNames))
  return unique.length > 0 ? unique.join(', ') : 'No role assigned'
}

function EntityNotice() {
  const { notice } = useEntity()
  if (!notice) return null
  return (
    <p role="status" className="mb-4 flex items-start gap-2 rounded-md border border-warn-700 bg-warn-50 p-3 text-warn-700">
      <AlertIcon className="mt-0.5 size-5" />
      {notice}
    </p>
  )
}

function Frame({ selector, children }: { selector: ReactNode; children: ReactNode }) {
  const me = useMe()
  const { signOut } = useSession()
  const [drawerOpen, setDrawerOpen] = useState(false)
  const [signingOut, setSigningOut] = useState(false)
  const [signOutError, setSignOutError] = useState<string | null>(null)
  const menuButton = useRef<HTMLButtonElement>(null)

  const roles = roleSummary(me.roles.map((role) => role.role_name))

  async function handleSignOut() {
    setSigningOut(true)
    setSignOutError(null)
    try {
      await signOut()
    } catch (error) {
      setSignOutError(error instanceof Error ? error.message : 'Could not sign out. Try again.')
    } finally {
      setSigningOut(false)
    }
  }

  const signOutButton = (
    <button type="button" className="btn-secondary" onClick={handleSignOut} disabled={signingOut}>
      <SignOutIcon />
      Sign out
    </button>
  )

  return (
    <>
      <div inert={drawerOpen}>
        <a
          href="#main"
          className="sr-only focus:not-sr-only focus:fixed focus:top-2 focus:left-2 focus:z-50 focus:rounded-md focus:bg-panel focus:px-3 focus:py-2"
        >
          Skip to main content
        </a>
        <div className="md:flex md:min-h-screen">
          <nav
            aria-label="Main navigation"
            className="on-dark hidden w-56 shrink-0 overflow-y-auto bg-ink-900 py-4 text-rail-text md:sticky md:top-0 md:block md:h-screen lg:w-72"
          >
            <p className="px-4 pb-4 text-base font-semibold text-white">Nsimbe One</p>
            <div className="px-2">
              <NavList />
            </div>
          </nav>
          <div className="flex min-w-0 flex-1 flex-col">
            <header className="sticky top-0 z-20 border-b border-line bg-panel">
              <p className="bg-ink-900 px-4 py-1 text-center text-[0.8125rem] font-medium text-white">
                Synthetic demonstration data
              </p>
              <div className="flex flex-wrap items-center gap-x-3 gap-y-1 px-3 py-2 md:px-6">
                <button
                  ref={menuButton}
                  type="button"
                  className="btn-secondary md:hidden"
                  aria-haspopup="dialog"
                  aria-expanded={drawerOpen}
                  onClick={() => setDrawerOpen(true)}
                >
                  <MenuIcon />
                  Menu
                </button>
                {selector}
                <div className="ml-auto hidden min-w-0 items-center gap-4 md:flex">
                  <p className="min-w-0 text-right text-sm leading-tight">
                    <span className="block truncate font-semibold">{me.user.full_name}</span>
                    <span className="meta block truncate">{roles}</span>
                  </p>
                  {signOutButton}
                </div>
              </div>
              {signOutError ? (
                <p role="alert" className="px-3 pb-2 text-sm text-danger-700 md:px-6">
                  {signOutError}
                </p>
              ) : null}
            </header>
            <main id="main" tabIndex={-1} className="mx-auto w-full max-w-[80rem] flex-1 px-3 py-4 focus:outline-none md:px-6 md:py-6">
              {children}
            </main>
          </div>
        </div>
      </div>
      {drawerOpen ? (
        <MobileDrawer onClose={() => setDrawerOpen(false)} returnFocusTo={menuButton}>
          <div className="border-y border-white/15 px-4 py-3 text-sm">
            <p className="font-semibold text-white">{me.user.full_name}</p>
            <p className="text-rail-muted">{roles}</p>
          </div>
          <nav aria-label="Main navigation" className="flex-1 px-2 py-4">
            <NavList onNavigate={() => setDrawerOpen(false)} />
          </nav>
          <div className="border-t border-white/15 p-3">
            <button type="button" className="btn w-full border-white/40 text-rail-text hover:bg-white/10" onClick={handleSignOut} disabled={signingOut}>
              <SignOutIcon />
              Sign out
            </button>
          </div>
        </MobileDrawer>
      ) : null}
    </>
  )
}

/** Signed-in chrome. Loads the accessible entities once; every page renders inside it. */
export function AppShell() {
  const companies = useResource('companies', (signal) => api.companies(signal))
  const list = companies.status === 'success' ? (companies.data ?? []) : []
  const ready = list.length > 0

  return (
    <EntityProvider companies={list}>
      <Frame selector={ready ? <CompanySelect /> : null}>
        {ready ? (
          <>
            <EntityNotice />
            <Outlet />
          </>
        ) : (
          <ResourceView resource={companies} what="entities" rows={3}>
            {() => (
              <EmptyState title="No entities are available to your account">
                Your account holds no role in any legal entity. A system administrator can assign one.
              </EmptyState>
            )}
          </ResourceView>
        )}
      </Frame>
    </EntityProvider>
  )
}
