import { Link, NavLink, Outlet } from 'react-router'
import { useEntity } from '../../app/entity-context'
import { PageHeader } from '../../components/PageHeader'
import { glLink } from './glCommon'

const SECTIONS = [
  { path: '/gl/journals', label: 'Journals' },
  { path: '/gl/accounts', label: 'Chart of accounts' },
  { path: '/gl/ledger', label: 'Ledger' },
  { path: '/gl/trial-balance', label: 'Trial balance' },
] as const

function ChooseEntity() {
  const { companies } = useEntity()
  return (
    <>
      <PageHeader title="General Ledger">
        The General Ledger works in one legal entity at a time. Figures in different currencies are never added together.
      </PageHeader>
      <section aria-labelledby="choose-entity" className="panel p-4">
        <h2 id="choose-entity">Choose an entity</h2>
        <ul className="mt-3 space-y-2">
          {companies.map((company) => (
            <li key={company.id}>
              <Link to={glLink(company.code, '/gl/journals')}>
                {company.code} - {company.short_name} ({company.functional_currency.code})
              </Link>
            </li>
          ))}
        </ul>
      </section>
    </>
  )
}

export function GlLayout() {
  const { company, selection } = useEntity()
  if (!company) return <ChooseEntity />
  return (
    <div className="space-y-4">
      <nav aria-label="General Ledger sections">
        <ul className="flex flex-wrap gap-x-1 border-b border-line">
          {SECTIONS.map((section) => (
            <li key={section.path}>
              <NavLink
                to={glLink(selection, section.path)}
                className={({ isActive }) =>
                  `-mb-px flex min-h-9 items-center border-b-2 px-3 text-sm no-underline max-md:min-h-11 ${
                    isActive
                      ? 'border-accent-600 font-semibold text-ink-900'
                      : 'border-transparent text-ink-700 hover:border-line-strong'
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
