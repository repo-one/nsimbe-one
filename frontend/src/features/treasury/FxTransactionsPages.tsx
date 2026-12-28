import { useId, useState, type FormEvent } from 'react'
import { Link, useNavigate, useParams } from 'react-router'
import { useCan } from '../../app/permissions'
import { useMe } from '../../app/session-context'
import { EmptyState, ResourceView } from '../../components/DataState'
import { PlusIcon } from '../../components/icons'
import { PageHeader } from '../../components/PageHeader'
import { RequirePermission } from '../../components/RequirePermission'
import { useAnnouncer } from '../../hooks/useAnnouncer'
import { useResource } from '../../hooks/useResource'
import { bankApi } from '../../services/bankApi'
import { formatDate, formatTimestamp } from '../../services/format'
import { formatMinorPlain } from '../../services/money'
import { treasuryApi } from '../../services/treasuryApi'
import type { BankAccountSummary } from '../../types/bank'
import type { FxTransaction, FxTransactionInput, FxTransactionStatus, FxTransactionSummary, RealisedFxRegister, RealisedFxRow } from '../../types/treasury'
import { useCompany, useCurrencyFor, useDocLink, type ActionSpec, type DetailContext } from '../documents/documentCommon'
import { ActionBar, Amount, BackLink, DetailList, DetailShell, Field, FxText, JournalLinkText, Note, ResultNotice } from '../documents/DocumentUi'
import { ErrorSummary, FormActions, FormField } from '../documents/FormKit'
import { summaryItems, useSubmission, type FieldErrors } from '../documents/formState'
import { Figure, RowList, type RowColumn } from '../bank/bankUi'
import type { ChipTone } from '../bank/bankMath'
import { StatusList } from './StatusList'
import { EntityGate } from './TreasuryLayout'
import { FX_TRANSACTION_STATUS_LABEL, PAGE_SIZE, SETTLEMENT_LABEL, TODAY, gainLossPhrase, monthStart, useDateField, useMoneyText } from './treasuryCommon'
import { parsePositiveAmount, previewFxTransaction } from './treasuryMath'
import { DateInput, JournalLinesTable, JournalTotals, StatusChip, SyntheticNote, TransactionAmount } from './treasuryUi'

const TONE: Record<FxTransactionStatus, ChipTone> = { pending_approval: 'proposed', posted: 'ok', rejected: 'attention' }
const STATUSES = (Object.keys(FX_TRANSACTION_STATUS_LABEL) as FxTransactionStatus[]).map((value) => ({ value, label: FX_TRANSACTION_STATUS_LABEL[value] }))

export function FxTransactionChip({ status }: { status: FxTransactionStatus }) {
  return <StatusChip label={FX_TRANSACTION_STATUS_LABEL[status]} tone={TONE[status]} />
}

// ---- List and realised FX register --------------------------------------------------------------------------------------

function TransactionsTable({ rows }: { rows: FxTransactionSummary[] }) {
  const link = useDocLink()
  const functional = useCompany().functional_currency.code
  const columns: RowColumn<FxTransactionSummary>[] = [
    {
      key: 'number',
      header: 'Transaction',
      rowHeader: true,
      cell: (row) => (
        <Link to={link(`/treasury/transactions/${row.id}`)} className="code">
          {row.transaction_number}
        </Link>
      ),
    },
    { key: 'date', header: 'Trade date', cell: (row) => <span className="num whitespace-nowrap">{formatDate(row.trade_date)}</span> },
    {
      key: 'sell',
      header: 'Sold',
      align: 'right',
      cell: (row) => (
        <>
          <Amount minor={row.sell_amount_minor} code={row.sell_currency} />
          <br />
          <span className="meta code">{row.sell_bank_account.code}</span>
        </>
      ),
    },
    {
      key: 'buy',
      header: 'Bought',
      align: 'right',
      cell: (row) => (
        <>
          <Amount minor={row.buy_amount_minor} code={row.buy_currency} />
          <br />
          <span className="meta code">{row.buy_bank_account.code}</span>
        </>
      ),
    },
    { key: 'fx', header: 'Realised FX', align: 'right', cell: (row) => <FxText minor={row.realised_fx_minor} code={functional} direction={row.realised_fx_direction} /> },
    { key: 'status', header: 'Status', cell: (row) => <FxTransactionChip status={row.status} /> },
    { key: 'prepared', header: 'Prepared by', cell: (row) => row.prepared_by.full_name },
  ]
  return <RowList label="FX transactions" rows={rows} columns={columns} rowKey={(row) => row.id} />
}

function RegisterTable({ register }: { register: RealisedFxRegister }) {
  const link = useDocLink()
  const code = register.functional_currency
  const columns: RowColumn<RealisedFxRow>[] = [
    {
      key: 'settlement',
      header: 'Settlement',
      rowHeader: true,
      cell: (row) => (
        !row.traced || row.settlement_kind === null || row.settlement_id === null ? (
          <>
            <span className="font-semibold">Not traced</span>
            {row.settlement_number ? (
              <>
                {' '}
                <span className="code">{row.settlement_number}</span>
              </>
            ) : null}
            <br />
            <span className="meta">No settlement was found for this 7100 line</span>
          </>
        ) : (
        <>
          {row.settlement_kind === 'fx_transaction' ? (
            <Link to={link(`/treasury/transactions/${row.settlement_id}`)} className="code">
              {row.settlement_number}
            </Link>
          ) : row.settlement_kind === 'ar_receipt' ? (
            <Link to={link(`/ar/receipts/${row.settlement_id}`)} className="code">
              {row.settlement_number}
            </Link>
          ) : (
            <span className="code">{row.settlement_number}</span>
          )}
          <br />
          <span className="meta">{SETTLEMENT_LABEL[row.settlement_kind]}</span>
        </>
        )
      ),
    },
    { key: 'date', header: 'GL date', cell: (row) => <span className="num whitespace-nowrap">{formatDate(row.gl_date)}</span> },
    { key: 'document', header: 'Document', cell: (row) => (row.document_number ? <span className="code">{row.document_number}</span> : <span className="meta">None</span>) },
    { key: 'transaction', header: 'Amount settled', align: 'right', cell: (row) => <Amount minor={row.transaction_amount_minor} code={row.currency_code} /> },
    { key: 'carrying', header: `Carrying cleared (${code})`, align: 'right', cell: (row) => <Amount minor={row.carrying_cleared_minor} code={code} /> },
    { key: 'settled', header: `Settled (${code})`, align: 'right', cell: (row) => <Amount minor={row.functional_settled_minor} code={code} /> },
    { key: 'fx', header: 'Realised FX', align: 'right', cell: (row) => <FxText minor={row.realised_fx_minor} code={code} direction={row.direction} /> },
    { key: 'journal', header: 'Journal', cell: (row) => <JournalLinkText journal={row.journal} /> },
  ]
  return <RowList label="Realised FX register table" rows={register.rows} columns={columns} rowKey={(row) => `${row.journal.id}-${row.journal_line_number}`} />
}

function RegisterSection() {
  const company = useCompany()
  const from = useDateField(monthStart(TODAY()))
  const to = useDateField(TODAY())
  const resource = useResource(`realised:${company.id}:${from.valid}:${to.valid}`, (signal) => treasuryApi.realised(company.id, from.valid, to.valid, signal))
  return (
    <section aria-labelledby="register-heading" className="space-y-3">
      <h2 id="register-heading">Realised FX register</h2>
      <p className="meta">Every exchange gain or loss posted to 7100 when something was settled: a supplier payment, a customer receipt or an FX transaction, traced to its journal.</p>
      <div className="flex flex-wrap gap-4">
        <DateInput label="Register from" field={from} />
        <DateInput label="Register to" field={to} />
      </div>
      <ResourceView resource={resource} what="the realised FX register">
        {(register) => {
          const code = register.functional_currency
          return (
            <div className="space-y-3">
              {register.rows.length === 0 ? <EmptyState title="No realised FX in this range">Nothing was settled with an exchange difference between these dates.</EmptyState> : <RegisterTable register={register} />}
              <dl aria-label="Register totals" className="panel p-3" data-testid="register-totals">
                <Figure term="Register total" testId="register-total" strong>
                  <FxText minor={register.register_total_minor} code={code} />
                </Figure>
                <Figure term="Ledger movement on 7100 for the range" testId="ledger-7100">
                  <FxText minor={register.ledger_7100_movement_minor} code={code} />
                </Figure>
              </dl>
              <p data-testid="register-check" className="font-semibold">
                {register.agrees ? 'The register agrees to the ledger.' : 'The register does NOT agree to the ledger: investigate before relying on it.'}
              </p>
            </div>
          )
        }}
      </ResourceView>
    </section>
  )
}

function FxTransactionsPageInner() {
  const company = useCompany()
  const can = useCan()
  const link = useDocLink()
  return (
    <>
      <PageHeader title="FX transactions">
        Currency conversions and transfers between two bank accounts of {company.legal_name}. One person prepares one and a different person approves it, which posts its journal.
      </PageHeader>
      <RequirePermission permission="fx.read" what="FX transactions">
        {can('treasury.transactions.prepare') ? (
          <p className="mb-3">
            <Link to={link('/treasury/transactions/new')} className="btn-primary no-underline hover:text-white">
              <PlusIcon />
              New FX transaction
            </Link>
          </p>
        ) : null}
        <div className="space-y-8">
          <StatusList
            keyPrefix={`fxt:${company.id}`}
            what="FX transactions"
            singular="FX transaction"
            statuses={STATUSES}
            load={(status, offset, signal) => treasuryApi.fxTransactions({ companyId: company.id, status, limit: PAGE_SIZE, offset }, signal)}
            emptyText="A conversion or transfer between two bank accounts is listed here."
          >
            {(rows) => <TransactionsTable rows={rows} />}
          </StatusList>
          <RegisterSection />
        </div>
      </RequirePermission>
    </>
  )
}

export function FxTransactionsPage() {
  return (
    <EntityGate title="FX transactions" entryPath="/treasury/transactions">
      <FxTransactionsPageInner />
    </EntityGate>
  )
}

// ---- New --------------------------------------------------------------------------------------------------------------

interface PreviewInputs {
  sell: BankAccountSummary
  buy: BankAccountSummary
  sellMinor: number
  buyMinor: number
  date: string
}

function FxPreview({ inputs, functional }: { inputs: PreviewInputs; functional: string }) {
  const { sell, buy, date } = inputs
  const resource = useResource(`fxt-preview:${sell.id}:${buy.id}:${date}`, async (signal) => {
    const rateFor = async (currency: string): Promise<{ rate: string | null; missing: string | null }> => {
      if (currency === functional) return { rate: '1.0000', missing: null }
      const page = await treasuryApi.rateOn(currency, functional, date, signal)
      const found = page.items[0]
      return found ? { rate: found.rate, missing: null } : { rate: null, missing: `no rate for ${currency}${functional} on ${date}` }
    }
    return { sell: await rateFor(sell.currency_code), buy: await rateFor(buy.currency_code) }
  })
  return (
    <ResourceView resource={resource} what="the rates for the preview" rows={3}>
      {(rates) => {
        const missing = [rates.sell.missing, rates.buy.missing].filter((text): text is string => text !== null)
        if (missing.length > 0 || rates.sell.rate === null || rates.buy.rate === null) {
          return <Note>The journal cannot be previewed: {missing.join('; ')}. The server will refuse the transaction too.</Note>
        }
        const preview = previewFxTransaction({
          sellAccount: `${sell.gl_account.code} ${sell.gl_account.name} (${sell.code})`,
          sellCurrency: sell.currency_code,
          sellMinor: inputs.sellMinor,
          sellRate: rates.sell.rate,
          buyAccount: `${buy.gl_account.code} ${buy.gl_account.name} (${buy.code})`,
          buyCurrency: buy.currency_code,
          buyMinor: inputs.buyMinor,
          buyRate: rates.buy.rate,
          functional,
        })
        if (!preview) return <Note>The journal cannot be previewed.</Note>
        return (
          <section aria-labelledby="fxt-preview-heading" className="panel space-y-2 p-4" data-testid="fxt-preview">
            <h2 id="fxt-preview-heading">Preview of the journal</h2>
            <p className="meta">Shown for your information, worked out in your browser. The server works out the real figures when you prepare the transaction.</p>
            <PreviewLines preview={preview} functional={functional} />
          </section>
        )
      }}
    </ResourceView>
  )
}

function PreviewLines({ preview, functional }: { preview: NonNullable<ReturnType<typeof previewFxTransaction>>; functional: string }) {
  const currencyFor = useCurrencyFor()
  const columns: RowColumn<(typeof preview.lines)[number]>[] = [
    { key: 'account', header: 'Account', rowHeader: true, cell: (line) => line.account },
    { key: 'side', header: 'Side', cell: (line) => (line.side === 'Dr' ? 'Debit (Dr)' : 'Credit (Cr)') },
    { key: 'txn', header: 'Transaction amount and rate', align: 'right', cell: (line) => <TransactionAmount amount={`${formatMinorPlain(line.transactionMinor, currencyFor(line.currency).minor_units)} ${line.currency}`} rate={line.rate} /> },
    { key: 'functional', header: `Amount (${functional})`, align: 'right', cell: (line) => <Amount minor={line.functionalMinor} code={functional} /> },
  ]
  return (
    <>
      <RowList label="Previewed journal lines" rows={preview.lines} columns={columns} rowKey={(line) => `${line.side}-${line.account}`} />
      <JournalTotals debit={preview.debitMinor} credit={preview.creditMinor} functional={functional} />
      <p data-testid="fxt-preview-fx" className="font-semibold">
        Realised FX on this transaction: <FxText minor={preview.realisedMinor} code={functional} />
      </p>
    </>
  )
}

function NewFxTransaction({ accounts }: { accounts: BankAccountSummary[] }) {
  const base = useId()
  const company = useCompany()
  const link = useDocLink()
  const navigate = useNavigate()
  const { announce } = useAnnouncer()
  const submission = useSubmission()
  const functional = company.functional_currency.code
  const currencyFor = useCurrencyFor()
  const active = accounts.filter((account) => account.is_active)
  const [sellId, setSellId] = useState('')
  const [buyId, setBuyId] = useState('')
  const [sellText, setSellText] = useState('')
  const [buyText, setBuyText] = useState('')
  const date = useDateField(TODAY())
  const [reference, setReference] = useState('')
  const [errors, setErrors] = useState<FieldErrors>({})
  const ids = { sell: `${base}-sell`, buy: `${base}-buy`, sellAmount: `${base}-sell-amount`, buyAmount: `${base}-buy-amount`, date: `${base}-date`, reference: `${base}-reference` }
  const sell = active.find((account) => String(account.id) === sellId)
  const buy = active.find((account) => String(account.id) === buyId)
  const sellParsed = sell ? parsePositiveAmount(sellText, currencyFor(sell.currency_code).minor_units) : null
  const buyParsed = buy ? parsePositiveAmount(buyText, currencyFor(buy.currency_code).minor_units) : null
  const ready = sell && buy && sell.id !== buy.id && sellParsed?.ok && buyParsed?.ok && !date.invalid

  async function save(event: FormEvent) {
    event.preventDefault()
    const found: FieldErrors = {}
    if (!sell) found.sell = 'Choose the account to sell from.'
    if (!buy) found.buy = 'Choose the account to buy into.'
    else if (sell && sell.id === buy.id) found.buy = 'Choose a different account from the one you sell from.'
    if (sell && sellParsed && !sellParsed.ok) found.sellAmount = sellParsed.error
    else if (!sell) found.sellAmount = 'Choose the account first, then enter the amount.'
    if (buy && buyParsed && !buyParsed.ok) found.buyAmount = buyParsed.error
    else if (!buy) found.buyAmount = 'Choose the account first, then enter the amount.'
    if (date.invalid) found.date = 'Enter the trade date.'
    if (sell && buy && sell.currency_code === buy.currency_code && sellParsed?.ok && buyParsed?.ok && sellParsed.value !== buyParsed.value) {
      found.buyAmount = 'A transfer between accounts in the same currency needs equal amounts.'
    }
    setErrors(found)
    if (Object.keys(found).length > 0 || !sell || !buy || !sellParsed?.ok || !buyParsed?.ok) {
      submission.stop()
      return
    }
    const input: FxTransactionInput = {
      company_id: company.id,
      trade_date: date.text,
      sell_bank_account_id: sell.id,
      sell_amount_minor: sellParsed.value,
      buy_bank_account_id: buy.id,
      buy_amount_minor: buyParsed.value,
      reference: reference.trim() === '' ? null : reference.trim(),
    }
    await submission.run(
      async () => {
        const created = await treasuryApi.createFxTransaction(input)
        const message = `FX transaction ${created.transaction_number} prepared. A different person must approve it before it posts.`
        announce(message)
        void navigate(link(`/treasury/transactions/${created.id}`), { state: { notice: message } })
      },
      { codeToField: { insufficient_funds: 'sellAmount', rate_not_found: 'date' } },
    )
  }

  const shown = { ...errors, ...(submission.problem?.fields ?? {}) }
  const show = (key: string) => (submission.tried ? shown[key] : undefined)
  const items = summaryItems(
    [
      { key: 'sell', label: 'Sell from', id: ids.sell },
      { key: 'sellAmount', label: 'Amount sold', id: ids.sellAmount },
      { key: 'buy', label: 'Buy into', id: ids.buy },
      { key: 'buyAmount', label: 'Amount bought', id: ids.buyAmount },
      { key: 'date', label: 'Trade date', id: ids.date },
    ],
    submission.tried ? shown : {},
    submission.problem?.message ?? null,
  )
  const option = (account: BankAccountSummary) => (
    <option key={account.id} value={account.id}>
      {account.code} - {account.name} ({account.currency_code}, balance {formatMinorPlain(account.ledger_balance_minor, currencyFor(account.currency_code).minor_units)})
    </option>
  )
  return (
    <form onSubmit={save} noValidate className="space-y-4">
      <ErrorSummary items={items} attempt={submission.attempt} />
      <section aria-labelledby={`${base}-heading`} className="panel space-y-3 p-4">
        <h2 id={`${base}-heading`}>Conversion or transfer</h2>
        <p className="meta">
          Between two active bank accounts of {company.code}. In the same currency the two amounts must be equal and there is no exchange difference. The sell account must hold at least the sell amount at the trade date.
        </p>
        <div className="grid gap-3 sm:grid-cols-2">
          <FormField id={ids.sell} label="Sell from" required error={show('sell')}>
            {(props) => (
              <select {...props} className="field" value={sellId} onChange={(event) => setSellId(event.target.value)}>
                <option value="">Choose an account</option>
                {active.map(option)}
              </select>
            )}
          </FormField>
          <FormField id={ids.sellAmount} label="Amount sold" required hint={sell ? `In ${sell.currency_code}.` : undefined} error={show('sellAmount')}>
            {(props) => <input {...props} className="field" inputMode="decimal" value={sellText} onChange={(event) => setSellText(event.target.value)} />}
          </FormField>
          <FormField id={ids.buy} label="Buy into" required error={show('buy')}>
            {(props) => (
              <select {...props} className="field" value={buyId} onChange={(event) => setBuyId(event.target.value)}>
                <option value="">Choose an account</option>
                {active.map(option)}
              </select>
            )}
          </FormField>
          <FormField id={ids.buyAmount} label="Amount bought" required hint={buy ? `In ${buy.currency_code}.` : undefined} error={show('buyAmount')}>
            {(props) => <input {...props} className="field" inputMode="decimal" value={buyText} onChange={(event) => setBuyText(event.target.value)} />}
          </FormField>
          <FormField id={ids.date} label="Trade date" required hint="The rates of this date are used." error={show('date')}>
            {(props) => <input {...props} type="date" className="field" value={date.text} onChange={(event) => date.onChange(event.target.value)} />}
          </FormField>
          <FormField id={ids.reference} label="Reference" required={false}>
            {(props) => <input {...props} className="field" maxLength={50} value={reference} onChange={(event) => setReference(event.target.value)} />}
          </FormField>
        </div>
      </section>
      {ready ? <FxPreview inputs={{ sell, buy, sellMinor: sellParsed.value, buyMinor: buyParsed.value, date: date.valid }} functional={functional} /> : null}
      <FormActions busy={submission.busy} saveLabel="Prepare FX transaction">
        <Link to={link('/treasury/transactions')} className="btn-secondary no-underline">
          Cancel
        </Link>
      </FormActions>
    </form>
  )
}

function NewFxBody() {
  const company = useCompany()
  const accounts = useResource(`fxt-accounts:${company.id}`, (signal) => bankApi.accounts(company.id, signal))
  return (
    <>
      <div className="mt-4">
        <ResourceView resource={accounts} what="bank accounts">
          {(page) => (page.items.filter((account) => account.is_active).length < 2 ? <EmptyState title="Two active bank accounts are needed">An FX transaction moves money between two active bank accounts of {company.code}.</EmptyState> : <NewFxTransaction accounts={page.items} />)}
        </ResourceView>
      </div>
    </>
  )
}

export function FxTransactionNewPage() {
  return (
    <EntityGate title="New FX transaction" entryPath="/treasury/transactions/new">
      <PageHeader title="New FX transaction">Convert money between two bank accounts, or move it between two accounts in the same currency.</PageHeader>
      <SyntheticNote />
      <RequirePermission permission="treasury.transactions.prepare" what="preparing an FX transaction">
        <NewFxBody />
      </RequirePermission>
    </EntityGate>
  )
}

// ---- Detail ---------------------------------------------------------------------------------------------------------------

function useTransactionSpecs(transaction: FxTransaction): Record<string, ActionSpec> {
  const text = useMoneyText()
  const name = transaction.transaction_number
  const fx = gainLossPhrase(transaction.realised_fx_minor, (minor) => text(minor, transaction.functional_currency))
  const move = `${text(transaction.sell_amount_minor, transaction.sell_currency)} sold from ${transaction.sell_bank_account.code} for ${text(transaction.buy_amount_minor, transaction.buy_currency)} bought into ${transaction.buy_bank_account.code}`
  return {
    approve: {
      label: 'Approve',
      variant: 'primary',
      title: `Approve FX transaction ${name}?`,
      description: `Approving posts the journal: ${move}, with ${fx} realised. The sell account must still hold the amount.`,
      confirmLabel: 'Approve and post',
      run: async () => {
        const updated = await treasuryApi.approveFxTransaction(transaction.id)
        return { message: `FX transaction ${updated.transaction_number} approved and posted${updated.journal?.journal_number ? ` as ${updated.journal.journal_number}` : ''}.` }
      },
    },
    reject: {
      label: 'Reject',
      title: `Reject FX transaction ${name}?`,
      description: `Rejecting closes this transaction (${move}). Nothing is posted.`,
      confirmLabel: 'Reject transaction',
      fields: [{ key: 'reason', label: 'Reason', type: 'textarea', required: true, min: 3, max: 500, hint: '3 to 500 characters.' }],
      run: async (values) => {
        await treasuryApi.rejectFxTransaction(transaction.id, values.reason ?? '')
        return { message: `FX transaction ${name} rejected.` }
      },
    },
  }
}

function FxTransactionView({ transaction, context }: { transaction: FxTransaction; context: DetailContext }) {
  const me = useMe()
  const link = useDocLink()
  const specs = useTransactionSpecs(transaction)
  const functional = transaction.functional_currency
  const preparedByMe = me.user.id === transaction.prepared_by.id
  const sameCurrency = transaction.sell_currency === transaction.buy_currency
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-3">
        <h2 className="code text-lg" data-testid="fx-transaction-number">
          {transaction.transaction_number}
        </h2>
        <FxTransactionChip status={transaction.status} />
      </div>
      <ResultNotice result={context.result} />
      {preparedByMe && transaction.status === 'pending_approval' ? <Note testId="sod-note">You prepared this transaction, so you cannot approve it: a different person with approval rights must.</Note> : null}
      {transaction.status === 'rejected' ? (
        <section aria-labelledby="rejection-heading" className="panel border-danger-700 bg-danger-50 p-4 text-danger-700">
          <h2 id="rejection-heading">Rejected{transaction.rejected_by ? ` by ${transaction.rejected_by.full_name}` : ''}</h2>
          <p className="mt-1">{transaction.rejection_reason}</p>
          {transaction.rejected_at ? <p className="mt-1 text-sm">{formatTimestamp(transaction.rejected_at)}</p> : null}
        </section>
      ) : null}
      <ActionBar allowed={transaction.allowed_actions} order={['approve', 'reject']} specs={specs} onDone={context.done} />
      <SyntheticNote />
      <section aria-labelledby="fxt-details" className="panel p-4 max-md:p-3">
        <h2 id="fxt-details">Details</h2>
        <DetailList>
          <Field term="Trade date">
            <span className="num">{formatDate(transaction.trade_date)}</span>
          </Field>
          <Field term="Sold">
            <Amount minor={transaction.sell_amount_minor} code={transaction.sell_currency} /> from <span className="code">{transaction.sell_bank_account.code}</span> at <span className="num">{transaction.sell_rate}</span>
          </Field>
          <Field term="Bought">
            <Amount minor={transaction.buy_amount_minor} code={transaction.buy_currency} /> into <span className="code">{transaction.buy_bank_account.code}</span> at <span className="num">{transaction.buy_rate}</span>
          </Field>
          <Field term="Realised FX">
            <span data-testid="fx-transaction-fx">{sameCurrency ? 'None: a transfer in the same currency' : <FxText minor={transaction.realised_fx_minor} code={functional} direction={transaction.realised_fx_direction} />}</span>
          </Field>
          <Field term="Reference">{transaction.reference ?? 'None'}</Field>
          <Field term="Journal">
            <JournalLinkText journal={transaction.journal} />
          </Field>
          <Field term="Prepared by">
            {transaction.prepared_by.full_name}, {formatTimestamp(transaction.prepared_at)}
          </Field>
          {transaction.approved_by ? (
            <Field term="Approved by">
              {transaction.approved_by.full_name}
              {transaction.approved_at ? `, ${formatTimestamp(transaction.approved_at)}` : ''}
            </Field>
          ) : null}
          {transaction.posted_at ? <Field term="Posted">{formatTimestamp(transaction.posted_at)}</Field> : null}
        </DetailList>
      </section>
      <section aria-labelledby="journal-heading" className="space-y-2">
        <h2 id="journal-heading">Journal lines</h2>
        <JournalLinesTable lines={transaction.journal_lines} functional={functional} label="FX transaction journal lines" />
        <JournalTotals debit={transaction.total_debit_minor} credit={transaction.total_credit_minor} functional={functional} />
      </section>
      <BackLink to={link('/treasury/transactions')}>Back to FX transactions</BackLink>
    </div>
  )
}

export function FxTransactionDetailPage() {
  const id = Number(useParams().id)
  return (
    <EntityGate title="FX transaction" entryPath="/treasury/transactions">
      <PageHeader title="FX transaction">The journal and approval of one conversion or transfer.</PageHeader>
      <RequirePermission permission="fx.read" what="FX transactions">
        {Number.isInteger(id) && id > 0 ? (
          <DetailShell key={id} id={id} what="FX transaction" load={(value, signal) => treasuryApi.fxTransaction(value, signal)}>
            {(transaction, context) => <FxTransactionView transaction={transaction} context={context} />}
          </DetailShell>
        ) : (
          <EmptyState title="FX transaction not found">That address is not an FX transaction.</EmptyState>
        )}
      </RequirePermission>
    </EntityGate>
  )
}
