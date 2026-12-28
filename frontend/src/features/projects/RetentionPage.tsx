import { useId, useState, type FormEvent, type ReactNode } from 'react'
import { useNavigate, useParams } from 'react-router'
import { PageHeader } from '../../components/PageHeader'
import { EmptyState, ResourceView } from '../../components/DataState'
import { RequirePermission } from '../../components/RequirePermission'
import { useAnnouncer } from '../../hooks/useAnnouncer'
import { useResource } from '../../hooks/useResource'
import { formatDate } from '../../services/format'
import { projectsApi } from '../../services/projectsApi'
import type { CertificateType, ReceiptStatus, RetentionHeldEntry, RetentionRelease, RetentionReleaseRow, RetentionSchedule, RetentionTranche } from '../../types/projects'
import { Figure, type RowColumn } from '../bank/bankUi'
import { Amount, DetailList, DetailShell, Field, GuardedLink, ResultNotice, StatusBadge } from '../documents/DocumentUi'
import { useCompany, useDocLink } from '../documents/documentCommon'
import { ErrorSummary, FormActions, FormField } from '../documents/FormKit'
import { summaryItems, useSubmission } from '../documents/formState'
import { DateInput } from '../treasury/treasuryUi'
import { useAsAt, useProject } from './projectsCommon'
import { checkRelease, previewMinor, type ReleaseDraft } from './projectsMath'
import { DrCr, JournalRef, ProjectLink, RecordActions, Statement, WorkflowMeta, RowList } from './projectsUi'

const CERTIFICATE_LABEL: Record<CertificateType, string> = {
  practical_completion: 'Practical completion certificate',
  making_good_defects: 'Making good defects certificate (final)',
}

const RECEIPT_WORDS: Record<ReceiptStatus, string> = {
  not_received: 'Not received',
  part_received: 'Partly received',
  received: 'Received in full',
}

function ReceiptWords({ status }: { status: ReceiptStatus }) {
  return <span data-testid="receipt-status">{RECEIPT_WORDS[status]}</span>
}

// ---- Schedule tables -----------------------------------------------------------------------------------------------

function TranchesTable({ schedule }: { schedule: RetentionSchedule }) {
  const columns: RowColumn<RetentionTranche>[] = [
    { key: 'tranche', header: 'Tranche', rowHeader: true, cell: (row) => `${row.tranche}. ${CERTIFICATE_LABEL[row.certificate_type]}` },
    { key: 'date', header: 'Expected date', cell: (row) => (row.expected_date ? <span className="num whitespace-nowrap">{formatDate(row.expected_date)}</span> : <span className="meta">Not known: no completion date is set</span>) },
    { key: 'amount', header: 'Amount', align: 'right', cell: (row) => <Amount minor={row.amount_minor} code={schedule.currency_code} /> },
    {
      key: 'status',
      header: 'Status',
      cell: (row) =>
        row.status === 'released' ? (
          <>
            Released
            {row.release_id !== null ? (
              <>
                {' '}
                <ProjectLink to={`/projects/${schedule.project_id}/retention/releases/${row.release_id}`}>View release</ProjectLink>
              </>
            ) : null}
          </>
        ) : (
          <>Expected, not yet released</>
        ),
    },
  ]
  return <RowList label={`Retention tranches of ${schedule.contract_number}`} rows={schedule.tranches} columns={columns} rowKey={(row) => row.tranche} testId="retention-tranches" />
}

function ReleasesTable({ schedule }: { schedule: RetentionSchedule }) {
  const link = useDocLink()
  const columns: RowColumn<RetentionReleaseRow>[] = [
    {
      key: 'certificate',
      header: 'Certificate',
      rowHeader: true,
      cell: (row) => (
        <>
          <ProjectLink to={`/projects/${schedule.project_id}/retention/releases/${row.id}`} className="code">
            {row.certificate_number}
          </ProjectLink>
          <br />
          <span className="meta">{CERTIFICATE_LABEL[row.certificate_type]}</span>
        </>
      ),
    },
    { key: 'date', header: 'Certificate date', cell: (row) => <span className="num whitespace-nowrap">{formatDate(row.certificate_date)}</span> },
    { key: 'amount', header: 'Released', align: 'right', cell: (row) => <Amount minor={row.release_minor} code={schedule.currency_code} /> },
    {
      key: 'invoice',
      header: 'Release invoice',
      cell: (row) =>
        row.customer_invoice ? (
          <GuardedLink permission="ar.read" to={link(`/ar/invoices/${row.customer_invoice.id}`)} className="code">
            {row.customer_invoice.invoice_number}
          </GuardedLink>
        ) : (
          <span>
            <span className="code">{row.release_invoice_number}</span> <span className="meta">(created on approval)</span>
          </span>
        ),
    },
    { key: 'journal', header: 'Journal', cell: (row) => (row.journal ? <JournalRef id={row.journal.id} number={row.journal.journal_number} /> : <span className="meta">Not posted</span>) },
    { key: 'receipt', header: 'Receipt', cell: (row) => <ReceiptWords status={row.receipt_status} /> },
    { key: 'status', header: 'Status', cell: (row) => <StatusBadge status={row.status} /> },
  ]
  return <RowList label={`Retention releases of ${schedule.contract_number}`} rows={schedule.releases} columns={columns} rowKey={(row) => row.id} testId="retention-releases" />
}

function HeldEntries({ entries, code }: { entries: RetentionHeldEntry[]; code: string }) {
  const columns: RowColumn<RetentionHeldEntry>[] = [
    { key: 'journal', header: 'Journal', rowHeader: true, cell: (row) => <JournalRef id={row.journal.id} number={row.journal.journal_number} /> },
    { key: 'date', header: 'GL date', cell: (row) => <span className="num whitespace-nowrap">{formatDate(row.gl_date)}</span> },
    { key: 'reference', header: 'Reference', cell: (row) => row.reference ?? <span className="meta">None</span> },
    { key: 'amount', header: 'Contract asset movement (1110)', align: 'right', cell: (row) => <DrCr minor={row.amount_minor} code={code} /> },
  ]
  return <RowList label="Retention ledger entries" rows={entries} columns={columns} rowKey={(row) => `${row.journal.id}:${row.amount_minor}:${row.gl_date}`} testId="retention-entries" />
}

// ---- Release form ----------------------------------------------------------------------------------------------------

function ReleaseForm({ schedule, onCancel }: { schedule: RetentionSchedule; onCancel: () => void }) {
  const base = useId()
  const link = useDocLink()
  const navigate = useNavigate()
  const { announce } = useAnnouncer()
  const submission = useSubmission()
  const taken = new Set(schedule.releases.filter((release) => release.status !== 'rejected').map((release) => release.certificate_type))
  const choices = (['practical_completion', 'making_good_defects'] as CertificateType[]).filter((type) => !taken.has(type))
  const [draft, setDraft] = useState<ReleaseDraft>({ certificateType: choices[0] ?? '', certificateNumber: '', certificateDate: '', invoiceNumber: '' })
  const [errors, setErrors] = useState<Record<string, string>>({})
  const set = (change: Partial<ReleaseDraft>) => setDraft((current) => ({ ...current, ...change }))
  const ids = { type: `${base}-type`, number: `${base}-number`, date: `${base}-date`, invoice: `${base}-invoice` }
  const preview = draft.certificateType === '' ? null : previewMinor(schedule, draft.certificateType)

  async function save(event: FormEvent) {
    event.preventDefault()
    const found = checkRelease(draft)
    setErrors(found)
    if (Object.keys(found).length > 0 || draft.certificateType === '') {
      submission.stop()
      return
    }
    const type = draft.certificateType
    await submission.run(
      async () => {
        const created = await projectsApi.prepareRelease(schedule.contract_id, {
          certificate_type: type,
          certificate_number: draft.certificateNumber.trim(),
          certificate_date: draft.certificateDate,
          release_invoice_number: draft.invoiceNumber.trim(),
        })
        const message = `The release on certificate ${created.certificate_number} was prepared and now waits for approval by a different user. Nothing is posted yet.`
        announce(message)
        void navigate(link(`/projects/${schedule.project_id}/retention/releases/${created.id}`), { state: { notice: message } })
      },
      { codeToField: { no_retention_held: 'type', retention_contract_ambiguous: 'type', duplicate_invoice: 'invoice', duplicate_invoice_number: 'invoice' } },
    )
  }
  const shown = { ...errors, ...(submission.problem?.fields ?? {}) }
  const show = (key: string) => (submission.tried ? shown[key] : undefined)
  const items = summaryItems(
    [
      { key: 'type', label: 'Certificate', id: ids.type },
      { key: 'number', label: 'Certificate number', id: ids.number },
      { key: 'date', label: 'Certificate date', id: ids.date },
      { key: 'invoice', label: 'Release invoice number', id: ids.invoice },
    ],
    submission.tried ? shown : {},
    submission.problem?.message ?? null,
  )
  return (
    <form onSubmit={save} noValidate className="panel space-y-3 p-4" aria-label={`Release retention of ${schedule.contract_number}`}>
      <h3 className="text-base font-semibold">Prepare a retention release</h3>
      <ErrorSummary items={items} attempt={submission.attempt} />
      <div className="grid gap-3 sm:grid-cols-2">
        <FormField id={ids.type} label="Certificate" required error={show('type')}>
          {(props) => (
            <select {...props} className="field" value={draft.certificateType} onChange={(event) => set({ certificateType: event.target.value as CertificateType | '' })}>
              <option value="">Choose a certificate</option>
              {choices.map((type) => (
                <option key={type} value={type}>
                  {CERTIFICATE_LABEL[type]}
                </option>
              ))}
            </select>
          )}
        </FormField>
        <FormField id={ids.number} label="Certificate number" required error={show('number')}>
          {(props) => <input {...props} className="field" maxLength={50} value={draft.certificateNumber} onChange={(event) => set({ certificateNumber: event.target.value })} />}
        </FormField>
        <FormField id={ids.date} label="Certificate date" required hint="This is also the release invoice date and the GL date." error={show('date')}>
          {(props) => <input {...props} type="date" className="field w-44" value={draft.certificateDate} onChange={(event) => set({ certificateDate: event.target.value })} />}
        </FormField>
        <FormField id={ids.invoice} label="Release invoice number" required hint="Entered by hand, as for other customer invoices." error={show('invoice')}>
          {(props) => <input {...props} className="field" maxLength={30} value={draft.invoiceNumber} onChange={(event) => set({ invoiceNumber: event.target.value })} />}
        </FormField>
      </div>
      <p data-testid="release-preview" className="rounded-md border border-line bg-sunken p-3">
        {preview === null ? (
          'Choose a certificate to see the amount that would be released.'
        ) : (
          <>
            Release preview: <Amount minor={preview} code={schedule.currency_code} /> would be released, out of <Amount minor={schedule.held_minor} code={schedule.currency_code} /> held. The server worked this out from the schedule; approval re-checks it against the ledger.
          </>
        )}
      </p>
      <FormActions busy={submission.busy} saveLabel="Prepare release">
        <button type="button" className="btn-secondary" onClick={onCancel}>
          Cancel
        </button>
      </FormActions>
    </form>
  )
}

// ---- One contract ----------------------------------------------------------------------------------------------------------

function ContractRetention({ contractId, asAt }: { contractId: number; asAt: string }) {
  const [releasing, setReleasing] = useState(false)
  const resource = useResource(`retention-schedule:${contractId}:${asAt}`, (signal) => projectsApi.retentionSchedule(contractId, asAt, signal))
  return (
    <ResourceView resource={resource} what="the retention schedule" rows={5}>
      {(schedule) => (
        <section aria-labelledby={`retention-${schedule.contract_id}`} className="space-y-4">
          <h2 id={`retention-${schedule.contract_id}`}>
            Contract {schedule.contract_number}: {schedule.customer.name}
          </h2>
          <DetailList>
            <Field term="Retention rate">
              <span className="num">{schedule.retention_rate}%</span>
            </Field>
            <Field term="Tranche 1 share">
              <span className="num">{schedule.release_1_share}%</span> on practical completion
            </Field>
            <Field term="Defects period">{schedule.defects_period_months} months</Field>
            <Field term="Expected practical completion">{schedule.expected_completion_on ? <span className="num">{formatDate(schedule.expected_completion_on)}</span> : 'Not set'}</Field>
          </DetailList>
          <dl aria-label={`Retention figures of ${schedule.contract_number}`} className="panel p-4">
            <Figure term={`Retention held at ${formatDate(schedule.as_at)}`} testId="retention-held" strong>
              <Amount minor={schedule.held_minor} code={schedule.currency_code} />
            </Figure>
            <Figure term="Due after more than one year" testId="retention-due-after-one-year" strong>
              <Amount minor={schedule.due_after_one_year_minor} code={schedule.currency_code} />
            </Figure>
          </dl>
          <p className="meta" data-testid="retention-disclosure">
            Of the retention held at {formatDate(schedule.as_at)}, the part due after more than one year is the sum of the unreleased tranches whose expected date is after {formatDate(schedule.due_after_one_year_cutoff)}. Retention is a contract asset (account 1110) until a certificate releases it to the customer's debtor account (1100).
          </p>
          <section aria-labelledby={`tranches-${schedule.contract_id}`} className="space-y-2">
            <h3 id={`tranches-${schedule.contract_id}`} className="text-base font-semibold">
              Tranches and expected dates
            </h3>
            <TranchesTable schedule={schedule} />
          </section>
          <section aria-labelledby={`released-${schedule.contract_id}`} className="space-y-2">
            <h3 id={`released-${schedule.contract_id}`} className="text-base font-semibold">
              Releases
            </h3>
            {schedule.releases.length === 0 ? <EmptyState title="Nothing released yet">A release is prepared on a certificate and approved by a different user; approval creates the release invoice.</EmptyState> : <ReleasesTable schedule={schedule} />}
          </section>
          {schedule.held_entries.length > 0 ? (
            <section aria-labelledby={`entries-${schedule.contract_id}`} className="space-y-2">
              <h3 id={`entries-${schedule.contract_id}`} className="text-base font-semibold">
                Ledger entries behind the amount held
              </h3>
              <HeldEntries entries={schedule.held_entries} code={schedule.currency_code} />
            </section>
          ) : null}
          {schedule.allowed_actions.includes('prepare_release') ? (
            releasing ? (
              <ReleaseForm schedule={schedule} onCancel={() => setReleasing(false)} />
            ) : (
              <p>
                <button type="button" className="btn-primary" onClick={() => setReleasing(true)}>
                  Prepare a release
                </button>
              </p>
            )
          ) : null}
        </section>
      )}
    </ResourceView>
  )
}

function RetentionBody({ asAt }: { asAt: string }) {
  const company = useCompany()
  const project = useProject()
  const resource = useResource(`project-retention:${company.id}:${asAt}`, (signal) => projectsApi.companyRetention(company.id, asAt, signal))
  return (
    <ResourceView resource={resource} what="retention" rows={4}>
      {(data) => {
        const contracts = data.items.filter((row) => row.project_id === project.id)
        return contracts.length === 0 ? (
          <EmptyState title="No retention on this project">A contract with retention terms that holds retention appears here with its schedule, the amount due after more than one year and its releases.</EmptyState>
        ) : (
          <div className="space-y-8">
            {contracts.map((row) =>
              row.ambiguous ? (
                <section key={row.contract_id} aria-labelledby={`ambiguous-${row.contract_id}`} className="space-y-2">
                  <h2 id={`ambiguous-${row.contract_id}`}>Contract {row.contract_number}: {row.customer.name}</h2>
                  <Statement tone="warn" testId={`ambiguous-${row.contract_id}`}>
                    Ambiguous: {row.ambiguity_reason ?? 'more than one active contract has the same customer and project, so retention cannot be told apart.'}
                  </Statement>
                </section>
              ) : (
                <ContractRetention key={row.contract_id} contractId={row.contract_id} asAt={asAt} />
              ),
            )}
          </div>
        )
      }}
    </ResourceView>
  )
}

export function RetentionPage() {
  const project = useProject()
  const asAt = useAsAt()
  return (
    <>
      <PageHeader title={`${project.label}: Retention`}>Retention the customer holds on this project, when each tranche is expected to be released, and the releases made on certificates.</PageHeader>
      <RequirePermission permission={['projects.finance.read', 'projects.retention.prepare']} what="retention">
        <div className="space-y-4">
          <DateInput label="As at" field={asAt} />
          <RetentionBody asAt={asAt.valid} />
        </div>
      </RequirePermission>
    </>
  )
}

// ---- Release detail ----------------------------------------------------------------------------------------------------------

function ReleaseView({ release, reload, notice }: { release: RetentionRelease; reload: (message: string) => void; notice: ReactNode }) {
  const link = useDocLink()
  const code = release.currency_code
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-3">
        <h2 className="code text-lg" data-testid="release-certificate">
          {release.certificate_number}
        </h2>
        <StatusBadge status={release.status} />
      </div>
      {notice}
      <section aria-labelledby="release-details" className="panel space-y-3 p-4 max-md:p-3">
        <h2 id="release-details">{CERTIFICATE_LABEL[release.certificate_type]}</h2>
        <DetailList>
          <Field term="Contract">
            <ProjectLink to={`/projects/${release.project_id}/retention`} className="code">
              {release.contract_number}
            </ProjectLink>
          </Field>
          <Field term="Customer">{release.customer.name}</Field>
          <Field term="Certificate date">
            <span className="num">{formatDate(release.certificate_date)}</span> (also the release invoice date and the GL date)
          </Field>
          <Field term="Release invoice number">
            <span className="code">{release.release_invoice_number}</span>
          </Field>
        </DetailList>
        <dl aria-label="Release amounts">
          <Figure term="Retention held before the release" testId="release-held-before">
            <Amount minor={release.held_before_minor} code={code} />
          </Figure>
          <Figure term="Released" testId="release-amount" strong>
            <Amount minor={release.release_minor} code={code} />
          </Figure>
          <Figure term="Retention held after the release" testId="release-held-after">
            <Amount minor={release.held_after_minor} code={code} />
          </Figure>
        </dl>
      </section>
      <section aria-labelledby="release-posting" className="panel space-y-3 p-4 max-md:p-3">
        <h2 id="release-posting">Invoice, journal and receipt</h2>
        <DetailList>
          <Field term="Release invoice">
            {release.customer_invoice ? (
              <GuardedLink permission="ar.read" to={link(`/ar/invoices/${release.customer_invoice.id}`)} className="code">
                {release.customer_invoice.invoice_number}
              </GuardedLink>
            ) : (
              'Created and posted when the release is approved'
            )}
          </Field>
          <Field term="Journal">{release.journal ? <JournalRef id={release.journal.id} number={release.journal.journal_number} /> : 'Not posted'}</Field>
          <Field term="Receipt">
            <ReceiptWords status={release.receipt_status} />
          </Field>
        </DetailList>
        <p className="meta">The journal debits the customer's debtor account (1100) and credits contract asset &ndash; retentions (1110), with the customer and the project on the 1110 line. The customer's payment is recorded with the ordinary receipt flow.</p>
        {release.receipts.length > 0 ? (
          <ul className="space-y-1" aria-label="Receipts of the release invoice">
            {release.receipts.map((receipt) => (
              <li key={receipt.id}>
                <GuardedLink permission="ar.read" to={link(`/ar/receipts/${receipt.id}`)} className="code">
                  {receipt.receipt_number}
                </GuardedLink>{' '}
                <Amount minor={receipt.amount_minor} code={code} />, {receipt.status}
                {receipt.journal ? (
                  <>
                    , journal <JournalRef id={receipt.journal.id} number={receipt.journal.journal_number} />
                  </>
                ) : null}
              </li>
            ))}
          </ul>
        ) : null}
      </section>
      <WorkflowMeta record={release} />
      <RecordActions
        noun={`retention release ${release.certificate_number}`}
        status={release.status}
        allowed={release.allowed_actions}
        preparedBy={release.prepared_by}
        onApprove={() => projectsApi.approveRelease(release.id)}
        onReject={(reason) => projectsApi.rejectRelease(release.id, reason)}
        onDone={reload}
      />
      <ProjectLink to={`/projects/${release.project_id}/retention`}>Back to the retention schedule</ProjectLink>
    </div>
  )
}

export function ReleaseDetailPage() {
  const id = Number(useParams().releaseId)
  const project = useProject()
  return (
    <>
      <PageHeader title={`${project.label}: Retention release`}>A release of retention on a certificate, its invoice, journal and receipt.</PageHeader>
      <RequirePermission permission={['projects.finance.read', 'projects.retention.prepare']} what="retention releases">
        {Number.isInteger(id) && id > 0 ? (
          <DetailShell key={id} id={id} what="retention release" load={(value, signal) => projectsApi.release(value, signal)}>
            {(release, context) => <ReleaseView release={release} reload={(message) => context.done(message)} notice={<ResultNotice result={context.result} />} />}
          </DetailShell>
        ) : (
          <EmptyState title="Release not found">That address is not a retention release.</EmptyState>
        )}
      </RequirePermission>
    </>
  )
}
