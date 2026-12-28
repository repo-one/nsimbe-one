import type { ReactNode } from 'react'
import { NavLink, Outlet } from 'react-router'
import { useEntity } from '../../app/entity-context'
import { entityLink } from '../documents/documentCommon'
import { EntityRequired } from '../documents/DocumentUi'

const SECTIONS = [
  { path: '/treasury/cash', label: 'Cash position' },
  { path: '/treasury/rates', label: 'Currencies and rates' },
  { path: '/treasury/revaluations', label: 'Revaluation' },
  { path: '/treasury/exposure', label: 'Exposure' },
  { path: '/treasury/contracts', label: 'Contracts' },
  { path: '/treasury/transactions', label: 'FX transactions' },
  { path: '/treasury/liquidity', label: 'Liquidity' },
  { path: '/treasury/intercompany', label: 'Intercompany' },
] as const

/**
 * Section tabs of FX and Treasury. Unlike the other destinations this one also works in the group view, because the
 * cash position can show the whole group; every other page asks for one entity (`EntityGate`).
 */
export function TreasuryLayout() {
  const { selection } = useEntity()
  return (
    <div className="space-y-4">
      <nav aria-label="FX and Treasury sections">
        <ul className="flex flex-wrap gap-x-1 border-b border-line">
          {SECTIONS.map((section) => (
            <li key={section.path}>
              <NavLink
                to={entityLink(selection, section.path)}
                className={({ isActive }) =>
                  `-mb-px flex min-h-9 items-center border-b-2 px-3 text-sm no-underline max-md:min-h-11 ${
                    isActive ? 'border-accent-600 font-semibold text-ink-900' : 'border-transparent text-ink-700 hover:border-line-strong'
                  }`
                }
              >
                {section.label}
              </NavLink>
            </li>
          ))}
        </ul>
      </nav>
      <Outlet />
    </div>
  )
}

/** A page that works in one legal entity at a time: in the group view it asks for an entity instead. */
export function EntityGate({ title, entryPath, children }: { title: string; entryPath: string; children: ReactNode }) {
  return (
    <EntityRequired title={title} intro={`${title} works in one legal entity at a time. Figures in different currencies are never added together.`} entryPath={entryPath}>
      {children}
    </EntityRequired>
  )
}
