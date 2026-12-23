import { Link } from 'react-router'
import { useEntity } from '../../app/entity-context'
import { ResourceView } from '../../components/DataState'
import { PageHeader } from '../../components/PageHeader'
import { PeriodStatus } from '../../components/PeriodStatus'
import { useAnnouncement } from '../../hooks/useAnnouncer'
import { useResource } from '../../hooks/useResource'
import { api } from '../../services/api'
import { formatFiscalYear, plural } from '../../services/format'
import type { FinancialPeriod } from '../../types/api'

export function GroupHome() {
  const { companies } = useEntity()
  // The open-period count covers the fiscal year of each entity's current period.
  const resource = useResource(`group-periods:${companies.map((company) => company.id).join(',')}`, (signal) =>
    Promise.all(
      companies.map((company) =>
        company.current_period
          ? api.financialPeriods(company.id, company.current_period.fiscal_year, signal)
          : Promise.resolve<FinancialPeriod[]>([]),
      ),
    ),
  )
  useAnnouncement(resource.status === 'success' ? `${plural(companies.length, 'entity', 'entities')} loaded` : null)

  return (
    <div className="space-y-4">
      <PageHeader title="Finance Home">
        Group view. Each entity reports in its own functional currency, so entities are listed side by side and no amounts are added
        together.
      </PageHeader>
      <ResourceView resource={resource} what="entity periods" rows={3}>
        {(periodsByCompany) => (
          <div className="table-region" role="region" aria-label="Entities in the group" tabIndex={0}>
            <table className="table">
              <caption>Entities in the group</caption>
              <thead>
                <tr>
                  <th scope="col">Code</th>
                  <th scope="col">Legal name</th>
                  <th scope="col">Country</th>
                  <th scope="col">Functional currency</th>
                  <th scope="col">Current period</th>
                  <th scope="col">Open periods</th>
                </tr>
              </thead>
              <tbody>
                {companies.map((company, index) => {
                  const periods = periodsByCompany[index] ?? []
                  const open = periods.filter((period) => period.status === 'open').length
                  return (
                    <tr key={company.id}>
                      <th scope="row" className="code sticky-col">
                        <Link to={`/?entity=${encodeURIComponent(company.code)}`}>
                          {company.code}
                          <span className="sr-only"> Finance Home</span>
                        </Link>
                      </th>
                      <td>{company.legal_name}</td>
                      <td>{company.country_name}</td>
                      <td>{company.functional_currency.code}</td>
                      <td>
                        {company.current_period ? (
                          <span className="inline-flex flex-wrap items-center gap-2">
                            {company.current_period.name}
                            <PeriodStatus status={company.current_period.status} />
                          </span>
                        ) : (
                          <span className="meta">None</span>
                        )}
                      </td>
                      <td className="num">
                        {company.current_period ? (
                          <>
                            {open}
                            <span className="meta"> in {formatFiscalYear(company.current_period.fiscal_year, company.fiscal_year_start_month)}</span>
                          </>
                        ) : (
                          <span className="meta">Not applicable</span>
                        )}
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        )}
      </ResourceView>
    </div>
  )
}
