import { useId, useMemo, useState, type FormEvent } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router'
import { useMe } from '../../app/session-context'
import { EmptyState, ResourceView } from '../../components/DataState'
import { PencilIcon } from '../../components/icons'
import { PageHeader } from '../../components/PageHeader'
import { RequirePermission } from '../../components/RequirePermission'
import { useAnnouncer } from '../../hooks/useAnnouncer'
import { useResource } from '../../hooks/useResource'
import { apApi } from '../../services/apApi'
import { formatDate, formatTimestamp } from '../../services/format'
import { glApi } from '../../services/glApi'
import { formatMoney } from '../../services/money'
import type { Company } from '../../types/api'
import type { CreditNoteAction, SupplierCreditNote, SupplierCreditNoteSummary, SupplierInvoiceSummary } from '../../types/ap'
import type { Account, ProjectRef } from '../../types/gl'
import { useCompany, useCurrencyFor, useDocLink, type ActionSpec, type DetailContext } from '../documents/documentCommon'
import { DocumentList, type Column } from '../documents/DocumentList'
import { ActionBar, Amount, BackLink, DetailList, DetailShell, Field, JournalLinkText, Note, PartyLink, ResultNotice, StatusBadge } from '../documents/DocumentUi'
import { ErrorSummary, FormActions, FormField, ReadOnlyField } from '../documents/FormKit'
import { summaryItems, useSubmission } from '../documents/formState'
import { CREDIT_NOTE_CODE_FIELDS, creditNoteFormFrom, emptyCreditNoteForm, validateCreditNote, type CreditNoteFormState } from './creditNoteForm'

const STATUS_FILTER = [
  { value: 'draft', label: 'Draft' },
  { value: 'pending_approval', label: 'Awaiting approval' },
  { value: 'approved', label: 'Approved' },
  { value: 'rejected', label: 'Rejected' },
]

export function CreditNotesPage() {
  const company = useCompany()
  const link = useDocLink()
  const functional = company.functional_currency.code
  const columns: Column<SupplierCreditNoteSummary>[] = [
    {
      key: 'number',
      header: 'Credit note',
      rowHeader: true,
      sort: (row) => row.credit_note_number,
      cell: (row) => (
        <Link to={link(`/ap/credit-notes/${row.id}`)} className="code">
          {row.credit_note_number}
        </Link>
      ),
    },
    {
      key: 'supplier',
      header: 'Supplier',
      sort: (row) => row.counterparty.name,
      cell: (row) => (
        <>
          <span className="code">{row.counterparty.code}</span> {row.counterparty.name}
        </>
      ),
    },
    {
      key: 'invoice',
      header: 'Against invoice',
      cell: (row) => (
        <Link to={link(`/ap/invoices/${row.supplier_invoice.id}`)} className="code">
          {row.supplier_invoice.number}
        </Link>
      ),
    },
    { key: 'date', header: 'Date', sort: (row) => row.credit_note_date, cell: (row) => <span className="num whitespace-nowrap">{formatDate(row.credit_note_date)}</span> },
    { key: 'status', header: 'Status', sort: (row) => row.status, cell: (row) => <StatusBadge status={row.status} /> },
    { key: 'currency', header: 'Currency', cell: (row) => row.currency_code },
    { key: 'amount', header: 'Amount', align: 'right', sort: (row) => row.amount_minor, cell: (row) => <Amount minor={row.amount_minor} code={row.currency_code} /> },
    {
      key: 'functional',
      header: `In ${functional}`,
      align: 'right',
      cell: (row) => (row.currency_code === functional ? <span className="meta">same currency</span> : <Amount minor={row.functional_amount_minor} code={functional} />),
    },
  ]
  return (
    <>
      <PageHeader title="Supplier credit notes">
        A credit note reduces what an approved invoice leaves open. It is raised from the invoice and approved by a second person.
      </PageHeader>
      <RequirePermission permission="ap.read" what="supplier credit notes">
        <DocumentList
          what="credit notes"
          statuses={STATUS_FILTER}
          load={(params, signal) => apApi.creditNotes(params, signal)}
          columns={columns}
          rowKey={(row) => row.id}
          totals={[
            { label: 'Credit note total', read: (row) => ({ currency: row.currency_code, minor: row.amount_minor }) },
            { label: `Functional equivalent (${functional})`, read: (row) => ({ currency: functional, minor: row.functional_amount_minor }) },
          ]}
          emptyHint="Open an approved invoice and choose Create credit note to raise one."
          searchHint="Credit note number, invoice number, supplier code or name."
        />
      </RequirePermission>
    </>
  )
}

// ---- Detail ---------------------------------------------------------------------------------

const ORDER: CreditNoteAction[] = ['submit', 'approve', 'reject']

function useNoteSpecs(note: SupplierCreditNote): Record<string, ActionSpec> {
  const currency = useCurrencyFor()(note.currency_code)
  const name = note.credit_note_number
  return {
    submit: {
      label: 'Submit for approval',
      variant: 'primary',
      title: `Submit credit note ${name} for approval?`,
      description: 'The server checks the period and that the amount is not more than the invoice leaves open. Once submitted it cannot be edited.',
      confirmLabel: 'Submit for approval',
      run: async () => {
        await apApi.creditNoteAction(note.id, 'submit')
        return { message: `Credit note ${name} submitted for approval.` }
      },
    },
    approve: {
      label: 'Approve',
      variant: 'primary',
      title: `Approve credit note ${name}?`,
      description: `Approving posts the credit note journal and reduces what ${note.supplier_invoice.number} leaves open by ${formatMoney(note.amount_minor, currency)}.`,
      confirmLabel: 'Approve and post',
      run: async () => {
        const updated = await apApi.creditNoteAction(note.id, 'approve')
        return { message: `Credit note ${name} approved and posted${updated.journal?.journal_number ? ` as ${updated.journal.journal_number}` : ''}.` }
      },
    },
    reject: {
      label: 'Reject',
      title: `Reject credit note ${name}?`,
      description: 'The preparer will see your reason. A rejected credit note is closed.',
      confirmLabel: 'Reject credit note',
      fields: [{ key: 'reason', label: 'Reason', type: 'textarea', required: true, min: 3, max: 500, hint: '3 to 500 characters.' }],
      run: async (values) => {
        await apApi.rejectCreditNote(note.id, values.reason ?? '')
        return { message: `Credit note ${name} rejected.` }
      },
    },
  }
}

function CreditNoteView({ note, context }: { note: SupplierCreditNote; context: DetailContext }) {
  const me = useMe()
  const company = useCompany()
  const link = useDocLink()
  const specs = useNoteSpecs(note)
  const functional = company.functional_currency.code
  const foreign = note.currency_code !== functional
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-3">
        <h2 className="code text-lg" data-testid="credit-note-number">
          {note.credit_note_number}
        </h2>
        <StatusBadge status={note.status} />
      </div>
      <ResultNotice result={context.result} />
      {me.user.id === note.prepared_by.id && note.status === 'pending_approval' ? <Note>You prepared this credit note; another approver must approve it.</Note> : null}
      {note.status === 'rejected' ? (
        <section aria-labelledby="rejection-heading" className="panel border-danger-700 bg-danger-50 p-4 text-danger-700">
          <h2 id="rejection-heading">Rejected{note.rejected_by ? ` by ${note.rejected_by.full_name}` : ''}</h2>
          <p className="mt-1">{note.rejection_reason}</p>
        </section>
      ) : null}
      <ActionBar allowed={note.allowed_actions} order={ORDER} specs={specs} onDone={context.done}>
        {note.allowed_actions.includes('edit') ? (
          <Link to={link(`/ap/credit-notes/${note.id}/edit`)} className="btn-secondary no-underline">
            <PencilIcon />
            Edit draft
          </Link>
        ) : null}
      </ActionBar>
      <section aria-labelledby="note-details" className="panel p-4 max-md:p-3">
        <h2 id="note-details">Details</h2>
        <DetailList>
          <Field term="Supplier">
            <PartyLink party={note.counterparty}>
              <span className="code">{note.counterparty.code}</span> {note.counterparty.name}
            </PartyLink>
          </Field>
          <Field term="Against invoice">
            <Link to={link(`/ap/invoices/${note.supplier_invoice.id}`)} className="code">
              {note.supplier_invoice.number}
            </Link>
          </Field>
          <Field term="Credit note date">
            <span className="num">{formatDate(note.credit_note_date)}</span>
          </Field>
          <Field term="Reason">{note.reason}</Field>
          <Field term="Account">
            <span className="code">{note.account.code}</span> {note.account.name}
          </Field>
          {note.project ? <Field term="Project">{`${note.project.code} ${note.project.name}`}</Field> : null}
          <Field term="Currency">{note.currency_code}</Field>
          {foreign ? (
            <Field term="Synthetic rate">
              <span className="num">{note.exchange_rate}</span> {functional} per 1 {note.currency_code} (rate for the credit note date)
            </Field>
          ) : null}
          <Field term="Amount">
            <Amount minor={note.amount_minor} code={note.currency_code} />
          </Field>
          {foreign ? (
            <Field term={`Functional equivalent (${functional})`}>
              <Amount minor={note.functional_amount_minor} code={functional} />
            </Field>
          ) : null}
          <Field term="Prepared by">
            {note.prepared_by.full_name}, {formatTimestamp(note.prepared_at)}
          </Field>
          {note.approved_by ? (
            <Field term="Approved by">
              {note.approved_by.full_name}
              {note.approved_at ? `, ${formatTimestamp(note.approved_at)}` : ''}
            </Field>
          ) : null}
          <Field term="Journal">
            <JournalLinkText journal={note.journal} />
          </Field>
        </DetailList>
      </section>
    </div>
  )
}

export function CreditNoteDetailPage() {
  const params = useParams()
  const id = Number(params.id)
  const link = useDocLink()
  return (
    <>
      <PageHeader title="Supplier credit note">
        <BackLink to={link('/ap/credit-notes')}>Back to credit notes</BackLink>
      </PageHeader>
      <RequirePermission permission="ap.read" what="supplier credit notes">
        {Number.isInteger(id) && id > 0 ? (
          <DetailShell key={id} id={id} what="credit note" load={(value, signal) => apApi.creditNote(value, signal)}>
            {(note, context) => <CreditNoteView note={note} context={context} />}
          </DetailShell>
        ) : (
          <EmptyState title="Credit note not found">There is no credit note at this address.</EmptyState>
        )}
      </RequirePermission>
    </>
  )
}

// ---- Create and edit ------------------------------------------------------------------------

interface FormData {
  invoices: SupplierInvoiceSummary[]
  accounts: Account[]
  projects: ProjectRef[]
  existing: SupplierCreditNote | null
}

function CreditNoteForm({ company, data, initialInvoice }: { company: Company; data: FormData; initialInvoice: string }) {
  const base = useId()
  const navigate = useNavigate()
  const link = useDocLink()
  const { announce } = useAnnouncer()
  const currencyFor = useCurrencyFor()
  const submission = useSubmission()
  const { existing } = data
  const [form, setForm] = useState<CreditNoteFormState>(() => {
    if (existing) {
      const invoice = data.invoices.find((item) => item.id === existing.supplier_invoice.id)
      return creditNoteFormFrom(existing, currencyFor(invoice?.currency_code ?? existing.currency_code).minor_units)
    }
    return emptyCreditNoteForm(initialInvoice)
  })
  const invoice = data.invoices.find((item) => String(item.id) === form.invoiceId) ?? null
  const currency = currencyFor(invoice?.currency_code ?? existing?.currency_code ?? company.functional_currency.code)
  const validation = useMemo(() => validateCreditNote(form, invoice ? invoice.open_minor : null, currency), [form, invoice, currency])
  const errors = { ...(submission.tried ? validation.errors : {}), ...(submission.problem?.fields ?? {}) }
  const id = (name: string) => `${base}-${name}`
  const items = summaryItems(
    [
      { key: 'supplier_invoice_id', label: 'Invoice', id: id('invoice') },
      { key: 'credit_note_number', label: 'Credit note number', id: id('number') },
      { key: 'credit_note_date', label: 'Credit note date', id: id('date') },
      { key: 'amount_minor', label: 'Amount', id: id('amount') },
      { key: 'reason', label: 'Reason', id: id('reason') },
      { key: 'account_code', label: 'Account', id: id('account') },
      { key: 'project_code', label: 'Project', id: id('project') },
    ],
    errors,
    submission.problem?.message ?? null,
  )
  const set = <K extends keyof CreditNoteFormState>(key: K, value: CreditNoteFormState[K]) => setForm((current) => ({ ...current, [key]: value }))
  const accounts = data.accounts.filter((account) => account.is_active && (account.account_type === 'cost_of_sales' || account.account_type === 'expense'))

  async function onSubmit(event: FormEvent) {
    event.preventDefault()
    if (!validation.input) {
      submission.stop()
      return
    }
    const input = validation.input
    await submission.run(
      async () => {
        const saved = existing
          ? await apApi.updateCreditNote(existing.id, { ...input, supplier_invoice_id: undefined })
          : await apApi.createCreditNote(input)
        const message = `Credit note ${saved.credit_note_number} saved as a draft.`
        announce(message)
        await navigate(link(`/ap/credit-notes/${saved.id}`), { state: { notice: message } })
      },
      { codeToField: CREDIT_NOTE_CODE_FIELDS },
    )
  }

  return (
    <form onSubmit={onSubmit} noValidate className="space-y-4" aria-label={existing ? `Edit credit note ${existing.credit_note_number}` : 'New credit note'}>
      <ErrorSummary items={items} attempt={submission.attempt} />
      <section className="panel grid gap-4 p-4 md:grid-cols-2">
        {existing || initialInvoice !== '' ? (
          <ReadOnlyField label="Invoice" className="md:col-span-2">
            {invoice ? (
              <span>
                <span className="code">{invoice.supplier_invoice_number}</span> from {invoice.counterparty.name}, open{' '}
                <Amount minor={invoice.open_minor} code={invoice.currency_code} />
              </span>
            ) : (
              <span className="text-danger-700">This invoice is not an approved invoice with an open amount.</span>
            )}
          </ReadOnlyField>
        ) : (
          <FormField id={id('invoice')} label="Invoice" required error={errors.supplier_invoice_id} className="md:col-span-2" hint="Only approved invoices with an open amount can be credited.">
            {(props) => (
              <select {...props} className="field" value={form.invoiceId} onChange={(event) => set('invoiceId', event.target.value)}>
                <option value="">Choose an invoice</option>
                {data.invoices.map((item) => (
                  <option key={item.id} value={String(item.id)}>
                    {item.supplier_invoice_number} - {item.counterparty.name} (open {formatMoney(item.open_minor, currencyFor(item.currency_code))})
                  </option>
                ))}
              </select>
            )}
          </FormField>
        )}
        <FormField id={id('number')} label="Credit note number" required error={errors.credit_note_number} hint="The supplier's own number.">
          {(props) => <input {...props} className="field" value={form.number} maxLength={40} onChange={(event) => set('number', event.target.value)} />}
        </FormField>
        <FormField id={id('date')} label="Credit note date" required error={errors.credit_note_date}>
          {(props) => <input {...props} type="date" className="field w-48" value={form.date} onChange={(event) => set('date', event.target.value)} />}
        </FormField>
        <FormField
          id={id('amount')}
          label={`Amount (${currency.code})`}
          required
          error={errors.amount_minor}
          hint={invoice ? `At most the invoice's open amount: ${formatMoney(invoice.open_minor, currency)}.` : undefined}
        >
          {(props) => <input {...props} className="field num w-48 text-right" inputMode="decimal" value={form.amount} onChange={(event) => set('amount', event.target.value)} />}
        </FormField>
        <FormField id={id('reason')} label="Reason" required error={errors.reason} className="md:col-span-2">
          {(props) => <textarea {...props} className="field min-h-16 py-1" rows={2} maxLength={500} value={form.reason} onChange={(event) => set('reason', event.target.value)} />}
        </FormField>
        <FormField id={id('account')} label="Account" required={false} error={errors.account_code} hint="Left blank, the credit goes to the account of the invoice's first line.">
          {(props) => (
            <select {...props} className="field" value={form.account} onChange={(event) => set('account', event.target.value)}>
              <option value="">Same as the invoice</option>
              {accounts.map((account) => (
                <option key={account.id} value={account.code}>
                  {account.code} - {account.name}
                </option>
              ))}
            </select>
          )}
        </FormField>
        <FormField id={id('project')} label="Project" required={false} error={errors.project_code}>
          {(props) => (
            <select {...props} className="field" value={form.project} onChange={(event) => set('project', event.target.value)}>
              <option value="">Same as the invoice</option>
              {data.projects.map((project) => (
                <option key={project.id} value={project.code}>
                  {project.code} - {project.name}
                </option>
              ))}
            </select>
          )}
        </FormField>
      </section>
      <p className="meta">Nothing is posted until the credit note is submitted and a second person approves it.</p>
      <FormActions busy={submission.busy} saveLabel="Save as draft">
        <Link to={link(existing ? `/ap/credit-notes/${existing.id}` : '/ap/credit-notes')} className="btn-secondary no-underline">
          Cancel
        </Link>
      </FormActions>
    </form>
  )
}

function CreditNoteFormLoader({ existingId }: { existingId: number | null }) {
  const company = useCompany()
  const [params] = useSearchParams()
  const data = useResource(`credit-note-form:${company.id}:${existingId ?? 'new'}`, async (signal): Promise<FormData> => {
    const [invoices, accounts, projects, existing] = await Promise.all([
      apApi.invoices({ companyId: company.id, status: 'approved', limit: 200, offset: 0 }, signal),
      glApi.accounts(false, signal),
      glApi.projects(company.id, signal),
      existingId === null ? Promise.resolve(null) : apApi.creditNote(existingId, signal),
    ])
    return { invoices: invoices.items.filter((item) => item.open_minor > 0), accounts, projects, existing }
  })
  return (
    <ResourceView resource={data} what="the credit note form" rows={6}>
      {(loaded) =>
        loaded.existing && loaded.existing.company_id !== company.id ? (
          <EmptyState title="This credit note belongs to another entity">Switch to that entity to edit it.</EmptyState>
        ) : loaded.existing && !loaded.existing.allowed_actions.includes('edit') ? (
          <EmptyState title={`${loaded.existing.credit_note_number} cannot be edited`}>Only a draft you prepared can be edited.</EmptyState>
        ) : (
          <CreditNoteForm company={company} data={loaded} initialInvoice={params.get('invoice') ?? ''} />
        )
      }
    </ResourceView>
  )
}

export function CreditNoteNewPage() {
  return (
    <>
      <PageHeader title="New credit note">Raise a supplier credit note against an approved invoice. It is saved as a draft first.</PageHeader>
      <RequirePermission permission="ap.invoices.prepare" what="credit note preparation">
        <CreditNoteFormLoader existingId={null} />
      </RequirePermission>
    </>
  )
}

export function CreditNoteEditPage() {
  const params = useParams()
  const id = Number(params.id)
  return (
    <>
      <PageHeader title="Edit draft credit note">Change the draft, then save it. Submit it from the credit note page.</PageHeader>
      <RequirePermission permission="ap.invoices.prepare" what="credit note preparation">
        {Number.isInteger(id) && id > 0 ? <CreditNoteFormLoader key={id} existingId={id} /> : <EmptyState title="Credit note not found">There is no credit note at this address.</EmptyState>}
      </RequirePermission>
    </>
  )
}
