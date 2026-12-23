import type { FinancialPeriod } from '../types/api'
import { formatDate } from '../services/format'
import { CheckIcon } from './icons'
import { PeriodStatus } from './PeriodStatus'

interface PeriodsTableProps {
  periods: FinancialPeriod[]
  caption: string
  currentPeriodId: number | null
}

export function PeriodsTable({ periods, caption, currentPeriodId }: PeriodsTableProps) {
  return (
    <div className="table-region" role="region" aria-label={caption} tabIndex={0}>
      <table className="table">
        <caption>{caption}</caption>
        <thead>
          <tr>
            <th scope="col">Period</th>
            <th scope="col">Name</th>
            <th scope="col">Starts</th>
            <th scope="col">Ends</th>
            <th scope="col">Status</th>
          </tr>
        </thead>
        <tbody>
          {periods.map((period) => {
            const current = period.id === currentPeriodId
            return (
              <tr key={period.id} data-current={current}>
                <th scope="row" className="num sticky-col">
                  {period.period_number}
                </th>
                <td>
                  {period.name}
                  {current ? (
                    <span className="ml-2 inline-flex items-center gap-1 text-[0.8125rem] font-medium text-accent-700">
                      <CheckIcon />
                      Current period
                    </span>
                  ) : null}
                </td>
                <td className="num">{formatDate(period.start_date)}</td>
                <td className="num">{formatDate(period.end_date)}</td>
                <td>
                  <PeriodStatus status={period.status} />
                </td>
              </tr>
            )
          })}
        </tbody>
      </table>
    </div>
  )
}
