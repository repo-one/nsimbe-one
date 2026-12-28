import { useState, type ReactNode } from 'react'
import { useMe } from '../../app/session-context'
import { formatDate, formatTimestamp } from '../../services/format'
import type { BudgetCategory, DecisionAction, UserRef, WorkflowAudit } from '../../types/projects'
import { useDocLink } from '../documents/documentCommon'
import { Amount, Field, GuardedLink, Note, ResultNotice, DetailList } from '../documents/DocumentUi'
import { FormField } from '../documents/FormKit'
import { ReasonDialog, type RowColumn } from '../bank/bankUi'
import { useIsNarrow } from '../../hooks/useIsNarrow'
import { ConfirmDialog } from '../gl/GlUi'
import { Link } from 'react-router'
import { STATUS_LABEL } from './projectsCommon'
import type { Notice } from './useNotice'
import { CATEGORY_LABEL, type CategoryDrafts } from './projectsMath'

/** A 2 dp percentage from the server as "13.04%"; null shows "Not defined" and, when the server gave one, the reason. */
export function Pct({ value, reason, unit = '%' }: { value: string | null; reason?: string; unit?: string }) {
  if (value === null) {
    return (
      <span>
        Not defined{reason ? <span className="meta block font-normal">{reason}</span> : null}
      </span>
    )
  }
  return <span className="num">{`${value}${unit}`}</span>
}

/** A note the reader must see (honesty statements, flags). */
export function Statement({ children, testId, tone = 'info' }: { children: ReactNode; testId?: string; tone?: 'info' | 'warn' }) {
  return (
    <Note tone={tone} testId={testId}>
      {children}
    </Note>
  )
}

/** Shows the outcome line of `useNotice`. */
export function NoticeLine({ notice }: { notice: Notice }) {
  return <ResultNotice result={notice.result} />
}

/** A link to a journal in the General Ledger, only a link when the caller may read journals. */
export function JournalRef({ id, number }: { id: number; number: string | null }) {
  const link = useDocLink()
  return (
    <GuardedLink permission="gl.journals.read" to={link(`/gl/journals/${id}`)} className="code">
      {number ?? `Journal ${id}`}
    </GuardedLink>
  )
}

/** A link inside the Project Finance destination that keeps the entity. */
export function ProjectLink({ to, hash, children, className }: { to: string; hash?: string; children: ReactNode; className?: string }) {
  const link = useDocLink()
  return (
    <Link to={`${link(to)}${hash ? `#${hash}` : ''}`} className={className}>
      {children}
    </Link>
  )
}

/** Prepared / approved / rejected lines of a workflow record. */
export function WorkflowMeta({ record }: { record: WorkflowAudit & { status: string } }) {
  return (
    <DetailList>
      <Field term="Status">{STATUS_LABEL[record.status as keyof typeof STATUS_LABEL] ?? record.status}</Field>
      <Field term="Prepared by">
        {record.prepared_by.full_name}, {formatTimestamp(record.prepared_at)}
      </Field>
      {record.approved_by ? (
        <Field term="Approved by">
          {record.approved_by.full_name}
          {record.approved_at ? `, ${formatTimestamp(record.approved_at)}` : ''}
        </Field>
      ) : null}
      {record.rejected_by ? (
        <Field term="Rejected by">
          {record.rejected_by.full_name}
          {record.rejected_at ? `, ${formatTimestamp(record.rejected_at)}` : ''}
          {record.rejection_reason ? <span className="meta block font-normal">Reason: {record.rejection_reason}</span> : null}
        </Field>
      ) : null}
    </DetailList>
  )
}

interface RecordActionsProps {
  /** Names the record in button labels and dialogs ("variation VO-BTH-001"). */
  noun: string
  status: string
  allowed: readonly DecisionAction[]
  preparedBy: UserRef
  onApprove: () => Promise<unknown>
  onReject: (reason: string) => Promise<unknown>
  onDone: (message: string) => void
}

/**
 * Approve and reject for a pending record. A button exists only when the server lists the action in `allowed_actions`.
 * When a pending record is the caller's own, the reason is stated: someone else must decide it.
 */
export function RecordActions({ noun, status, allowed, preparedBy, onApprove, onReject, onDone }: RecordActionsProps) {
  const me = useMe()
  const [dialog, setDialog] = useState<DecisionAction | null>(null)
  const canApprove = allowed.includes('approve')
  const canReject = allowed.includes('reject')
  const own = preparedBy.id === me.user.id
  if (!canApprove && !canReject) {
    if (status !== 'pending_approval') return null
    return own ? (
      <Note testId="sod-note">You prepared this {noun}, so a different user must approve or reject it (segregation of duties).</Note>
    ) : (
      <p className="meta">Waiting for a user who may approve it.</p>
    )
  }
  return (
    <div className="flex flex-wrap items-center gap-2">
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
      {dialog === 'approve' ? (
        <ConfirmDialog
          title={`Approve ${noun}?`}
          description="Approval is recorded under your name and cannot be undone."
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
          description="The preparer sees your reason."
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

/** One box per category for a budget, a forecast or a take-on. Boxes are optional; the form decides what must be above 0. */
export function CategoryAmountFields({
  idBase,
  legend,
  categories,
  drafts,
  errors,
  currency,
  onChange,
}: {
  idBase: string
  legend: string
  categories: readonly BudgetCategory[]
  drafts: CategoryDrafts
  errors: Partial<Record<BudgetCategory, string>>
  currency: string
  onChange: (category: BudgetCategory, text: string) => void
}) {
  return (
    <fieldset className="space-y-2 rounded-md border border-line p-3">
      <legend className="px-1 font-semibold">{legend}</legend>
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
        {categories.map((category) => (
          <FormField key={category} id={`${idBase}-${category}`} label={`${CATEGORY_LABEL[category]} (${currency})`} required={false} error={errors[category]}>
            {(props) => <input {...props} className="field" inputMode="decimal" value={drafts[category] ?? ''} onChange={(event) => onChange(category, event.target.value)} />}
          </FormField>
        ))}
      </div>
    </fieldset>
  )
}

/** A dated heading line: "As at 31 Oct 2026, in GBP". */
export function AsAtLine({ asAt, currency }: { asAt: string; currency: string }) {
  return (
    <p className="meta">
      As at {formatDate(asAt)}. Every amount is in {currency}, the functional currency of this entity.
    </p>
  )
}

/** A signed ledger amount (debit positive) shown with Dr or Cr in words, never by sign or colour alone. */
export function DrCr({ minor, code }: { minor: number; code: string }) {
  return (
    <span className="whitespace-nowrap">
      <Amount minor={Math.abs(minor)} code={code} /> <span className="meta">{minor < 0 ? 'Cr' : 'Dr'}</span>
    </span>
  )
}

/**
 * A table, or a list of cards below 768 px (same contract as the shared RowList). On a card the label column is
 * `minmax(0,1fr)/auto`-sized and status chips may wrap, so a long chip or label wraps instead of widening the page at 390 px.
 */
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
          <li key={rowKey(row)} className="panel min-w-0 p-3" data-testid="list-card">
            <p className="break-words font-semibold">{title?.cell(row)}</p>
            <dl className="mt-2 grid grid-cols-[minmax(0,2fr)_minmax(0,3fr)] gap-x-3 gap-y-1">
              {columns
                .filter((column) => column !== title)
                .map((column) => (
                  <div key={column.key} className="contents">
                    <dt className="meta">{column.header}</dt>
                    <dd className={column.align === 'right' ? "min-w-0 break-words text-right [&_.status]:whitespace-normal" : "min-w-0 break-words [&_.status]:whitespace-normal"}>{column.cell(row)}</dd>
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
