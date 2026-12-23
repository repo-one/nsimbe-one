import { useState } from 'react'

export type SortDirection = 'asc' | 'desc'

export interface SortState<K extends string> {
  key: K
  direction: SortDirection
  toggle: (key: K) => void
}

export function useSort<K extends string>(initialKey: K, initialDirection: SortDirection = 'asc'): SortState<K> {
  const [state, setState] = useState<{ key: K; direction: SortDirection }>({
    key: initialKey,
    direction: initialDirection,
  })
  const toggle = (key: K) =>
    setState((current) =>
      current.key === key
        ? { key, direction: current.direction === 'asc' ? 'desc' : 'asc' }
        : { key, direction: 'asc' },
    )
  return { ...state, toggle }
}

const collator = new Intl.Collator('en-GB', { numeric: true, sensitivity: 'base' })

export function sortRows<T>(rows: readonly T[], value: (row: T) => string | number, direction: SortDirection): T[] {
  const factor = direction === 'asc' ? 1 : -1
  return [...rows].sort((a, b) => {
    const left = value(a)
    const right = value(b)
    const result =
      typeof left === 'number' && typeof right === 'number' ? left - right : collator.compare(String(left), String(right))
    return result * factor
  })
}
