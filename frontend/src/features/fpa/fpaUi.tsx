import { useId, useState, type ReactNode } from 'react'
import { useMe } from '../../app/session-context'
import { AlertIcon, CheckIcon } from '../../components/icons'
import { useIsNarrow } from '../../hooks/useIsNarrow'
import { formatTimestamp } from '../../services/format'
import type { UserRef, VarianceStatus, WorkflowStatus } from '../../types/fpa'
import { ReasonDialog } from '../bank/bankUi'
import { parseSignedMoney } from '../bank/bankMath'
import type { DetailResult } from '../documents/documentCommon'
import { DetailList, Field, Note, ResultNotice } from '../documents/DocumentUi'
import { ConfirmDialog } from '../gl/GlUi'
import { sumMinor } from '../reporting/reportingCommon'
import { Money } from '../reporting/reportingUi'
import { shortMonth, VARIANCE_WORDS } from './fpaCommon'
import type { GridCell, GridEdits, GridMonth, GridRow } from './gridEdits'

// ---- Words, not colour ---------------------------------------------------------------------------------------------------

/** Favourable / adverse / on budget in words, with an icon of its own shape: never colour alone. */
export function VarianceBadge({ status }: { status: VarianceStatus }) {
  const tone = status === 'favourable' ? 'border-ok-700 bg-ok-50 text-ok-700' : status === 'adverse' ? 'border-danger-700 bg-danger-50 text-danger-700' : 'status-closed'
  return (
    <span className={`status ${tone}`} data-testid="variance-status" data-status={status}>
      {status === 'favourable' ? <CheckIcon /> : status === 'adverse' ? <AlertIcon /> : null}
      {VARIANCE_WORDS[status]}
    </span>
  )
}

/** A variance % from the server: a null shows "Not defined" with the server's reason. */
export function PctText({ value, reason }: { value: string | null; reason: string | null }) {
  if (value === null) {
    return (
      <span data-testid="variance-pct">
        Not defined
        {reason ? <span className="meta block font-normal">{reason}</span> : null}
      </span>
    )
  }
  return (
    <span className="num whitespace-nowrap" data-testid="variance-pct">
      {value}%
    </span>
  )
}

/** Prepared / submitted / approved / rejected lines of a budget or forecast. */
export function WorkflowMeta({ record }: { record: { prepared_by: UserRef | null; prepared_at: string | null; submitted_by: UserRef | null; submitted_at: string | null; approved_by: UserRef | null; approved_at: string | null; rejected_by: UserRef | null; rejected_at: string | null; reject_reason: string | null } }) {
  const line = (who: UserRef | null, at: string | null) => (who ? `${who.full_name}${at ? `, ${formatTimestamp(at)}` : ''}` : null)
  return (
    <DetailList>
      {record.prepared_by ? <Field term="Prepared by">{line(record.prepared_by, record.prepared_at)}</Field> : null}
      {record.submitted_by ? <Field term="Submitted by">{line(record.submitted_by, record.submitted_at)}</Field> : null}
      {record.approved_by ? <Field term="Approved by">{line(record.approved_by, record.approved_at)}</Field> : null}
      {record.rejected_by ? (
        <Field term="Rejected by">
          {line(record.rejected_by, record.rejected_at)}
          {record.reject_reason ? <span className="meta block font-normal">Reason: {record.reject_reason}</span> : null}
        </Field>
      ) : null}
    </DetailList>
  )
}

// ---- Workflow buttons ----------------------------------------------------------------------------------------------------

interface WorkflowProps {
  /** Names the record in labels and dialogs ("budget Budget v1"). */
  noun: string
  status: WorkflowStatus
  /** The server's `allowed_actions`: a button exists only for an action listed here. */
  allowed: readonly string[]
  preparedBy: UserRef | null
  onSubmit: () => Promise<unknown>
  onApprove: () => Promise<unknown>
  onReject: (reason: string) => Promise<unknown>
  onDone: (message: string) => void
  /** Extra buttons (copy, export) placed in the same row. */
  children?: ReactNode
}

/**
 * Submit, approve and reject by `allowed_actions`. When a submitted record is the caller's own, the reason there is no
 * approve button is stated: another user must decide it (segregation of duties).
 */
export function WorkflowBar({ noun, status, allowed, preparedBy, onSubmit, onApprove, onReject, onDone, children }: WorkflowProps) {
  const me = useMe()
  const [dialog, setDialog] = useState<'approve' | 'reject' | null>(null)
  const [busy, setBusy] = useState(false)
  const [problem, setProblem] = useState<DetailResult>(null)
  const canApprove = allowed.includes('approve')
  const canReject = allowed.includes('reject')
  const canSubmit = allowed.includes('submit')
  const own = preparedBy !== null && preparedBy.id === me.user.id

  async function submit() {
    setBusy(true)
    setProblem(null)
    try {
      await onSubmit()
      onDone(`The ${noun} was submitted for approval.`)
    } catch (error) {
      setProblem({ tone: 'error', message: error instanceof Error ? error.message : 'That did not work. Try again.' })
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="space-y-2" data-testid="workflow-bar">
      <div className="flex flex-wrap items-center gap-2">
        {canSubmit ? (
          <button type="button" className="btn-primary" disabled={busy} onClick={() => void submit()}>
            {busy ? 'Submitting...' : 'Submit for approval'}
            {' '}
            <span className="sr-only">{`(${noun})`}</span>
          </button>
        ) : null}
        {canApprove ? (
          <button type="button" className="btn-primary" aria-label={`Approve ${noun}`} onClick={() => setDialog('approve')}>
            Approve
          </button>
        ) : null}
        {canReject ? (
          <button type="button" className="btn-secondary" aria-label={`Reject ${noun}`} onClick={() => setDialog('reject')}>
            Reject
          </button>
        ) : null}
        {children}
      </div>
      {status === 'submitted' && !canApprove && !canReject ? (
        own ? (
          <Note testId="sod-note">You prepared this {noun}, so a different user must approve or reject it (segregation of duties).</Note>
        ) : (
          <p className="meta">Waiting for a user who may approve it.</p>
        )
      ) : null}
      {status === 'rejected' ? <p className="meta">A rejected {noun} is final. Prepare a new one.</p> : null}
      <ResultNotice result={problem} />
      {dialog === 'approve' ? (
        <ConfirmDialog
          title={`Approve ${noun}?`}
          description="Approval is recorded under your name. An approved record cannot be edited."
          confirmLabel="Approve"
          onCancel={() => setDialog(null)}
          onConfirm={async () => {
            await onApprove()
            setDialog(null)
            onDone(`The ${noun} was approved.`)
          }}
        />
      ) : null}
      {dialog === 'reject' ? (
        <ReasonDialog
          title={`Reject ${noun}?`}
          description="The preparer sees your reason. A rejected record is final: a new one must be prepared."
          confirmLabel="Reject"
          onCancel={() => setDialog(null)}
          onSubmit={async (reason) => {
            await onReject(reason)
            setDialog(null)
            onDone(`The ${noun} was rejected.`)
          }}
        />
      ) : null}
    </div>
  )
}

// ---- The 12-month grid ---------------------------------------------------------------------------------------------------

/** The row's full-year total from what is shown now (typed text where it parses, else the saved figure): exact integer arithmetic. */
function rowTotal(row: GridRow, edits: GridEdits, units: number): bigint {
  return sumMinor(
    row.cells.map((cell) => {
      const text = edits.textOf(row, cell)
      if (text.trim() === '') return 0
      const parsed = parseSignedMoney(text, units)
      return parsed.ok ? parsed.minor : (cell.minor ?? 0)
    }),
  )
}

function CellView({ row, cell, source, edits, currency, narrow }: { row: GridRow; cell: GridCell; source?: 'actual' | 'forecast'; edits: GridEdits; currency: string; narrow: boolean }) {
  const id = useId()
  if (cell.editable) {
    const error = edits.errorOf(row, cell)
    return (
      <div>
        <input
          id={id}
          className={`field ${narrow ? 'w-full' : 'w-32'} text-right`}
          inputMode="decimal"
          autoComplete="off"
          aria-label={`${row.code} ${shortMonth(cell.period)}, ${currency}`}
          aria-invalid={error ? true : undefined}
          aria-describedby={error ? `${id}-error` : undefined}
          value={edits.textOf(row, cell)}
          onChange={(event) => edits.setText(row, cell, event.target.value)}
          data-testid={`cell-${row.code}-${cell.period}`}
        />
        {error ? (
          <p id={`${id}-error`} className="mt-1 text-[0.8125rem] font-medium text-danger-700">
            {error}
          </p>
        ) : null}
      </div>
    )
  }
  return (
    <span className="relative" data-testid={`cell-${row.code}-${cell.period}`} data-source={source ?? 'saved'}>
      <Money minor={cell.minor ?? 0} code={currency} />
      {source === 'actual' ? <span className={narrow ? 'meta ml-1' : 'sr-only'}> actual (ledger)</span> : null}
    </span>
  )
}

/**
 * A 12-month grid by account. At 768 px and above it is a table that scrolls inside its own region; below that every account
 * becomes a card with one line per month (the Day 6 card pattern), so a phone never scrolls the page sideways. Cells that are
 * `editable` are number boxes; the others are read-only figures, and `actual` months are marked "actual (ledger)".
 */
export function MonthGrid({ label, currency, months, edits, units, testId }: { label: string; currency: string; months: GridMonth[]; edits: GridEdits; units: number; testId?: string }) {
  const narrow = useIsNarrow()
  const sourceOf = (period: string) => months.find((month) => month.period === period)?.source
  if (edits.rows.length === 0) return null
  if (narrow) {
    return (
      <ul className="space-y-2" aria-label={label} data-testid={testId}>
        {edits.rows.map((row) => (
          <li key={row.code} className="panel min-w-0 p-3" data-testid="grid-card">
            <p className="break-words font-semibold">
              <span className="code">{row.code}</span> {row.name}
            </p>
            <dl className="mt-2 grid grid-cols-[minmax(0,2fr)_minmax(0,3fr)] items-center gap-x-3 gap-y-1">
              {row.cells.map((cell) => (
                <div key={cell.period} className="contents">
                  <dt className="meta">{shortMonth(cell.period)}</dt>
                  <dd className="min-w-0 break-words text-right">
                    <CellView row={row} cell={cell} source={sourceOf(cell.period)} edits={edits} currency={currency} narrow />
                  </dd>
                </div>
              ))}
              <dt className="meta font-semibold">Full year</dt>
              <dd className="text-right font-semibold">
                <Money minor={rowTotal(row, edits, units)} code={currency} testId={`total-${row.code}`} strong />
              </dd>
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
            <th scope="col">Account</th>
            {months.map((month) => (
              <th key={month.period} scope="col" className="text-right">
                {shortMonth(month.period)}
                {month.source === 'actual' ? <span className="meta block font-normal">actual (ledger)</span> : null}
              </th>
            ))}
            <th scope="col" className="text-right">
              Full year
            </th>
          </tr>
        </thead>
        <tbody>
          {edits.rows.map((row) => (
            <tr key={row.code}>
              <th scope="row" className="sticky-col">
                <span className="code">{row.code}</span> {row.name}
              </th>
              {row.cells.map((cell) => (
                <td key={cell.period} className="text-right">
                  <CellView row={row} cell={cell} source={sourceOf(cell.period)} edits={edits} currency={currency} narrow={false} />
                </td>
              ))}
              <td className="text-right">
                <Money minor={rowTotal(row, edits, units)} code={currency} testId={`total-${row.code}`} strong />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

/** One summary of what is wrong with the typed cells, as an alert the reader hears. */
export function GridProblems({ problems }: { problems: GridEdits['problems'] }) {
  if (problems.length === 0) return null
  return (
    <div role="alert" className="panel border-danger-700 bg-danger-50 p-3 text-danger-700" data-testid="grid-problems">
      <p className="font-semibold">{problems.length === 1 ? 'There is 1 amount to correct before saving' : `There are ${problems.length} amounts to correct before saving`}</p>
      <ul className="list-inside list-disc">
        {problems.map((problem) => (
          <li key={`${problem.code}|${problem.period}`}>
            {problem.code} {shortMonth(problem.period)}: {problem.message}
          </li>
        ))}
      </ul>
    </div>
  )
}
