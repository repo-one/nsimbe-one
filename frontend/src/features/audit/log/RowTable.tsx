import type { ReactNode } from 'react'
import { useIsNarrow } from '../../../hooks/useIsNarrow'

export interface TableColumn<T> {
  key: string
  header: string
  rowHeader?: boolean
  cell: (row: T) => ReactNode
}

/**
 * A table, or a list of cards below 768 px (the Day 6 card-list pattern), whose rows can carry a test id. `label` names
 * the scroll region and the list; the first column marked `rowHeader` (else the first) is the row header and the card title.
 */
export function RowTable<T>({
  label,
  rows,
  columns,
  rowKey,
  rowTestId,
  testId,
}: {
  label: string
  rows: readonly T[]
  columns: TableColumn<T>[]
  rowKey: (row: T) => string | number
  rowTestId?: (row: T, index: number) => string
  testId?: string
}) {
  const narrow = useIsNarrow()
  const title = columns.find((column) => column.rowHeader) ?? columns[0]
  if (narrow) {
    return (
      <ul className="space-y-2" aria-label={label} data-testid={testId}>
        {rows.map((row, index) => (
          <li key={rowKey(row)} className="panel min-w-0 p-3" data-testid={rowTestId?.(row, index)}>
            <div className="break-words font-semibold">{title?.cell(row)}</div>
            <dl className="mt-2 grid grid-cols-[minmax(0,2fr)_minmax(0,3fr)] gap-x-3 gap-y-1">
              {columns
                .filter((column) => column !== title)
                .map((column) => (
                  <div key={column.key} className="contents">
                    <dt className="meta">{column.header}</dt>
                    <dd className="min-w-0 break-words [&_.status]:whitespace-normal">{column.cell(row)}</dd>
                  </div>
                ))}
            </dl>
          </li>
        ))}
      </ul>
    )
  }
  return (
    <div className="table-region" role="region" aria-label={label} tabIndex={0} data-testid={testId}>
      <table className="table">
        <caption className="sr-only">{label}</caption>
        <thead>
          <tr>
            {columns.map((column) => (
              <th key={column.key} scope="col">
                {column.header}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, index) => (
            <tr key={rowKey(row)} data-testid={rowTestId?.(row, index)}>
              {columns.map((column) =>
                column === title ? (
                  <th key={column.key} scope="row" className="sticky-col">
                    {column.cell(row)}
                  </th>
                ) : (
                  <td key={column.key}>{column.cell(row)}</td>
                ),
              )}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
