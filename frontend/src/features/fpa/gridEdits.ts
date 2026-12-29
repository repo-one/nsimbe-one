import { useState } from 'react'
import { minorToInputText } from '../../services/money'
import type { LineInput } from '../../types/fpa'
import { parseSignedMoney } from '../bank/bankMath'

export interface GridCell {
  period: string
  /** null: no line (0). */
  minor: number | null
  editable: boolean
}

export interface GridRow {
  code: string
  name: string
  cells: GridCell[]
}

export interface GridMonth {
  period: string
  /** `actual` months are read live from the ledger and never editable. */
  source?: 'actual' | 'forecast'
}

const keyOf = (code: string, period: string) => `${code}|${period}`

export interface GridEdits {
  rows: GridRow[]
  textOf: (row: GridRow, cell: GridCell) => string
  setText: (row: GridRow, cell: GridCell, text: string) => void
  errorOf: (row: GridRow, cell: GridCell) => string | undefined
  /** The cells the user changed, as API lines; empty when nothing changed or nothing is editable. */
  changes: LineInput[]
  problems: { code: string; period: string; message: string }[]
  addRow: (code: string, editablePeriods: string[]) => string | null
  reset: () => void
}

/** The edit state of a grid: typed text per cell, new rows by account code, parsed changes and per-cell problems. */
export function useGridEdits(base: GridRow[], units: number): GridEdits {
  const [drafts, setDrafts] = useState<Record<string, string>>({})
  const [added, setAdded] = useState<GridRow[]>([])
  const rows = [...base, ...added]
  const savedText = (cell: GridCell) => (cell.minor === null ? '' : minorToInputText(cell.minor, units))
  const textOf = (row: GridRow, cell: GridCell) => drafts[keyOf(row.code, cell.period)] ?? savedText(cell)

  const changes: LineInput[] = []
  const problems: GridEdits['problems'] = []
  const errors: Record<string, string> = {}
  for (const row of rows) {
    for (const cell of row.cells) {
      const key = keyOf(row.code, cell.period)
      const typed = drafts[key]
      if (!cell.editable || typed === undefined || typed.trim() === savedText(cell)) continue
      if (typed.trim() === '') {
        if (cell.minor !== null) changes.push({ account_code: row.code, period: cell.period, amount_minor: null })
        continue
      }
      const parsed = parseSignedMoney(typed, units)
      if (!parsed.ok) {
        errors[key] = parsed.error
        problems.push({ code: row.code, period: cell.period, message: parsed.error })
      } else changes.push({ account_code: row.code, period: cell.period, amount_minor: parsed.minor })
    }
  }

  return {
    rows,
    textOf,
    setText: (row, cell, text) => setDrafts((previous) => ({ ...previous, [keyOf(row.code, cell.period)]: text })),
    errorOf: (row, cell) => errors[keyOf(row.code, cell.period)],
    changes,
    problems,
    addRow: (code, editablePeriods) => {
      const clean = code.trim()
      if (clean === '') return 'Enter an account code.'
      if (rows.some((row) => row.code === clean)) return `Account ${clean} is already in the grid.`
      setAdded((previous) => [...previous, { code: clean, name: 'New row', cells: editablePeriods.map((period) => ({ period, minor: null, editable: true })) }])
      return null
    },
    reset: () => {
      setDrafts({})
      setAdded([])
    },
  }
}
