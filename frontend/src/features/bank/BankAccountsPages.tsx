import { useId, useState, type FormEvent } from 'react'
import { Link, useNavigate, useParams } from 'react-router'
import { useCan } from '../../app/permissions'
import { EmptyState, ResourceView } from '../../components/DataState'
import { PencilIcon, PlusIcon } from '../../components/icons'
import { PageHeader } from '../../components/PageHeader'
import { RequirePermission } from '../../components/RequirePermission'
import { useResource } from '../../hooks/useResource'
import { bankApi } from '../../services/bankApi'
import { formatDate } from '../../services/format'
import type {
  BankAccountDetail,
  BankAccountInput,
  BankAccountSummary,
  BankPurpose,
  CsvDateFormat,
  CsvDelimiter,
  StatementMapping,
  StatementMappingInput,
} from '../../types/bank'
import { useCompany, useDocLink, type DetailContext } from '../documents/documentCommon'
import { Amount, BackLink, DetailList, DetailShell, Field, ResultNotice, StatusBadge } from '../documents/DocumentUi'
import { ErrorSummary, FormActions, FormField } from '../documents/FormKit'
import { summaryItems, useSubmission, type FieldErrors } from '../documents/formState'
import { ConfirmDialog } from '../gl/GlUi'
import { PURPOSE_LABEL, SYNTHETIC_NOTE } from './bankCommon'
import { RowList, type RowColumn } from './bankUi'
import { StatementsTable } from './StatementsPages'
import { ReconciliationsTable } from './ReconciliationsPages'

function BankLabel({ account }: { account: Pick<BankAccountSummary, 'bank_name' | 'masked_account_number'> }) {
  return (
    <>
      {account.bank_name} <span className="code">{account.masked_account_number}</span>
    </>
  )
}

export function BankAccountsPage() {
  const company = useCompany()
  const can = useCan()
  const link = useDocLink()
  return (
    <>
      <PageHeader title="Bank accounts">
        The bank accounts of {company.legal_name}, each linked to one General Ledger account. {SYNTHETIC_NOTE}
      </PageHeader>
      <RequirePermission permission="bank.read" what="bank accounts">
        {can('bank.accounts.manage') ? (
          <p className="mb-3">
            <Link to={link('/bank/accounts/new')} className="btn-primary no-underline hover:text-white">
              <PlusIcon />
              Add a bank account
            </Link>
          </p>
        ) : null}
        <AccountsBody />
      </RequirePermission>
    </>
  )
}

function AccountsBody() {
  const company = useCompany()
  const link = useDocLink()
  const accounts = useResource(`bank-accounts:${company.id}`, (signal) => bankApi.accounts(company.id, signal))
  const columns: RowColumn<BankAccountSummary>[] = [
    {
      key: 'code',
      header: 'Code',
      rowHeader: true,
      cell: (row) => (
        <Link to={link(`/bank/accounts/${row.id}`)} className="code">
          {row.code}
        </Link>
      ),
    },
    { key: 'name', header: 'Name', cell: (row) => row.name },
    { key: 'bank', header: 'Bank (synthetic)', cell: (row) => <BankLabel account={row} /> },
    { key: 'currency', header: 'Currency', cell: (row) => row.currency_code },
    {
      key: 'gl',
      header: 'GL account',
      cell: (row) => (
        <>
          <span className="code">{row.gl_account.code}</span> {row.gl_account.name}
        </>
      ),
    },
    {
      key: 'balance',
      header: 'Ledger balance',
      align: 'right',
      cell: (row) => <Amount minor={row.ledger_balance_minor} code={row.currency_code} />,
    },
    {
      key: 'reconciled',
      header: 'Last reconciled to',
      cell: (row) => (row.last_reconciled_period_end ? <span className="num whitespace-nowrap">{formatDate(row.last_reconciled_period_end)}</span> : 'Not yet reconciled'),
    },
    { key: 'status', header: 'Status', cell: (row) => <StatusBadge status={row.is_active ? 'active' : 'inactive'} /> },
  ]
  return (
    <ResourceView resource={accounts} what="bank accounts">
      {(page) =>
        page.total === 0 ? (
          <EmptyState title={`No bank accounts in ${company.code} yet`}>Bank accounts that are set up will be listed here.</EmptyState>
        ) : (
          <RowList label={`${company.code} bank accounts`} rows={page.items} columns={columns} rowKey={(row) => row.id} />
        )
      }
    </ResourceView>
  )
}

// ---- Detail -------------------------------------------------------------------------------------------------------

const keywordList = (text: string) =>
  text
    .split(',')
    .map((word) => word.trim())
    .filter((word) => word !== '')
    .join(', ')

function RulesPanel({ account }: { account: BankAccountDetail }) {
  const { rules } = account
  const days = `${rules.date_tolerance_days} calendar ${rules.date_tolerance_days === 1 ? 'day' : 'days'}`
  const fee = `${rules.fee_account.code} ${rules.fee_account.name}`
  const gl = `${account.gl_account.code} ${account.gl_account.name}`
  return (
    <section aria-labelledby="rules-heading" className="panel p-4">
      <h2 id="rules-heading">Matching rules</h2>
      <p className="meta mt-1">Applied in this order, the same way every time. These are fixed in the system; the values below are this account&apos;s parameters and cannot be changed here.</p>
      <ol className="mt-3 space-y-2" aria-label="Matching rules R0 to R5">
        <li>
          <strong>R0 Duplicate import.</strong> A statement row whose bank transaction ID repeats an earlier one is excluded and raised as a duplicate import.
        </li>
        <li>
          <strong>R1 Auto match.</strong> One statement row to one ledger line when the amounts are equal (same sign), the dates are no more than{' '}
          <span data-testid="rule-tolerance">{days}</span> apart, and the ledger reference appears in the statement reference (case-insensitive, spaces ignored).
        </li>
        <li>
          <strong>R2 Reference mismatch.</strong> Amounts equal and dates within {days}, but the reference does not appear: proposed as a pair, never matched automatically. A person confirms it with a reason.
        </li>
        <li>
          <strong>R3 Bank fee.</strong> Remaining statement rows whose reference contains <span data-testid="rule-keywords">{keywordList(rules.fee_keywords)}</span> are raised as bank fees; the journal is Dr{' '}
          <span className="code">{fee}</span> / Cr <span className="code">{gl}</span>.
        </li>
        <li>
          <strong>R4 Unmatched bank item.</strong> Any other remaining statement row is raised as unmatched and posted to{' '}
          <span className="code">
            {rules.suspense_account.code} {rules.suspense_account.name}
          </span>{' '}
          until it is investigated.
        </li>
        <li>
          <strong>R5 Unmatched ledger item.</strong> Remaining ledger lines are timing differences: payments are unpresented, receipts are deposits in transit. No journal.
        </li>
      </ol>
    </section>
  )
}

const DELIMITER_LABEL: Record<CsvDelimiter, string> = { ',': 'Comma', ';': 'Semicolon', '\t': 'Tab' }

function columnText(mapping: StatementMapping): string {
  const amount = mapping.col_amount !== null ? `amount ${mapping.col_amount}` : `debit ${mapping.col_debit ?? ''}, credit ${mapping.col_credit ?? ''}`
  return `transaction ID ${mapping.col_bank_txn_id}, date ${mapping.col_date}, reference ${mapping.col_reference}, ${amount}`
}

function MappingsPanel({ account, canManage, onChanged }: { account: BankAccountDetail; canManage: boolean; onChanged: (message: string) => void }) {
  const [editing, setEditing] = useState<StatementMapping | 'new' | null>(null)
  const columns: RowColumn<StatementMapping>[] = [
    { key: 'name', header: 'Name', rowHeader: true, cell: (row) => row.name },
    { key: 'header', header: 'Header row', cell: (row) => (row.has_header ? 'Yes, columns by name' : 'No, columns by number') },
    { key: 'delimiter', header: 'Delimiter', cell: (row) => DELIMITER_LABEL[row.delimiter] },
    { key: 'date', header: 'Date format', cell: (row) => row.date_format },
    { key: 'columns', header: 'Columns', cell: (row) => columnText(row) },
    ...(canManage
      ? [
          {
            key: 'edit',
            header: 'Action',
            cell: (row: StatementMapping) => (
              <button type="button" className="btn-secondary" aria-label={`Edit mapping ${row.name}`} onClick={() => setEditing(row)}>
                <PencilIcon />
                Edit
              </button>
            ),
          },
        ]
      : []),
  ]
  return (
    <section aria-labelledby="mappings-heading" className="space-y-3">
      <h2 id="mappings-heading">CSV mappings</h2>
      <p className="meta">A mapping says which column of a statement file holds which value. It is chosen when a statement is imported.</p>
      {account.mappings.length === 0 ? (
        <EmptyState title="No CSV mappings yet">Add a mapping before importing a statement for this account.</EmptyState>
      ) : (
        <RowList label={`CSV mappings of ${account.code}`} rows={account.mappings} columns={columns} rowKey={(row) => row.id} />
      )}
      {canManage ? (
        <p>
          <button type="button" className="btn-secondary" onClick={() => setEditing('new')}>
            <PlusIcon />
            Add a mapping
          </button>
        </p>
      ) : null}
      {editing !== null ? (
        <MappingDialog
          accountId={account.id}
          mapping={editing === 'new' ? null : editing}
          onCancel={() => setEditing(null)}
          onSaved={(message) => {
            setEditing(null)
            onChanged(message)
          }}
        />
      ) : null}
    </section>
  )
}

type AmountStyle = 'signed' | 'split'

function MappingDialog({
  accountId,
  mapping,
  onCancel,
  onSaved,
}: {
  accountId: number
  mapping: StatementMapping | null
  onCancel: () => void
  onSaved: (message: string) => void
}) {
  const base = useId()
  const [name, setName] = useState(mapping?.name ?? '')
  const [hasHeader, setHasHeader] = useState(mapping?.has_header ?? true)
  const [delimiter, setDelimiter] = useState<CsvDelimiter>(mapping?.delimiter ?? ',')
  const [dateFormat, setDateFormat] = useState<CsvDateFormat>(mapping?.date_format ?? 'YYYY-MM-DD')
  const [idCol, setIdCol] = useState(mapping?.col_bank_txn_id ?? '')
  const [dateCol, setDateCol] = useState(mapping?.col_date ?? '')
  const [refCol, setRefCol] = useState(mapping?.col_reference ?? '')
  const [style, setStyle] = useState<AmountStyle>(mapping && mapping.col_amount === null ? 'split' : 'signed')
  const [amountCol, setAmountCol] = useState(mapping?.col_amount ?? '')
  const [debitCol, setDebitCol] = useState(mapping?.col_debit ?? '')
  const [creditCol, setCreditCol] = useState(mapping?.col_credit ?? '')
  const [errors, setErrors] = useState<FieldErrors>({})
  const columnHint = hasHeader ? 'The column name in the header row.' : 'The column number, counting from 1.'

  async function save() {
    const found: FieldErrors = {}
    const need = (key: string, value: string, label: string) => {
      if (value.trim() === '') found[key] = `Enter ${label}.`
    }
    need('name', name, 'a name for the mapping')
    need('id', idCol, 'the transaction ID column')
    need('date', dateCol, 'the date column')
    need('reference', refCol, 'the reference column')
    if (style === 'signed') need('amount', amountCol, 'the amount column')
    else {
      need('debit', debitCol, 'the debit column')
      need('credit', creditCol, 'the credit column')
    }
    if (!hasHeader) {
      for (const [key, value] of [['id', idCol], ['date', dateCol], ['reference', refCol], ['amount', amountCol], ['debit', debitCol], ['credit', creditCol]] as const) {
        if (found[key] === undefined && value.trim() !== '' && !/^[1-9][0-9]*$/.test(value.trim()) && (style === 'signed' ? key !== 'debit' && key !== 'credit' : key !== 'amount')) {
          found[key] = 'Without a header row, use the column number (1, 2, 3 ...).'
        }
      }
    }
    setErrors(found)
    const first = Object.values(found)[0]
    if (first) throw new Error(first)
    const input: StatementMappingInput = {
      name: name.trim(),
      has_header: hasHeader,
      delimiter,
      date_format: dateFormat,
      col_bank_txn_id: idCol.trim(),
      col_date: dateCol.trim(),
      col_reference: refCol.trim(),
      col_amount: style === 'signed' ? amountCol.trim() : null,
      col_debit: style === 'split' ? debitCol.trim() : null,
      col_credit: style === 'split' ? creditCol.trim() : null,
    }
    if (mapping) await bankApi.updateMapping(mapping.id, input)
    else await bankApi.createMapping(accountId, input)
    onSaved(mapping ? `Mapping "${input.name}" saved.` : `Mapping "${input.name}" added.`)
  }

  const text = (key: string, label: string, value: string, set: (value: string) => void, hint?: string) => (
    <FormField id={`${base}-${key}`} label={label} required error={errors[key]} hint={hint}>
      {(props) => <input {...props} className="field" value={value} onChange={(event) => set(event.target.value)} />}
    </FormField>
  )

  return (
    <ConfirmDialog
      title={mapping ? `Edit mapping ${mapping.name}` : 'Add a CSV mapping'}
      description="Which column of the statement file holds which value."
      confirmLabel="Save mapping"
      onConfirm={save}
      onCancel={onCancel}
    >
      {text('name', 'Mapping name', name, setName)}
      <label className="flex min-h-8 items-center gap-2 max-md:min-h-11">
        <input type="checkbox" checked={hasHeader} onChange={(event) => setHasHeader(event.target.checked)} />
        The file has a header row
      </label>
      <div className="grid gap-3 sm:grid-cols-2">
        <FormField id={`${base}-delimiter`} label="Delimiter" required>
          {(props) => (
            <select {...props} className="field" value={delimiter} onChange={(event) => setDelimiter(event.target.value as CsvDelimiter)}>
              <option value=",">Comma</option>
              <option value=";">Semicolon</option>
              <option value={'\t'}>Tab</option>
            </select>
          )}
        </FormField>
        <FormField id={`${base}-dateformat`} label="Date format" required>
          {(props) => (
            <select {...props} className="field" value={dateFormat} onChange={(event) => setDateFormat(event.target.value as CsvDateFormat)}>
              <option value="YYYY-MM-DD">YYYY-MM-DD</option>
              <option value="DD/MM/YYYY">DD/MM/YYYY</option>
            </select>
          )}
        </FormField>
      </div>
      <p className="meta">{columnHint}</p>
      {text('id', 'Transaction ID column', idCol, setIdCol)}
      {text('date', 'Date column', dateCol, setDateCol)}
      {text('reference', 'Reference column', refCol, setRefCol)}
      <fieldset className="space-y-2">
        <legend className="label">Amounts</legend>
        <label className="flex min-h-8 items-center gap-2 max-md:min-h-11">
          <input type="radio" name={`${base}-style`} checked={style === 'signed'} onChange={() => setStyle('signed')} />
          One signed amount column (negative is money out)
        </label>
        <label className="flex min-h-8 items-center gap-2 max-md:min-h-11">
          <input type="radio" name={`${base}-style`} checked={style === 'split'} onChange={() => setStyle('split')} />
          Separate debit and credit columns (credit is money in)
        </label>
      </fieldset>
      {style === 'signed' ? (
        text('amount', 'Amount column', amountCol, setAmountCol)
      ) : (
        <>
          {text('debit', 'Debit column', debitCol, setDebitCol)}
          {text('credit', 'Credit column', creditCol, setCreditCol)}
        </>
      )}
    </ConfirmDialog>
  )
}

function AccountDetail({ account, context }: { account: BankAccountDetail; context: DetailContext }) {
  const link = useDocLink()
  const can = account.allowed_actions
  return (
    <div className="space-y-5">
      <ResultNotice result={context.result} />
      <section aria-labelledby="account-heading" className="panel p-4">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <h2 id="account-heading">
            <span className="code">{account.code}</span> {account.name}
          </h2>
          {can.includes('edit') ? (
            <Link to={link(`/bank/accounts/${account.id}/edit`)} className="btn-secondary no-underline">
              <PencilIcon />
              Edit bank account
            </Link>
          ) : null}
        </div>
        <DetailList>
          <Field term="Bank (synthetic)">
            <BankLabel account={account} />
          </Field>
          <Field term="Purpose">{PURPOSE_LABEL[account.purpose]}</Field>
          <Field term="Currency">{account.currency_code}</Field>
          <Field term="GL account">
            <span className="code">{account.gl_account.code}</span> {account.gl_account.name}
          </Field>
          <Field term="Ledger balance">
            <Amount minor={account.ledger_balance_minor} code={account.currency_code} />
          </Field>
          <Field term="Last reconciled to">{account.last_reconciled_period_end ? formatDate(account.last_reconciled_period_end) : 'Not yet reconciled'}</Field>
          <Field term="Status">
            <StatusBadge status={account.is_active ? 'active' : 'inactive'} />
          </Field>
          <Field term="Opened">{account.opened_on ? formatDate(account.opened_on) : '-'}</Field>
        </DetailList>
        <p className="meta mt-3">{SYNTHETIC_NOTE}</p>
      </section>
      <RulesPanel account={account} />
      <MappingsPanel account={account} canManage={can.includes('manage_mappings')} onChanged={context.done} />
      <section aria-labelledby="statements-heading" className="space-y-3">
        <h2 id="statements-heading">Statements</h2>
        {account.statements.length === 0 ? <EmptyState title="No statements imported yet">Statements imported for this account will be listed here.</EmptyState> : <StatementsTable statements={account.statements} />}
      </section>
      <section aria-labelledby="sessions-heading" className="space-y-3">
        <h2 id="sessions-heading">Reconciliations</h2>
        {account.reconciliations.length === 0 ? <EmptyState title="No reconciliations yet">A reconciliation is started from an imported statement.</EmptyState> : <ReconciliationsTable rows={account.reconciliations} />}
      </section>
      <BackLink to={link('/bank/accounts')}>Back to bank accounts</BackLink>
    </div>
  )
}

export function BankAccountDetailPage() {
  const id = Number(useParams().id)
  return (
    <>
      <PageHeader title="Bank account">Details, matching rules, CSV mappings, statements and reconciliations of one bank account.</PageHeader>
      <RequirePermission permission="bank.read" what="bank accounts">
        {Number.isInteger(id) && id > 0 ? (
          <DetailShell id={id} what="bank account" load={(accountId, signal) => bankApi.account(accountId, signal)}>
            {(account, context) => <AccountDetail account={account} context={context} />}
          </DetailShell>
        ) : (
          <EmptyState title="Bank account not found">There is no bank account at this address.</EmptyState>
        )}
      </RequirePermission>
    </>
  )
}

// ---- Create / edit ------------------------------------------------------------------------------------------------

interface AccountFormState {
  code: string
  name: string
  bankName: string
  masked: string
  currency: string
  purpose: BankPurpose
  glCode: string
  active: boolean
  openedOn: string
}

const emptyForm: AccountFormState = { code: '', name: '', bankName: '', masked: '', currency: '', purpose: 'operating', glCode: '', active: true, openedOn: '' }

const fromAccount = (account: BankAccountDetail): AccountFormState => ({
  code: account.code,
  name: account.name,
  bankName: account.bank_name,
  masked: account.masked_account_number,
  currency: account.currency_code,
  purpose: account.purpose,
  glCode: account.gl_account.code,
  active: account.is_active,
  openedOn: account.opened_on ?? '',
})

function validateAccount(form: AccountFormState, creating: boolean): FieldErrors {
  const errors: FieldErrors = {}
  if (creating && !/^BA-(UK|EU|ME)-[A-Z]{3}-\d{2}$/.test(form.code.trim())) errors.code = 'Use the form BA-UK-GBP-01 (UK, EU or ME; currency; two digits).'
  if (form.name.trim() === '') errors.name = 'Enter a name.'
  if (form.bankName.trim() === '') errors.bankName = 'Enter the synthetic bank name.'
  if (!/^SYN-\*{4}\d{4}$/.test(form.masked.trim())) errors.masked = 'Use a masked synthetic number such as SYN-****0481.'
  if (!/^[A-Z]{3}$/.test(form.currency.trim())) errors.currency = 'Enter a three-letter currency code such as GBP.'
  if (!/^\d{4}$/.test(form.glCode.trim())) errors.glCode = 'Enter the four-digit code of the linked GL account, such as 1011.'
  return errors
}

function AccountForm({ existing }: { existing: BankAccountDetail | null }) {
  const company = useCompany()
  const link = useDocLink()
  const navigate = useNavigate()
  const base = useId()
  const submission = useSubmission()
  const [form, setForm] = useState<AccountFormState>(existing ? fromAccount(existing) : emptyForm)
  const [errors, setErrors] = useState<FieldErrors>({})
  const set = <K extends keyof AccountFormState>(key: K, value: AccountFormState[K]) => setForm((current) => ({ ...current, [key]: value }))
  const fields = [
    { key: 'code', label: 'Code', id: `${base}-code` },
    { key: 'name', label: 'Name', id: `${base}-name` },
    { key: 'bankName', label: 'Bank name', id: `${base}-bank` },
    { key: 'masked', label: 'Masked account number', id: `${base}-masked` },
    { key: 'currency', label: 'Currency', id: `${base}-currency` },
    { key: 'glCode', label: 'Linked GL account', id: `${base}-gl` },
  ]
  const shown: FieldErrors = { ...errors }

  async function save(event: FormEvent) {
    event.preventDefault()
    const found = validateAccount(form, existing === null)
    setErrors(found)
    if (Object.keys(found).length > 0) {
      submission.stop()
      return
    }
    const input: BankAccountInput = {
      company_id: company.id,
      code: form.code.trim(),
      name: form.name.trim(),
      bank_name: form.bankName.trim(),
      masked_account_number: form.masked.trim(),
      currency_code: form.currency.trim(),
      purpose: form.purpose,
      gl_account_code: form.glCode.trim(),
      is_active: form.active,
      opened_on: form.openedOn === '' ? null : form.openedOn,
    }
    await submission.run(async () => {
      const saved = existing ? await bankApi.updateAccount(existing.id, input) : await bankApi.createAccount(input)
      await navigate(link(`/bank/accounts/${saved.id}`), { state: { notice: existing ? `Bank account ${saved.code} saved.` : `Bank account ${saved.code} created.` } })
    })
  }

  const serverFields = submission.problem?.fields ?? {}
  const items = summaryItems(fields, { ...shown, ...serverFields }, submission.problem?.message ?? null)
  return (
    <form onSubmit={save} noValidate className="space-y-4" aria-label={existing ? 'Edit bank account' : 'New bank account'}>
      <ErrorSummary items={items} attempt={submission.attempt} />
      <p className="meta">{SYNTHETIC_NOTE} Enter synthetic values only.</p>
      <div className="grid max-w-3xl gap-3 sm:grid-cols-2">
        <FormField id={`${base}-code`} label="Code" required error={shown.code} hint={existing ? 'The code cannot change.' : 'Format BA-UK-GBP-01.'}>
          {(props) => <input {...props} className="field" value={form.code} readOnly={existing !== null} onChange={(event) => set('code', event.target.value.toUpperCase())} />}
        </FormField>
        <FormField id={`${base}-name`} label="Name" required error={shown.name}>
          {(props) => <input {...props} className="field" value={form.name} onChange={(event) => set('name', event.target.value)} />}
        </FormField>
        <FormField id={`${base}-bank`} label="Bank name" required error={shown.bankName} hint="A synthetic name, for example Synthetic Bank plc (demo).">
          {(props) => <input {...props} className="field" value={form.bankName} onChange={(event) => set('bankName', event.target.value)} />}
        </FormField>
        <FormField id={`${base}-masked`} label="Masked account number" required error={shown.masked} hint="For example SYN-****0481.">
          {(props) => <input {...props} className="field" value={form.masked} onChange={(event) => set('masked', event.target.value)} />}
        </FormField>
        <FormField id={`${base}-currency`} label="Currency" required error={shown.currency}>
          {(props) => <input {...props} className="field" value={form.currency} maxLength={3} onChange={(event) => set('currency', event.target.value.toUpperCase())} />}
        </FormField>
        <FormField id={`${base}-purpose`} label="Purpose" required>
          {(props) => (
            <select {...props} className="field" value={form.purpose} onChange={(event) => set('purpose', event.target.value as BankPurpose)}>
              {(Object.keys(PURPOSE_LABEL) as BankPurpose[]).map((purpose) => (
                <option key={purpose} value={purpose}>
                  {PURPOSE_LABEL[purpose]}
                </option>
              ))}
            </select>
          )}
        </FormField>
        <FormField id={`${base}-gl`} label="Linked GL account" required error={shown.glCode} hint="The four-digit code. One bank account per GL account in this entity.">
          {(props) => <input {...props} className="field" inputMode="numeric" maxLength={4} value={form.glCode} onChange={(event) => set('glCode', event.target.value)} />}
        </FormField>
        <FormField id={`${base}-opened`} label="Opened on" required={false}>
          {(props) => <input {...props} type="date" className="field" value={form.openedOn} onChange={(event) => set('openedOn', event.target.value)} />}
        </FormField>
      </div>
      <label className="flex min-h-8 items-center gap-2 max-md:min-h-11">
        <input type="checkbox" checked={form.active} onChange={(event) => set('active', event.target.checked)} />
        Active
      </label>
      <FormActions busy={submission.busy} saveLabel={existing ? 'Save bank account' : 'Create bank account'}>
        <Link to={link(existing ? `/bank/accounts/${existing.id}` : '/bank/accounts')} className="btn-secondary no-underline">
          Cancel
        </Link>
      </FormActions>
    </form>
  )
}

function AccountFormLoader({ existingId }: { existingId: number | null }) {
  const resource = useResource(`bank-account-form:${existingId ?? 'new'}`, (signal) => (existingId === null ? Promise.resolve(null) : bankApi.account(existingId, signal)))
  return <ResourceView resource={resource} what="the bank account">{(data) => <AccountForm existing={data} />}</ResourceView>
}

export function BankAccountNewPage() {
  const company = useCompany()
  return (
    <>
      <PageHeader title="Add a bank account">Create a bank account in {company.code}, linked to one General Ledger account.</PageHeader>
      <RequirePermission permission="bank.accounts.manage" what="bank account maintenance">
        <AccountFormLoader existingId={null} />
      </RequirePermission>
    </>
  )
}

export function BankAccountEditPage() {
  const id = Number(useParams().id)
  return (
    <>
      <PageHeader title="Edit bank account">Change the bank account&apos;s details. Its code cannot change.</PageHeader>
      <RequirePermission permission="bank.accounts.manage" what="bank account maintenance">
        {Number.isInteger(id) && id > 0 ? <AccountFormLoader key={id} existingId={id} /> : <EmptyState title="Bank account not found">There is no bank account at this address.</EmptyState>}
      </RequirePermission>
    </>
  )
}
