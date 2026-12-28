import { useEffect, useId, useRef, useState, type FormEvent, type KeyboardEvent, type ReactNode } from 'react'
import { Link } from 'react-router'
import { useEntity } from '../../app/entity-context'
import { useCan } from '../../app/permissions'
import { EmptyState } from '../../components/DataState'
import { AlertIcon, CheckIcon, ClockIcon, CloseIcon, LockIcon, PencilIcon } from '../../components/icons'
import { formatMoney, type CurrencyFormat } from '../../services/money'
import type { Journal, JournalStatus, RejectionReason } from '../../types/gl'
import { sourceDocumentLink, useDocLink } from '../documents/documentCommon'
import { describeImbalance } from './journalForm'
import { SOURCE_LABEL, STATUS_LABEL, glLink, useCurrencyFor } from './glCommon'

const STATUS_STYLE: Record<JournalStatus, { className: string; Icon: typeof CheckIcon }> = {
  draft: { className: 'status-closed', Icon: PencilIcon },
  pending_approval: { className: 'status-future', Icon: ClockIcon },
  approved: { className: 'status-open', Icon: CheckIcon },
  posted: { className: 'status-open', Icon: LockIcon },
  rejected: { className: 'border-danger-700 bg-danger-50 text-danger-700', Icon: AlertIcon },
}

/** Status is text plus a distinct icon, never colour alone. */
export function JournalStatusBadge({ status }: { status: JournalStatus }) {
  const { className, Icon } = STATUS_STYLE[status]
  return (
    <span className={`status ${className}`}>
      <Icon />
      {STATUS_LABEL[status]}
    </span>
  )
}

export function Money({ minor, currency }: { minor: number; currency: CurrencyFormat }) {
  return <span className="num whitespace-nowrap">{formatMoney(minor, currency)}</span>
}

const FOCUSABLE =
  'a[href], button:not([disabled]), select:not([disabled]), input:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])'

interface ConfirmDialogProps {
  title: string
  description?: string
  confirmLabel: string
  /** Throw an Error to keep the dialog open and show its message. */
  onConfirm: () => Promise<void>
  onCancel: () => void
  children?: ReactNode
}

/** Modal confirmation: labelled, focus moves in and is trapped, Escape closes, focus returns to the opener. */
export function ConfirmDialog({ title, description, confirmLabel, onConfirm, onCancel, children }: ConfirmDialogProps) {
  const titleId = useId()
  const descriptionId = useId()
  const box = useRef<HTMLDivElement>(null)
  const [opener] = useState(() => (document.activeElement instanceof HTMLElement ? document.activeElement : null))
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    // A field if there is one; otherwise the primary action (never the close button).
    const target =
      box.current?.querySelector<HTMLElement>('input, select, textarea') ??
      box.current?.querySelector<HTMLElement>('button[type="submit"]') ??
      box.current?.querySelector<HTMLElement>(FOCUSABLE)
    target?.focus()
    return () => opener?.focus()
  }, [opener])

  function onKeyDown(event: KeyboardEvent<HTMLDivElement>) {
    if (event.key === 'Escape') {
      event.stopPropagation()
      if (!busy) onCancel()
      return
    }
    if (event.key !== 'Tab' || !box.current) return
    const items = Array.from(box.current.querySelectorAll<HTMLElement>(FOCUSABLE))
    const first = items[0]
    const last = items[items.length - 1]
    if (!first || !last) return
    if (event.shiftKey && document.activeElement === first) {
      event.preventDefault()
      last.focus()
    } else if (!event.shiftKey && document.activeElement === last) {
      event.preventDefault()
      first.focus()
    }
  }

  async function submit(event: FormEvent) {
    event.preventDefault()
    setBusy(true)
    setError(null)
    try {
      await onConfirm()
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'That did not work. Try again.')
      setBusy(false)
    }
  }

  return (
    <div className="fixed inset-0 z-40 flex items-center justify-center p-3" onKeyDown={onKeyDown}>
      <div className="absolute inset-0 bg-ink-900/60" aria-hidden="true" onClick={() => (busy ? undefined : onCancel())} />
      <div
        ref={box}
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        aria-describedby={description ? descriptionId : undefined}
        className="panel relative max-h-full w-full max-w-lg overflow-y-auto p-4 shadow-xl"
      >
        <form onSubmit={submit} noValidate>
          <div className="flex items-start justify-between gap-3">
            <h2 id={titleId}>{title}</h2>
            <button type="button" className="btn-quiet" onClick={onCancel} disabled={busy} aria-label="Close dialog">
              <CloseIcon />
            </button>
          </div>
          {description ? (
            <p id={descriptionId} className="meta mt-2">
              {description}
            </p>
          ) : null}
          <div className="mt-3 space-y-3">{children}</div>
          {error ? (
            <p role="alert" className="mt-3 flex items-start gap-2 text-danger-700">
              <AlertIcon className="mt-0.5 size-5" />
              {error}
            </p>
          ) : null}
          <div className="mt-4 flex flex-wrap justify-end gap-2">
            <button type="button" className="btn-secondary" onClick={onCancel} disabled={busy}>
              Cancel
            </button>
            <button type="submit" className="btn-primary" disabled={busy}>
              {busy ? 'Working...' : confirmLabel}
            </button>
          </div>
        </form>
      </div>
    </div>
  )
}

export function RejectionReasons({ reasons, imbalanceMinor, currency }: { reasons: RejectionReason[]; imbalanceMinor: number; currency: CurrencyFormat }) {
  return (
    <div>
      {imbalanceMinor !== 0 ? (
        <p className="font-semibold" data-testid="imbalance">
          Difference: {describeImbalance(imbalanceMinor, currency)}
        </p>
      ) : null}
      {reasons.length > 0 ? (
        <ul className="mt-1 list-disc space-y-1 pl-5">
          {reasons.map((reason, index) => (
            <li key={`${reason.code}-${index}`}>
              <span className="code">{reason.code}</span>: <span>{reason.message}</span>
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  )
}

export function JournalLinesTable({ journal, currency }: { journal: Journal; currency: CurrencyFormat }) {
  const currencyFor = useCurrencyFor()
  const can = useCan()
  const docLink = useDocLink()
  // Sub-ledger journals can carry foreign-currency lines: show currency, transaction amount and rate beside the functional figures.
  const showTransaction = journal.lines.some((line) => line.currency_code !== journal.currency_code)
  return (
    <div className="table-region" role="region" aria-label={`Lines of ${journal.display_number}`} tabIndex={0}>
      <table className="table">
        <caption className="sr-only">{`Lines of ${journal.display_number}`}</caption>
        <thead>
          <tr>
            <th scope="col">#</th>
            <th scope="col">Account</th>
            <th scope="col" className="text-right">
              Debit
            </th>
            <th scope="col" className="text-right">
              Credit
            </th>
            {showTransaction ? <th scope="col">Transaction (currency, amount, rate)</th> : null}
            <th scope="col">Project</th>
            <th scope="col">Cost centre</th>
            <th scope="col">Counterparty</th>
            <th scope="col">Reference</th>
            <th scope="col">Bank ref</th>
            <th scope="col">Description</th>
          </tr>
        </thead>
        <tbody>
          {journal.lines.map((line) => (
            <tr key={line.id}>
              <td className="num">{line.line_number}</td>
              <th scope="row">
                <span className="code">{line.account.code}</span> {line.account.name}
              </th>
              <td className="text-right">
                {line.side === 'Dr' ? <Money minor={line.functional_amount_minor} currency={currency} /> : null}
              </td>
              <td className="text-right">
                {line.side === 'Cr' ? <Money minor={line.functional_amount_minor} currency={currency} /> : null}
              </td>
              {showTransaction ? (
                <td className="whitespace-nowrap" data-testid={`transaction-${line.line_number}`}>
                  <Money minor={line.transaction_amount_minor} currency={currencyFor(line.currency_code)} /> @ <span className="num">{line.exchange_rate}</span>
                </td>
              ) : null}
              <td>
                {line.project ? (
                  can('projects.finance.read') ? (
                    <Link to={docLink(`/projects/${line.project.id}/summary`)} className="code">
                      {`${line.project.code} ${line.project.name}`}
                    </Link>
                  ) : (
                    `${line.project.code} ${line.project.name}`
                  )
                ) : (
                  ''
                )}
              </td>
              <td>{line.cost_centre ? line.cost_centre.code : ''}</td>
              <td>{line.counterparty_code ? `${line.counterparty_code} (${line.counterparty_type ?? ''})` : ''}</td>
              <td>{line.reference ?? ''}</td>
              <td className="code">{line.bank_ref ?? ''}</td>
              <td>{line.description ?? ''}</td>
            </tr>
          ))}
        </tbody>
        <tfoot>
          <tr>
            <th scope="row" colSpan={2} className="px-3 py-1.5 text-left font-semibold">
              Totals
            </th>
            <td className="px-3 py-1.5 text-right font-semibold">
              <Money minor={journal.total_debit_minor} currency={currency} />
            </td>
            <td className="px-3 py-1.5 text-right font-semibold">
              <Money minor={journal.total_credit_minor} currency={currency} />
            </td>
            <td colSpan={showTransaction ? 7 : 6} />
          </tr>
        </tfoot>
      </table>
    </div>
  )
}

/**
 * Where a journal came from: "Manual journal", or the sub-ledger document that posted it. The document links to its
 * page (supplier or customer invoice, credit note, payment batch, receipt).
 */
export function JournalSource({ journal }: { journal: Pick<Journal, 'source' | 'source_reference' | 'source_document'> }) {
  const { selection } = useEntity()
  const label = SOURCE_LABEL[journal.source] ?? journal.source
  const doc = journal.source_document
  if (!doc) return <span data-testid="journal-source">{journal.source_reference ? `${label}: ${journal.source_reference}` : label}</span>
  const target = sourceDocumentLink(doc.type, doc.id, doc.number)
  return (
    <span data-testid="journal-source">
      {label}:{' '}
      {target ? (
        <Link to={glLink(selection, target.path, target.params)} className="code">
          {doc.number}
        </Link>
      ) : (
        <span className="code">{doc.number}</span>
      )}
    </span>
  )
}

/** Shown instead of a journal that belongs to another entity than the one selected. Offers no actions. */
export function WrongEntity({ journalCompanyId, journalId }: { journalCompanyId: number; journalId: number }) {
  const { companies, selection } = useEntity()
  const owner = companies.find((company) => company.id === journalCompanyId)
  const ownerLabel = owner?.code ?? 'another entity'
  return (
    <div data-testid="wrong-entity">
      <EmptyState title={`This journal belongs to ${ownerLabel}`}>
        It is not shown under {selection}, so its amounts and actions are not offered here.
      </EmptyState>
      <p className="mt-3 flex flex-wrap gap-4">
        {owner ? <Link to={glLink(owner.code, `/gl/journals/${journalId}`)}>Switch to {owner.code} to open this journal</Link> : null}
        <Link to={glLink(selection, '/gl/journals')}>Back to {selection} journals</Link>
      </p>
    </div>
  )
}
