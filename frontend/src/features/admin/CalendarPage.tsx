import { useState } from 'react'
import { useEntity } from '../../app/entity-context'
import { EmptyState, ResourceView } from '../../components/DataState'
import { PageHeader } from '../../components/PageHeader'
import { PeriodsTable } from '../../components/PeriodsTable'
import { useAnnouncement } from '../../hooks/useAnnouncer'
import { useResource } from '../../hooks/useResource'
import { api } from '../../services/api'
import { formatFiscalYear, plural } from '../../services/format'
import type { Company, FinancialPeriod } from '../../types/api'

function PeriodsView({ company, periods }: { company: Company; periods: FinancialPeriod[] }) {
  // Fiscal years come from the data, so a changed year convention needs no code change.
  const years = Array.from(new Set(periods.map((period) => period.fiscal_year))).sort((x, y) => x - y)
  const currentYear = company.current_period?.fiscal_year
  const [choice, setChoice] = useState<number | null>(null)
  const fiscalYear =
    choice !== null && years.includes(choice) ? choice : currentYear !== undefined && years.includes(currentYear) ? currentYear : (years[0] ?? null)
  const rows = periods.filter((period) => period.fiscal_year === fiscalYear)
  if (fiscalYear === null) return <EmptyState title={`No periods are defined for ${company.code}`} />
  return (
    <>
      <fieldset className="flex flex-wrap items-center gap-2">
        <legend className="label">Fiscal year</legend>
        {years.map((year) => (
          <label
            key={year}
            className={`btn cursor-pointer has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-offset-2 has-[:focus-visible]:outline-accent-600 ${
              year === fiscalYear ? 'border-accent-600 bg-accent-50 font-semibold text-ink-900' : 'border-line-strong bg-panel text-ink-900'
            }`}
          >
            <input
              type="radio"
              name="fiscal-year"
              value={year}
              checked={year === fiscalYear}
              onChange={() => setChoice(year)}
              className="sr-only"
            />
            {formatFiscalYear(year, company.fiscal_year_start_month)}
          </label>
        ))}
      </fieldset>
      <PeriodsTable periods={rows} caption={`${company.code} financial periods, ${formatFiscalYear(fiscalYear, company.fiscal_year_start_month)}`} currentPeriodId={company.current_period?.id ?? null} />
    </>
  )
}

function PeriodsSection({ company }: { company: Company }) {
  const resource = useResource(`calendar-periods:${company.id}`, (signal) => api.financialPeriods(company.id, undefined, signal))
  useAnnouncement(resource.status === 'success' ? `${plural(resource.data?.length ?? 0, 'financial period')} loaded` : null)
  return (
    <section aria-labelledby="calendar-periods" className="space-y-3">
      <h2 id="calendar-periods">Financial periods for {company.code}</h2>
      <ResourceView resource={resource} what="financial periods" rows={6}>
        {(periods) => (periods.length === 0 ? <EmptyState title={`No periods are defined for ${company.code}`} /> : <PeriodsView company={company} periods={periods} />)}
      </ResourceView>
    </section>
  )
}

function CurrenciesSection() {
  const resource = useResource('currencies', (signal) => api.currencies(signal))
  useAnnouncement(resource.status === 'success' ? `${plural(resource.data?.length ?? 0, 'currency', 'currencies')} loaded` : null)
  return (
    <section aria-labelledby="currencies" className="space-y-3">
      <h2 id="currencies">Currencies</h2>
      <ResourceView resource={resource} what="currencies" rows={4}>
        {(currencies) =>
          currencies.length === 0 ? (
            <EmptyState title="No currencies are defined" />
          ) : (
            <div className="table-region" role="region" aria-label="Currency table" tabIndex={0}>
              <table className="table">
                <caption className="sr-only">Currencies and their minor units</caption>
                <thead>
                  <tr>
                    <th scope="col">Code</th>
                    <th scope="col">Name</th>
                    <th scope="col">Symbol</th>
                    <th scope="col">Minor units (decimal places)</th>
                  </tr>
                </thead>
                <tbody>
                  {currencies.map((currency) => (
                    <tr key={currency.code}>
                      <th scope="row" className="code sticky-col">
                        {currency.code}
                      </th>
                      <td>{currency.name}</td>
                      <td>{currency.symbol}</td>
                      <td className="num">{currency.minor_units}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )
        }
      </ResourceView>
    </section>
  )
}

export function CalendarPage() {
  const { company } = useEntity()
  return (
    <div className="space-y-6">
      <PageHeader title="Calendar and currencies">Financial periods are kept per entity. Currencies are shared by the whole group.</PageHeader>
      {company ? (
        <PeriodsSection key={company.id} company={company} />
      ) : (
        <EmptyState title="Choose one entity to see its financial periods">
          Periods belong to a single legal entity. Use the Entity selector at the top to pick one; the currencies below apply to every entity.
        </EmptyState>
      )}
      <CurrenciesSection />
    </div>
  )
}
