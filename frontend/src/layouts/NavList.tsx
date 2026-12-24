import { useId, type ReactNode } from 'react'
import { Link, useLocation } from 'react-router'
import { useEntityPath } from '../app/entity-context'
import { DESTINATION_GROUPS, adminLandingPath } from '../app/navigation'
import { useMe } from '../app/session-context'

function NavGroup({ label, children }: { label: string; children: ReactNode }) {
  const headingId = useId()
  return (
    <li>
      <p id={headingId} className="px-3 pb-1 text-xs font-semibold text-rail-muted">
        {label}
      </p>
      <ul aria-labelledby={headingId} className="space-y-0.5">
        {children}
      </ul>
    </li>
  )
}

const ITEM = 'flex min-h-9 items-center gap-2 rounded-md border-l-[3px] px-3 py-1.5 text-sm max-md:min-h-11'

export function NavList({ onNavigate }: { onNavigate?: () => void }) {
  const me = useMe()
  const withEntity = useEntityPath()
  const { pathname } = useLocation()

  return (
    <ul className="space-y-4">
      {DESTINATION_GROUPS.map((group) => (
        <NavGroup key={group.id} label={group.label}>
          {group.destinations.map((destination) => {
            if (!destination.live) {
              return (
                <li key={destination.id}>
                  <span
                    aria-disabled="true"
                    className={`${ITEM} cursor-not-allowed border-transparent text-rail-muted`}
                  >
                    {destination.label}
                    <span className="ml-auto text-xs italic">Not built yet</span>
                  </span>
                </li>
              )
            }
            const isHome = destination.id === 'home'
            const isGl = destination.id === 'gl'
            const to = isHome ? '/' : isGl ? '/gl/journals' : adminLandingPath(me.permissions)
            const current = isHome ? pathname === '/' : pathname.startsWith(isGl ? '/gl' : '/admin')
            return (
              <li key={destination.id}>
                <Link
                  to={withEntity(to)}
                  onClick={onNavigate}
                  aria-current={current ? 'page' : undefined}
                  className={`${ITEM} no-underline hover:bg-white/10 hover:text-white ${
                    current
                      ? 'border-white bg-white/15 font-semibold text-white'
                      : 'border-transparent text-rail-text'
                  }`}
                >
                  {destination.label}
                </Link>
              </li>
            )
          })}
        </NavGroup>
      ))}
    </ul>
  )
}
