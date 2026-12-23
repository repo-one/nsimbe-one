import type { SortState } from '../hooks/useSort'
import { SortIcon } from './icons'

interface SortHeaderProps<K extends string> {
  label: string
  column: K
  sort: SortState<K>
}

export function SortHeader<K extends string>({ label, column, sort }: SortHeaderProps<K>) {
  const active = sort.key === column
  const ariaSort = active ? (sort.direction === 'asc' ? 'ascending' : 'descending') : undefined
  return (
    <th scope="col" aria-sort={ariaSort}>
      <button
        type="button"
        onClick={() => sort.toggle(column)}
        className="-mx-1 inline-flex min-h-6 items-center gap-1 rounded-sm px-1 font-semibold max-md:min-h-11"
      >
        {label}
        <SortIcon direction={active ? sort.direction : 'none'} />
      </button>
    </th>
  )
}
