import { useId, useState } from 'react'
import { Link, useSearchParams } from 'react-router'
import { EmptyState, ResourceView } from '../../components/DataState'
import { PageHeader } from '../../components/PageHeader'
import { RequirePermission } from '../../components/RequirePermission'
import { useAnnouncement } from '../../hooks/useAnnouncer'
import { useResource } from '../../hooks/useResource'
import { isIsoDate } from '../../services/dates'
import { bankApi } from '../../services/bankApi'
import { formatDate, plural } from '../../services/format'
import { formatMoney } from '../../services/money'
import type { ClearanceInput, SuspenseItem, SuspenseStatus } from '../../types/bank'
import { PAGE_SIZE, useCompany, useCurrencyFor, useDocLink, type DetailResult } from '../documents/documentCommon'
import { JournalLinkText, Pager, ResultNotice } from '../documents/DocumentUi'
import { FormField } from '../documents/FormKit'
import { ConfirmDialog } from '../gl/GlUi'
import { SUSPENSE_STATUS_LABEL } from './bankCommon'
import { REASON_MAX, reasonProblem } from './bankMath'
import { Chip, Flow, ReasonDialog, RowList, type RowColumn } from './bankUi'

const STATUSES: SuspenseStatus[] = ['open', 'pending_clearance', 'cleared']

type Dialog = { kind: 'clear' | 'approve' | 'reject'; item: SuspenseItem }

function ClearanceDialog({ item, onCancel, onDone }: { item: SuspenseItem; onCancel: () => void; onDone: (message: string) => void }) {
  const base = useId()
  const company = useCompany()
  const [account, setAccount] = useState('')
  const [counterparty, setCounterparty] = useState('')
  const [glDate, setGlDate] = useState(company.current_period?.start_date ?? '')
  const [reason, setReason] = useState('')
  const [errors, setErrors] = useState<Record<string, string>>({})
  const code = account.trim()
  const counterpartyType = code === '1100' ? 'customer' : code === '2100' ? 'supplier' : null

  async function save() {
    const found: Record<string, string> = {}
    if (!/^\d{4}$/.test(code)) found.account = 'Enter the four-digit code of the account to clear to.'
    else if (code === '2900') found.account = 'Choose an account other than 2900 Suspense.'
    else if (code === item.bank_account.gl_account.code) found.account = 'Choose an account other than the bank ledger account.'
    if (counterpartyType && counterparty.trim() === '') found.counterparty = `Enter the ${counterpartyType} code: account ${code} needs one.`
    if (!isIsoDate(glDate)) found.glDate = 'Enter the GL date of the clearing journal.'
    const problem = reasonProblem(reason)
    if (problem) found.reason = problem
    setErrors(found)
    const first = Object.values(found)[0]
    if (first) throw new Error(first)
    const input: ClearanceInput = {
      account_code: code,
      ...(counterpartyType ? { counterparty_type: counterpartyType, counterparty_code: counterparty.trim() } : {}),
      gl_date: glDate,
      reason: reason.trim(),
    }
    await bankApi.prepareClearance(item.id, input)
    onDone(`Clearance of ${item.bank_transaction.bank_txn_id} prepared for approval.`)
  }

  return (
    <ConfirmDialog
      title={`Clear ${item.bank_transaction.bank_txn_id} to an account`}
      description="Move this item out of suspense into the account it belongs to. A different person must approve the clearance before the journal posts."
      confirmLabel="Prepare clearance"
      onConfirm={save}
      onCancel={onCancel}
    >
      <FormField id={`${base}-account`} label="Account to clear to" required error={errors.account} hint="The four-digit account code, for example 1100.">
        {(props) => <input {...props} className="field" inputMode="numeric" maxLength={4} value={account} onChange={(event) => setAccount(event.target.value)} />}
      </FormField>
      {counterpartyType ? (
        <FormField id={`${base}-counterparty`} label={`${counterpartyType === 'customer' ? 'Customer' : 'Supplier'} code`} required error={errors.counterparty}>
          {(props) => <input {...props} className="field" value={counterparty} onChange={(event) => setCounterparty(event.target.value)} />}
        </FormField>
      ) : null}
      <FormField id={`${base}-date`} label="GL date" required error={errors.glDate} hint="Must fall in an open period.">
        {(props) => <input {...props} type="date" className="field" value={glDate} onChange={(event) => setGlDate(event.target.value)} />}
      </FormField>
      <FormField id={`${base}-reason`} label="Reason" required error={errors.reason} hint={`5 to ${REASON_MAX} characters.`}>
        {(props) => <textarea {...props} className="field min-h-20 py-1" rows={3} maxLength={REASON_MAX} value={reason} onChange={(event) => setReason(event.target.value)} />}
      </FormField>
    </ConfirmDialog>
  )
}

function SuspenseTable({ items, onChanged }: { items: SuspenseItem[]; onChanged: (message: string) => void }) {
  const link = useDocLink()
  const currencyFor = useCurrencyFor()
  const [dialog, setDialog] = useState<Dialog | null>(null)
  const columns: RowColumn<SuspenseItem>[] = [
    {
      key: 'row',
      header: 'Bank row',
      rowHeader: true,
      cell: (item) => (
        <>
          <span className="code">{item.bank_transaction.bank_txn_id}</span>
          <br />
          {item.bank_transaction.reference}
          <br />
          <span className="meta num">{formatDate(item.bank_transaction.txn_date)}</span>
        </>
      ),
    },
    { key: 'amount', header: 'Amount', align: 'right', cell: (item) => <Flow minor={item.amount_minor} code={item.currency_code} /> },
    { key: 'opened', header: 'Opened', cell: (item) => <span className="num whitespace-nowrap">{formatDate(item.opened_on)}</span> },
    { key: 'age', header: 'Age', align: 'right', cell: (item) => (item.status === 'cleared' ? '-' : <span className="num whitespace-nowrap">{plural(item.age_days, 'day')}</span>) },
    {
      key: 'status',
      header: 'Status',
      cell: (item) => <Chip label={SUSPENSE_STATUS_LABEL[item.status]} tone={item.status === 'cleared' ? 'ok' : item.status === 'pending_clearance' ? 'proposed' : 'attention'} />,
    },
    {
      key: 'source',
      header: 'Source',
      cell: (item) => (
        <>
          {item.session ? (
            <Link to={link(`/bank/reconciliations/${item.session.id}`)} className="code">
              {item.session.session_number}
            </Link>
          ) : null}{' '}
          <JournalLinkText journal={item.journal} />
        </>
      ),
    },
    {
      key: 'clearance',
      header: 'Clearance',
      cell: (item) =>
        item.clearance ? (
          <>
            To <span className="code">{item.clearance.account.code}</span> {item.clearance.account.name}
            {item.clearance.counterparty_code ? ` (${item.clearance.counterparty_code})` : ''}, GL date {formatDate(item.clearance.gl_date)}.
            <br />
            <span className="meta">
              {item.clearance.reason}. Prepared by {item.clearance.prepared_by.full_name}
              {item.clearance.approved_by ? `, approved by ${item.clearance.approved_by.full_name}` : ''}.
            </span>
            {item.clearance.journal ? (
              <>
                {' '}
                <JournalLinkText journal={item.clearance.journal} />
              </>
            ) : null}
          </>
        ) : (
          <span className="meta">None yet</span>
        ),
    },
    {
      key: 'action',
      header: 'Action',
      cell: (item) => (
        <span className="flex flex-wrap gap-2">
          {item.allowed_actions.includes('prepare_clearance') ? (
            <button type="button" className="btn-secondary" aria-label={`Clear to account for ${item.bank_transaction.bank_txn_id}`} onClick={() => setDialog({ kind: 'clear', item })}>
              Clear to account
            </button>
          ) : null}
          {item.allowed_actions.includes('approve_clearance') ? (
            <button type="button" className="btn-primary" aria-label={`Approve clearance of ${item.bank_transaction.bank_txn_id}`} onClick={() => setDialog({ kind: 'approve', item })}>
              Approve clearance
            </button>
          ) : null}
          {item.allowed_actions.includes('reject_clearance') ? (
            <button type="button" className="btn-secondary" aria-label={`Reject clearance of ${item.bank_transaction.bank_txn_id}`} onClick={() => setDialog({ kind: 'reject', item })}>
              Reject clearance
            </button>
          ) : null}
        </span>
      ),
    },
  ]
  const finish = (message: string) => {
    setDialog(null)
    onChanged(message)
  }
  return (
    <>
      <RowList label="Suspense items" rows={items} columns={columns} rowKey={(item) => item.id} />
      {dialog?.kind === 'clear' ? <ClearanceDialog item={dialog.item} onCancel={() => setDialog(null)} onDone={finish} /> : null}
      {dialog?.kind === 'approve' ? (
        <ConfirmDialog
          title="Approve clearance"
          description={`Approving posts a journal that moves ${formatMoney(Math.abs(dialog.item.amount_minor), currencyFor(dialog.item.currency_code))} out of suspense into account ${dialog.item.clearance?.account.code ?? ''} ${dialog.item.clearance?.account.name ?? ''}, dated ${dialog.item.clearance ? formatDate(dialog.item.clearance.gl_date) : ''}. Reason given: ${dialog.item.clearance?.reason ?? ''}`}
          confirmLabel="Approve clearance"
          onCancel={() => setDialog(null)}
          onConfirm={async () => {
            await bankApi.approveClearance(dialog.item.id)
            finish(`Clearance of ${dialog.item.bank_transaction.bank_txn_id} approved and posted.`)
          }}
        />
      ) : null}
      {dialog?.kind === 'reject' ? (
        <ReasonDialog
          title="Reject clearance"
          description="The item goes back to open, still in suspense."
          confirmLabel="Reject clearance"
          onCancel={() => setDialog(null)}
          onSubmit={async (reason) => {
            await bankApi.rejectClearance(dialog.item.id, reason)
            finish(`Clearance of ${dialog.item.bank_transaction.bank_txn_id} rejected.`)
          }}
        />
      ) : null}
    </>
  )
}

function SuspenseBody() {
  const company = useCompany()
  const statusId = useId()
  const [params, setParams] = useSearchParams()
  const status = (STATUSES as string[]).includes(params.get('status') ?? '') ? (params.get('status') as SuspenseStatus) : undefined
  const offset = Math.max(0, Number(params.get('offset') ?? '0') || 0)
  const [result, setResult] = useState<DetailResult>(null)
  const resource = useResource(`suspense:${company.id}:${status ?? ''}:${offset}`, (signal) => bankApi.suspenseItems({ companyId: company.id, status, limit: PAGE_SIZE, offset }, signal))
  const update = (changes: Record<string, string | null>) =>
    setParams((previous) => {
      const next = new URLSearchParams(previous)
      for (const [key, value] of Object.entries(changes)) {
        if (value === null || value === '') next.delete(key)
        else next.set(key, value)
      }
      return next
    })
  const summary = resource.data ? (resource.data.total === 0 ? 'No suspense items found.' : `${plural(resource.data.total, 'suspense item')}.`) : null
  useAnnouncement(summary)
  return (
    <div className="space-y-3">
      <ResultNotice result={result} />
      <div>
        <label htmlFor={statusId} className="label">
          Status
        </label>
        <select id={statusId} className="field w-64" value={status ?? ''} onChange={(event) => update({ status: event.target.value, offset: null })}>
          <option value="">All</option>
          {STATUSES.map((value) => (
            <option key={value} value={value}>
              {SUSPENSE_STATUS_LABEL[value]}
            </option>
          ))}
        </select>
      </div>
      <ResourceView resource={resource} what="suspense items">
        {(page) =>
          page.total === 0 ? (
            <EmptyState title={status ? 'No suspense items with this status' : `Nothing in suspense in ${company.code}`}>
              {status ? 'Choose another status to see more.' : 'An unidentified bank receipt or payment posted to suspense from a reconciliation is listed here until it is cleared.'}
            </EmptyState>
          ) : (
            <div className="space-y-3">
              <SuspenseTable
                items={page.items}
                onChanged={(message) => {
                  setResult({ tone: 'ok', message, focus: true })
                  resource.retry()
                }}
              />
              <Pager total={page.total} offset={offset} limit={PAGE_SIZE} shown={page.items.length} what="suspense items" onPage={(next) => update({ offset: next === 0 ? null : String(next) })} />
            </div>
          )
        }
      </ResourceView>
    </div>
  )
}

export function SuspensePage() {
  const company = useCompany()
  return (
    <>
      <PageHeader title="Suspense">
        Bank items in {company.code} that could not be identified and were posted to suspense. Each is cleared to the account it belongs to: one person prepares the clearance and a different person approves it.
      </PageHeader>
      <RequirePermission permission="bank.read" what="the suspense register">
        <SuspenseBody />
      </RequirePermission>
    </>
  )
}
