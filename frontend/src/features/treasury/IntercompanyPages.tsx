import { useId, useState, type FormEvent } from 'react'
import { Link, useNavigate, useParams } from 'react-router'
import { useEntity } from '../../app/entity-context'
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
import { treasuryApi } from '../../services/treasuryApi'
import type { BankAccountSummary } from '../../types/bank'
import type { CounterpartyAccount, IntercompanyInput, IntercompanySummary, IntercompanyStatus, IntercompanyTransaction } from '../../types/treasury'
import { useCompany, useCurrencyFor, useDocLink, type ActionSpec, type DetailContext } from '../documents/documentCommon'
import { ActionBar, Amount, BackLink, DetailList, DetailShell, Field, JournalLinkText, Note, ResultNotice } from '../documents/DocumentUi'
import { ErrorSummary, FormActions, FormField } from '../documents/FormKit'
import { summaryItems, useSubmission, type FieldErrors } from '../documents/formState'
import { RowList, type RowColumn } from '../bank/bankUi'
import type { ChipTone } from '../bank/bankMath'
import { StatusList } from './StatusList'
import { EntityGate } from './TreasuryLayout'
import { INTERCOMPANY_STATUS_LABEL, PAGE_SIZE, TODAY, useMoneyText } from './treasuryCommon'
import { parsePositiveAmount } from './treasuryMath'
import { JournalLinesTable, JournalTotals, StatusChip, SyntheticNote } from './treasuryUi'
import { isIsoDate } from '../../services/dates'

const TONE: Record<IntercompanyStatus, ChipTone> = { pending_approval: 'proposed', posted: 'ok', rejected: 'attention' }
const STATUSES = (Object.keys(INTERCOMPANY_STATUS_LABEL) as IntercompanyStatus[]).map((value) => ({ value, label: INTERCOMPANY_STATUS_LABEL[value] }))

export function IntercompanyChip({ status }: { status: IntercompanyStatus }) {
  return <StatusChip label={INTERCOMPANY_STATUS_LABEL[status]} tone={TONE[status]} />
}

function AgreementText({ record }: { record: IntercompanySummary }) {
  const agreement = record.agreement
  if (!agreement) return <span className="meta">Not posted yet, so not compared</span>
  if (agreement.agrees) {
    return (
      <span data-testid={`agreement-${record.ic_number}`}>
        Agrees: 1300 <Amount minor={agreement.receivable_1300_minor} code={record.currency_code} /> equals 2300 <Amount minor={agreement.payable_2300_minor} code={record.currency_code} />
      </span>
    )
  }
  return (
    <span data-testid={`agreement-${record.ic_number}`}>
      Does NOT agree: 1300 <Amount minor={agreement.receivable_1300_minor} code={record.currency_code} />, 2300 <Amount minor={agreement.payable_2300_minor} code={record.currency_code} />, difference <Amount minor={agreement.difference_minor} code={record.currency_code} />
    </span>
  )
}

function SideText({ side }: { side: IntercompanySummary['from_side'] }) {
  return (
    <>
      <span className="code">{side.company.code}</span> <span className="code">{side.bank_account.code}</span>
      <br />
      <span className="meta">
        <Amount minor={side.functional_amount_minor} code={side.functional_currency} /> at <span className="num">{side.rate}</span>
      </span>
    </>
  )
}

function IntercompanyTable({ rows }: { rows: IntercompanySummary[] }) {
  const link = useDocLink()
  const columns: RowColumn<IntercompanySummary>[] = [
    {
      key: 'number',
      header: 'Transfer',
      rowHeader: true,
      cell: (row) => (
        <Link to={link(`/treasury/intercompany/${row.id}`)} className="code">
          {row.ic_number}
        </Link>
      ),
    },
    { key: 'date', header: 'Date', cell: (row) => <span className="num whitespace-nowrap">{formatDate(row.transaction_date)}</span> },
    { key: 'amount', header: 'Amount', align: 'right', cell: (row) => <Amount minor={row.amount_minor} code={row.currency_code} /> },
    { key: 'from', header: 'Lender (Dr 1300 receivable)', cell: (row) => <SideText side={row.from_side} /> },
    { key: 'to', header: 'Borrower (Cr 2300 payable)', cell: (row) => <SideText side={row.to_side} /> },
    { key: 'agreement', header: 'Do 1300 and 2300 agree?', cell: (row) => <AgreementText record={row} /> },
    { key: 'status', header: 'Status', cell: (row) => <IntercompanyChip status={row.status} /> },
  ]
  return <RowList label="Intercompany transfers" rows={rows} columns={columns} rowKey={(row) => row.id} />
}

function IntercompanyPageInner() {
  const company = useCompany()
  const can = useCan()
  const link = useDocLink()
  return (
    <>
      <PageHeader title="Intercompany">
        Funding transfers between two entities of the group, as {company.code} sees them. The lender posts Dr 1300 Intercompany receivable and the borrower Cr 2300 Intercompany payable, both in one step when a person with approval rights in both entities approves.
      </PageHeader>
      <SyntheticNote />
      <RequirePermission permission="fx.read" what="intercompany transfers">
        {can('treasury.intercompany.prepare') ? (
          <p className="mb-3">
            <Link to={link('/treasury/intercompany/new')} className="btn-primary no-underline hover:text-white">
              <PlusIcon />
              New intercompany transfer
            </Link>
          </p>
        ) : null}
        <StatusList
          keyPrefix={`ic:${company.id}`}
          what="intercompany transfers"
          singular="intercompany transfer"
          statuses={STATUSES}
          load={(status, offset, signal) => treasuryApi.intercompany({ companyId: company.id, status, limit: PAGE_SIZE, offset }, signal)}
          emptyText="A funding transfer from or to this entity is listed here with both sides."
        >
          {(rows) => <IntercompanyTable rows={rows} />}
        </StatusList>
      </RequirePermission>
    </>
  )
}

export function IntercompanyPage() {
  return (
    <EntityGate title="Intercompany" entryPath="/treasury/intercompany">
      <IntercompanyPageInner />
    </EntityGate>
  )
}

// ---- New ----------------------------------------------------------------------------------------------------------------

function AccountSelect({ id, label, accounts, value, onChange, error, hint }: { id: string; label: string; accounts: Pick<BankAccountSummary, 'id' | 'code' | 'name' | 'currency_code'>[]; value: string; onChange: (next: string) => void; error?: string; hint?: string }) {
  return (
    <FormField id={id} label={label} required error={error} hint={hint}>
      {(props) => (
        <select {...props} className="field" value={value} onChange={(event) => onChange(event.target.value)}>
          <option value="">Choose an account</option>
          {accounts.map((account) => (
            <option key={account.id} value={account.id}>
              {account.code} - {account.name} ({account.currency_code})
            </option>
          ))}
        </select>
      )}
    </FormField>
  )
}

function BorrowerAccounts({ companyId, currency, ...rest }: { companyId: number; currency: string; id: string; label: string; value: string; onChange: (next: string) => void; error?: string }) {
  const resource = useResource(`ic-to-accounts:${companyId}`, (signal) => treasuryApi.counterpartyAccounts(companyId, signal))
  return (
    <ResourceView resource={resource} what="the borrower's bank accounts">
      {(page) => <AccountSelect {...rest} accounts={page.items.filter((account: CounterpartyAccount) => account.currency_code === currency)} hint={`Only accounts in ${currency} are listed.`} />}
    </ResourceView>
  )
}

function NewTransfer({ lenderAccounts }: { lenderAccounts: BankAccountSummary[] }) {
  const base = useId()
  const company = useCompany()
  const { companies } = useEntity()
  const link = useDocLink()
  const navigate = useNavigate()
  const { announce } = useAnnouncer()
  const submission = useSubmission()
  const currencyFor = useCurrencyFor()
  const others = companies.filter((entity) => entity.id !== company.id)
  const active = lenderAccounts.filter((account) => account.is_active)
  const currencies = Array.from(new Set(active.map((account) => account.currency_code))).sort()
  const [toCompany, setToCompany] = useState('')
  const [currency, setCurrency] = useState(currencies[0] ?? '')
  const [fromAccount, setFromAccount] = useState('')
  const [toAccount, setToAccount] = useState('')
  const [amount, setAmount] = useState('')
  const [date, setDate] = useState(TODAY())
  const [description, setDescription] = useState('')
  const [errors, setErrors] = useState<FieldErrors>({})
  const ids = { to: `${base}-to`, currency: `${base}-currency`, from: `${base}-from`, toAccount: `${base}-to-account`, amount: `${base}-amount`, date: `${base}-date`, description: `${base}-description` }

  async function save(event: FormEvent) {
    event.preventDefault()
    const found: FieldErrors = {}
    if (toCompany === '') found.to = 'Choose the entity that receives the money.'
    if (currency === '') found.currency = 'Choose the currency.'
    if (fromAccount === '') found.from = 'Choose the account the money leaves.'
    if (toAccount === '') found.toAccount = 'Choose the account the money arrives in.'
    const parsed = parsePositiveAmount(amount, currencyFor(currency).minor_units)
    if (!parsed.ok) found.amount = parsed.error
    if (!isIsoDate(date)) found.date = 'Enter the transfer date.'
    if (description.trim().length < 3) found.description = 'Describe the transfer in at least 3 characters.'
    setErrors(found)
    if (Object.keys(found).length > 0 || !parsed.ok) {
      submission.stop()
      return
    }
    const input: IntercompanyInput = {
      from_company_id: company.id,
      to_company_id: Number(toCompany),
      transaction_date: date,
      currency_code: currency,
      amount_minor: parsed.value,
      from_bank_account_id: Number(fromAccount),
      to_bank_account_id: Number(toAccount),
      description: description.trim(),
    }
    await submission.run(async () => {
      const created = await treasuryApi.createIntercompany(input)
      const message = `Intercompany transfer ${created.ic_number} prepared. A person with approval rights in both entities, other than you, must approve it.`
      announce(message)
      void navigate(link(`/treasury/intercompany/${created.id}`), { state: { notice: message } })
    }, { codeToField: { rate_not_found: 'date' } })
  }

  const shown = { ...errors, ...(submission.problem?.fields ?? {}) }
  const show = (key: string) => (submission.tried ? shown[key] : undefined)
  const items = summaryItems(
    [
      { key: 'to', label: 'Borrowing entity', id: ids.to },
      { key: 'currency', label: 'Currency', id: ids.currency },
      { key: 'from', label: 'Lender bank account', id: ids.from },
      { key: 'toAccount', label: 'Borrower bank account', id: ids.toAccount },
      { key: 'amount', label: 'Amount', id: ids.amount },
      { key: 'date', label: 'Transfer date', id: ids.date },
      { key: 'description', label: 'Description', id: ids.description },
    ],
    submission.tried ? shown : {},
    submission.problem?.message ?? null,
  )
  return (
    <form onSubmit={save} noValidate className="panel space-y-3 p-4">
      <SyntheticNote />
      <p className="meta">
        {company.code} lends: it posts Dr 1300 Intercompany receivable and Cr its bank account. The borrower posts Dr its bank account and Cr 2300 Intercompany payable. Both accounts are in the same currency, and each entity posts in its own functional currency at the rate of the transfer date.
      </p>
      <ErrorSummary items={items} attempt={submission.attempt} />
      <div className="grid gap-3 sm:grid-cols-2">
        <FormField id={ids.to} label="Borrowing entity" required error={show('to')}>
          {(props) => (
            <select {...props} className="field" value={toCompany} onChange={(event) => { setToCompany(event.target.value); setToAccount('') }}>
              <option value="">Choose an entity</option>
              {others.map((entity) => (
                <option key={entity.id} value={entity.id}>
                  {entity.code} - {entity.short_name}
                </option>
              ))}
            </select>
          )}
        </FormField>
        <FormField id={ids.currency} label="Currency" required error={show('currency')}>
          {(props) => (
            <select {...props} className="field" value={currency} onChange={(event) => { setCurrency(event.target.value); setFromAccount(''); setToAccount('') }}>
              {currencies.map((code) => (
                <option key={code} value={code}>
                  {code}
                </option>
              ))}
            </select>
          )}
        </FormField>
        <AccountSelect id={ids.from} label="Lender bank account" accounts={active.filter((account) => account.currency_code === currency)} value={fromAccount} onChange={setFromAccount} error={show('from')} hint={`Only ${company.code} accounts in ${currency} are listed.`} />
        {toCompany === '' ? (
          <FormField id={ids.toAccount} label="Borrower bank account" required error={show('toAccount')} hint="Choose the borrowing entity first.">
            {(props) => (
              <select {...props} className="field" value="" disabled>
                <option value="">Choose an entity first</option>
              </select>
            )}
          </FormField>
        ) : (
          <BorrowerAccounts companyId={Number(toCompany)} currency={currency} id={ids.toAccount} label="Borrower bank account" value={toAccount} onChange={setToAccount} error={show('toAccount')} />
        )}
        <FormField id={ids.amount} label="Amount" required hint={currency ? `In ${currency}.` : undefined} error={show('amount')}>
          {(props) => <input {...props} className="field" inputMode="decimal" value={amount} onChange={(event) => setAmount(event.target.value)} />}
        </FormField>
        <FormField id={ids.date} label="Transfer date" required error={show('date')}>
          {(props) => <input {...props} type="date" className="field" value={date} onChange={(event) => setDate(event.target.value)} />}
        </FormField>
        <FormField id={ids.description} label="Description" required className="sm:col-span-2" error={show('description')}>
          {(props) => <input {...props} className="field" maxLength={200} value={description} onChange={(event) => setDescription(event.target.value)} />}
        </FormField>
      </div>
      <FormActions busy={submission.busy} saveLabel="Prepare transfer">
        <Link to={link('/treasury/intercompany')} className="btn-secondary no-underline">
          Cancel
        </Link>
      </FormActions>
    </form>
  )
}

function NewTransferLoader() {
  const company = useCompany()
  const accounts = useResource(`ic-from-accounts:${company.id}`, (signal) => bankApi.accounts(company.id, signal))
  return (
    <ResourceView resource={accounts} what="bank accounts">
      {(page) => <NewTransfer lenderAccounts={page.items} />}
    </ResourceView>
  )
}

function IntercompanyNewPageInner() {
  const company = useCompany()
  return (
    <>
      <PageHeader title="New intercompany transfer">Fund another entity of the group from a bank account of {company.code}.</PageHeader>
      <RequirePermission permission="treasury.intercompany.prepare" what="preparing an intercompany transfer">
        <NewTransferLoader />
      </RequirePermission>
    </>
  )
}

export function IntercompanyNewPage() {
  return (
    <EntityGate title="New intercompany transfer" entryPath="/treasury/intercompany/new">
      <IntercompanyNewPageInner />
    </EntityGate>
  )
}

// ---- Detail -------------------------------------------------------------------------------------------------------------

function useTransferSpecs(record: IntercompanyTransaction): Record<string, ActionSpec> {
  const text = useMoneyText()
  const name = record.ic_number
  const move = `${text(record.amount_minor, record.currency_code)} from ${record.from_side.company.code} (${record.from_side.bank_account.code}) to ${record.to_side.company.code} (${record.to_side.bank_account.code})`
  return {
    approve: {
      label: 'Approve',
      variant: 'primary',
      title: `Approve intercompany transfer ${name}?`,
      description: `Approving posts both journals in one step: ${move}. ${record.from_side.company.code} records Dr 1300 / Cr bank and ${record.to_side.company.code} records Dr bank / Cr 2300.`,
      confirmLabel: 'Approve and post both',
      run: async () => {
        const updated = await treasuryApi.approveIntercompany(record.id)
        return { message: `Intercompany transfer ${updated.ic_number} approved and posted in both entities.` }
      },
    },
    reject: {
      label: 'Reject',
      title: `Reject intercompany transfer ${name}?`,
      description: `Rejecting closes this transfer (${move}). Nothing is posted in either entity.`,
      confirmLabel: 'Reject transfer',
      fields: [{ key: 'reason', label: 'Reason', type: 'textarea', required: true, min: 3, max: 500, hint: '3 to 500 characters.' }],
      run: async (values) => {
        await treasuryApi.rejectIntercompany(record.id, values.reason ?? '')
        return { message: `Intercompany transfer ${name} rejected.` }
      },
    },
  }
}

function SideDetails({ title, side }: { title: string; side: IntercompanySummary['from_side'] }) {
  return (
    <>
      <Field term={title}>
        <span className="code">{side.company.code}</span> {side.company.short_name}, bank account <span className="code">{side.bank_account.code}</span>
      </Field>
      <Field term={`${title}: its journal`}>
        <Amount minor={side.functional_amount_minor} code={side.functional_currency} /> at <span className="num">{side.rate}</span> <JournalLinkText journal={side.journal} />
      </Field>
    </>
  )
}

function IntercompanyView({ record, context }: { record: IntercompanyTransaction; context: DetailContext }) {
  const me = useMe()
  const link = useDocLink()
  const specs = useTransferSpecs(record)
  const preparedByMe = me.user.id === record.prepared_by.id
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-3">
        <h2 className="code text-lg" data-testid="ic-number">
          {record.ic_number}
        </h2>
        <IntercompanyChip status={record.status} />
      </div>
      <ResultNotice result={context.result} />
      {preparedByMe && record.status === 'pending_approval' ? <Note testId="sod-note">You prepared this transfer, so you cannot approve it: a different person with approval rights in both entities must.</Note> : null}
      {record.status === 'rejected' ? (
        <section aria-labelledby="rejection-heading" className="panel border-danger-700 bg-danger-50 p-4 text-danger-700">
          <h2 id="rejection-heading">Rejected{record.rejected_by ? ` by ${record.rejected_by.full_name}` : ''}</h2>
          <p className="mt-1">{record.rejection_reason}</p>
          {record.rejected_at ? <p className="mt-1 text-sm">{formatTimestamp(record.rejected_at)}</p> : null}
        </section>
      ) : null}
      <SyntheticNote />
      <ActionBar allowed={record.allowed_actions} order={['approve', 'reject']} specs={specs} onDone={context.done} />
      <section aria-labelledby="ic-details" className="panel p-4 max-md:p-3">
        <h2 id="ic-details">Details</h2>
        <DetailList>
          <Field term="Date">
            <span className="num">{formatDate(record.transaction_date)}</span>
          </Field>
          <Field term="Amount">
            <Amount minor={record.amount_minor} code={record.currency_code} />
          </Field>
          <Field term="Description">{record.description}</Field>
          <SideDetails title="Lender" side={record.from_side} />
          <SideDetails title="Borrower" side={record.to_side} />
          <Field term="Do 1300 and 2300 agree?">
            <AgreementText record={record} />
          </Field>
          <Field term="Prepared by">
            {record.prepared_by.full_name}, {formatTimestamp(record.prepared_at)}
          </Field>
          {record.approved_by ? (
            <Field term="Approved by">
              {record.approved_by.full_name}
              {record.approved_at ? `, ${formatTimestamp(record.approved_at)}` : ''}
            </Field>
          ) : null}
          {record.posted_at ? <Field term="Posted">{formatTimestamp(record.posted_at)}</Field> : null}
        </DetailList>
      </section>
      {record.journals.map((journal) => (
        <section key={journal.company.code} aria-labelledby={`journal-${journal.company.code}`} className="space-y-2">
          <h2 id={`journal-${journal.company.code}`}>Journal in {journal.company.code}</h2>
          <JournalLinesTable lines={journal.lines} functional={journal.functional_currency} label={`${journal.company.code} journal lines`} />
          <JournalTotals debit={journal.total_debit_minor} credit={journal.total_credit_minor} functional={journal.functional_currency} />
        </section>
      ))}
      <BackLink to={link('/treasury/intercompany')}>Back to intercompany transfers</BackLink>
    </div>
  )
}

export function IntercompanyDetailPage() {
  const id = Number(useParams().id)
  return (
    <EntityGate title="Intercompany transfer" entryPath="/treasury/intercompany">
      <PageHeader title="Intercompany transfer">Both sides of one funding transfer, their journals and the approval.</PageHeader>
      <RequirePermission permission="fx.read" what="intercompany transfers">
        {Number.isInteger(id) && id > 0 ? (
          <IntercompanyDetailShell id={id} />
        ) : (
          <EmptyState title="Intercompany transfer not found">That address is not an intercompany transfer.</EmptyState>
        )}
      </RequirePermission>
    </EntityGate>
  )
}

/**
 * A transfer is listed under both entities, so the detail page accepts either: `DetailShell` insists the record's company
 * is the selected one, which an intercompany record (two companies) does not have. The shell here only loads and holds the result.
 */
function IntercompanyDetailShell({ id }: { id: number }) {
  const company = useCompany()
  return (
    <DetailShell key={id} id={id} what="intercompany transfer" load={async (value, signal) => withCompany(await treasuryApi.intercompanyTransaction(value, signal), company.id)}>
      {(record, context) => <IntercompanyView record={record} context={context} />}
    </DetailShell>
  )
}

/** The shared shell wants one `company_id`: the selected entity when it is a side of the transfer, else the lender (the shell then says it belongs elsewhere). */
function withCompany(record: IntercompanyTransaction, companyId: number): IntercompanyTransaction & { company_id: number } {
  const isSide = record.from_side.company.id === companyId || record.to_side.company.id === companyId
  return { ...record, company_id: isSide ? companyId : record.from_side.company.id }
}
