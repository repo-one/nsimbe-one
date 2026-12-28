import { useId, useMemo, useState, type FormEvent } from 'react'
import { Link, useNavigate, useParams } from 'react-router'
import { useCan } from '../../app/permissions'
import { useMe } from '../../app/session-context'
import { EmptyState, ResourceView } from '../../components/DataState'
import { PlusIcon } from '../../components/icons'
import { PageHeader } from '../../components/PageHeader'
import { RequirePermission } from '../../components/RequirePermission'
import { useAnnouncer } from '../../hooks/useAnnouncer'
import { useResource } from '../../hooks/useResource'
import { apApi } from '../../services/apApi'
import { isIsoDate } from '../../services/dates'
import { formatDate, formatTimestamp, plural } from '../../services/format'
import { formatMoney } from '../../services/money'
import type { BatchAction, BatchPayment, PaymentBatch, PaymentBatchSummary, PaymentDocument, PaymentProposal } from '../../types/ap'
import { fxDirectionOf, fxWords, useCompany, useCurrencyFor, useDocLink, type ActionSpec, type DetailContext } from '../documents/documentCommon'
import { DocumentList, type Column } from '../documents/DocumentList'
import { ActionBar, Amount, BackLink, DetailList, DetailShell, Field, JournalLinkText, Note, PartyLink, ResultNotice, StatusBadge } from '../documents/DocumentUi'
import { ErrorSummary, FormActions, FormField } from '../documents/FormKit'
import { summaryItems, useSubmission } from '../documents/formState'
import { BankAccountSelect } from './BankAccountSelect'
import { BANK_CODE_FIELDS, allowedBankAccounts, effectiveBankAccount } from './bankChoice'
import { docKey, previewPayments, validateBatch } from './batchForm'

const STATUS_FILTER = [
  { value: 'draft', label: 'Draft' },
  { value: 'pending_approval', label: 'Awaiting approval' },
  { value: 'approved', label: 'Approved' },
  { value: 'released', label: 'Released' },
  { value: 'rejected', label: 'Rejected' },
  { value: 'cancelled', label: 'Cancelled' },
]

export function PaymentBatchesPage() {
  const company = useCompany()
  const can = useCan()
  const link = useDocLink()
  const functional = company.functional_currency.code
  const columns: Column<PaymentBatchSummary>[] = [
    {
      key: 'number',
      header: 'Batch',
      rowHeader: true,
      sort: (row) => row.batch_number,
      cell: (row) => (
        <Link to={link(`/ap/payment-batches/${row.id}`)} className="code">
          {row.batch_number}
        </Link>
      ),
    },
    { key: 'date', header: 'Payment date', sort: (row) => row.payment_date, cell: (row) => <span className="num whitespace-nowrap">{formatDate(row.payment_date)}</span> },
    { key: 'status', header: 'Status', sort: (row) => row.status, cell: (row) => <StatusBadge status={row.status} /> },
    { key: 'count', header: 'Payments', align: 'right', sort: (row) => row.payment_count, cell: (row) => <span className="num">{row.payment_count}</span> },
    { key: 'bank', header: 'Bank account', cell: (row) => <span className="code">{row.bank_account_code}</span> },
    { key: 'total', header: `Total (${functional})`, align: 'right', sort: (row) => row.total_functional_minor, cell: (row) => <Amount minor={row.total_functional_minor} code={functional} /> },
    { key: 'created', header: 'Created by', cell: (row) => row.created_by.full_name },
    { key: 'approved', header: 'Approved by', cell: (row) => row.approved_by?.full_name ?? '-' },
    { key: 'released', header: 'Released by', cell: (row) => row.released_by?.full_name ?? '-' },
  ]
  return (
    <>
      <PageHeader title="Payment batches">
        A payment batch is created by one person, approved by a second and released by a third. Releasing posts the payment journals.
      </PageHeader>
      <RequirePermission permission="ap.read" what="payment batches">
        {can('ap.payments.prepare') ? (
          <p className="mb-3">
            <Link to={link('/ap/payment-batches/new')} className="btn-primary no-underline hover:text-white">
              <PlusIcon />
              New payment batch
            </Link>
          </p>
        ) : null}
        <DocumentList
          what="payment batches"
          statuses={STATUS_FILTER}
          load={(params, signal) => apApi.batches(params, signal)}
          columns={columns}
          rowKey={(row) => row.id}
          totals={[{ label: `Total paid from the bank (${functional})`, read: (row) => ({ currency: functional, minor: row.total_functional_minor }) }]}
          emptyHint="Batches you create from the payment proposal will be listed here."
          searchHint="Batch number, payment number, supplier code or name."
        />
      </RequirePermission>
    </>
  )
}

// ---- Detail ---------------------------------------------------------------------------------

const ORDER: BatchAction[] = ['submit', 'approve', 'release', 'reject', 'cancel']

function useBatchSpecs(batch: PaymentBatch): Record<string, ActionSpec> {
  const company = useCompany()
  const functional = useCurrencyFor()(company.functional_currency.code)
  const name = batch.batch_number
  const total = formatMoney(batch.total_functional_minor, functional)
  return {
    submit: {
      label: 'Submit for approval',
      variant: 'primary',
      title: `Submit batch ${name} for approval?`,
      description: 'Once submitted the batch cannot be changed. A second person approves it and a third releases it.',
      confirmLabel: 'Submit for approval',
      run: async () => {
        await apApi.batchAction(batch.id, 'submit')
        return { message: `Batch ${name} submitted for approval.` }
      },
    },
    approve: {
      label: 'Approve',
      variant: 'primary',
      title: `Approve batch ${name}?`,
      description: `You are approving ${plural(batch.payment_count, 'payment')} totalling ${total}. A third person must release it; approving posts nothing.`,
      confirmLabel: 'Approve batch',
      run: async () => {
        await apApi.batchAction(batch.id, 'approve')
        return { message: `Batch ${name} approved.` }
      },
    },
    release: {
      label: 'Release payments',
      variant: 'primary',
      title: `Release batch ${name}?`,
      description: `This pays ${total} from bank account ${batch.bank_account_code} and posts ${plural(batch.payment_count, 'payment journal')} to the ledger. Releasing cannot be undone.`,
      confirmLabel: `Release ${total} from ${batch.bank_account_code}`,
      run: async () => {
        await apApi.batchAction(batch.id, 'release')
        return { message: `Batch ${name} released: ${total} paid from bank account ${batch.bank_account_code}.` }
      },
    },
    reject: {
      label: 'Reject',
      title: `Reject batch ${name}?`,
      description: 'The creator will see your reason. A rejected batch is closed and its documents become payable again.',
      confirmLabel: 'Reject batch',
      fields: [{ key: 'reason', label: 'Reason', type: 'textarea', required: true, min: 3, max: 500, hint: '3 to 500 characters.' }],
      run: async (values) => {
        await apApi.rejectBatch(batch.id, values.reason ?? '')
        return { message: `Batch ${name} rejected.` }
      },
    },
    cancel: {
      label: 'Cancel batch',
      title: `Cancel batch ${name}?`,
      description: 'A cancelled batch is closed and its documents become payable again.',
      confirmLabel: 'Cancel batch',
      run: async () => {
        await apApi.batchAction(batch.id, 'cancel')
        return { message: `Batch ${name} cancelled.` }
      },
    },
  }
}

function DocumentsTable({ documents, currency, caption }: { documents: PaymentDocument[]; currency: string; caption: string }) {
  const link = useDocLink()
  const functional = useCompany().functional_currency.code
  return (
    <div className="table-region" role="region" aria-label={caption} tabIndex={0}>
      <table className="table">
        <caption className="sr-only">{caption}</caption>
        <thead>
          <tr>
            <th scope="col">Document</th>
            <th scope="col">Type</th>
            <th scope="col">Document date</th>
            <th scope="col">Due date</th>
            <th scope="col">Synthetic rate</th>
            <th scope="col" className="text-right">Amount</th>
            <th scope="col" className="text-right">Carrying amount</th>
          </tr>
        </thead>
        <tbody>
          {documents.map((doc) => (
            <tr key={docKey(doc)}>
              <th scope="row">
                <Link to={link(doc.kind === 'invoice' ? `/ap/invoices/${doc.id}` : `/ap/credit-notes/${doc.id}`)} className="code">
                  {doc.number}
                </Link>
              </th>
              <td>{doc.kind === 'invoice' ? 'Invoice' : 'Credit note'}</td>
              <td className="num whitespace-nowrap">{formatDate(doc.document_date)}</td>
              <td className="num whitespace-nowrap">{doc.due_date ? formatDate(doc.due_date) : '-'}</td>
              <td className="num">{doc.exchange_rate}</td>
              <td className="text-right">{doc.kind === 'credit_note' ? 'less ' : ''}<Amount minor={doc.amount_minor} code={currency} /></td>
              <td className="text-right">{doc.kind === 'credit_note' ? 'less ' : ''}<Amount minor={doc.carrying_minor} code={functional} /></td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function PaymentSection({ payment, functional, journals }: { payment: BatchPayment; functional: string; journals: boolean }) {
  const foreign = payment.currency_code !== functional
  const functionalCurrency = useCurrencyFor()(functional)
  return (
    <section aria-labelledby={`payment-${payment.id}`} className="panel space-y-3 p-4 max-md:p-3" data-testid={`payment-${payment.payment_number}`}>
      <h3 id={`payment-${payment.id}`} className="text-base font-semibold">
        <span className="code">{payment.payment_number}</span> to{' '}
        <PartyLink party={payment.counterparty}>
          {payment.counterparty.code} {payment.counterparty.name}
        </PartyLink>
      </h3>
      <DetailList>
        <Field term="Amount paid">
          <Amount minor={payment.amount_minor} code={payment.currency_code} />
        </Field>
        {foreign ? (
          <Field term="Synthetic rate">
            <span className="num">{payment.payment_rate}</span> {functional} per 1 {payment.currency_code} (payment date)
          </Field>
        ) : null}
        <Field term={`Functional paid (${functional})`}>
          <Amount minor={payment.functional_paid_minor} code={functional} />
        </Field>
        <Field term={`Carrying amount (${functional})`}>
          <Amount minor={payment.carrying_amount_minor} code={functional} />
        </Field>
        <Field term="Realised FX">
          <span data-testid={`fx-${payment.payment_number}`}>{fxWords(payment.realised_fx_minor, payment.realised_fx_direction, functionalCurrency)}</span>
        </Field>
        {journals ? (
          <Field term="Journal">
            <JournalLinkText journal={payment.journal} />
          </Field>
        ) : null}
      </DetailList>
      <DocumentsTable documents={payment.documents} currency={payment.currency_code} caption={`Documents paid by ${payment.payment_number}`} />
    </section>
  )
}

function BatchView({ batch, context }: { batch: PaymentBatch; context: DetailContext }) {
  const me = useMe()
  const company = useCompany()
  const specs = useBatchSpecs(batch)
  const functional = company.functional_currency.code
  const functionalCurrency = useCurrencyFor()(functional)
  const iCreated = me.user.id === batch.created_by.id
  const iApproved = batch.approved_by !== null && me.user.id === batch.approved_by.id
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-3">
        <h2 className="code text-lg" data-testid="batch-number">
          {batch.batch_number}
        </h2>
        <StatusBadge status={batch.status} />
      </div>
      <ResultNotice result={context.result} />
      {iCreated && (batch.status === 'pending_approval' || batch.status === 'approved') ? (
        <Note>You created this batch: someone else approves it and a third person releases it.</Note>
      ) : null}
      {iApproved && batch.status === 'approved' ? <Note>You approved this batch: a third person, not you or its creator, releases it.</Note> : null}
      {batch.status === 'rejected' ? (
        <section aria-labelledby="rejection-heading" className="panel border-danger-700 bg-danger-50 p-4 text-danger-700">
          <h2 id="rejection-heading">Rejected{batch.rejected_by ? ` by ${batch.rejected_by.full_name}` : ''}</h2>
          <p className="mt-1">{batch.rejection_reason}</p>
        </section>
      ) : null}
      <ActionBar allowed={batch.allowed_actions} order={ORDER} specs={specs} onDone={context.done} />

      <section aria-labelledby="batch-details" className="panel p-4 max-md:p-3">
        <h2 id="batch-details">Details</h2>
        <DetailList>
          <Field term="Payment date">
            <span className="num">{formatDate(batch.payment_date)}</span>
          </Field>
          <Field term="Bank account">
            <span data-testid="batch-bank">
              <span className="code">{batch.bank_account_code}</span> {batch.bank_account_name} ({batch.bank_account_currency}), GL account <span className="code">{batch.bank_gl_account_code}</span>
            </span>
          </Field>
          <Field term="Payments">{batch.payment_count}</Field>
          <Field term={`Total paid from the bank (${functional})`}>
            <span data-testid="batch-total">
              <Amount minor={batch.total_functional_minor} code={functional} />
            </span>
          </Field>
          <Field term="Total realised FX">
            <span data-testid="batch-fx">{fxWords(batch.total_realised_fx_minor, fxDirectionOf(batch.total_realised_fx_minor), functionalCurrency)}</span>
          </Field>
          <Field term="Created by">
            {batch.created_by.full_name}, {formatTimestamp(batch.created_at)}
          </Field>
          <Field term="Approved by">
            {batch.approved_by ? `${batch.approved_by.full_name}${batch.approved_at ? `, ${formatTimestamp(batch.approved_at)}` : ''}` : <span className="meta">Not approved yet</span>}
          </Field>
          <Field term="Released by">
            {batch.released_by ? `${batch.released_by.full_name}${batch.released_at ? `, ${formatTimestamp(batch.released_at)}` : ''}` : <span className="meta">Not released yet</span>}
          </Field>
        </DetailList>
      </section>

      <section aria-labelledby="batch-payments" className="space-y-3">
        <h2 id="batch-payments">Payments</h2>
        {batch.status !== 'released' ? (
          <p className="meta">Realised FX shown here is what the payment will produce at the payment-date rate; it is posted when the batch is released.</p>
        ) : null}
        {batch.payments.map((payment) => (
          <PaymentSection key={payment.id} payment={payment} functional={functional} journals={batch.status === 'released'} />
        ))}
      </section>
    </div>
  )
}

export function PaymentBatchDetailPage() {
  const params = useParams()
  const id = Number(params.id)
  const link = useDocLink()
  return (
    <>
      <PageHeader title="Payment batch">
        <BackLink to={link('/ap/payment-batches')}>Back to payment batches</BackLink>
      </PageHeader>
      <RequirePermission permission="ap.read" what="payment batches">
        {Number.isInteger(id) && id > 0 ? (
          <DetailShell key={id} id={id} what="payment batch" load={(value, signal) => apApi.batch(value, signal)}>
            {(batch, context) => <BatchView batch={batch} context={context} />}
          </DetailShell>
        ) : (
          <EmptyState title="Payment batch not found">There is no payment batch at this address.</EmptyState>
        )}
      </RequirePermission>
    </>
  )
}

// ---- Proposal and creation ----------------------------------------------------------------

function ProposalForm({ proposal }: { proposal: PaymentProposal }) {
  const base = useId()
  const company = useCompany()
  const navigate = useNavigate()
  const link = useDocLink()
  const { announce } = useAnnouncer()
  const submission = useSubmission()
  const functional = proposal.functional_currency
  const functionalCurrency = useCurrencyFor()(functional)

  const allKeys = useMemo(() => proposal.payments.flatMap((payment) => [...payment.invoices, ...payment.credit_notes].map(docKey)), [proposal])
  const [selected, setSelected] = useState<Set<string>>(() => new Set(allKeys))
  const [numbers, setNumbers] = useState<Record<string, string>>({})
  const [batchNumber, setBatchNumber] = useState('')
  const [chosenBank, setChosenBank] = useState<number | null>(null)
  const proposalCurrencies = useMemo(() => Array.from(new Set(proposal.payments.map((payment) => payment.currency_code))).sort(), [proposal])
  const banks = useResource(`settlement-banks:ap:${company.id}:${proposalCurrencies.join(',')}`, (signal) =>
    apApi.settlementBankAccounts(company.id, 'ap_payment', proposalCurrencies, signal),
  )

  const previews = useMemo(() => previewPayments(proposal, selected), [proposal, selected])
  // The batch's document currencies: those of the selected payments (all of them while nothing is selected).
  const documentCurrencies = useMemo(
    () => Array.from(new Set((previews.length > 0 ? previews.map((item) => item.proposed) : proposal.payments).map((payment) => payment.currency_code))),
    [previews, proposal],
  )
  const allBanks = useMemo(() => banks.data?.items ?? [], [banks.data])
  const allowedBanks = useMemo(() => allowedBankAccounts(allBanks, functional, documentCurrencies), [allBanks, functional, documentCurrencies])
  const selection = useMemo(
    () => effectiveBankAccount(allowedBanks, allBanks, chosenBank, functional, documentCurrencies, 'batch'),
    [allowedBanks, allBanks, chosenBank, functional, documentCurrencies],
  )
  const bank = banks.status === 'success' ? selection.account : null
  const bankProblem = banks.status === 'success' && bank === null ? 'No active bank account can be used for this batch.' : null
  const validation = useMemo(
    () => validateBatch(proposal, selected, numbers, batchNumber, company.id, { id: bank?.id ?? null, problem: bankProblem }),
    [proposal, selected, numbers, batchNumber, company.id, bank, bankProblem],
  )
  const errors = { ...(submission.tried ? validation.errors : {}), ...(submission.problem?.fields ?? {}) }
  const totalFunctional = previews.reduce((sum, item) => sum + item.functionalPaidMinor, 0)
  const totalFx = previews.reduce((sum, item) => sum + item.realisedFxMinor, 0)
  const items = summaryItems(
    [
      { key: 'documents', label: 'Documents', id: `${base}-docs` },
      { key: 'bank_account_id', label: 'Bank account', id: `${base}-bank` },
      { key: 'number', label: 'Batch number', id: `${base}-number` },
    ],
    errors,
    submission.problem?.message ?? null,
  )

  function toggle(key: string, on: boolean) {
    setSelected((current) => {
      const next = new Set(current)
      if (on) next.add(key)
      else next.delete(key)
      return next
    })
  }

  async function onSubmit(event: FormEvent) {
    event.preventDefault()
    if (!validation.input) {
      submission.stop()
      return
    }
    const input = validation.input
    await submission.run(async () => {
      const saved = await apApi.createBatch(input)
      const message = `Batch ${saved.batch_number} created as a draft with ${plural(saved.payment_count, 'payment')}.`
      announce(message)
      await navigate(link(`/ap/payment-batches/${saved.id}`), { state: { notice: message } })
    }, { codeToField: BANK_CODE_FIELDS })
  }

  if (proposal.payments.length === 0) {
    return (
      <EmptyState title="Nothing to pay">
        No approved invoice is due by {formatDate(proposal.due_by)} and dated on or before {formatDate(proposal.payment_date)} that is not already in a live batch.
      </EmptyState>
    )
  }

  return (
    <form onSubmit={onSubmit} noValidate className="space-y-4" aria-label="Create payment batch">
      <ErrorSummary items={items} attempt={submission.attempt} />
      <h2 id={`${base}-docs`} tabIndex={-1}>
        Documents proposed for {formatDate(proposal.payment_date)}
      </h2>
      <p className="meta">
        Everything approved and due by {formatDate(proposal.due_by)} is ticked. Untick what you do not want to pay. Foreign-currency documents are paid in full at the synthetic rate for the payment date; the figures
        below are a preview and the server recalculates when you create the batch.
      </p>
      {proposal.payments.map((payment) => {
        const preview = previews.find((item) => item.proposed.counterparty_code === payment.counterparty_code)
        const foreign = payment.currency_code !== functional
        const numberId = `${base}-pay-${payment.counterparty_code}`
        return (
          <fieldset key={payment.counterparty_code} className="panel space-y-3 p-4 max-md:p-3">
            <legend className="px-1 font-semibold">
              <span className="code">{payment.counterparty_code}</span> {payment.counterparty_name} ({payment.currency_code})
            </legend>
            <div className="table-region" role="region" aria-label={`Documents of ${payment.counterparty_code}`} tabIndex={0}>
              <table className="table">
                <caption className="sr-only">Documents proposed for {payment.counterparty_code}</caption>
                <thead>
                  <tr>
                    <th scope="col">Pay</th>
                    <th scope="col">Document</th>
                    <th scope="col">Type</th>
                    <th scope="col">Due date</th>
                    <th scope="col">Synthetic rate</th>
                    <th scope="col" className="text-right">Amount</th>
                  </tr>
                </thead>
                <tbody>
                  {[...payment.invoices, ...payment.credit_notes].map((doc) => (
                    <tr key={docKey(doc)}>
                      <td>
                        <input
                          type="checkbox"
                          className="size-4"
                          aria-label={`Pay ${doc.kind === 'invoice' ? 'invoice' : 'credit note'} ${doc.number}`}
                          checked={selected.has(docKey(doc))}
                          onChange={(event) => toggle(docKey(doc), event.target.checked)}
                        />
                      </td>
                      <th scope="row" className="code">{doc.number}</th>
                      <td>{doc.kind === 'invoice' ? 'Invoice' : 'Credit note'}</td>
                      <td className="num whitespace-nowrap">{doc.due_date ? formatDate(doc.due_date) : '-'}</td>
                      <td className="num">{doc.exchange_rate}</td>
                      <td className="text-right">
                        {doc.kind === 'credit_note' ? 'less ' : ''}
                        <Amount minor={doc.amount_minor} code={payment.currency_code} />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {preview ? (
              <dl className="grid grid-cols-[max-content_1fr] gap-x-6 gap-y-1" data-testid={`preview-${payment.counterparty_code}`}>
                <dt className="meta">Pays</dt>
                <dd className="font-medium">
                  <Amount minor={preview.amountMinor} code={payment.currency_code} />
                </dd>
                {foreign ? (
                  <>
                    <dt className="meta">Synthetic rate</dt>
                    <dd className="num font-medium">{payment.payment_rate}</dd>
                  </>
                ) : null}
                <dt className="meta">{`Functional paid (${functional})`}</dt>
                <dd className="font-medium">{formatMoney(preview.functionalPaidMinor, functionalCurrency)}</dd>
                <dt className="meta">{`Carrying amount (${functional})`}</dt>
                <dd className="font-medium">{formatMoney(preview.carryingMinor, functionalCurrency)}</dd>
                <dt className="meta">Realised FX</dt>
                <dd className="font-medium">{fxWords(preview.realisedFxMinor, preview.direction, functionalCurrency)}</dd>
              </dl>
            ) : (
              <p className="meta">Nothing selected for this payment.</p>
            )}
            {preview?.problem ? (
              <p role="alert" className="text-danger-700">
                {preview.problem}
              </p>
            ) : null}
            <FormField id={numberId} label="Payment number" required={false} error={errors[`number.${payment.counterparty_code}`]} hint="Left blank, the next payment number in the series is assigned.">
              {(props) => (
                <input
                  {...props}
                  className="field w-56"
                  maxLength={50}
                  value={numbers[payment.counterparty_code] ?? ''}
                  onChange={(event) => setNumbers((current) => ({ ...current, [payment.counterparty_code]: event.target.value }))}
                />
              )}
            </FormField>
          </fieldset>
        )
      })}

      <section className="panel space-y-3 p-4 max-md:p-3" aria-label="Batch">
        <div className="grid gap-4 md:grid-cols-2">
          <BankAccountSelect
            id={`${base}-bank`}
            resource={banks}
            allowed={allowedBanks}
            value={bank?.id ?? null}
            onChange={setChosenBank}
            error={errors.bank_account_id}
            noun="batch"
            functional={functional}
            reason={banks.status === 'success' ? selection.reason : null}
          />
          <FormField id={`${base}-number`} label="Batch number" required={false} error={errors.number} hint="Left blank, the next batch number in the series is assigned.">
            {(props) => <input {...props} className="field w-56" maxLength={50} value={batchNumber} onChange={(event) => setBatchNumber(event.target.value)} />}
          </FormField>
        </div>
        <p className="font-semibold" data-testid="selection-total">
          Selected: {plural(previews.length, 'payment')}, {formatMoney(totalFunctional, functionalCurrency)} from bank account {bank ? bank.code : `the operating account in ${functional}`}. Realised FX: {fxWords(totalFx, fxDirectionOf(totalFx), functionalCurrency)}.
        </p>
        {bank && bank.currency_code !== functional ? (
          <p className="meta" data-testid="bank-foreign-note">
            {bank.code} is a {bank.currency_code} account: its bank line is posted in {bank.currency_code} at the synthetic rate of the payment date. The figures above are a preview; the server recalculates.
          </p>
        ) : null}
      </section>
      <FormActions busy={submission.busy} saveLabel="Create batch">
        <Link to={link('/ap/payment-batches')} className="btn-secondary no-underline">
          Cancel
        </Link>
      </FormActions>
    </form>
  )
}

function ProposalLoader({ paymentDate, dueBy }: { paymentDate: string; dueBy: string }) {
  const company = useCompany()
  const proposal = useResource(`proposal:${company.id}:${paymentDate}:${dueBy}`, (signal) => apApi.proposal(company.id, paymentDate, dueBy, signal))
  return (
    <ResourceView resource={proposal} what="the payment proposal">
      {(data) => <ProposalForm key={`${data.payment_date}:${data.due_by}`} proposal={data} />}
    </ResourceView>
  )
}

export function PaymentBatchNewPage() {
  const company = useCompany()
  const base = useId()
  const [paymentDate, setPaymentDate] = useState('')
  const [dueBy, setDueBy] = useState('')
  const [applied, setApplied] = useState<{ paymentDate: string; dueBy: string } | null>(null)
  const [errors, setErrors] = useState<Record<string, string>>({})

  function show(event: FormEvent) {
    event.preventDefault()
    const found: Record<string, string> = {}
    if (!isIsoDate(paymentDate)) found.paymentDate = 'Enter the payment date.'
    if (!isIsoDate(dueBy)) found.dueBy = 'Enter the date invoices must be due by.'
    setErrors(found)
    if (Object.keys(found).length === 0) setApplied({ paymentDate, dueBy })
  }

  return (
    <>
      <PageHeader title="New payment batch">Choose the payment date and which invoices to include for {company.code}. You then select the documents and create the batch as a draft.</PageHeader>
      <RequirePermission permission="ap.payments.prepare" what="payment preparation">
        <div className="space-y-4">
          <form onSubmit={show} noValidate className="panel flex flex-wrap items-end gap-4 p-4" aria-label="Payment proposal">
            <FormField id={`${base}-date`} label="Payment date" required error={errors.paymentDate} hint="Also the date of the exchange rate used.">
              {(props) => <input {...props} type="date" className="field w-48" value={paymentDate} onChange={(event) => setPaymentDate(event.target.value)} />}
            </FormField>
            <FormField id={`${base}-due`} label="Due by" required error={errors.dueBy} hint="Invoices due on or before this date are proposed.">
              {(props) => <input {...props} type="date" className="field w-48" value={dueBy} onChange={(event) => setDueBy(event.target.value)} />}
            </FormField>
            <button type="submit" className="btn-primary self-start">
              Show proposal
            </button>
          </form>
          {applied ? <ProposalLoader paymentDate={applied.paymentDate} dueBy={applied.dueBy} /> : null}
        </div>
      </RequirePermission>
    </>
  )
}
