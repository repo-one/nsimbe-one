import { useId, useState } from 'react'
import { useSearchParams } from 'react-router'
import { EmptyState, ResourceView } from '../../components/DataState'
import { PageHeader } from '../../components/PageHeader'
import { RequirePermission } from '../../components/RequirePermission'
import { useAnnouncement } from '../../hooks/useAnnouncer'
import { useResource } from '../../hooks/useResource'
import { api } from '../../services/api'
import { bankApi } from '../../services/bankApi'
import { formatDate, formatTimestamp } from '../../services/format'
import { formatMoney, parseMoney } from '../../services/money'
import type { BsrOverview, BsrPrepareInput, BsrRow } from '../../types/bank'
import { useCompany, useCurrencyFor, type DetailResult } from '../documents/documentCommon'
import { ResultNotice } from '../documents/DocumentUi'
import { FormField } from '../documents/FormKit'
import { ConfirmDialog } from '../gl/GlUi'
import { formatBalance } from '../gl/glCommon'
import { BSR_SOURCE_LABEL, BSR_STATUS_LABEL } from './bankCommon'
import { Chip, ReasonDialog, RowList, type RowColumn } from './bankUi'

type Dialog = { kind: 'prepare' | 'review' | 'reject'; row: BsrRow }

const EXPLANATION_MAX = 1000

function PrepareDialog({ row, overview, onCancel, onDone }: { row: BsrRow; overview: BsrOverview; onCancel: () => void; onDone: (message: string) => void }) {
  const base = useId()
  const company = useCompany()
  const currency = useCurrencyFor()(row.currency_code)
  const manual = row.support_source === 'manual'
  const [figure, setFigure] = useState('')
  const [side, setSide] = useState<'Dr' | 'Cr'>('Dr')
  const [explanation, setExplanation] = useState('')
  const [errors, setErrors] = useState<Record<string, string>>({})

  async function save() {
    const found: Record<string, string> = {}
    let minor: number | undefined
    if (manual) {
      const parsed = parseMoney(figure, currency.minor_units)
      if (!parsed.ok) found.figure = parsed.error
      else minor = side === 'Cr' && parsed.minor !== 0 ? -parsed.minor : parsed.minor
    }
    const text = explanation.trim()
    if (text === '') found.explanation = 'Enter an explanation.'
    else if (text.length > EXPLANATION_MAX) found.explanation = `The explanation must be at most ${EXPLANATION_MAX} characters.`
    setErrors(found)
    const first = Object.values(found)[0]
    if (first) throw new Error(first)
    const input: BsrPrepareInput = {
      company_id: company.id,
      period_id: overview.period.id,
      account_code: row.account.code,
      ...(manual && minor !== undefined ? { supporting_balance_minor: minor } : {}),
      explanation: text,
    }
    await bankApi.prepareBsr(input)
    onDone(`Reconciliation of ${row.account.code} prepared for review.`)
  }

  return (
    <ConfirmDialog
      title={`Prepare reconciliation of ${row.account.code} ${row.account.name}`}
      description={`GL balance at ${formatDate(overview.period.end_date)}: ${formatBalance(row.gl_balance_minor, currency)}. A different person must review it.`}
      confirmLabel="Prepare for review"
      onConfirm={save}
      onCancel={onCancel}
    >
      {manual ? (
        <div className="grid grid-cols-[1fr_auto] gap-3">
          <FormField id={`${base}-figure`} label="Supporting balance" required error={errors.figure} hint={`In ${row.currency_code}, from the supporting record.`}>
            {(props) => <input {...props} inputMode="decimal" className="field" value={figure} onChange={(event) => setFigure(event.target.value)} />}
          </FormField>
          <FormField id={`${base}-side`} label="Side" required>
            {(props) => (
              <select {...props} className="field" value={side} onChange={(event) => setSide(event.target.value as 'Dr' | 'Cr')}>
                <option value="Dr">Dr (debit)</option>
                <option value="Cr">Cr (credit)</option>
              </select>
            )}
          </FormField>
        </div>
      ) : (
        <p>
          Supporting balance from {BSR_SOURCE_LABEL[row.support_source].toLowerCase()}:{' '}
          <strong>{row.supporting_balance_minor === null ? 'none available yet' : formatBalance(row.supporting_balance_minor, currency)}</strong>. {row.support_note ?? ''}
        </p>
      )}
      <FormField id={`${base}-explanation`} label="Explanation" required error={errors.explanation} hint={`Up to ${EXPLANATION_MAX} characters. Say what the balance is made of and explain any difference.`}>
        {(props) => <textarea {...props} className="field min-h-24 py-1" rows={4} maxLength={EXPLANATION_MAX} value={explanation} onChange={(event) => setExplanation(event.target.value)} />}
      </FormField>
    </ConfirmDialog>
  )
}

function OverviewTable({ overview, onChanged }: { overview: BsrOverview; onChanged: (message: string) => void }) {
  const currencyFor = useCurrencyFor()
  const [dialog, setDialog] = useState<Dialog | null>(null)
  const columns: RowColumn<BsrRow>[] = [
    {
      key: 'account',
      header: 'Account',
      rowHeader: true,
      cell: (row) => (
        <>
          <span className="code">{row.account.code}</span> {row.account.name}
        </>
      ),
    },
    { key: 'gl', header: 'GL balance', align: 'right', cell: (row) => <span className="num whitespace-nowrap">{formatBalance(row.gl_balance_minor, currencyFor(row.currency_code))}</span> },
    {
      key: 'source',
      header: 'Support source',
      cell: (row) => (
        <>
          {BSR_SOURCE_LABEL[row.support_source]}
          {row.support_note ? (
            <>
              <br />
              <span className="meta">{row.support_note}</span>
            </>
          ) : null}
        </>
      ),
    },
    {
      key: 'support',
      header: 'Supporting balance',
      align: 'right',
      cell: (row) => (row.supporting_balance_minor === null ? <span className="meta">None yet</span> : <span className="num whitespace-nowrap">{formatBalance(row.supporting_balance_minor, currencyFor(row.currency_code))}</span>),
    },
    {
      key: 'difference',
      header: 'Difference',
      align: 'right',
      cell: (row) =>
        row.difference_minor === null ? (
          '-'
        ) : (
          <span className="num whitespace-nowrap" data-testid={`difference-${row.account.code}`}>
            {formatMoney(row.difference_minor, currencyFor(row.currency_code))}
          </span>
        ),
    },
    {
      key: 'status',
      header: 'Status',
      cell: (row) =>
        row.reconciliation ? (
          <>
            <Chip label={BSR_STATUS_LABEL[row.reconciliation.status]} tone={row.reconciliation.status === 'reviewed' ? 'ok' : row.reconciliation.status === 'rejected' ? 'attention' : 'proposed'} />
            <br />
            <span className="meta">
              {row.reconciliation.status === 'rejected'
                ? `Rejected by ${row.reconciliation.rejected_by?.full_name ?? 'a reviewer'}: ${row.reconciliation.rejection_reason ?? ''}`
                : `Prepared by ${row.reconciliation.prepared_by.full_name}, ${formatTimestamp(row.reconciliation.prepared_at)}${row.reconciliation.reviewed_by ? `. Reviewed by ${row.reconciliation.reviewed_by.full_name}` : ''}`}
            </span>
            <br />
            <span className="meta">{row.reconciliation.explanation}</span>
          </>
        ) : (
          <Chip label="Not prepared" tone="closed" />
        ),
    },
    {
      key: 'action',
      header: 'Action',
      cell: (row) => {
        const open = row.reconciliation?.difference_minor !== 0
        return (
          <span className="flex flex-wrap items-start gap-2">
            {row.allowed_actions.includes('prepare') ? (
              <button type="button" className="btn-secondary" aria-label={`Prepare reconciliation of ${row.account.code}`} onClick={() => setDialog({ kind: 'prepare', row })}>
                Prepare
              </button>
            ) : null}
            {row.allowed_actions.includes('review') ? (
              <span>
                <button
                  type="button"
                  className="btn-primary"
                  aria-label={`Review reconciliation of ${row.account.code}`}
                  disabled={open}
                  aria-describedby={open ? `why-${row.account.code}` : undefined}
                  onClick={() => setDialog({ kind: 'review', row })}
                >
                  Review
                </button>
                {open ? (
                  <span id={`why-${row.account.code}`} className="meta block">
                    Review needs a difference of {formatMoney(0, currencyFor(row.currency_code))}.
                  </span>
                ) : null}
              </span>
            ) : null}
            {row.allowed_actions.includes('reject') ? (
              <button type="button" className="btn-secondary" aria-label={`Reject reconciliation of ${row.account.code}`} onClick={() => setDialog({ kind: 'reject', row })}>
                Reject
              </button>
            ) : null}
          </span>
        )
      },
    },
  ]
  const finish = (message: string) => {
    setDialog(null)
    onChanged(message)
  }
  return (
    <>
      <RowList label={`Balance sheet accounts at ${formatDate(overview.period.end_date)}`} rows={overview.rows} columns={columns} rowKey={(row) => row.account.id} testId="bsr-table" />
      {dialog?.kind === 'prepare' ? <PrepareDialog row={dialog.row} overview={overview} onCancel={() => setDialog(null)} onDone={finish} /> : null}
      {dialog?.kind === 'review' && dialog.row.reconciliation ? (
        <ConfirmDialog
          title={`Review reconciliation of ${dialog.row.account.code}`}
          description={`Mark the reconciliation of ${dialog.row.account.code} ${dialog.row.account.name} as reviewed. GL balance ${formatBalance(dialog.row.gl_balance_minor, currencyFor(dialog.row.currency_code))}, supporting balance ${formatBalance(dialog.row.reconciliation.supporting_balance_minor, currencyFor(dialog.row.currency_code))}, difference ${formatMoney(dialog.row.reconciliation.difference_minor, currencyFor(dialog.row.currency_code))}.`}
          confirmLabel="Review"
          onCancel={() => setDialog(null)}
          onConfirm={async () => {
            await bankApi.reviewBsr((dialog.row.reconciliation as NonNullable<BsrRow['reconciliation']>).id)
            finish(`Reconciliation of ${dialog.row.account.code} reviewed.`)
          }}
        />
      ) : null}
      {dialog?.kind === 'reject' && dialog.row.reconciliation ? (
        <ReasonDialog
          title={`Reject reconciliation of ${dialog.row.account.code}`}
          description="The preparer is told why, and a new reconciliation can be prepared."
          confirmLabel="Reject"
          onCancel={() => setDialog(null)}
          onSubmit={async (reason) => {
            await bankApi.rejectBsr((dialog.row.reconciliation as NonNullable<BsrRow['reconciliation']>).id, reason)
            finish(`Reconciliation of ${dialog.row.account.code} rejected.`)
          }}
        />
      ) : null}
    </>
  )
}

function Overview({ periodId }: { periodId: number }) {
  const company = useCompany()
  const [result, setResult] = useState<DetailResult>(null)
  const resource = useResource(`bsr:${company.id}:${periodId}`, (signal) => bankApi.bsrOverview(company.id, periodId, signal))
  useAnnouncement(resource.data ? `${resource.data.rows.length} balance sheet accounts for ${resource.data.period.name}.` : null)
  return (
    <div className="space-y-3">
      <ResultNotice result={result} />
      <ResourceView resource={resource} what="balance sheet reconciliations">
        {(overview) =>
          overview.rows.length === 0 ? (
            <EmptyState title="No balance sheet accounts">There are no asset, liability or equity accounts to reconcile.</EmptyState>
          ) : (
            <OverviewTable
              overview={overview}
              onChanged={(message) => {
                setResult({ tone: 'ok', message, focus: true })
                resource.retry()
              }}
            />
          )
        }
      </ResourceView>
    </div>
  )
}

function BalanceSheetBody() {
  const company = useCompany()
  const periodSelectId = useId()
  const [params, setParams] = useSearchParams()
  const periods = useResource(`periods:${company.id}`, (signal) => api.financialPeriods(company.id, undefined, signal))
  return (
    <ResourceView resource={periods} what="financial periods">
      {(list) => {
        const chosen = list.find((period) => String(period.id) === params.get('period')) ?? list.find((period) => period.id === company.current_period?.id) ?? list[0]
        if (!chosen) return <EmptyState title="No financial periods">Periods are set up in Administration.</EmptyState>
        return (
          <div className="space-y-3">
            <div>
              <label htmlFor={periodSelectId} className="label">
                Period
              </label>
              <select
                id={periodSelectId}
                className="field w-64"
                value={chosen.id}
                onChange={(event) =>
                  setParams((previous) => {
                    const next = new URLSearchParams(previous)
                    next.set('period', event.target.value)
                    return next
                  })
                }
              >
                {list.map((period) => (
                  <option key={period.id} value={period.id}>
                    {period.name} ({period.status})
                  </option>
                ))}
              </select>
            </div>
            <Overview key={chosen.id} periodId={chosen.id} />
          </div>
        )
      }}
    </ResourceView>
  )
}

export function BalanceSheetPage() {
  const company = useCompany()
  return (
    <>
      <PageHeader title="Balance sheet reconciliations">
        Every asset, liability and equity account of {company.code} at the end of a period, set against its supporting balance. One person prepares the reconciliation and a different person reviews it; review needs a difference of nil. Balances are shown Dr or Cr.
      </PageHeader>
      <RequirePermission permission={['bank.read', 'gl.account_recs.prepare', 'gl.account_recs.review']} what="balance sheet reconciliations">
        <BalanceSheetBody />
      </RequirePermission>
    </>
  )
}
