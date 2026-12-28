import { useId, useState, type FormEvent } from 'react'
import { Link, useNavigate, useParams } from 'react-router'
import { useCan } from '../../app/permissions'
import { useMe } from '../../app/session-context'
import { EmptyState, ResourceView } from '../../components/DataState'
import { PageHeader } from '../../components/PageHeader'
import { RequirePermission } from '../../components/RequirePermission'
import { useAnnouncer } from '../../hooks/useAnnouncer'
import { useResource } from '../../hooks/useResource'
import { bankApi } from '../../services/bankApi'
import { isIsoDate } from '../../services/dates'
import { expensesApi } from '../../services/expensesApi'
import { formatDate, formatTimestamp } from '../../services/format'
import { formatMoney } from '../../services/money'
import { useCompany, useCurrencyFor, useDocLink, type ActionSpec, type DetailContext } from '../documents/documentCommon'
import { ActionBar, Amount, BackLink, DetailList, DetailShell, Field, Note, ResultNotice } from '../documents/DocumentUi'
import { ErrorSummary, FormActions, FormField } from '../documents/FormKit'
import { summaryItems, useSubmission } from '../documents/formState'
import type { RowColumn } from '../bank/bankUi'
import { JournalRef, RowList } from '../projects/projectsUi'
import type { Batch, BatchSummary, ClaimStatus, UnpaidClaim } from '../../types/workforce'
import { BatchStatusBadge, ClaimStatusBadge, POSTING_STATEMENT } from './expensesCommon'

const BATCH_READ = ['expenses.read', 'expenses.reimburse.prepare', 'expenses.reimburse.approve']

/** The account picker: a list for a user who may read bank accounts, otherwise the code is typed (the API takes either). */
function BankPicker({ id, value, onChange, error }: { id: string; value: string; onChange: (code: string) => void; error?: string }) {
  const company = useCompany()
  const can = useCan()
  const accounts = useResource(`exp-bank-accounts:${company.id}`, (signal) => (can('bank.read') ? bankApi.accounts(company.id, signal) : Promise.resolve(null)))
  return (
    <FormField id={id} label="Pay from bank account" required error={error} hint={can('bank.read') ? 'The reimbursement posts Dr 2240 and Cr the ledger account of this bank account.' : 'Type the bank account code (for example BA-UK-GBP-02). The reimbursement posts Dr 2240 and Cr its ledger account.'}>
      {(props) =>
        can('bank.read') && accounts.status === 'success' && accounts.data ? (
          <select {...props} className="field" value={value} onChange={(event) => onChange(event.target.value)}>
            <option value="">Choose a bank account</option>
            {accounts.data.items
              .filter((account) => account.is_active && account.currency_code === company.functional_currency.code)
              .map((account) => (
                <option key={account.id} value={account.code}>
                  {account.code} - {account.name} (ledger {account.gl_account.code})
                </option>
              ))}
          </select>
        ) : (
          <input {...props} className="field w-64" maxLength={30} value={value} onChange={(event) => onChange(event.target.value)} />
        )
      }
    </FormField>
  )
}

function PrepareForm({ claims, onCancel }: { claims: UnpaidClaim[]; onCancel: () => void }) {
  const base = useId()
  const company = useCompany()
  const navigate = useNavigate()
  const link = useDocLink()
  const { announce } = useAnnouncer()
  const currency = useCurrencyFor()(company.functional_currency.code)
  const submission = useSubmission()
  const [bank, setBank] = useState('')
  const [date, setDate] = useState('')
  const [picked, setPicked] = useState<Record<number, boolean>>(() => Object.fromEntries(claims.map((claim) => [claim.id, true])))
  const chosen = claims.filter((claim) => picked[claim.id])
  const totalMinor = chosen.reduce((sum, claim) => sum + claim.total_minor, 0)
  const local: Record<string, string> = {}
  if (bank.trim() === '') local.bank_account = 'Choose or enter the bank account.'
  if (date === '') local.payment_date = 'Enter the payment date.'
  else if (!isIsoDate(date)) local.payment_date = 'Enter a valid date.'
  if (chosen.length === 0) local.claim_ids = 'Choose at least one claim.'
  const errors = { ...(submission.tried ? local : {}), ...(submission.problem?.fields ?? {}) }
  const items = summaryItems(
    [
      { key: 'bank_account', label: 'Bank account', id: `${base}-bank` },
      { key: 'payment_date', label: 'Payment date', id: `${base}-date` },
      { key: 'claim_ids', label: 'Claims', id: `${base}-claims` },
    ],
    errors,
    submission.problem?.message ?? null,
  )

  async function onSubmit(event: FormEvent) {
    event.preventDefault()
    if (Object.keys(local).length > 0) {
      submission.stop()
      return
    }
    await submission.run(async () => {
      const batch = await expensesApi.createBatch({ company_id: company.id, bank_account_code: bank.trim(), payment_date: date, claim_ids: chosen.map((claim) => claim.id) })
      const message = `Reimbursement batch ${batch.batch_number} prepared. A second person approves it, which posts the payment.`
      announce(message)
      await navigate(link(`/expenses/reimbursements/${batch.id}`), { state: { notice: message } })
    })
  }

  return (
    <form onSubmit={onSubmit} noValidate className="panel space-y-4 p-4 max-md:p-3" aria-label="Prepare reimbursement batch">
      <h2>Prepare a reimbursement batch</h2>
      <ErrorSummary items={items} attempt={submission.attempt} />
      <div className="grid gap-4 sm:grid-cols-2">
        <BankPicker id={`${base}-bank`} value={bank} onChange={setBank} error={errors.bank_account} />
        <FormField id={`${base}-date`} label="Payment date" required error={errors.payment_date}>
          {(props) => <input {...props} type="date" className="field" value={date} onChange={(event) => setDate(event.target.value)} />}
        </FormField>
      </div>
      <fieldset id={`${base}-claims`} tabIndex={-1} className="space-y-2">
        <legend className="font-semibold">Claims in this batch</legend>
        {errors.claim_ids ? (
          <p role="alert" className="text-danger-700">
            {errors.claim_ids}
          </p>
        ) : null}
        <ul className="space-y-2">
          {claims.map((claim) => (
            <li key={claim.id}>
              <label className="flex min-h-11 items-start gap-2">
                <input type="checkbox" className="mt-1 size-5" checked={picked[claim.id] ?? false} onChange={(event) => setPicked((current) => ({ ...current, [claim.id]: event.target.checked }))} />
                <span className="min-w-0 break-words">
                  <span className="code">{claim.claim_number}</span> {claim.employee.full_name}, <span className="num">{formatMoney(claim.total_minor, currency)}</span>
                </span>
              </label>
            </li>
          ))}
        </ul>
      </fieldset>
      <p className="font-semibold" data-testid="batch-total">
        Batch total: <span className="num">{formatMoney(totalMinor, currency)}</span> for {chosen.length} claim{chosen.length === 1 ? '' : 's'}
      </p>
      <FormActions busy={submission.busy} saveLabel="Prepare batch">
        <button type="button" className="btn-secondary" onClick={onCancel}>
          Cancel
        </button>
      </FormActions>
    </form>
  )
}

/** The page body: it loads only inside the permission gate. */
function ReimbursementsBody() {
  const company = useCompany()
  const can = useCan()
  const link = useDocLink()
  const [preparing, setPreparing] = useState(false)
  const resource = useResource(`exp-batches:${company.id}`, (signal) => expensesApi.batches(company.id, signal))
  const columns: RowColumn<BatchSummary>[] = [
    {
      key: 'number',
      header: 'Batch',
      rowHeader: true,
      cell: (row) => (
        <Link to={link(`/expenses/reimbursements/${row.id}`)} className="code">
          {row.batch_number}
        </Link>
      ),
    },
    { key: 'status', header: 'Status', cell: (row) => <BatchStatusBadge status={row.status} /> },
    { key: 'date', header: 'Payment date', cell: (row) => <span className="num whitespace-nowrap">{formatDate(row.payment_date)}</span> },
    { key: 'bank', header: 'Bank account', cell: (row) => <span className="code">{row.bank_account.code}</span> },
    { key: 'claims', header: 'Claims', align: 'right', cell: (row) => <span className="num">{row.claim_count}</span> },
    { key: 'total', header: 'Total', align: 'right', cell: (row) => <Amount minor={row.total_minor} code={row.currency_code} /> },
    { key: 'prepared', header: 'Prepared by', cell: (row) => row.prepared_by.full_name },
  ]
  const unpaidColumns: RowColumn<UnpaidClaim>[] = [
    {
      key: 'number',
      header: 'Claim',
      rowHeader: true,
      cell: (row) => (
        <Link to={link(`/expenses/claims/${row.id}`)} className="code">
          {row.claim_number}
        </Link>
      ),
    },
    { key: 'employee', header: 'Employee', cell: (row) => row.employee.full_name },
    { key: 'total', header: 'Total', align: 'right', cell: (row) => <Amount minor={row.total_minor} code={company.functional_currency.code} /> },
  ]
  return (
        <div className="space-y-6">
          <ResourceView resource={resource} what="reimbursement batches">
            {(page) => (
              <>
                <section aria-labelledby="unpaid-claims" className="space-y-2">
                  <h2 id="unpaid-claims">Approved claims waiting for a batch</h2>
                  {page.unpaid_claims.length === 0 ? (
                    <EmptyState title="No approved claims are waiting">Claims appear here once finance has approved and posted them, until they are in a batch.</EmptyState>
                  ) : (
                    <>
                      <RowList label="Approved claims not yet in a batch" rows={page.unpaid_claims} columns={unpaidColumns} rowKey={(row) => row.id} testId="unpaid-claims" />
                      {can('expenses.reimburse.prepare') && !preparing ? (
                        <button type="button" className="btn-primary" onClick={() => setPreparing(true)}>
                          Prepare a batch
                        </button>
                      ) : null}
                      {!can('expenses.reimburse.prepare') ? <p className="meta">You cannot prepare batches. A user with the reimbursement preparation permission does that.</p> : null}
                    </>
                  )}
                </section>
                {preparing && can('expenses.reimburse.prepare') && page.unpaid_claims.length > 0 ? <PrepareForm claims={page.unpaid_claims} onCancel={() => setPreparing(false)} /> : null}
                <section aria-labelledby="batches-heading" className="space-y-2">
                  <h2 id="batches-heading">Batches</h2>
                  {page.total === 0 ? (
                    <EmptyState title={`No reimbursement batches in ${company.code} yet`}>Batches you prepare will be listed here.</EmptyState>
                  ) : (
                    <RowList label={`${company.code} reimbursement batches`} rows={page.items} columns={columns} rowKey={(row) => row.id} testId="batches-list" />
                  )}
                </section>
              </>
            )}
          </ResourceView>
        </div>
  )
}

export function ReimbursementsPage() {
  return (
    <>
      <PageHeader title="Reimbursement batches">Pay approved expense claims to employees. A batch is prepared by one person and approved by another; approval posts Dr 2240 (employee) and Cr the bank account.</PageHeader>
      <RequirePermission permission={BATCH_READ} what="reimbursement batches">
        <ReimbursementsBody />
      </RequirePermission>
    </>
  )
}

// ---- Detail --------------------------------------------------------------------------------------------------------

function useBatchSpecs(batch: Batch): Record<string, ActionSpec> {
  const currency = useCurrencyFor()(batch.currency_code)
  const name = batch.batch_number
  return {
    approve: {
      label: 'Approve and post',
      variant: 'primary',
      title: `Approve ${name} and post the payment?`,
      description: `You are approving ${formatMoney(batch.total_minor, currency)} for ${batch.claim_count} claim${batch.claim_count === 1 ? '' : 's'}, paid from ${batch.bank_account.code} on ${formatDate(batch.payment_date)}. Approval posts Dr 2240 (employee) and Cr ledger account ${batch.bank_account.gl_account_code}.`,
      confirmLabel: 'Approve and post',
      run: async () => {
        await expensesApi.approveBatch(batch.id)
        return { message: `Batch ${name} approved and posted. Its claims are now reimbursed.` }
      },
    },
    reject: {
      label: 'Reject',
      title: `Reject ${name}?`,
      description: 'The preparer sees your reason. The claims go back to waiting for a batch.',
      confirmLabel: 'Reject batch',
      fields: [{ key: 'reason', label: 'Reason', type: 'textarea', required: true, min: 3, max: 500, hint: '3 to 500 characters.' }],
      run: async (values) => {
        await expensesApi.rejectBatch(batch.id, values.reason ?? '')
        return { message: `Batch ${name} rejected.` }
      },
    },
  }
}

function BatchView({ batch, context }: { batch: Batch; context: DetailContext }) {
  const me = useMe()
  const link = useDocLink()
  const specs = useBatchSpecs(batch)
  const preparedByMe = batch.prepared_by.id === me.user.id
  const claimColumns: RowColumn<Batch['claims'][number]>[] = [
    {
      key: 'number',
      header: 'Claim',
      rowHeader: true,
      cell: (row) => (
        <Link to={link(`/expenses/claims/${row.id}`)} className="code">
          {row.claim_number}
        </Link>
      ),
    },
    { key: 'employee', header: 'Employee', cell: (row) => row.employee.full_name },
    { key: 'status', header: 'Status', cell: (row) => <ClaimStatusBadge status={row.status as ClaimStatus} /> },
    { key: 'total', header: 'Total', align: 'right', cell: (row) => <Amount minor={row.total_minor} code={batch.currency_code} /> },
  ]
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-3">
        <h2 className="code text-lg" data-testid="batch-number">
          {batch.batch_number}
        </h2>
        <BatchStatusBadge status={batch.status} />
      </div>
      <ResultNotice result={context.result} />
      {batch.status === 'pending_approval' && preparedByMe ? <Note testId="sod-note">You prepared this batch, so a different user must approve or reject it (segregation of duties).</Note> : null}
      {batch.status === 'rejected' ? (
        <section aria-labelledby="batch-rejection" className="panel border-danger-700 bg-danger-50 p-4 text-danger-700">
          <h2 id="batch-rejection">Rejected{batch.rejected_by ? ` by ${batch.rejected_by.full_name}` : ''}</h2>
          <p className="mt-1">{batch.rejection_reason}</p>
        </section>
      ) : null}
      <ActionBar allowed={batch.allowed_actions} order={['approve', 'reject']} specs={specs} onDone={context.done} emptyText="No actions are available to you on this batch right now." />
      <section aria-labelledby="batch-details" className="panel p-4 max-md:p-3">
        <h2 id="batch-details">Details</h2>
        <DetailList>
          <Field term="Payment date">
            <span className="num">{formatDate(batch.payment_date)}</span>
          </Field>
          <Field term="Bank account">
            <span className="code">{batch.bank_account.code}</span> {batch.bank_account.name}, ledger account <span className="code">{batch.bank_account.gl_account_code}</span>
          </Field>
          <Field term="Total">
            <span data-testid="batch-total">
              <Amount minor={batch.total_minor} code={batch.currency_code} />
            </span>
          </Field>
          <Field term="Prepared by">
            {batch.prepared_by.full_name}, {formatTimestamp(batch.prepared_at)}
          </Field>
          {batch.approved_by ? (
            <Field term="Approved by">
              {batch.approved_by.full_name}
              {batch.approved_at ? `, ${formatTimestamp(batch.approved_at)}` : ''}
            </Field>
          ) : null}
          <Field term="Posted journal">
            {batch.journal ? (
              <span data-testid="batch-journal">
                <JournalRef id={batch.journal.id} number={batch.journal.journal_number} /> (Dr 2240 employee, Cr {batch.bank_account.gl_account_code})
              </span>
            ) : (
              <span className="meta">Not posted yet</span>
            )}
          </Field>
        </DetailList>
        <p className="meta mt-3">{POSTING_STATEMENT}</p>
      </section>
      <section aria-labelledby="batch-claims" className="space-y-2">
        <h2 id="batch-claims">Claims in this batch</h2>
        <RowList label={`Claims in ${batch.batch_number}`} rows={batch.claims} columns={claimColumns} rowKey={(row) => row.id} testId="batch-claims" />
      </section>
    </div>
  )
}

export function ReimbursementDetailPage() {
  const params = useParams()
  const id = Number(params.id)
  const link = useDocLink()
  return (
    <>
      <PageHeader title="Reimbursement batch">
        <BackLink to={link('/expenses/reimbursements')}>Back to reimbursement batches</BackLink>
      </PageHeader>
      <RequirePermission permission={BATCH_READ} what="reimbursement batches">
        {Number.isInteger(id) && id > 0 ? (
          <DetailShell key={id} id={id} what="reimbursement batch" load={(value, signal) => expensesApi.batch(value, signal)}>
            {(batch, context) => <BatchView batch={batch} context={context} />}
          </DetailShell>
        ) : (
          <EmptyState title="Batch not found">There is no batch at this address.</EmptyState>
        )}
      </RequirePermission>
    </>
  )
}
