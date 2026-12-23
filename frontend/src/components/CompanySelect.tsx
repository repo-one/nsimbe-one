import { useId } from 'react'
import { GROUP, useEntity } from '../app/entity-context'
import { useMe } from '../app/session-context'

export function CompanySelect() {
  const id = useId()
  const me = useMe()
  const { companies, selection, select } = useEntity()
  return (
    <div className="flex min-w-0 flex-1 items-center gap-2 md:flex-none">
      <label htmlFor={id} className="text-[0.8125rem] font-medium whitespace-nowrap">
        Entity
      </label>
      <select
        id={id}
        className="field min-w-0 flex-1 md:w-64 md:flex-none lg:w-72"
        value={selection}
        onChange={(event) => select(event.target.value)}
      >
        {companies.map((company) => (
          <option key={company.id} value={company.code}>
            {`${company.code} - ${company.short_name} (${company.functional_currency.code})`}
          </option>
        ))}
        {me.has_group_scope ? <option value={GROUP}>Group - all entities</option> : null}
      </select>
    </div>
  )
}
