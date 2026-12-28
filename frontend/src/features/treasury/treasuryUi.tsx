import { useId } from 'react'
import { formatMinorPlain } from '../../services/money'
import type { FxPositionItem, FxRevaluationItem, LinkedDocument, TreasuryJournalLine } from '../../types/treasury'
import { sourceDocumentLink, useCurrencyFor, useDocLink } from '../documents/documentCommon'
import { Amount, FxText, GuardedLink, Note } from '../documents/DocumentUi'
import { formatBalance } from '../gl/glCommon'
import { Chip, RowList, type RowColumn } from '../bank/bankUi'
import type { ChipTone } from '../bank/bankMath'
import { ITEM_KIND_LABEL, SYNTHETIC_RATES_NOTE, type DateField } from './treasuryCommon'
import { isRevaluationLine, revaluationZeroText } from './treasuryMath'

/** A signed balance (Dr +) in words: "EUR 750,000.00 Dr" or "EUR 1,000.00 Cr". */
export function Balance({ minor, code }: { minor: number; code: string }) {
  const currency = useCurrencyFor()(code)
  return <span className="num whitespace-nowrap">{formatBalance(minor, currency)}</span>
}

/** A signed Dr + adjustment as "Gain of ..." / "Loss of ..." (never colour or sign alone). */
export function GainLoss({ minor, code }: { minor: number; code: string }) {
  return <FxText minor={minor} code={code} />
}

export function StatusChip({ label, tone }: { label: string; tone: ChipTone }) {
  return <Chip label={label} tone={tone} />
}

export function DocumentLink({ document }: { document: LinkedDocument }) {
  const link = useDocLink()
  const target = sourceDocumentLink(document.type, document.id, document.number)
  const permission = document.type === 'customer_invoice' ? 'ar.read' : 'ap.read'
  if (!target) return <span className="code">{document.number}</span>
  return (
    <GuardedLink permission={permission} to={link(target.path, target.params)} className="code">
      {document.number}
    </GuardedLink>
  )
}

function counterpartyText(item: FxPositionItem) {
  if (item.bank_account_code) return <span className="code">{item.bank_account_code}</span>
  if (!item.counterparty_code) return <span className="meta">None</span>
  return (
    <>
      <span className="code">{item.counterparty_code}</span> {item.counterparty_name ?? ''}
    </>
  )
}

function referenceText(item: FxPositionItem) {
  return (
    <>
      {item.reference ?? <span className="meta">None</span>}
      {item.linked_document ? (
        <>
          <br />
          <DocumentLink document={item.linked_document} />
        </>
      ) : null}
    </>
  )
}

function itemColumns(functional: string): RowColumn<FxPositionItem>[] {
  return [
    {
      key: 'account',
      header: 'Account',
      rowHeader: true,
      cell: (item) => (
        <>
          <span className="code">{item.account_code}</span> {item.account_name}
          <br />
          <span className="meta">{ITEM_KIND_LABEL[item.item_kind]}</span>
        </>
      ),
    },
    { key: 'currency', header: 'Currency', cell: (item) => item.currency_code },
    { key: 'party', header: 'Counterparty or bank account', cell: counterpartyText },
    { key: 'reference', header: 'Reference', cell: referenceText },
    { key: 'balance', header: 'Transaction balance', align: 'right', cell: (item) => <Balance minor={item.transaction_balance_minor} code={item.currency_code} /> },
    { key: 'carrying', header: `Carrying (${functional})`, align: 'right', cell: (item) => <Balance minor={item.carrying_minor} code={functional} /> },
  ]
}

/** The FX position: every foreign-currency monetary item with its balance and carrying amount. */
export function PositionItemsTable({ items, functional, label }: { items: readonly FxPositionItem[]; functional: string; label: string }) {
  return <RowList label={label} rows={items} columns={itemColumns(functional)} rowKey={(item) => `${item.account_code}|${item.currency_code}|${item.counterparty_code ?? item.bank_account_code ?? ''}|${item.reference ?? ''}`} />
}

/** A revaluation's items: the position columns plus the closing rate, the revalued amount and the unrealised gain or loss. */
export function RevaluationItemsTable({ items, functional, label }: { items: readonly FxRevaluationItem[]; functional: string; label: string }) {
  const columns: RowColumn<FxRevaluationItem>[] = [
    ...itemColumns(functional).slice(0, 1).map((column) => ({
      ...column,
      cell: (item: FxRevaluationItem) => (
        <>
          <span className="meta">Item {item.item_number}</span>
          <br />
          {column.cell(item)}
        </>
      ),
    })),
    ...itemColumns(functional).slice(1),
    { key: 'rate', header: 'Closing rate', align: 'right', cell: (item) => <span className="num">{item.closing_rate}</span> },
    { key: 'revalued', header: `Revalued (${functional})`, align: 'right', cell: (item) => <Balance minor={item.revalued_minor} code={functional} /> },
    { key: 'unrealised', header: 'Unrealised FX', align: 'right', cell: (item) => <GainLoss minor={item.unrealised_fx_minor} code={functional} /> },
  ]
  return <RowList label={label} rows={items} columns={columns} rowKey={(item) => item.item_number} />
}

/**
 * "12.00 USD @ 0.7900" that may wrap before the rate (so it cannot overflow a 390 px card) while the amount with its
 * currency, and the rate with its "@", each stay in one piece.
 */
export function TransactionAmount({ amount, rate }: { amount: string; rate: string }) {
  return (
    <span className="num" data-testid="txn-cell">
      <span className="whitespace-nowrap">{amount}</span> <span className="whitespace-nowrap">@ {rate}</span>
    </span>
  )
}

/** Journal lines as the FX journals carry them. A revaluation line of a foreign item shows its transaction amount 0 as "0.00 EUR (revaluation)". */
export function JournalLinesTable({ lines, functional, label }: { lines: readonly TreasuryJournalLine[]; functional: string; label: string }) {
  const currencyFor = useCurrencyFor()
  const columns: RowColumn<TreasuryJournalLine>[] = [
    { key: 'line', header: 'Line', rowHeader: true, cell: (line) => <span className="num">{line.line_number}</span> },
    {
      key: 'account',
      header: 'Account',
      cell: (line) => (
        <>
          <span className="code">{line.account_code}</span> {line.account_name}
        </>
      ),
    },
    { key: 'side', header: 'Side', cell: (line) => (line.side === 'Dr' ? 'Debit (Dr)' : 'Credit (Cr)') },
    { key: 'functional', header: `Amount (${functional})`, align: 'right', cell: (line) => <Amount minor={line.functional_amount_minor} code={functional} /> },
    {
      key: 'transaction',
      header: 'Transaction amount and rate',
      align: 'right',
      cell: (line) => (
        <TransactionAmount
          amount={isRevaluationLine(line) ? revaluationZeroText(line.currency_code, currencyFor(line.currency_code).minor_units) : `${formatMinorPlain(line.transaction_amount_minor, currencyFor(line.currency_code).minor_units)} ${line.currency_code}`}
          rate={line.exchange_rate}
        />
      ),
    },
    { key: 'party', header: 'Counterparty', cell: (line) => (line.counterparty_code ? <span className="code">{line.counterparty_code}</span> : <span className="meta">None</span>) },
    { key: 'reference', header: 'Reference', cell: (line) => line.reference ?? <span className="meta">None</span> },
  ]
  return <RowList label={label} rows={lines} columns={columns} rowKey={(line) => line.line_number} />
}

/** Dr and Cr totals under a journal. */
export function JournalTotals({ debit, credit, functional }: { debit: number; credit: number; functional: string }) {
  return (
    <p className="meta" data-testid="journal-totals">
      Total debits <Amount minor={debit} code={functional} />, total credits <Amount minor={credit} code={functional} />.{' '}
      {debit === credit ? 'The journal balances.' : 'The journal does NOT balance.'}
    </p>
  )
}

/** The statement that goes with every screen that shows a rate (AC18). */
export function SyntheticNote() {
  return (
    <Note tone="info" testId="synthetic-note">
      {SYNTHETIC_RATES_NOTE}
    </Note>
  )
}

/** A labelled date box bound to `useDateField`. */
export function DateInput({ label, field, className }: { label: string; field: DateField; className?: string }) {
  const id = useId()
  return (
    <div className={className}>
      <label htmlFor={id} className="label">
        {label}
      </label>
      <input id={id} type="date" className="field w-44" value={field.text} aria-invalid={field.invalid ? true : undefined} onChange={(event) => field.onChange(event.target.value)} />
      {field.invalid ? <p className="mt-1 text-[0.8125rem] font-medium text-danger-700">Enter a valid date.</p> : null}
    </div>
  )
}
