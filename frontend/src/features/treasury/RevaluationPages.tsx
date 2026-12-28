import { useId, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router'
import { useCan } from '../../app/permissions'
import { useMe } from '../../app/session-context'
import { EmptyState, ResourceView } from '../../components/DataState'
import { PlusIcon } from '../../components/icons'
import { PageHeader } from '../../components/PageHeader'
import { RequirePermission } from '../../components/RequirePermission'
import { useAnnouncer } from '../../hooks/useAnnouncer'
import { useResource } from '../../hooks/useResource'
import { ApiError, api } from '../../services/api'
import { formatDate, formatTimestamp, plural } from '../../services/format'
import { treasuryApi } from '../../services/treasuryApi'
import type { Revaluation, RevaluationPreview, RevaluationStatus, RevaluationSummary } from '../../types/treasury'
import { useCompany, useDocLink, type ActionSpec, type DetailContext, type DetailResult } from '../documents/documentCommon'
import { ActionBar, Amount, BackLink, DetailList, DetailShell, Field, JournalLinkText, Note, ResultNotice } from '../documents/DocumentUi'
import { RowList, Figure, type RowColumn } from '../bank/bankUi'
import type { ChipTone } from '../bank/bankMath'
import { StatusList } from './StatusList'
import { EntityGate } from './TreasuryLayout'
import { PAGE_SIZE, REVALUATION_STATUS_LABEL, gainLossPhrase, useMoneyText } from './treasuryCommon'
import { GainLoss, JournalLinesTable, JournalTotals, RevaluationItemsTable, StatusChip, SyntheticNote } from './treasuryUi'

const TONE: Record<RevaluationStatus, ChipTone> = { proposed: 'proposed', posted: 'ok', rejected: 'attention' }

export function RevaluationChip({ status }: { status: RevaluationStatus }) {
  return <StatusChip label={REVALUATION_STATUS_LABEL[status]} tone={TONE[status]} />
}

const STATUSES = (Object.keys(REVALUATION_STATUS_LABEL) as RevaluationStatus[]).map((value) => ({ value, label: REVALUATION_STATUS_LABEL[value] }))

// ---- List -----------------------------------------------------------------------------------------------------------

function RevaluationsTable({ rows }: { rows: RevaluationSummary[] }) {
  const link = useDocLink()
  const columns: RowColumn<RevaluationSummary>[] = [
    {
      key: 'number',
      header: 'Revaluation',
      rowHeader: true,
      cell: (row) => (
        <Link to={link(`/treasury/revaluations/${row.id}`)} className="code">
          {row.revaluation_number}
        </Link>
      ),
    },
    { key: 'period', header: 'Period', cell: (row) => `${row.period.name}, as at ${formatDate(row.revaluation_date)}` },
    { key: 'status', header: 'Status', cell: (row) => <RevaluationChip status={row.status} /> },
    { key: 'items', header: 'Items', align: 'right', cell: (row) => row.items_count },
    { key: 'net', header: 'Net unrealised FX', align: 'right', cell: (row) => <GainLoss minor={row.net_unrealised_minor} code={row.functional_currency} /> },
    { key: 'journal', header: 'Journal', cell: (row) => <JournalLinkText journal={row.journal} /> },
    { key: 'prepared', header: 'Prepared by', cell: (row) => `${row.prepared_by.full_name}, ${formatTimestamp(row.prepared_at)}` },
  ]
  return <RowList label="FX revaluations" rows={rows} columns={columns} rowKey={(row) => row.id} />
}

function RevaluationsPageInner() {
  const company = useCompany()
  const can = useCan()
  const link = useDocLink()
  return (
    <>
      <PageHeader title="Revaluation">
        The period-end revaluation of the foreign-currency balances of {company.legal_name} at the closing rate. One person prepares it and a different person approves it, which posts the journal.
      </PageHeader>
      <SyntheticNote />
      <RequirePermission permission="fx.read" what="revaluations">
        {can('fx.revaluations.prepare') ? (
          <p className="mb-3">
            <Link to={link('/treasury/revaluations/new')} className="btn-primary no-underline hover:text-white">
              <PlusIcon />
              Prepare a revaluation
            </Link>
          </p>
        ) : null}
        <StatusList
          keyPrefix={`reval:${company.id}`}
          what="revaluations"
          singular="revaluation"
          statuses={STATUSES}
          load={(status, offset, signal) => treasuryApi.revaluations({ companyId: company.id, status: status as RevaluationStatus | undefined, limit: PAGE_SIZE, offset }, signal)}
          emptyText="A revaluation prepared for a period is listed here, whatever its status."
        >
          {(rows) => <RevaluationsTable rows={rows} />}
        </StatusList>
      </RequirePermission>
    </>
  )
}

export function RevaluationsPage() {
  return (
    <EntityGate title="Revaluation" entryPath="/treasury/revaluations">
      <RevaluationsPageInner />
    </EntityGate>
  )
}

// ---- New: period, preview, prepare -----------------------------------------------------------------------------------

function PreviewPanel({ preview, onPrepare, busy }: { preview: RevaluationPreview; onPrepare: () => void; busy: boolean }) {
  const code = preview.functional_currency
  const adjusted = preview.items.filter((item) => item.unrealised_fx_minor !== 0).length
  return (
    <div className="space-y-4" data-testid="revaluation-preview">
      <section aria-labelledby="preview-heading" className="panel p-4">
        <h2 id="preview-heading">
          Preview for {preview.period.name}, as at {formatDate(preview.revaluation_date)}
        </h2>
        <p className="meta mt-1">Nothing is saved until you prepare it. Every item below is valued at the closing rate for that date.</p>
        {preview.anomalies.length > 0 ? (
          <Note testId="preview-anomalies">
            Some ledger entries were left out of an item because they are in another currency than the bank account:
            <span className="block">{preview.anomalies.join(' ')}</span>
          </Note>
        ) : null}
        <dl className="mt-2" aria-label="Preview totals">
          <Figure term="Items revalued" testId="preview-items">
            {preview.items_count}
          </Figure>
          <Figure term="Total gain" testId="preview-gain">
            <Amount minor={preview.total_gain_minor} code={code} />
          </Figure>
          <Figure term="Total loss" testId="preview-loss">
            <Amount minor={preview.total_loss_minor} code={code} />
          </Figure>
          <Figure term="Net unrealised FX" strong testId="preview-net">
            <GainLoss minor={preview.net_unrealised_minor} code={code} />
          </Figure>
        </dl>
      </section>
      <section aria-labelledby="preview-items-heading" className="space-y-2">
        <h2 id="preview-items-heading">Items</h2>
        {preview.items.length === 0 ? <EmptyState title="Nothing to revalue">No foreign-currency monetary balance exists in this entity at that date.</EmptyState> : <RevaluationItemsTable items={preview.items} functional={code} label="Items to revalue" />}
      </section>
      <section aria-labelledby="preview-journal-heading" className="space-y-2">
        <h2 id="preview-journal-heading">Journal it will propose</h2>
        {preview.journal_lines.length === 0 ? (
          <EmptyState title="No journal lines">No item needs an adjustment, so there is nothing to prepare.</EmptyState>
        ) : (
          <>
            <JournalLinesTable lines={preview.journal_lines} functional={code} label="Proposed revaluation journal lines" />
            <JournalTotals debit={preview.total_debit_minor} credit={preview.total_credit_minor} functional={code} />
          </>
        )}
      </section>
      <p>
        <button type="button" className="btn-primary" disabled={busy || adjusted === 0} onClick={onPrepare}>
          {busy ? 'Preparing...' : 'Prepare revaluation'}
        </button>
      </p>
    </div>
  )
}

function NewRevaluation() {
  const company = useCompany()
  const link = useDocLink()
  const navigate = useNavigate()
  const periodId = useId()
  const periods = useResource(`reval-periods:${company.id}`, (signal) => api.financialPeriods(company.id, undefined, signal))
  const [chosen, setChosen] = useState('')
  const [preview, setPreview] = useState<RevaluationPreview | null>(null)
  const [busy, setBusy] = useState(false)
  const [result, setResult] = useState<DetailResult>(null)
  const { announce } = useAnnouncer()

  async function run(action: () => Promise<void>) {
    setBusy(true)
    setResult(null)
    try {
      await action()
    } catch (error) {
      setResult({ tone: 'error', message: error instanceof Error ? error.message : 'That did not work. Try again.', focus: true })
    } finally {
      setBusy(false)
    }
  }

  return (
    <ResourceView resource={periods} what="financial periods">
      {(all) => {
        const open = all.filter((period) => period.status === 'open')
        return (
          <div className="space-y-4">
            <SyntheticNote />
            <Note tone="info">
              One revaluation can exist for each period, and not for a period that has a later one. If a closing rate is missing, the preview says which pair, and nothing is prepared.
            </Note>
            <ResultNotice result={result} />
            {open.length === 0 ? (
              <EmptyState title={`No open period in ${company.code}`}>A revaluation can only be prepared for an open period.</EmptyState>
            ) : (
              <form
                className="space-y-3"
                onSubmit={(event) => {
                  event.preventDefault()
                  const period = open.find((entry) => String(entry.id) === chosen)
                  if (!period) {
                    setResult({ tone: 'error', message: 'Choose the period to revalue.', focus: true })
                    return
                  }
                  void run(async () => {
                    setPreview(await treasuryApi.previewRevaluation(company.id, period.id))
                  })
                }}
              >
                <div>
                  <label htmlFor={periodId} className="label">
                    Period <span className="font-normal text-ink-600">(required)</span>
                  </label>
                  <select
                    id={periodId}
                    className="field w-72"
                    aria-required="true"
                    value={chosen}
                    onChange={(event) => {
                      setChosen(event.target.value)
                      setPreview(null)
                      setResult(null)
                    }}
                  >
                    <option value="">Choose a period</option>
                    {open.map((period) => (
                      <option key={period.id} value={period.id}>
                        {period.name} (ends {formatDate(period.end_date)})
                      </option>
                    ))}
                  </select>
                </div>
                <button type="submit" className="btn-secondary" disabled={busy}>
                  {busy && preview === null ? 'Previewing...' : 'Preview revaluation'}
                </button>
              </form>
            )}
            {preview ? (
              <PreviewPanel
                preview={preview}
                busy={busy}
                onPrepare={() =>
                  void run(async () => {
                    const created = await treasuryApi.prepareRevaluation(preview.company_id, preview.period.id)
                    const message = `Revaluation ${created.revaluation_number} prepared. It is Proposed until a different person approves it.`
                    announce(message)
                    void navigate(link(`/treasury/revaluations/${created.id}`), { state: { notice: message } })
                  })
                }
              />
            ) : null}
            <BackLink to={link('/treasury/revaluations')}>Back to revaluations</BackLink>
          </div>
        )
      }}
    </ResourceView>
  )
}

export function RevaluationNewPage() {
  return (
    <EntityGate title="Prepare a revaluation" entryPath="/treasury/revaluations/new">
      <PageHeader title="Prepare a revaluation">Choose an open period, preview every item at the closing rate and the journal it will propose, then prepare it for approval.</PageHeader>
      <RequirePermission permission="fx.revaluations.prepare" what="preparing a revaluation">
        <NewRevaluation />
      </RequirePermission>
    </EntityGate>
  )
}

// ---- Detail --------------------------------------------------------------------------------------------------------

function useRevaluationSpecs(revaluation: Revaluation): Record<string, ActionSpec> {
  const text = useMoneyText()
  const code = revaluation.functional_currency
  const net = gainLossPhrase(revaluation.net_unrealised_minor, (minor) => text(minor, code))
  const name = revaluation.revaluation_number
  return {
    approve: {
      label: 'Approve',
      variant: 'primary',
      title: `Approve revaluation ${name}?`,
      description: `Approving posts the revaluation journal unchanged: ${net} (net unrealised FX) across ${plural(revaluation.items_count, 'item')}, dated ${formatDate(revaluation.revaluation_date)}. The items are re-checked first; if the ledger has changed since it was prepared, it cannot be approved.`,
      confirmLabel: 'Approve and post',
      run: async () => {
        try {
          const updated = await treasuryApi.approveRevaluation(revaluation.id)
          return { message: `Revaluation ${updated.revaluation_number} approved and posted${updated.journal.journal_number ? ` as ${updated.journal.journal_number}` : ''}.` }
        } catch (error) {
          if (error instanceof ApiError && error.code === 'revaluation_stale') {
            throw new Error('The ledger has changed since this revaluation was prepared, so it cannot be approved. Reject it and prepare it again.', { cause: error })
          }
          throw error
        }
      },
    },
    reject: {
      label: 'Reject',
      title: `Reject revaluation ${name}?`,
      description: `Rejecting closes this revaluation (${net}) and its journal. A new one can then be prepared for the period.`,
      confirmLabel: 'Reject revaluation',
      fields: [{ key: 'reason', label: 'Reason', type: 'textarea', required: true, min: 3, max: 500, hint: '3 to 500 characters.' }],
      run: async (values) => {
        await treasuryApi.rejectRevaluation(revaluation.id, values.reason ?? '')
        return { message: `Revaluation ${name} rejected.` }
      },
    },
  }
}

function RevaluationView({ revaluation, context }: { revaluation: Revaluation; context: DetailContext }) {
  const me = useMe()
  const link = useDocLink()
  const specs = useRevaluationSpecs(revaluation)
  const code = revaluation.functional_currency
  const preparedByMe = me.user.id === revaluation.prepared_by.id
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-3">
        <h2 className="code text-lg" data-testid="revaluation-number">
          {revaluation.revaluation_number}
        </h2>
        <span data-testid="revaluation-status">
          <RevaluationChip status={revaluation.status} />
        </span>
      </div>
      <ResultNotice result={context.result} />
      {preparedByMe && revaluation.status === 'proposed' ? <Note testId="sod-note">You prepared this revaluation, so you cannot approve it: a different person with approval rights must.</Note> : null}
      {revaluation.status === 'rejected' ? (
        <section aria-labelledby="rejection-heading" className="panel border-danger-700 bg-danger-50 p-4 text-danger-700">
          <h2 id="rejection-heading">Rejected{revaluation.rejected_by ? ` by ${revaluation.rejected_by.full_name}` : ''}</h2>
          <p className="mt-1">{revaluation.rejection_reason}</p>
          {revaluation.rejected_at ? <p className="mt-1 text-sm">{formatTimestamp(revaluation.rejected_at)}</p> : null}
        </section>
      ) : null}
      <SyntheticNote />
      <ActionBar allowed={revaluation.allowed_actions} order={['approve', 'reject']} specs={specs} onDone={context.done} />

      <section aria-labelledby="revaluation-details" className="panel p-4 max-md:p-3">
        <h2 id="revaluation-details">Details</h2>
        <DetailList>
          <Field term="Period">{revaluation.period.name}</Field>
          <Field term="Revaluation date">
            <span className="num">{formatDate(revaluation.revaluation_date)}</span> (the period end; the rates are the closing rates for this date)
          </Field>
          <Field term="Items revalued">{revaluation.items_count}</Field>
          <Field term="Total gain">
            <Amount minor={revaluation.total_gain_minor} code={code} />
          </Field>
          <Field term="Total loss">
            <Amount minor={revaluation.total_loss_minor} code={code} />
          </Field>
          <Field term="Net unrealised FX">
            <span data-testid="revaluation-net">
              <GainLoss minor={revaluation.net_unrealised_minor} code={code} />
            </span>
          </Field>
          <Field term="Journal">
            <JournalLinkText journal={revaluation.journal} />{' '}
            <span className="meta">({revaluation.journal_status === 'pending_approval' ? 'awaiting approval' : revaluation.journal_status})</span>
          </Field>
          <Field term="Prepared by">
            {revaluation.prepared_by.full_name}, {formatTimestamp(revaluation.prepared_at)}
          </Field>
          {revaluation.approved_by ? (
            <Field term="Approved by">
              {revaluation.approved_by.full_name}
              {revaluation.approved_at ? `, ${formatTimestamp(revaluation.approved_at)}` : ''}
            </Field>
          ) : null}
          {revaluation.posted_at ? <Field term="Posted">{formatTimestamp(revaluation.posted_at)}</Field> : null}
        </DetailList>
        <p className="meta mt-3">A posted revaluation cannot be changed, and it is not reversed next period: the next revaluation starts from the carrying amounts it leaves.</p>
      </section>

      <section aria-labelledby="items-heading" className="space-y-2">
        <h2 id="items-heading">Items</h2>
        <RevaluationItemsTable items={revaluation.items} functional={code} label="Revalued items" />
      </section>
      <section aria-labelledby="journal-heading" className="space-y-2">
        <h2 id="journal-heading">Journal lines</h2>
        {revaluation.journal_lines.length === 0 ? <EmptyState title="No journal lines">No item had an adjustment.</EmptyState> : <JournalLinesTable lines={revaluation.journal_lines} functional={code} label="Revaluation journal lines" />}
        <JournalTotals debit={revaluation.total_debit_minor} credit={revaluation.total_credit_minor} functional={code} />
      </section>
      <BackLink to={link('/treasury/revaluations')}>Back to revaluations</BackLink>
    </div>
  )
}

export function RevaluationDetailPage() {
  const id = Number(useParams().id)
  return (
    <EntityGate title="Revaluation" entryPath="/treasury/revaluations">
      <PageHeader title="Revaluation">The items, journal lines and approval of one period-end FX revaluation.</PageHeader>
      <RequirePermission permission="fx.read" what="revaluations">
        {Number.isInteger(id) && id > 0 ? (
          <DetailShell key={id} id={id} what="revaluation" load={(value, signal) => treasuryApi.revaluation(value, signal)}>
            {(revaluation, context) => <RevaluationView revaluation={revaluation} context={context} />}
          </DetailShell>
        ) : (
          <EmptyState title="Revaluation not found">That address is not a revaluation.</EmptyState>
        )}
      </RequirePermission>
    </EntityGate>
  )
}
