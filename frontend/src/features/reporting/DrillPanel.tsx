import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router'
import { useCan } from '../../app/permissions'
import { ResourceView } from '../../components/DataState'
import { useResource } from '../../hooks/useResource'
import { formatDate } from '../../services/format'
import { reportsApi } from '../../services/reportsApi'
import type { Drill, DrillAccount, DrillEntry, DrillRequest, DrillSourceDocument } from '../../types/reporting'
import { RowList } from '../projects/projectsUi'
import type { RowColumn } from '../bank/bankUi'
import { useCompany, useCurrencyFor, useDocLink } from '../documents/documentCommon'
import { GuardedLink } from '../documents/DocumentUi'
import { formatBracket, formatDrCr, SOURCE_PERMISSION, SOURCE_TYPE_LABEL, sumMinor } from './reportingCommon'
import { Money } from './reportingUi'

interface Step {
  request: DrillRequest
  label: string
}

function SourceDocument({ doc }: { doc: DrillSourceDocument }) {
  const can = useCan()
  const link = useDocLink()
  const text = `${SOURCE_TYPE_LABEL[doc.type] ?? doc.type} ${doc.number}`
  const needs = SOURCE_PERMISSION[doc.type] ?? []
  const allowed = needs.length === 0 || needs.some((code) => can(code))
  // A document type with no page of its own (a supplier payment, a reimbursement) shows its number only.
  // The API sends no link for a reimbursement, but its id is the batch id (drill engine), and the batch page exists.
  const path = doc.link ?? (doc.type === 'expense_reimbursement' ? `/expenses/reimbursements/${doc.id}` : null)
  if (!path || !allowed) return <span data-testid="source-document-text">{text}</span>
  return (
    <Link to={link(path)} className="max-md:inline-flex max-md:min-h-11 max-md:items-center" data-testid="source-document-link">
      {text}
    </Link>
  )
}

function entryColumns(code: string): RowColumn<DrillEntry>[] {
  return [
    {
      key: 'journal',
      header: 'Journal',
      rowHeader: true,
      cell: (entry) => (
        <JournalLink entry={entry} />
      ),
    },
    { key: 'date', header: 'Date', cell: (entry) => <span className="num whitespace-nowrap">{formatDate(entry.gl_date)}</span> },
    { key: 'line', header: 'Line', cell: (entry) => <span className="num">{entry.line_number}</span> },
    {
      key: 'description',
      header: 'Description',
      cell: (entry) => (
        <>
          {entry.description ?? <span className="meta">No description</span>}
          {entry.project_code || entry.counterparty_code || entry.reference || entry.bank_ref ? (
            <span className="meta block">{[entry.project_code && `Project ${entry.project_code}`, entry.counterparty_code, entry.reference, entry.bank_ref].filter(Boolean).join(', ')}</span>
          ) : null}
        </>
      ),
    },
    { key: 'source', header: 'Source document', cell: (entry) => (entry.source_document ? <SourceDocument doc={entry.source_document} /> : <span className="meta">None (manual or system journal)</span>) },
    { key: 'dr', header: 'Debit (Dr)', align: 'right', cell: (entry) => <Money minor={entry.debit_minor} code={code} /> },
    { key: 'cr', header: 'Credit (Cr)', align: 'right', cell: (entry) => <Money minor={entry.credit_minor} code={code} /> },
  ]
}

function JournalLink({ entry }: { entry: DrillEntry }) {
  const link = useDocLink()
  return (
    <GuardedLink permission="gl.journals.read" to={link(entry.journal_link)} className="code max-md:inline-flex max-md:min-h-11 max-md:items-center">
      {entry.journal_number ?? `Journal ${entry.journal_id}`}
    </GuardedLink>
  )
}

/** The ledger entries behind one account of a line: loaded on request, with the arithmetic that ties them to the account. */
function AccountEntries({ companyId, request, account, currencyCode }: { companyId: number; request: DrillRequest; account: DrillAccount; currencyCode: string }) {
  const entriesRequest: DrillRequest = { ...request, account_id: account.account_id, include_entries: true }
  const resource = useResource(`drill-entries:${companyId}:${JSON.stringify(entriesRequest)}`, (signal) => reportsApi.drill(companyId, entriesRequest, signal))
  const currencyFor = useCurrencyFor()
  return (
    <section aria-label={`Ledger entries of account ${account.code}`} className="space-y-2" data-testid={`drill-entries-${account.code}`}>
      <h4 className="font-semibold">
        Ledger entries: {account.code} {account.name}
      </h4>
      <ResourceView resource={resource} what="ledger entries" rows={3}>
        {(data) => {
          const match = data.accounts.find((entry) => entry.account_id === account.account_id)
          const entries = match?.entries ?? []
          if (entries.length === 0) return <p className="meta">No ledger entries in this range.</p>
          const total = sumMinor(entries.map((entry) => entry.net_debit_minor))
          const expected = BigInt(match?.sign ?? 1) * total
          const agrees = expected === BigInt(match?.amount_minor ?? 0)
          const currency = currencyFor(currencyCode)
          return (
            <div className="space-y-2">
              <RowList label={`Ledger entries of account ${account.code}`} rows={entries} columns={entryColumns(currencyCode)} rowKey={(entry) => entry.entry_id} />
              <p className="meta" data-testid={`drill-entries-check-${account.code}`}>
                {agrees ? 'Agrees' : 'Does not agree'}: the entries net to {formatDrCr(total, currency)} and the account amount on the line is {formatBracket(match?.amount_minor ?? 0, currency)}.
              </p>
            </div>
          )
        }}
      </ResourceView>
    </section>
  )
}

function ComponentsView({ data, onOpen }: { data: Drill; onOpen: (code: string, label: string) => void }) {
  const total = sumMinor(data.components.map((component) => component.amount_minor))
  const agrees = total === BigInt(data.amount_minor)
  const columns: RowColumn<Drill['components'][number]>[] = [
    {
      key: 'line',
      header: 'Component line',
      rowHeader: true,
      cell: (component) => (
        <button type="button" className="text-left underline max-md:inline-flex max-md:min-h-11 max-md:items-center" aria-label={`Drill into ${component.label}`} onClick={() => onOpen(component.code, component.label)}>
          {component.label}
        </button>
      ),
    },
    { key: 'amount', header: 'Amount', align: 'right', cell: (component) => <Money minor={component.amount_minor} code={data.currency_code} /> },
  ]
  return (
    <div className="space-y-2">
      <p className="meta">This is a subtotal. It drills to the lines it adds up.</p>
      <RowList label={`Components of ${data.label}`} rows={data.components} columns={columns} rowKey={(component) => component.code} />
      <p className="meta" data-testid="drill-components-check">
        {agrees ? 'Agrees' : 'Does not agree'}: the components add up to <Money minor={total} code={data.currency_code} />, and the line is <Money minor={data.amount_minor} code={data.currency_code} />.
      </p>
    </div>
  )
}

function AccountsView({ companyId, data, request }: { companyId: number; data: Drill; request: DrillRequest }) {
  const [open, setOpen] = useState<number | null>(null)
  const currencyFor = useCurrencyFor()
  const currency = currencyFor(data.currency_code)
  const cash = data.statement === 'cf'
  const total = sumMinor(data.accounts.map((account) => account.amount_minor))
  const agrees = total === BigInt(data.amount_minor)
  const columns: RowColumn<DrillAccount>[] = [
    { key: 'account', header: 'Account', rowHeader: true, cell: (account) => <><span className="code">{account.code}</span> {account.name}</> },
    ...(cash
      ? ([
          { key: 'opening', header: 'Opening balance', align: 'right', cell: (account) => <span className="num whitespace-nowrap">{account.opening_minor === null ? '-' : formatDrCr(account.opening_minor, currency)}</span> },
          { key: 'closing', header: 'Closing balance', align: 'right', cell: (account) => <span className="num whitespace-nowrap">{account.closing_minor === null ? '-' : formatDrCr(account.closing_minor, currency)}</span> },
          { key: 'movement', header: 'Movement', align: 'right', cell: (account) => <span className="num whitespace-nowrap">{account.movement_minor === null ? '-' : formatDrCr(account.movement_minor, currency)}</span> },
        ] as RowColumn<DrillAccount>[])
      : []),
    { key: 'amount', header: 'Amount on the line', align: 'right', cell: (account) => <Money minor={account.amount_minor} code={data.currency_code} testId={`drill-account-${account.code}`} /> },
    {
      key: 'entries',
      header: 'Ledger entries',
      cell: (account) => (
        <button type="button" className="btn-secondary relative" aria-expanded={open === account.account_id} onClick={() => setOpen(open === account.account_id ? null : account.account_id)}>
          {open === account.account_id ? 'Hide entries' : 'Show entries'}
          {' '}
          <span className="sr-only">{`of ledger account ${account.code}`}</span>
        </button>
      ),
    },
  ]
  const opened = data.accounts.find((account) => account.account_id === open)
  return (
    <div className="space-y-3">
      <RowList label={`Accounts of ${data.label}`} rows={data.accounts} columns={columns} rowKey={(account) => account.account_id} />
      <p className="meta" data-testid="drill-accounts-check">
        {agrees ? 'Agrees' : 'Does not agree'}: the accounts add up to {formatBracket(total, currency)}, and the line is {formatBracket(data.amount_minor, currency)}.
      </p>
      {cash ? <p className="meta">Opening, closing and movement are the account&apos;s own balances as net debit (Dr) or net credit (Cr).</p> : null}
      {opened ? <AccountEntries companyId={companyId} request={request} account={opened} currencyCode={data.currency_code} /> : null}
    </div>
  )
}

/**
 * The drill-down of one statement line: a subtotal opens its component lines (each can be drilled again), any other line opens
 * its accounts, and an account opens its ledger entries with links to the journal and the source document. Every level states
 * whether it adds up to the figure above it.
 */
export function DrillPanel({ root, label, onClose }: { root: DrillRequest; label: string; onClose: () => void }) {
  const company = useCompany()
  const [stack, setStack] = useState<Step[]>([{ request: root, label }])
  const current = stack[stack.length - 1] as Step
  const heading = useRef<HTMLHeadingElement>(null)
  const resource = useResource(`drill:${company.id}:${JSON.stringify(current.request)}`, (signal) => reportsApi.drill(company.id, current.request, signal))
  useEffect(() => {
    heading.current?.focus()
  }, [stack.length])
  function openComponent(code: string, componentLabel: string) {
    setStack((previous) => [...previous, { request: { ...current.request, line: code, account_id: undefined, include_entries: undefined }, label: componentLabel }])
  }
  return (
    <section aria-label="Drill-down" data-testid="drill-panel" className="panel space-y-3 p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 ref={heading} tabIndex={-1} className="text-base font-semibold">
          Drill-down: {stack.map((step) => step.label).join(' > ')}
        </h3>
        <div className="flex gap-2">
          {stack.length > 1 ? (
            <button type="button" className="btn-secondary" onClick={() => setStack((previous) => previous.slice(0, -1))}>
              Back
            </button>
          ) : null}
          <button type="button" className="btn-secondary" onClick={onClose}>
            Close drill-down
          </button>
        </div>
      </div>
      <ResourceView resource={resource} what="the drill-down" rows={3}>
        {(data) => (
          <div className="space-y-2">
            <p>
              {data.label}
              {data.column === 'ytd' ? ' (year to date)' : data.column === 'prior_month_end' ? ' (prior month end)' : ''}:{' '}
              <Money minor={data.amount_minor} code={data.currency_code} strong testId="drill-amount" />
            </p>
            {data.kind === 'components' ? (
              <ComponentsView data={data} onOpen={openComponent} />
            ) : data.kind === 'accounts' ? (
              data.accounts.length === 0 ? (
                <p className="meta">No accounts have a balance on this line in this range.</p>
              ) : (
                <AccountsView companyId={company.id} data={data} request={current.request} />
              )
            ) : (
              <p className="meta" data-testid="drill-none">
                This line has no ledger accounts behind it.{' '}
                {data.labels.join(' ')}
              </p>
            )}
          </div>
        )}
      </ResourceView>
    </section>
  )
}
