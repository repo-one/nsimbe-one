import { useId, useMemo, useState } from 'react'
import { Link, useParams } from 'react-router'
import { EmptyState } from '../../components/DataState'
import { AlertIcon, CheckIcon } from '../../components/icons'
import { PageHeader } from '../../components/PageHeader'
import { RequirePermission } from '../../components/RequirePermission'
import { useAnnouncement } from '../../hooks/useAnnouncer'
import { bankApi } from '../../services/bankApi'
import { formatDate, formatTimestamp, plural } from '../../services/format'
import { formatMoney } from '../../services/money'
import type {
  AdjustmentKind,
  AdjustmentLine,
  ReconAdjustment,
  ReconException,
  ReconLedgerLine,
  ReconMatch,
  ReconStatementRow,
  Reconciliation,
  ExceptionType,
} from '../../types/bank'
import { sourceDocumentLink, useCurrencyFor, useDocLink, type ActionSpec, type DetailContext } from '../documents/documentCommon'
import { ActionBar, BackLink, DetailList, DetailShell, Field, JournalLinkText, Note, ResultNotice } from '../documents/DocumentUi'
import { FormField } from '../documents/FormKit'
import { ConfirmDialog } from '../gl/GlUi'
import {
  ADJUSTMENT_LABEL,
  ADJUSTMENT_STATUS_LABEL,
  EXCEPTION_LABEL,
  EXCEPTION_ORDER,
  EXCEPTION_SINGULAR,
  EXCEPTION_STATUS_LABEL,
  MATCH_RULE_LABEL,
  RECON_STATUS_LABEL,
} from './bankCommon'
import { adjustmentSources, lineChip, lineIsFree, previewAdjustmentLines, reasonProblem, REASON_MAX, rowChip, rowIsFree, selectionTotals, signoffBlockers } from './bankMath'
import { Chip, Figure, Flow, ReasonDialog, ReconStatusBadge, RowList, type RowColumn } from './bankUi'

type Dialog =
  | { kind: 'confirm'; exception: ReconException }
  | { kind: 'reject'; exception: ReconException }
  | { kind: 'unmatch'; match: ReconMatch }
  | { kind: 'propose'; adjustment: AdjustmentKind }
  | { kind: 'approve'; adjustment: ReconAdjustment }
  | { kind: 'rejectAdjustment'; adjustment: ReconAdjustment }

// ---- Summary ------------------------------------------------------------------------------------------------------

function Summary({ rec }: { rec: Reconciliation }) {
  const code = rec.figures.currency_code
  const currency = useCurrencyFor()(code)
  const f = rec.figures
  const m = (minor: number) => formatMoney(minor, currency)
  const reconciled = f.unreconciled_difference_minor === 0
  return (
    <section aria-labelledby="figures-heading" className="panel p-4">
      <h2 id="figures-heading">Reconciliation statement</h2>
      <p className="meta mt-1">
        All figures are in {code}, the currency of the bank account.{' '}
        {f.is_snapshot ? 'These are the figures stored at sign-off.' : 'These figures are live: they change as you match items and as adjustment journals are posted.'}
      </p>
      <dl className="mt-3 max-w-2xl">
        <Figure term="Statement closing balance" testId="figure-statement_closing_balance_minor">
          {m(f.statement_closing_balance_minor)}
        </Figure>
        <Figure term="Ledger balance before adjustments" testId="figure-ledger_balance_before_adjustments_minor">
          {m(f.ledger_balance_before_adjustments_minor)}
        </Figure>
        <Figure term="Unadjusted difference" testId="figure-unadjusted_difference_minor">
          {m(f.unadjusted_difference_minor)}
        </Figure>
        <Figure term="Adjustments" testId="figure-adjustments_minor">
          {m(f.adjustments_minor)}
        </Figure>
        <Figure term="Adjusted ledger balance" testId="figure-adjusted_ledger_balance_minor">
          {m(f.adjusted_ledger_balance_minor)}
        </Figure>
        <Figure term="Unpresented payments" testId="figure-unpresented_payments_minor">
          {m(f.unpresented_payments_minor)}
        </Figure>
        <Figure term="Deposits in transit" testId="figure-deposits_in_transit_minor">
          {m(f.deposits_in_transit_minor)}
        </Figure>
        <Figure term="Reconciled bank balance" testId="figure-reconciled_bank_balance_minor">
          {m(f.reconciled_bank_balance_minor)}
        </Figure>
        <Figure term="Unreconciled difference" testId="figure-unreconciled_difference_minor" strong>
          {m(f.unreconciled_difference_minor)} <span className="font-normal">{reconciled ? '(reconciled)' : '(not reconciled)'}</span>
        </Figure>
      </dl>
      <h3 className="mt-4">Matching results</h3>
      <dl className="mt-2 max-w-2xl" aria-label="Matching results">
        <Figure term="Statement rows imported" testId="figure-statement_rows_imported">
          {f.statement_rows_imported}
        </Figure>
        <Figure term="Duplicate rows excluded" testId="figure-duplicate_rows_excluded">
          {f.duplicate_rows_excluded}
        </Figure>
        <Figure term="Auto-matched pairs" testId="figure-auto_matched_pairs">
          {f.auto_matched_pairs}
        </Figure>
        <Figure term="Reference mismatches" testId="figure-reference_mismatch_count">
          {f.reference_mismatch_count}
        </Figure>
        <Figure term="Bank fees" testId="figure-bank_fees">
          {plural(f.bank_fee_rows, 'row')}, {m(f.bank_fees_minor)}
        </Figure>
        <Figure term="Unmatched bank items to suspense" testId="figure-unmatched_bank">
          {plural(f.unmatched_bank_rows, 'row')}, {m(f.unmatched_bank_minor)}
        </Figure>
        <Figure term="Unpresented payment items" testId="figure-unpresented_payment_count">
          {f.unpresented_payment_count}
        </Figure>
        <Figure term="Deposits in transit items" testId="figure-deposit_in_transit_count">
          {f.deposit_in_transit_count}
        </Figure>
      </dl>
      <p className="meta mt-3 max-w-2xl">
        Unadjusted difference = statement closing balance - ledger balance before adjustments. Reconciled bank balance = statement closing balance - unpresented payments + deposits in transit.
        Unreconciled difference = reconciled bank balance - adjusted ledger balance.
      </p>
    </section>
  )
}

// ---- Statement rows and ledger lines, with manual matching ------------------------------------------------------

function Workbench({ rec, selectable, context }: { rec: Reconciliation; selectable: boolean; context: DetailContext }) {
  const code = rec.figures.currency_code
  const currency = useCurrencyFor()(code)
  const link = useDocLink()
  const reasonId = useId()
  const [rowIds, setRowIds] = useState<ReadonlySet<number>>(new Set())
  const [lineIds, setLineIds] = useState<ReadonlySet<number>>(new Set())
  const [reason, setReason] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const totals = useMemo(() => selectionTotals(rec.rows, rec.ledger_lines, rowIds, lineIds), [rec.rows, rec.ledger_lines, rowIds, lineIds])
  const reasonIssue = reasonProblem(reason)
  const picked = rowIds.size > 0 && lineIds.size > 0
  const canMatch = picked && totals.differenceMinor === 0 && reasonIssue === null && !busy
  const why = !picked ? 'Select at least one statement row and one ledger line.' : totals.differenceMinor !== 0 ? 'The totals of the two sides must be equal.' : (reasonIssue ?? '')
  const status = rowIds.size === 0 && lineIds.size === 0
    ? 'Nothing selected.'
    : `Statement rows ${formatMoney(totals.bankMinor, currency)}, ledger lines ${formatMoney(totals.ledgerMinor, currency)}. Difference ${formatMoney(totals.differenceMinor, currency)}${totals.differenceMinor === 0 ? ': the totals agree.' : ': the totals do not agree.'}`

  const toggle = (set: ReadonlySet<number>, id: number): ReadonlySet<number> => {
    const next = new Set(set)
    if (next.has(id)) next.delete(id)
    else next.add(id)
    return next
  }

  const rowColumns: RowColumn<ReconStatementRow>[] = [
    ...(selectable
      ? [
          {
            key: 'select',
            header: 'Select',
            cell: (row: ReconStatementRow) =>
              rowIsFree(row, rec.matches) ? (
                <input type="checkbox" className="size-5" aria-label={`Select statement row ${row.row_number} ${row.bank_txn_id}`} checked={rowIds.has(row.id)} onChange={() => setRowIds((set) => toggle(set, row.id))} />
              ) : (
                <span className="meta">-</span>
              ),
          },
        ]
      : []),
    { key: 'row', header: 'Row', rowHeader: true, cell: (row) => <span className="num">{row.row_number}</span> },
    { key: 'id', header: 'Bank transaction ID', cell: (row) => <span className="code">{row.bank_txn_id}</span> },
    { key: 'date', header: 'Date', cell: (row) => <span className="num whitespace-nowrap">{formatDate(row.txn_date)}</span> },
    { key: 'reference', header: 'Reference', cell: (row) => row.reference },
    { key: 'amount', header: 'Amount', align: 'right', cell: (row) => <Flow minor={row.amount_minor} code={code} /> },
    { key: 'status', header: 'Status', cell: (row) => <Chip {...rowChip(row, rec.matches, rec.exceptions)} /> },
  ]

  const lineColumns: RowColumn<ReconLedgerLine>[] = [
    ...(selectable
      ? [
          {
            key: 'select',
            header: 'Select',
            cell: (line: ReconLedgerLine) =>
              lineIsFree(line, rec.matches) ? (
                <input type="checkbox" className="size-5" aria-label={`Select ledger line ${line.reference ?? line.ledger_entry_id} dated ${line.gl_date}`} checked={lineIds.has(line.ledger_entry_id)} onChange={() => setLineIds((set) => toggle(set, line.ledger_entry_id))} />
              ) : (
                <span className="meta">-</span>
              ),
          },
        ]
      : []),
    { key: 'reference', header: 'Reference', rowHeader: true, cell: (line) => <span className="code">{line.reference ?? '-'}</span> },
    { key: 'date', header: 'GL date', cell: (line) => <span className="num whitespace-nowrap">{formatDate(line.gl_date)}</span> },
    {
      key: 'source',
      header: 'Source',
      cell: (line) => {
        const doc = line.source_document
        const target = doc ? sourceDocumentLink(doc.type, doc.id, doc.number) : null
        return (
          <>
            {line.description ?? ''}
            {doc ? (
              <>
                {line.description ? ' ' : ''}
                {target ? (
                  <Link to={link(target.path, target.params)} className="code">
                    {doc.number}
                  </Link>
                ) : (
                  <span className="code">{doc.number}</span>
                )}
              </>
            ) : null}
          </>
        )
      },
    },
    { key: 'amount', header: 'Amount', align: 'right', cell: (line) => <Flow minor={line.amount_minor} code={line.currency_code} /> },
    { key: 'bankref', header: 'Bank ref', cell: (line) => (line.bank_ref ? <span className="code">{line.bank_ref}</span> : '') },
    { key: 'journal', header: 'Journal', cell: (line) => <JournalLinkText journal={line.journal} /> },
    { key: 'status', header: 'Status', cell: (line) => <Chip {...lineChip(line, rec.matches, rec.exceptions)} /> },
  ]

  async function createMatch() {
    setBusy(true)
    setError(null)
    try {
      await bankApi.manualMatch(rec.id, { bank_transaction_ids: [...rowIds], ledger_entry_ids: [...lineIds], reason: reason.trim() })
      context.done('Manual match created.')
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'The match could not be created.')
      setBusy(false)
    }
  }

  return (
    <section aria-labelledby="workbench-heading" className="space-y-3">
      <h2 id="workbench-heading">Statement rows and ledger lines</h2>
      <div className="grid gap-4 xl:grid-cols-2">
        <div className="min-w-0 space-y-2">
          <h3>Statement rows ({rec.rows.length})</h3>
          <RowList label="Statement rows" rows={rec.rows} columns={rowColumns} rowKey={(row) => row.id} testId="statement-rows" />
        </div>
        <div className="min-w-0 space-y-2">
          <h3>Ledger lines ({rec.ledger_lines.length})</h3>
          {rec.ledger_lines.length === 0 ? (
            <EmptyState title="No ledger lines">There are no posted lines on the ledger account of this bank account up to the statement end date.</EmptyState>
          ) : (
            <RowList label="Ledger lines" rows={rec.ledger_lines} columns={lineColumns} rowKey={(line) => line.ledger_entry_id} testId="ledger-lines" />
          )}
        </div>
      </div>
      {selectable ? (
        <form
          aria-label="Manual match"
          className="panel space-y-3 p-4"
          onSubmit={(event) => {
            event.preventDefault()
            if (canMatch) void createMatch()
          }}
        >
          <h3>Match selected items manually</h3>
          <p className="meta">Tick the statement rows and the ledger lines that belong together. Their totals must be equal to the penny, and you must say why they match.</p>
          <p role="status" data-testid="match-totals" className="font-medium">
            {status}
          </p>
          <FormField id={reasonId} label="Reason for the match" required hint={`5 to ${REASON_MAX} characters. ${reason.trim().length} typed.`}>
            {(props) => <textarea {...props} className="field min-h-20 py-1" rows={3} maxLength={REASON_MAX} value={reason} onChange={(event) => setReason(event.target.value)} />}
          </FormField>
          {error ? (
            <p role="alert" className="flex items-start gap-2 text-danger-700">
              <AlertIcon className="mt-0.5 size-5" />
              {error}
            </p>
          ) : null}
          <div className="flex flex-wrap items-center gap-3">
            <button type="submit" className="btn-primary" disabled={!canMatch} aria-describedby={canMatch ? undefined : `${reasonId}-why`}>
              {busy ? 'Working...' : 'Create manual match'}
            </button>
            {!canMatch && !busy ? (
              <p id={`${reasonId}-why`} className="meta" data-testid="match-blocker">
                Not available yet: {why}
              </p>
            ) : null}
          </div>
        </form>
      ) : null}
    </section>
  )
}

// ---- Exceptions ---------------------------------------------------------------------------------------------------

function Exceptions({ rec, onDialog }: { rec: Reconciliation; onDialog: (dialog: Dialog) => void }) {
  const code = rec.figures.currency_code
  const rowById = new Map(rec.rows.map((row) => [row.id, row]))
  const lineById = new Map(rec.ledger_lines.map((line) => [line.ledger_entry_id, line]))
  const columns: RowColumn<ReconException>[] = [
    {
      key: 'bank',
      header: 'Statement row',
      rowHeader: true,
      cell: (exception) => {
        const row = exception.bank_transaction_id === null ? undefined : rowById.get(exception.bank_transaction_id)
        return row ? (
          <>
            <span className="code">{row.bank_txn_id}</span> <span className="meta">row {row.row_number}</span>
            <br />
            {row.reference}
          </>
        ) : (
          <span className="meta">No statement row</span>
        )
      },
    },
    {
      key: 'line',
      header: 'Ledger line',
      cell: (exception) => {
        const line = exception.ledger_entry_id === null ? undefined : lineById.get(exception.ledger_entry_id)
        return line ? (
          <>
            <span className="code">{line.reference ?? '-'}</span> <span className="meta">{formatDate(line.gl_date)}</span>
          </>
        ) : (
          <span className="meta">No ledger line</span>
        )
      },
    },
    { key: 'amount', header: 'Amount', align: 'right', cell: (exception) => <Flow minor={exception.amount_minor} code={code} /> },
    { key: 'rule', header: 'Rule', cell: (exception) => exception.rule },
    { key: 'status', header: 'Status', cell: (exception) => EXCEPTION_STATUS_LABEL[exception.status] },
    { key: 'resolution', header: 'Resolution', cell: (exception) => exception.resolution ?? exception.note ?? '' },
    {
      key: 'actions',
      header: 'Action',
      cell: (exception) => {
        const row = exception.bank_transaction_id === null ? undefined : rowById.get(exception.bank_transaction_id)
        const name = row ? `row ${row.row_number}` : `exception ${exception.id}`
        return (
          <span className="flex flex-wrap gap-2">
            {exception.allowed_actions.includes('confirm') ? (
              <button type="button" className="btn-secondary" aria-label={`Confirm match for ${name}`} onClick={() => onDialog({ kind: 'confirm', exception })}>
                Confirm match
              </button>
            ) : null}
            {exception.allowed_actions.includes('reject') ? (
              <button type="button" className="btn-secondary" aria-label={`Reject proposal for ${name}`} onClick={() => onDialog({ kind: 'reject', exception })}>
                Reject proposal
              </button>
            ) : null}
          </span>
        )
      },
    },
  ]
  const groups = EXCEPTION_ORDER.map((type) => ({ type, items: rec.exceptions.filter((exception) => exception.exception_type === type) })).filter((group) => group.items.length > 0)
  return (
    <section aria-labelledby="exceptions-heading" className="space-y-3">
      <h2 id="exceptions-heading">Exceptions</h2>
      {groups.length === 0 ? (
        <EmptyState title="No exceptions">Run matching to find duplicates, mismatches, fees, unmatched items and timing differences.</EmptyState>
      ) : (
        groups.map((group) => (
          <section key={group.type} aria-labelledby={`exceptions-${group.type}`} className="space-y-2">
            <h3 id={`exceptions-${group.type}`}>{`${EXCEPTION_LABEL[group.type]} (${group.items.length})`}</h3>
            <RowList label={EXCEPTION_SINGULAR[group.type as ExceptionType]} rows={group.items} columns={columns} rowKey={(exception) => exception.id} />
          </section>
        ))
      )}
    </section>
  )
}

// ---- Adjustments --------------------------------------------------------------------------------------------------

function JournalLinesPreview({ lines, code, label }: { lines: AdjustmentLine[]; code: string; label: string }) {
  const columns: RowColumn<AdjustmentLine>[] = [
    { key: 'n', header: '#', rowHeader: true, cell: (line) => <span className="num">{line.line_number}</span> },
    {
      key: 'account',
      header: 'Account',
      cell: (line) => (
        <>
          <span className="code">{line.account.code}</span> {line.account.name}
        </>
      ),
    },
    { key: 'side', header: 'Dr/Cr', cell: (line) => line.side },
    { key: 'amount', header: 'Amount', align: 'right', cell: (line) => <JournalAmount minor={line.amount_minor} code={code} /> },
    { key: 'ref', header: 'Bank ref', cell: (line) => <span className="code">{line.bank_ref}</span> },
  ]
  return <RowList label={label} rows={lines} columns={columns} rowKey={(line) => line.line_number} />
}

function JournalAmount({ minor, code }: { minor: number; code: string }) {
  const currency = useCurrencyFor()(code)
  return <span className="num whitespace-nowrap">{formatMoney(minor, currency)}</span>
}

function Adjustments({ rec, allowed, onDialog }: { rec: Reconciliation; allowed: boolean; onDialog: (dialog: Dialog) => void }) {
  const code = rec.figures.currency_code
  const proposals = (['bank_charges', 'suspense'] as AdjustmentKind[]).filter(
    (kind) => allowed && adjustmentSources(rec, kind).length > 0 && !rec.adjustments.some((adjustment) => adjustment.kind === kind && adjustment.status === 'pending_approval'),
  )
  return (
    <section aria-labelledby="adjustments-heading" className="space-y-3">
      <h2 id="adjustments-heading">Adjustment journals</h2>
      <p className="meta">
        Bank fees and unidentified items are put right by journals. One person prepares a journal, a different person approves it, and approval posts it to the ledger.
      </p>
      {proposals.length > 0 ? (
        <div className="flex flex-wrap gap-2">
          {proposals.map((kind) => (
            <button key={kind} type="button" className="btn-secondary" onClick={() => onDialog({ kind: 'propose', adjustment: kind })}>
              {kind === 'bank_charges' ? 'Propose bank charges journal' : 'Propose suspense journal'}
            </button>
          ))}
        </div>
      ) : null}
      {rec.adjustments.length === 0 ? (
        <EmptyState title="No adjustment journals">None has been prepared for this reconciliation.</EmptyState>
      ) : (
        rec.adjustments.map((adjustment) => (
          <article key={adjustment.id} aria-label={`${ADJUSTMENT_LABEL[adjustment.kind]} ${adjustment.id}`} className="panel space-y-2 p-4" data-testid={`adjustment-${adjustment.id}`}>
            <h3>{ADJUSTMENT_LABEL[adjustment.kind]}</h3>
            <DetailList>
              <Field term="Status">
                <Chip label={ADJUSTMENT_STATUS_LABEL[adjustment.status]} tone={adjustment.status === 'posted' ? 'ok' : adjustment.status === 'rejected' ? 'attention' : 'proposed'} />
              </Field>
              <Field term="GL date">{formatDate(adjustment.gl_date)}</Field>
              <Field term="Total">
                <JournalAmount minor={adjustment.total_minor} code={code} />
              </Field>
              <Field term="Prepared by">
                {adjustment.prepared_by.full_name}, {formatTimestamp(adjustment.prepared_at)}
              </Field>
              {adjustment.approved_by ? (
                <Field term="Approved by">
                  {adjustment.approved_by.full_name}
                  {adjustment.approved_at ? `, ${formatTimestamp(adjustment.approved_at)}` : ''}
                </Field>
              ) : null}
              {adjustment.rejected_by ? (
                <Field term="Rejected by">
                  {adjustment.rejected_by.full_name}
                  {adjustment.rejected_at ? `, ${formatTimestamp(adjustment.rejected_at)}` : ''}: {adjustment.rejection_reason}
                </Field>
              ) : null}
              <Field term="Journal">
                <JournalLinkText journal={adjustment.journal} />
              </Field>
            </DetailList>
            <JournalLinesPreview lines={adjustment.lines} code={code} label={`Lines of the ${ADJUSTMENT_LABEL[adjustment.kind].toLowerCase()}`} />
            {adjustment.allowed_actions.length > 0 ? (
              <p className="flex flex-wrap gap-2">
                {adjustment.allowed_actions.includes('approve') ? (
                  <button type="button" className="btn-primary" onClick={() => onDialog({ kind: 'approve', adjustment })}>
                    Approve and post
                  </button>
                ) : null}
                {adjustment.allowed_actions.includes('reject') ? (
                  <button type="button" className="btn-secondary" onClick={() => onDialog({ kind: 'rejectAdjustment', adjustment })}>
                    Reject journal
                  </button>
                ) : null}
              </p>
            ) : null}
          </article>
        ))
      )}
    </section>
  )
}

// ---- Matches ------------------------------------------------------------------------------------------------------

function Matches({ rec, onDialog }: { rec: Reconciliation; onDialog: (dialog: Dialog) => void }) {
  const rowById = new Map(rec.rows.map((row) => [row.id, row]))
  const lineById = new Map(rec.ledger_lines.map((line) => [line.ledger_entry_id, line]))
  const columns: RowColumn<ReconMatch>[] = [
    { key: 'rule', header: 'Match', rowHeader: true, cell: (match) => MATCH_RULE_LABEL[match.rule] },
    {
      key: 'rows',
      header: 'Statement rows',
      cell: (match) => match.bank_transaction_ids.map((id) => rowById.get(id)?.bank_txn_id ?? `#${id}`).join(', '),
    },
    {
      key: 'lines',
      header: 'Ledger lines',
      cell: (match) => match.ledger_entry_ids.map((id) => lineById.get(id)?.reference ?? `#${id}`).join(', '),
    },
    { key: 'reason', header: 'Reason', cell: (match) => match.reason ?? '' },
    { key: 'by', header: 'Made by', cell: (match) => `${match.created_by.full_name}, ${formatTimestamp(match.created_at)}` },
    {
      key: 'status',
      header: 'Status',
      cell: (match) =>
        match.status === 'active' ? (
          <Chip label="Active" tone="ok" />
        ) : (
          <>
            <Chip label="Reversed" tone="closed" />
            <br />
            <span className="meta">
              {match.reversed_by?.full_name}
              {match.reversed_at ? `, ${formatTimestamp(match.reversed_at)}` : ''}: {match.reversal_reason}
            </span>
          </>
        ),
    },
    {
      key: 'action',
      header: 'Action',
      cell: (match) =>
        match.allowed_actions.includes('reverse') ? (
          <button type="button" className="btn-secondary" aria-label={`Undo match ${match.id}, ${MATCH_RULE_LABEL[match.rule].toLowerCase()}`} onClick={() => onDialog({ kind: 'unmatch', match })}>
            Undo match
          </button>
        ) : null,
    },
  ]
  return (
    <section aria-labelledby="matches-heading" className="space-y-3">
      <h2 id="matches-heading">Matches ({rec.matches.filter((match) => match.status === 'active').length} active)</h2>
      {rec.matches.length === 0 ? (
        <EmptyState title="No matches yet">Matches made by the rules or by a person are listed here. An undone match is kept for audit.</EmptyState>
      ) : (
        <RowList label="Matches" rows={rec.matches} columns={columns} rowKey={(match) => match.id} />
      )}
    </section>
  )
}

// ---- Dialogs ------------------------------------------------------------------------------------------------------

function Dialogs({ rec, dialog, close, context }: { rec: Reconciliation; dialog: Dialog; close: () => void; context: DetailContext }) {
  const code = rec.figures.currency_code
  const currency = useCurrencyFor()(code)
  const finish = (message: string) => {
    close()
    context.done(message)
  }
  const rowOf = (exception: ReconException) => rec.rows.find((row) => row.id === exception.bank_transaction_id)
  const lineOf = (exception: ReconException) => rec.ledger_lines.find((line) => line.ledger_entry_id === exception.ledger_entry_id)

  switch (dialog.kind) {
    case 'confirm':
    case 'reject': {
      const row = rowOf(dialog.exception)
      const line = lineOf(dialog.exception)
      const confirming = dialog.kind === 'confirm'
      return (
        <ReasonDialog
          title={confirming ? 'Confirm proposed match' : 'Reject proposed match'}
          description={
            confirming
              ? 'The amounts and dates agree but the references do not. Confirming makes this a manual match, and you must say why they belong together.'
              : 'Rejecting returns the statement row and the ledger line to the remaining rules (R3 to R5).'
          }
          confirmLabel={confirming ? 'Confirm match' : 'Reject proposal'}
          onCancel={close}
          onSubmit={async (reason) => {
            if (confirming) await bankApi.confirmProposal(rec.id, dialog.exception.id, reason)
            else await bankApi.rejectProposal(rec.id, dialog.exception.id, reason)
            finish(confirming ? 'Proposed match confirmed as a manual match.' : 'Proposal rejected.')
          }}
        >
          <dl className="grid grid-cols-[max-content_1fr] gap-x-3 gap-y-1">
            <dt className="meta">Statement row</dt>
            <dd>{row ? `${row.bank_txn_id}: ${row.reference}` : '-'}</dd>
            <dt className="meta">Ledger line</dt>
            <dd>{line ? `${line.reference ?? '-'} dated ${formatDate(line.gl_date)}` : '-'}</dd>
            <dt className="meta">Amount</dt>
            <dd>{formatMoney(dialog.exception.amount_minor, currency)}</dd>
          </dl>
        </ReasonDialog>
      )
    }
    case 'unmatch':
      return (
        <ReasonDialog
          title="Undo match"
          description="The match stays on record, marked as reversed, and its rows and lines go back to being unmatched."
          confirmLabel="Undo match"
          onCancel={close}
          onSubmit={async (reason) => {
            await bankApi.reverseMatch(rec.id, dialog.match.id, reason)
            finish('Match undone.')
          }}
        />
      )
    case 'propose': {
      const kind = dialog.adjustment
      const lines = previewAdjustmentLines(kind, adjustmentSources(rec, kind), rec.rules, rec.bank_account.gl_account)
      const total = lines.filter((line) => line.side === 'Dr').reduce((sum, line) => sum + line.amount_minor, 0)
      return (
        <ConfirmDialog
          title={kind === 'bank_charges' ? 'Propose bank charges journal' : 'Propose suspense journal'}
          description={`These are the lines that will be prepared, dated ${formatDate(rec.period_end)}. A different person must approve the journal before it posts.`}
          confirmLabel="Prepare journal for approval"
          onCancel={close}
          onConfirm={async () => {
            await bankApi.proposeAdjustment(rec.id, kind)
            finish(kind === 'bank_charges' ? 'Bank charges journal prepared for approval.' : 'Suspense journal prepared for approval.')
          }}
        >
          <JournalLinesPreview lines={lines} code={code} label="Journal lines that will be prepared" />
          <p data-testid="proposal-total" className="font-medium">
            Total {formatMoney(total, currency)} debit and {formatMoney(total, currency)} credit.
          </p>
        </ConfirmDialog>
      )
    }
    case 'approve':
      return (
        <ConfirmDialog
          title="Approve and post journal"
          description={`Approving posts this ${ADJUSTMENT_LABEL[dialog.adjustment.kind].toLowerCase()} to the ledger with GL date ${formatDate(dialog.adjustment.gl_date)}. It cannot be edited afterwards.`}
          confirmLabel="Approve and post"
          onCancel={close}
          onConfirm={async () => {
            await bankApi.approveAdjustment(rec.id, dialog.adjustment.id)
            finish('Journal approved and posted.')
          }}
        >
          <JournalLinesPreview lines={dialog.adjustment.lines} code={code} label="Journal lines to be posted" />
        </ConfirmDialog>
      )
    case 'rejectAdjustment':
      return (
        <ReasonDialog
          title="Reject journal"
          description="The journal is not posted and the fees or unidentified items stay open for a new proposal."
          confirmLabel="Reject journal"
          onCancel={close}
          onSubmit={async (reason) => {
            await bankApi.rejectAdjustment(rec.id, dialog.adjustment.id, reason)
            finish('Journal rejected.')
          }}
        />
      )
  }
}

// ---- The page -----------------------------------------------------------------------------------------------------

function Workspace({ rec, context }: { rec: Reconciliation; context: DetailContext }) {
  const link = useDocLink()
  const currency = useCurrencyFor()(rec.figures.currency_code)
  const [dialog, setDialog] = useState<Dialog | null>(null)
  const closed = rec.status === 'closed'
  const differenceText = formatMoney(rec.figures.unreconciled_difference_minor, currency)
  const blockers = closed ? [] : signoffBlockers(rec, differenceText)
  const activeMatches = rec.matches.filter((match) => match.status === 'active').length
  useAnnouncement(`${rec.session_number}: ${RECON_STATUS_LABEL[rec.status]}. Unreconciled difference ${differenceText}.`)

  const specs: Record<string, ActionSpec> = {
    run_matching: {
      label: 'Run matching again',
      title: 'Run matching again',
      description: 'Keeps the active matches and resolved exceptions and works out the open ones again from the statement and the ledger.',
      confirmLabel: 'Run matching',
      run: async () => {
        await bankApi.runMatching(rec.id)
        return { message: 'Matching run again.' }
      },
    },
    submit: {
      label: 'Submit for sign-off',
      title: 'Submit for sign-off',
      description: `Submit ${rec.session_number} for sign-off. The unreconciled difference is ${differenceText}. A different person must sign it off, and the server refuses it while anything blocking is open.`,
      confirmLabel: 'Submit for sign-off',
      variant: 'primary',
      run: async () => {
        await bankApi.submit(rec.id)
        return { message: `${rec.session_number} submitted for sign-off.` }
      },
    },
    sign_off: {
      label: 'Sign off',
      title: 'Sign off reconciliation',
      description: `You are signing off ${rec.session_number} for ${formatDate(rec.period_start)} to ${formatDate(rec.period_end)}. The unreconciled difference is ${differenceText}. Sign-off stores the figures and locks the reconciliation, its matches and its exceptions: they cannot be changed afterwards.`,
      confirmLabel: 'Sign off',
      variant: 'primary',
      run: async () => {
        await bankApi.signOff(rec.id)
        return { message: `${rec.session_number} signed off and closed.` }
      },
    },
    reject_signoff: {
      label: 'Reject sign-off',
      title: 'Reject sign-off',
      description: `Returns ${rec.session_number} to in progress, with your reason shown to the preparer. The unreconciled difference is ${differenceText}.`,
      confirmLabel: 'Reject sign-off',
      fields: [{ key: 'reason', label: 'Reason', type: 'textarea', required: true, min: 5, max: 500, hint: '5 to 500 characters.' }],
      run: async (values) => {
        await bankApi.rejectSignOff(rec.id, values.reason ?? '')
        return { message: `Sign-off rejected. ${rec.session_number} is back in progress.` }
      },
    },
  }

  const editable = rec.status === 'in_progress'
  return (
    <div className="space-y-5">
      <ResultNotice result={context.result} />
      <section aria-labelledby="session-heading" className="panel p-4">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <h2 id="session-heading">
            <span className="code">{rec.session_number}</span>
          </h2>
          <ReconStatusBadge status={rec.status} />
        </div>
        <DetailList>
          <Field term="Bank account">
            <Link to={link(`/bank/accounts/${rec.bank_account.id}`)} className="code">
              {rec.bank_account.code}
            </Link>{' '}
            {rec.bank_account.name} ({rec.bank_account.currency_code}), ledger account <span className="code">{rec.bank_account.gl_account.code}</span>
          </Field>
          <Field term="Statement">
            <Link to={link(`/bank/statements/${rec.statement_id}`)} className="code">
              {rec.statement_reference}
            </Link>
          </Field>
          <Field term="Period">
            {formatDate(rec.period_start)} to {formatDate(rec.period_end)}
          </Field>
          <Field term="Prepared by">
            {rec.prepared_by.full_name}, {formatTimestamp(rec.created_at)}
          </Field>
          {rec.submitted_by ? (
            <Field term="Submitted by">
              {rec.submitted_by.full_name}
              {rec.submitted_at ? `, ${formatTimestamp(rec.submitted_at)}` : ''}
            </Field>
          ) : null}
          {rec.signed_off_by ? (
            <Field term="Signed off by">
              {rec.signed_off_by.full_name}
              {rec.signed_off_at ? `, ${formatTimestamp(rec.signed_off_at)}` : ''}
            </Field>
          ) : null}
          <Field term="Matches">{activeMatches} active</Field>
        </DetailList>
      </section>
      {closed ? (
        <Note tone="info" testId="closed-note">
          This reconciliation is closed and read-only. It was prepared by {rec.prepared_by.full_name}
          {rec.signed_off_by ? ` and signed off by ${rec.signed_off_by.full_name}${rec.signed_off_at ? ` on ${formatTimestamp(rec.signed_off_at)}` : ''}` : ''}. Its figures, matches and exceptions cannot be changed.
        </Note>
      ) : null}
      {rec.signoff_rejection && editable ? (
        <Note testId="signoff-rejection">
          Sign-off was rejected by {rec.signoff_rejection.rejected_by.full_name} on {formatTimestamp(rec.signoff_rejection.rejected_at)}: {rec.signoff_rejection.reason}
        </Note>
      ) : null}
      <Summary rec={rec} />
      {!closed && blockers.length > 0 ? (
        <Note testId="signoff-blockers">Before sign-off is possible: {blockers.join('; ')}.</Note>
      ) : null}
      {!closed && blockers.length === 0 ? (
        <p className="flex items-center gap-2 text-ok-700" data-testid="signoff-ready">
          <CheckIcon className="size-5" />
          Nothing blocks sign-off: no open exceptions, no pending journals, and the unreconciled difference is {differenceText}.
        </p>
      ) : null}
      <ActionBar
        allowed={rec.allowed_actions}
        order={['run_matching', 'submit', 'sign_off', 'reject_signoff']}
        specs={specs}
        onDone={context.done}
        emptyText={closed ? 'This reconciliation is closed. There is nothing more to do.' : 'No actions are available to you on this reconciliation right now.'}
      />
      <Workbench rec={rec} selectable={editable && rec.allowed_actions.includes('manual_match')} context={context} />
      <Exceptions rec={rec} onDialog={setDialog} />
      <Adjustments rec={rec} allowed={editable && rec.allowed_actions.includes('propose_adjustment')} onDialog={setDialog} />
      <Matches rec={rec} onDialog={setDialog} />
      {dialog ? <Dialogs rec={rec} dialog={dialog} close={() => setDialog(null)} context={context} /> : null}
      <BackLink to={link('/bank/reconciliations')}>Back to reconciliations</BackLink>
    </div>
  )
}

export function ReconciliationPage() {
  const id = Number(useParams().id)
  return (
    <>
      <PageHeader title="Reconciliation">A bank statement matched against the ledger. Every figure is worked out from the statement and the ledger, never typed in.</PageHeader>
      <RequirePermission permission="bank.read" what="reconciliations">
        {Number.isInteger(id) && id > 0 ? (
          <DetailShell id={id} what="reconciliation" load={(sessionId, signal) => bankApi.reconciliation(sessionId, signal)}>
            {(rec, context) => <Workspace rec={rec} context={context} />}
          </DetailShell>
        ) : (
          <EmptyState title="Reconciliation not found">There is no reconciliation at this address.</EmptyState>
        )}
      </RequirePermission>
    </>
  )
}

