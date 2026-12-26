import { useId, useState } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router'
import { useCan } from '../../app/permissions'
import { EmptyState, ResourceView } from '../../components/DataState'
import { AlertIcon, CheckIcon, PlusIcon } from '../../components/icons'
import { PageHeader } from '../../components/PageHeader'
import { RequirePermission } from '../../components/RequirePermission'
import { useAnnouncement } from '../../hooks/useAnnouncer'
import { useResource } from '../../hooks/useResource'
import { bankApi } from '../../services/bankApi'
import { formatDate, formatTimestamp, plural } from '../../services/format'
import { formatMoney } from '../../services/money'
import type { BankStatement, BankStatementSummary, BankTransactionRow, StatementImportInput, StatementPreview, StatementPreviewRow } from '../../types/bank'
import { isIsoDate } from '../../services/dates'
import { useCompany, useCurrencyFor, useDocLink, PAGE_SIZE } from '../documents/documentCommon'
import { Amount, BackLink, DetailList, DetailShell, Field, Note, Pager, ResultNotice } from '../documents/DocumentUi'
import { ErrorSummary, FormField } from '../documents/FormKit'
import { summaryItems, useSubmission, type FieldErrors } from '../documents/formState'
import { EXCEPTION_SINGULAR, MATCH_RULE_LABEL, RECON_STATUS_LABEL, SYNTHETIC_NOTE } from './bankCommon'
import { balanceCheckSentence, parseSignedMoney } from './bankMath'
import { Chip, Flow, RowList, type RowColumn } from './bankUi'

const MAX_FILE_BYTES = 1_000_000

/** Starts the reconciliation of an imported statement, then opens it. */
function StartReconciliationButton({ statementId, reference, onError }: { statementId: number; reference: string; onError: (message: string | null) => void }) {
  const navigate = useNavigate()
  const link = useDocLink()
  const [busy, setBusy] = useState(false)
  async function start() {
    setBusy(true)
    onError(null)
    try {
      const rec = await bankApi.startReconciliation(statementId)
      await navigate(link(`/bank/reconciliations/${rec.id}`), { state: { notice: `Reconciliation ${rec.session_number} started. Matching has run.` } })
    } catch (error) {
      onError(error instanceof Error ? error.message : 'The reconciliation could not be started.')
      setBusy(false)
    }
  }
  return (
    <button type="button" className="btn-primary" disabled={busy} aria-label={`Start reconciliation for ${reference}`} onClick={() => void start()}>
      {busy ? 'Starting...' : 'Start reconciliation'}
    </button>
  )
}

export function StatementsTable({ statements, onStartError }: { statements: BankStatementSummary[]; onStartError?: (message: string | null) => void }) {
  const link = useDocLink()
  const can = useCan()
  const canStart = can('bank.reconciliations.prepare') && onStartError !== undefined
  const columns: RowColumn<BankStatementSummary>[] = [
    {
      key: 'reference',
      header: 'Statement',
      rowHeader: true,
      cell: (row) => (
        <Link to={link(`/bank/statements/${row.id}`)} className="code">
          {row.statement_reference}
        </Link>
      ),
    },
    {
      key: 'account',
      header: 'Bank account',
      cell: (row) => (
        <Link to={link(`/bank/accounts/${row.bank_account.id}`)} className="code">
          {row.bank_account.code}
        </Link>
      ),
    },
    {
      key: 'period',
      header: 'Period',
      cell: (row) => (
        <span className="num whitespace-nowrap">
          {formatDate(row.period_start)} to {formatDate(row.period_end)}
        </span>
      ),
    },
    { key: 'rows', header: 'Rows', cell: (row) => `${row.rows_imported} imported, ${row.duplicates_excluded} duplicate${row.duplicates_excluded === 1 ? '' : 's'} excluded` },
    { key: 'opening', header: 'Opening balance', align: 'right', cell: (row) => <Amount minor={row.opening_balance_minor} code={row.currency_code} /> },
    { key: 'closing', header: 'Closing balance', align: 'right', cell: (row) => <Amount minor={row.closing_balance_minor} code={row.currency_code} /> },
    { key: 'by', header: 'Imported by', cell: (row) => `${row.imported_by.full_name}, ${formatTimestamp(row.imported_at)}` },
    {
      key: 'rec',
      header: 'Reconciliation',
      cell: (row) =>
        row.reconciliation ? (
          <>
            <Link to={link(`/bank/reconciliations/${row.reconciliation.id}`)} className="code">
              {row.reconciliation.session_number}
            </Link>{' '}
            <span className="meta">{RECON_STATUS_LABEL[row.reconciliation.status]}</span>
          </>
        ) : canStart ? (
          <StartReconciliationButton statementId={row.id} reference={row.statement_reference} onError={onStartError} />
        ) : (
          <span className="meta">Not started</span>
        ),
    },
  ]
  return <RowList label="Bank statements" rows={statements} columns={columns} rowKey={(row) => row.id} />
}

function StatementsBody() {
  const company = useCompany()
  const [params, setParams] = useSearchParams()
  const offset = Math.max(0, Number(params.get('offset') ?? '0') || 0)
  const [startError, setStartError] = useState<string | null>(null)
  const statements = useResource(`bank-statements:${company.id}:${offset}`, (signal) => bankApi.statements({ companyId: company.id, limit: PAGE_SIZE, offset }, signal))
  return (
    <ResourceView resource={statements} what="statements">
      {(page) =>
        page.total === 0 ? (
          <EmptyState title={`No statements imported in ${company.code} yet`}>Import a bank statement file to start a reconciliation.</EmptyState>
        ) : (
          <div className="space-y-3">
            {startError ? (
              <p role="alert" className="flex items-start gap-2 text-danger-700">
                <AlertIcon className="mt-0.5 size-5" />
                {startError}
              </p>
            ) : null}
            <StatementsTable statements={page.items} onStartError={setStartError} />
            <Pager
              total={page.total}
              offset={offset}
              limit={PAGE_SIZE}
              shown={page.items.length}
              what="statements"
              onPage={(next) =>
                setParams((previous) => {
                  const updated = new URLSearchParams(previous)
                  if (next === 0) updated.delete('offset')
                  else updated.set('offset', String(next))
                  return updated
                })
              }
            />
          </div>
        )
      }
    </ResourceView>
  )
}

export function StatementsPage() {
  const company = useCompany()
  const can = useCan()
  const link = useDocLink()
  return (
    <>
      <PageHeader title="Statements">Bank statements imported for {company.legal_name}. Each statement is reconciled once, against the ledger.</PageHeader>
      <RequirePermission permission="bank.read" what="statements">
        {can('bank.statements.import') ? (
          <p className="mb-3">
            <Link to={link('/bank/statements/import')} className="btn-primary no-underline hover:text-white">
              <PlusIcon />
              Import a statement
            </Link>
          </p>
        ) : null}
        <StatementsBody />
      </RequirePermission>
    </>
  )
}

// ---- Import -------------------------------------------------------------------------------------------------------

function readText(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = () => resolve(typeof reader.result === 'string' ? reader.result : '')
    reader.onerror = () => reject(new Error('The file could not be read.'))
    reader.readAsText(file)
  })
}

function PreviewRowCheck({ row }: { row: StatementPreviewRow }) {
  if (row.errors.length > 0) {
    return (
      <span className="flex items-start gap-1 text-danger-700">
        <AlertIcon className="mt-0.5 size-4" />
        <span>Error: {row.errors.join(' ')}</span>
      </span>
    )
  }
  if (row.is_duplicate) {
    return <Chip tone="closed" label={`Duplicate of row ${row.duplicate_of_row_number ?? '?'} (R0) – excluded`} />
  }
  return <Chip tone="ok" label="Row is fine" />
}

function PreviewPanel({ preview }: { preview: StatementPreview }) {
  const currency = useCurrencyFor()(preview.currency_code)
  const sentence = balanceCheckSentence(preview.balance_check, currency)
  useAnnouncement(`Preview ready. ${sentence}`)
  const columns: RowColumn<StatementPreviewRow>[] = [
    { key: 'row', header: 'Row', rowHeader: true, cell: (row) => <span className="num">{row.row_number}</span> },
    { key: 'id', header: 'Bank transaction ID', cell: (row) => <span className="code">{row.bank_txn_id ?? '-'}</span> },
    { key: 'date', header: 'Date', cell: (row) => (row.txn_date ? <span className="num whitespace-nowrap">{formatDate(row.txn_date)}</span> : '-') },
    { key: 'reference', header: 'Reference', cell: (row) => row.reference ?? '-' },
    { key: 'amount', header: 'Amount', align: 'right', cell: (row) => (row.amount_minor === null ? '-' : <Flow minor={row.amount_minor} code={preview.currency_code} />) },
    { key: 'check', header: 'Check', cell: (row) => <PreviewRowCheck row={row} /> },
  ]
  return (
    <section aria-labelledby="preview-heading" className="space-y-3">
      <h2 id="preview-heading">Preview</h2>
      <p data-testid="preview-counts">
        {plural(preview.row_count, 'row')} read, {plural(preview.duplicate_count, 'duplicate')} excluded (R0), {plural(preview.error_count, 'row error')}.
      </p>
      <p
        role="status"
        data-testid="balance-check"
        className={`flex items-start gap-2 rounded-md border p-3 font-medium ${preview.balance_check.agrees ? 'border-ok-700 bg-ok-50 text-ok-700' : 'border-danger-700 bg-danger-50 text-danger-700'}`}
      >
        {preview.balance_check.agrees ? <CheckIcon className="mt-0.5 size-5" /> : <AlertIcon className="mt-0.5 size-5" />}
        {sentence}
      </p>
      {preview.already_imported ? <Note testId="already-imported">This exact file has already been imported for this bank account. It cannot be imported twice.</Note> : null}
      <RowList label="Statement rows in the file" rows={preview.rows} columns={columns} rowKey={(row) => row.row_number} testId="preview-rows" />
    </section>
  )
}

function ImportForm() {
  const company = useCompany()
  const link = useDocLink()
  const base = useId()
  const submission = useSubmission()
  const accounts = useResource(`bank-accounts:${company.id}`, (signal) => bankApi.accounts(company.id, signal))
  const [accountId, setAccountId] = useState('')
  const [mappingChoice, setMappingChoice] = useState('')
  const [reference, setReference] = useState('')
  const [start, setStart] = useState('')
  const [end, setEnd] = useState('')
  const [opening, setOpening] = useState('')
  const [closing, setClosing] = useState('')
  const [file, setFile] = useState<{ name: string; text: string; size: number } | null>(null)
  const [fileError, setFileError] = useState<string | null>(null)
  const [errors, setErrors] = useState<FieldErrors>({})
  const [preview, setPreview] = useState<{ key: string; data: StatementPreview } | null>(null)
  const [imported, setImported] = useState<BankStatement | null>(null)
  const [startError, setStartError] = useState<string | null>(null)
  const mappings = useResource(`mappings:${accountId}`, (signal) => (accountId === '' ? Promise.resolve({ items: [], total: 0 }) : bankApi.mappings(Number(accountId), signal)))
  const mappingItems = mappings.data?.items ?? []
  const mappingId = mappingItems.some((mapping) => String(mapping.id) === mappingChoice) ? mappingChoice : (mappingItems[0] ? String(mappingItems[0].id) : '')
  const account = accounts.data?.items.find((item) => String(item.id) === accountId)
  const currencyFor = useCurrencyFor()
  const minorUnits = currencyFor(account?.currency_code ?? company.functional_currency.code).minor_units

  /** The request body, or the field problems that stop it. */
  function build(): { body: StatementImportInput } | { found: FieldErrors } {
    const found: FieldErrors = {}
    if (accountId === '') found.account = 'Choose a bank account.'
    if (mappingId === '') found.mapping = accountId === '' ? 'Choose a bank account first.' : 'This account has no CSV mapping. Add one on the bank account page.'
    if (reference.trim() === '') found.reference = 'Enter the statement reference.'
    if (!isIsoDate(start)) found.start = 'Enter the first date of the statement.'
    if (!isIsoDate(end)) found.end = 'Enter the last date of the statement.'
    else if (isIsoDate(start) && end < start) found.end = 'The last date cannot be before the first date.'
    const open = parseSignedMoney(opening, minorUnits)
    if (!open.ok) found.opening = open.error
    const close = parseSignedMoney(closing, minorUnits)
    if (!close.ok) found.closing = close.error
    if (file === null) found.file = 'Choose the statement file.'
    else if (file.size > MAX_FILE_BYTES) found.file = 'The file is larger than 1 MB.'
    if (Object.keys(found).length > 0 || !open.ok || !close.ok || file === null) return { found }
    return {
      body: {
        bank_account_id: Number(accountId),
        mapping_id: Number(mappingId),
        statement_reference: reference.trim(),
        period_start: start,
        period_end: end,
        opening_balance: open.text,
        closing_balance: close.text,
        file_name: file.name,
        csv_text: file.text,
      },
    }
  }

  const built = build()
  const currentKey = 'body' in built ? JSON.stringify(built.body) : null
  const fresh = preview !== null && currentKey !== null && preview.key === currentKey
  const blocker =
    preview === null || !fresh
      ? 'Preview the file first.'
      : preview.data.error_count > 0
        ? `Fix the ${plural(preview.data.error_count, 'row error')} in the file first.`
        : !preview.data.balance_check.agrees
          ? 'The balances do not agree.'
          : preview.data.already_imported
            ? 'This file was already imported.'
            : null

  async function pick(files: FileList | null) {
    const chosen = files?.[0]
    setPreview(null)
    if (!chosen) {
      setFile(null)
      return
    }
    try {
      setFile({ name: chosen.name, text: await readText(chosen), size: chosen.size })
      setFileError(null)
    } catch (error) {
      setFile(null)
      setFileError(error instanceof Error ? error.message : 'The file could not be read.')
    }
  }

  async function runPreview() {
    if (!('body' in built)) {
      setErrors(built.found)
      submission.stop()
      return
    }
    setErrors({})
    const body = built.body
    await submission.run(async () => {
      const data = await bankApi.previewStatement(body)
      setPreview({ key: JSON.stringify(body), data })
    })
  }

  async function runImport() {
    if (!('body' in built) || blocker !== null) return
    const body = built.body
    await submission.run(async () => {
      setImported(await bankApi.importStatement(body))
    })
  }

  const fieldErrors: FieldErrors = { ...errors, ...(fileError ? { file: fileError } : {}), ...(submission.problem?.fields ?? {}) }
  const items = summaryItems(
    [
      { key: 'account', label: 'Bank account', id: `${base}-account` },
      { key: 'mapping', label: 'CSV mapping', id: `${base}-mapping` },
      { key: 'reference', label: 'Statement reference', id: `${base}-reference` },
      { key: 'start', label: 'Period start', id: `${base}-start` },
      { key: 'end', label: 'Period end', id: `${base}-end` },
      { key: 'opening', label: 'Opening balance', id: `${base}-opening` },
      { key: 'closing', label: 'Closing balance', id: `${base}-closing` },
      { key: 'file', label: 'Statement file', id: `${base}-file` },
    ],
    fieldErrors,
    submission.problem?.message ?? null,
  )

  if (imported) {
    return (
      <section aria-labelledby="imported-heading" className="panel space-y-3 p-4">
        <h2 id="imported-heading" className="flex items-center gap-2">
          <CheckIcon className="size-5 text-ok-700" />
          Statement imported
        </h2>
        <p data-testid="import-result" role="status">
          {imported.statement_reference}: {plural(imported.rows_imported, 'row')} imported, {plural(imported.duplicates_excluded, 'duplicate')} excluded. Nothing is matched until you start the reconciliation.
        </p>
        {startError ? (
          <p role="alert" className="flex items-start gap-2 text-danger-700">
            <AlertIcon className="mt-0.5 size-5" />
            {startError}
          </p>
        ) : null}
        <p className="flex flex-wrap items-center gap-3">
          {imported.reconciliation ? (
            <Link to={link(`/bank/reconciliations/${imported.reconciliation.id}`)}>Open reconciliation {imported.reconciliation.session_number}</Link>
          ) : (
            <StartReconciliationButton statementId={imported.id} reference={imported.statement_reference} onError={setStartError} />
          )}
          <Link to={link(`/bank/statements/${imported.id}`)}>Open the statement</Link>
        </p>
      </section>
    )
  }

  return (
    <div className="space-y-4">
      <ErrorSummary items={items} attempt={submission.attempt} />
      <form
        aria-label="Statement details"
        noValidate
        className="panel grid gap-3 p-4 md:grid-cols-2"
        onSubmit={(event) => {
          event.preventDefault()
          void runPreview()
        }}
      >
        <ResourceView resource={accounts} what="bank accounts">
          {(page) => (
            <FormField id={`${base}-account`} label="Bank account" required error={fieldErrors.account}>
              {(props) => (
                <select
                  {...props}
                  className="field"
                  value={accountId}
                  onChange={(event) => {
                    setAccountId(event.target.value)
                    setMappingChoice('')
                    setPreview(null)
                  }}
                >
                  <option value="">Choose a bank account</option>
                  {page.items
                    .filter((item) => item.is_active)
                    .map((item) => (
                      <option key={item.id} value={item.id}>
                        {item.code} - {item.name} ({item.currency_code})
                      </option>
                    ))}
                </select>
              )}
            </FormField>
          )}
        </ResourceView>
        <FormField id={`${base}-mapping`} label="CSV mapping" required error={fieldErrors.mapping}>
          {(props) => (
            <select {...props} className="field" value={mappingId} onChange={(event) => setMappingChoice(event.target.value)}>
              {mappingItems.length === 0 ? <option value="">{accountId === '' ? 'Choose a bank account first' : 'No mappings for this account'}</option> : null}
              {mappingItems.map((mapping) => (
                <option key={mapping.id} value={mapping.id}>
                  {mapping.name}
                </option>
              ))}
            </select>
          )}
        </FormField>
        <FormField id={`${base}-reference`} label="Statement reference" required error={fieldErrors.reference} hint="As printed on the statement, for example STMT-2026-10.">
          {(props) => <input {...props} className="field" value={reference} maxLength={100} onChange={(event) => setReference(event.target.value)} />}
        </FormField>
        <div className="grid grid-cols-2 gap-3">
          <FormField id={`${base}-start`} label="Period start" required error={fieldErrors.start}>
            {(props) => <input {...props} type="date" className="field" value={start} onChange={(event) => setStart(event.target.value)} />}
          </FormField>
          <FormField id={`${base}-end`} label="Period end" required error={fieldErrors.end}>
            {(props) => <input {...props} type="date" className="field" value={end} onChange={(event) => setEnd(event.target.value)} />}
          </FormField>
        </div>
        <FormField id={`${base}-opening`} label="Opening balance" required error={fieldErrors.opening} hint={`In ${account?.currency_code ?? 'the account currency'}, as stated on the statement. A minus sign means overdrawn.`}>
          {(props) => <input {...props} inputMode="decimal" className="field" value={opening} onChange={(event) => setOpening(event.target.value)} />}
        </FormField>
        <FormField id={`${base}-closing`} label="Closing balance" required error={fieldErrors.closing} hint="As stated on the statement. The import checks the rows against it.">
          {(props) => <input {...props} inputMode="decimal" className="field" value={closing} onChange={(event) => setClosing(event.target.value)} />}
        </FormField>
        <FormField id={`${base}-file`} label="Statement file (CSV)" required error={fieldErrors.file} hint="The file is read here as text and sent with the request. Up to 1 MB.">
          {(props) => <input {...props} type="file" accept=".csv,text/csv,text/plain" className="field py-1" onChange={(event) => void pick(event.target.files)} />}
        </FormField>
        <div className="flex flex-wrap items-center gap-3 md:col-span-2">
          <button type="submit" className="btn-secondary" disabled={submission.busy}>
            {submission.busy ? 'Working...' : 'Preview'}
          </button>
          {file ? (
            <span className="meta" data-testid="file-summary">
              {file.name}, {file.size} bytes
            </span>
          ) : null}
        </div>
      </form>
      {preview ? <PreviewPanel preview={preview.data} /> : null}
      {preview ? (
        <section aria-label="Import" className="flex flex-wrap items-center gap-3 max-md:sticky max-md:bottom-0 max-md:z-10 max-md:-mx-3 max-md:border-t max-md:border-line max-md:bg-panel max-md:p-3">
          <button type="button" className="btn-primary" disabled={blocker !== null || submission.busy} aria-describedby={blocker ? `${base}-why` : undefined} onClick={() => void runImport()}>
            Import statement
          </button>
          {blocker ? (
            <p id={`${base}-why`} className="meta" data-testid="import-blocker">
              Import is not available: {blocker}
            </p>
          ) : (
            <p className="meta">The file has no errors and the balances agree.</p>
          )}
        </section>
      ) : null}
    </div>
  )
}

export function StatementImportPage() {
  const company = useCompany()
  return (
    <>
      <PageHeader title="Import a statement">
        Import a bank statement CSV into {company.code}. Preview shows every row, the duplicates and whether the rows take the opening balance to the closing balance. {SYNTHETIC_NOTE}
      </PageHeader>
      <RequirePermission permission="bank.statements.import" what="statement import">
        <ImportForm />
      </RequirePermission>
    </>
  )
}

// ---- Statement detail ---------------------------------------------------------------------------------------------

function rowStatus(row: BankTransactionRow) {
  if (row.status === 'duplicate') return <Chip tone="closed" label="Duplicate – excluded" />
  if (row.status === 'matched') return <Chip tone="ok" label={row.match_rule ? `Matched ${MATCH_RULE_LABEL[row.match_rule]}` : 'Matched'} />
  if (row.exception_type) return <Chip tone="attention" label={EXCEPTION_SINGULAR[row.exception_type]} />
  return <Chip tone="proposed" label="Not matched yet" />
}

function StatementDetail({ statement, context }: { statement: BankStatement; context: { result: Parameters<typeof ResultNotice>[0]['result'] } }) {
  const link = useDocLink()
  const currency = useCurrencyFor()(statement.currency_code)
  const [startError, setStartError] = useState<string | null>(null)
  const columns: RowColumn<BankTransactionRow>[] = [
    { key: 'row', header: 'Row', rowHeader: true, cell: (row) => <span className="num">{row.row_number}</span> },
    { key: 'id', header: 'Bank transaction ID', cell: (row) => <span className="code">{row.bank_txn_id}</span> },
    { key: 'date', header: 'Date', cell: (row) => <span className="num whitespace-nowrap">{formatDate(row.txn_date)}</span> },
    { key: 'reference', header: 'Reference', cell: (row) => row.reference },
    { key: 'amount', header: 'Amount', align: 'right', cell: (row) => <Flow minor={row.amount_minor} code={statement.currency_code} /> },
    { key: 'status', header: 'Status', cell: rowStatus },
  ]
  return (
    <div className="space-y-4">
      <ResultNotice result={context.result} />
      <section aria-labelledby="statement-heading" className="panel p-4">
        <h2 id="statement-heading">
          <span className="code">{statement.statement_reference}</span>
        </h2>
        <DetailList>
          <Field term="Bank account">
            <Link to={link(`/bank/accounts/${statement.bank_account.id}`)} className="code">
              {statement.bank_account.code}
            </Link>{' '}
            {statement.bank_account.name}
          </Field>
          <Field term="Period">
            {formatDate(statement.period_start)} to {formatDate(statement.period_end)}
          </Field>
          <Field term="Opening balance">{formatMoney(statement.opening_balance_minor, currency)}</Field>
          <Field term="Closing balance">{formatMoney(statement.closing_balance_minor, currency)}</Field>
          <Field term="File">{statement.file_name}</Field>
          <Field term="Rows">
            {statement.rows_imported} imported, {statement.duplicates_excluded} duplicate{statement.duplicates_excluded === 1 ? '' : 's'} excluded
          </Field>
          <Field term="Imported">
            {statement.imported_by.full_name}, {formatTimestamp(statement.imported_at)}
          </Field>
        </DetailList>
        <p className="mt-3 flex flex-wrap items-center gap-3">
          {statement.reconciliation ? (
            <Link to={link(`/bank/reconciliations/${statement.reconciliation.id}`)}>Open reconciliation {statement.reconciliation.session_number}</Link>
          ) : statement.allowed_actions.includes('start_reconciliation') ? (
            <StartReconciliationButton statementId={statement.id} reference={statement.statement_reference} onError={setStartError} />
          ) : (
            <span className="meta">No reconciliation has been started for this statement.</span>
          )}
        </p>
        {startError ? (
          <p role="alert" className="mt-2 flex items-start gap-2 text-danger-700">
            <AlertIcon className="mt-0.5 size-5" />
            {startError}
          </p>
        ) : null}
      </section>
      <RowList label={`Rows of ${statement.statement_reference}`} rows={statement.rows} columns={columns} rowKey={(row) => row.id} />
      <BackLink to={link('/bank/statements')}>Back to statements</BackLink>
    </div>
  )
}

export function StatementDetailPage() {
  const id = Number(useParams().id)
  return (
    <>
      <PageHeader title="Statement">Every row of one imported statement, with its matching status.</PageHeader>
      <RequirePermission permission="bank.read" what="statements">
        {Number.isInteger(id) && id > 0 ? (
          <DetailShell id={id} what="statement" load={(statementId, signal) => bankApi.statement(statementId, signal)}>
            {(statement, context) => <StatementDetail statement={statement} context={context} />}
          </DetailShell>
        ) : (
          <EmptyState title="Statement not found">There is no statement at this address.</EmptyState>
        )}
      </RequirePermission>
    </>
  )
}
