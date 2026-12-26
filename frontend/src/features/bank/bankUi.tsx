import { useId, useState, type ReactNode } from 'react'
import { AlertIcon, CheckIcon, ClockIcon, LockIcon } from '../../components/icons'
import { useIsNarrow } from '../../hooks/useIsNarrow'
import { Amount } from '../documents/DocumentUi'
import { FormField } from '../documents/FormKit'
import { ConfirmDialog } from '../gl/GlUi'
import type { ReconciliationStatus } from '../../types/bank'
import { RECON_STATUS_LABEL, flowWord } from './bankCommon'
import { REASON_MAX, REASON_MIN, reasonProblem, type ChipSpec, type ChipTone } from './bankMath'

const CHIP_STYLE: Record<ChipTone, { className: string; Icon: typeof CheckIcon }> = {
  ok: { className: 'status-open', Icon: CheckIcon },
  proposed: { className: 'status-future', Icon: ClockIcon },
  attention: { className: 'border-danger-700 bg-danger-50 text-danger-700', Icon: AlertIcon },
  closed: { className: 'status-closed', Icon: LockIcon },
}

/** A status in words with an icon of its own shape; the meaning never rests on colour. */
export function Chip({ label, tone }: ChipSpec) {
  const { className, Icon } = CHIP_STYLE[tone]
  return (
    <span className={`status ${className}`}>
      <Icon />
      {label}
    </span>
  )
}

/** A signed statement or ledger amount with the direction in words. */
export function Flow({ minor, code }: { minor: number; code: string }) {
  return (
    <span className="whitespace-nowrap">
      <Amount minor={minor} code={code} /> <span className="meta">{flowWord(minor)}</span>
    </span>
  )
}

export interface RowColumn<T> {
  key: string
  header: string
  align?: 'right'
  rowHeader?: boolean
  cell: (row: T) => ReactNode
}

/** A table, or a list of cards below 768 px. `label` names the scroll region and the list. */
export function RowList<T>({
  label,
  rows,
  columns,
  rowKey,
  testId,
}: {
  label: string
  rows: readonly T[]
  columns: RowColumn<T>[]
  rowKey: (row: T) => string | number
  testId?: string
}) {
  const narrow = useIsNarrow()
  const title = columns.find((column) => column.rowHeader) ?? columns[0]
  if (narrow) {
    return (
      <ul className="space-y-2" aria-label={label} data-testid={testId}>
        {rows.map((row) => (
          <li key={rowKey(row)} className="panel p-3" data-testid="list-card">
            <p className="font-semibold">{title?.cell(row)}</p>
            <dl className="mt-2 grid grid-cols-[max-content_1fr] gap-x-3 gap-y-1">
              {columns
                .filter((column) => column !== title)
                .map((column) => (
                  <div key={column.key} className="contents">
                    <dt className="meta">{column.header}</dt>
                    <dd className={column.align === 'right' ? 'text-right' : undefined}>{column.cell(row)}</dd>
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
              <th key={column.key} scope="col" className={column.align === 'right' ? 'text-right' : undefined}>
                {column.header}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={rowKey(row)}>
              {columns.map((column) =>
                column === title ? (
                  <th key={column.key} scope="row" className="sticky-col">
                    {column.cell(row)}
                  </th>
                ) : (
                  <td key={column.key} className={column.align === 'right' ? 'text-right' : undefined}>
                    {column.cell(row)}
                  </td>
                ),
              )}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

/** Asks for a typed reason (5 to 500 characters by default) before an action. Throws inside the dialog to keep it open. */
export function ReasonDialog({
  title,
  description,
  label = 'Reason',
  confirmLabel,
  hint,
  min = REASON_MIN,
  max = REASON_MAX,
  onSubmit,
  onCancel,
  children,
}: {
  title: string
  description?: string
  label?: string
  confirmLabel: string
  hint?: string
  min?: number
  max?: number
  onSubmit: (reason: string) => Promise<void>
  onCancel: () => void
  children?: ReactNode
}) {
  const id = useId()
  const [text, setText] = useState('')
  const [error, setError] = useState<string | undefined>()

  async function confirm() {
    const problem = min === REASON_MIN && max === REASON_MAX ? reasonProblem(text) : text.trim().length < min ? `The ${label.toLowerCase()} must be at least ${min} characters.` : null
    if (problem) {
      setError(problem)
      throw new Error(problem)
    }
    setError(undefined)
    await onSubmit(text.trim())
  }

  return (
    <ConfirmDialog title={title} description={description} confirmLabel={confirmLabel} onConfirm={confirm} onCancel={onCancel}>
      {children}
      <FormField id={id} label={label} required hint={hint ?? `${min} to ${max} characters.`} error={error}>
        {(props) => <textarea {...props} className="field min-h-20 py-1" rows={3} maxLength={max} value={text} onChange={(event) => setText(event.target.value)} />}
      </FormField>
    </ConfirmDialog>
  )
}

/** Small labelled figure for a summary panel. */
export function Figure({ term, children, testId, strong }: { term: string; children: ReactNode; testId?: string; strong?: boolean }) {
  return (
    <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-0.5 border-b border-line py-1.5 last:border-b-0" data-testid={testId}>
      <dt className="text-sm text-ink-700">{term}</dt>
      <dd className={`num ${strong ? 'font-semibold' : 'font-medium'}`}>{children}</dd>
    </div>
  )
}

const RECON_TONE: Record<ReconciliationStatus, ChipTone> = { in_progress: 'proposed', pending_signoff: 'proposed', closed: 'closed' }

export function ReconStatusBadge({ status }: { status: ReconciliationStatus }) {
  return <Chip label={RECON_STATUS_LABEL[status]} tone={RECON_TONE[status]} />
}
