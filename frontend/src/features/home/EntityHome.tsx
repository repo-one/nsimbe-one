import { useMe } from '../../app/session-context'
import { EmptyState, ResourceView } from '../../components/DataState'
import { PageHeader } from '../../components/PageHeader'
import { PeriodStatus } from '../../components/PeriodStatus'
import { PeriodsTable } from '../../components/PeriodsTable'
import { useAnnouncement } from '../../hooks/useAnnouncer'
import { useResource, type Resource } from '../../hooks/useResource'
import { api } from '../../services/api'
import { formatDate, formatFiscalYear, plural } from '../../services/format'
import type { Company, FinancialPeriod } from '../../types/api'
import { ApprovalsPanel } from '../approvals/ApprovalsPanel'
import { CostCentresSection } from './CostCentresSection'

function EntityDetails({ company }: { company: Company }) {
  const currency = company.functional_currency
  const rows: [string, string][] = [
    ['Legal name', company.legal_name],
    ['Registration number (synthetic)', company.registration_number],
    ['Registered address (synthetic)', company.registered_address],
    ['Country', company.country_name],
    ['Functional currency', `${currency.code} - ${currency.name} (${currency.symbol}), ${plural(currency.minor_units, 'decimal place')}`],
    ['Time zone', company.timezone],
  ]
  return (
    <section aria-labelledby="entity-details" className="panel p-4 max-md:p-3">
      <h2 id="entity-details">{company.code} entity details</h2>
      <dl className="mt-3 grid gap-x-6 gap-y-2 sm:grid-cols-[max-content_1fr]">
        {rows.map(([term, value]) => (
          <div key={term} className="contents">
            <dt className="meta">{term}</dt>
            <dd className="font-medium">{value}</dd>
          </div>
        ))}
      </dl>
    </section>
  )
}

function CurrentPeriod({ company, periodCount }: { company: Company; periodCount: number | null }) {
  const period = company.current_period
  return (
    <section aria-labelledby="current-period" className="panel p-4 max-md:p-3">
      <h2 id="current-period">Current period</h2>
      {period ? (
        <div className="mt-3 space-y-1">
          <p className="flex flex-wrap items-center gap-2">
            <span className="text-xl font-semibold">{period.name}</span>
            <PeriodStatus status={period.status} />
          </p>
          <p className="meta num">
            {formatFiscalYear(period.fiscal_year, company.fiscal_year_start_month)}, period {period.period_number}{periodCount !== null ? ` of ${periodCount}` : ''}: {formatDate(period.start_date)} to{' '}
            {formatDate(period.end_date)}
          </p>
        </div>
      ) : (
        <p className="meta mt-3">No open period contains the demonstration date for this entity.</p>
      )}
    </section>
  )
}

function YourRoles({ company }: { company: Company }) {
  const me = useMe()
  const roles = me.roles.filter((role) => role.company === null || role.company.code === company.code)
  return (
    <section aria-labelledby="your-roles" className="panel p-4 max-md:p-3">
      <h2 id="your-roles">Your roles in {company.code}</h2>
      {roles.length > 0 ? (
        <ul className="mt-3 space-y-1">
          {roles.map((role) => (
            <li key={`${role.role_code}-${role.company?.code ?? 'group'}`}>
              <span className="font-medium">{role.role_name}</span>{' '}
              <span className="meta">{role.company ? `(${role.company.code})` : '(group scope: applies to every entity)'}</span>
            </li>
          ))}
        </ul>
      ) : (
        <p className="meta mt-3">You hold no role in this entity.</p>
      )}
    </section>
  )
}

function PeriodCalendar({ company, fiscalYear, periods }: { company: Company; fiscalYear: number; periods: Resource<FinancialPeriod[]> }) {
  useAnnouncement(periods.status === 'success' ? `${plural(periods.data?.length ?? 0, 'financial period')} loaded` : null)
  return (
    <section aria-labelledby="period-calendar" className="space-y-2">
      <h2 id="period-calendar">Fiscal year {formatFiscalYear(fiscalYear, company.fiscal_year_start_month)}</h2>
      <ResourceView resource={periods} what="financial periods" rows={6}>
        {(rows) => <PeriodsTable periods={rows} caption={`${company.code} financial periods, ${formatFiscalYear(fiscalYear, company.fiscal_year_start_month)}`} currentPeriodId={company.current_period?.id ?? null} />}
      </ResourceView>
    </section>
  )
}

export function EntityHome({ company }: { company: Company }) {
  const fiscalYear = company.current_period?.fiscal_year
  const periods = useResource(`home-periods:${company.id}:${fiscalYear ?? 'none'}`, (signal) =>
    fiscalYear === undefined ? Promise.resolve<FinancialPeriod[]>([]) : api.financialPeriods(company.id, fiscalYear, signal),
  )
  return (
    <div className="space-y-6">
      <PageHeader title="Finance Home">{company.legal_name}</PageHeader>
      <div className="grid gap-4 lg:grid-cols-2">
        <EntityDetails company={company} />
        <div className="space-y-4">
          <CurrentPeriod company={company} periodCount={periods.status === 'success' ? (periods.data?.length ?? null) : null} />
          <YourRoles company={company} />
          <ApprovalsPanel company={company} />
        </div>
      </div>
      {company.current_period ? (
        <PeriodCalendar company={company} fiscalYear={company.current_period.fiscal_year} periods={periods} />
      ) : (
        <EmptyState title="No period calendar to show">This entity has no current period, so there is no fiscal year to display.</EmptyState>
      )}
      <CostCentresSection company={company} />
    </div>
  )
}
