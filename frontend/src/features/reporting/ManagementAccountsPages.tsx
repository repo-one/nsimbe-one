import { useId, useState, type FormEvent, type ReactNode } from 'react'
import { Link, useLocation, useNavigate, useParams } from 'react-router'
import { useMe } from '../../app/session-context'
import { useCan } from '../../app/permissions'
import { EmptyState, ResourceView } from '../../components/DataState'
import { PageHeader } from '../../components/PageHeader'
import { RequirePermission } from '../../components/RequirePermission'
import { useAnnouncer } from '../../hooks/useAnnouncer'
import { useResource } from '../../hooks/useResource'
import { ApiError } from '../../services/api'
import { formatFiscalYear, formatTimestamp, plural } from '../../services/format'
import { packExportUrl, reportsApi } from '../../services/reportsApi'
import type { BudgetVariance, ForecastOutturn, Kpis, Pack, PackHeader, PackSection, PackStatus, ProjectProfitability, Statement, TrialBalance } from '../../types/reporting'
import { Chip, type RowColumn } from '../bank/bankUi'
import type { ChipTone } from '../bank/bankMath'
import { entityLink, useCompany, useDocLink, type ActionSpec } from '../documents/documentCommon'
import { ActionBar, DetailList, Field, Note, ResultNotice } from '../documents/DocumentUi'
import { FormField } from '../documents/FormKit'
import { RowList } from '../projects/projectsUi'
import { ForecastSection, KpiSection, ProjectsSection, VarianceSection } from './PackSections'
import { monthLabel, P_PREPARE, P_READ, PACK_ACTION_ORDER, PACK_SECTION_NOTE, PACK_STATUS_LABEL, PRINT_STATEMENT, useDefaultRange } from './reportingCommon'
import { ExportLink, HonestyNotes, IntegrityBanner } from './reportingUi'
import { StatementView } from './StatementView'
import { TrialBalanceView } from './TrialBalanceView'

const STATUS_TONE: Record<PackStatus, ChipTone> = { draft: 'closed', in_review: 'proposed', issued: 'ok', returned: 'attention' }

export function PackStatusChip({ status }: { status: PackStatus }) {
  return <Chip label={PACK_STATUS_LABEL[status]} tone={STATUS_TONE[status]} />
}

// ---- List and create ---------------------------------------------------------------------------------------------------------

function CreatePack() {
  const company = useCompany()
  const range = useDefaultRange()
  const navigate = useNavigate()
  const link = useDocLink()
  const { announce } = useAnnouncer()
  const id = useId()
  const [period, setPeriod] = useState(range.to.slice(0, 7))
  const [error, setError] = useState<{ message: string; packId?: number } | null>(null)
  const [busy, setBusy] = useState(false)
  const valid = /^\d{4}-(0[1-9]|1[0-2])$/.test(period)

  async function create(event: FormEvent) {
    event.preventDefault()
    if (!valid) {
      setError({ message: 'Choose a month.' })
      return
    }
    setBusy(true)
    setError(null)
    try {
      const pack = await reportsApi.createPack({ company_id: company.id, period })
      announce(`The ${monthLabel(period)} pack was created as a draft.`)
      void navigate(link(`/reports/management-accounts/${pack.id}`), { state: { notice: `The ${monthLabel(period)} pack was created as a draft.` } })
    } catch (failure) {
      const packId = failure instanceof ApiError && failure.code === 'pack_exists' && typeof failure.detail?.pack_id === 'number' ? failure.detail.pack_id : undefined
      setError({ message: failure instanceof Error ? failure.message : 'The pack could not be created.', packId })
    } finally {
      setBusy(false)
    }
  }

  return (
    <form aria-label="Create a management accounts pack" className="panel space-y-3 p-3" onSubmit={(event) => void create(event)}>
      <h2>Create a pack</h2>
      <div className="flex flex-wrap items-end gap-3">
        <FormField id={`${id}-period`} label="Month" required error={error && !valid ? error.message : undefined}>
          {(props) => <input {...props} type="month" className="field w-44" value={period} onChange={(event) => setPeriod(event.target.value)} />}
        </FormField>
        <button type="submit" className="btn-primary" disabled={busy}>
          Create pack
        </button>
      </div>
      <p className="meta">The pack uses the approved budget of the year and the latest approved forecast, if there are any. It starts as a draft and posts nothing.</p>
      {error && valid ? (
        <p role="alert" className="text-danger-700">
          {error.message}{' '}
          {error.packId !== undefined ? (
            <Link to={link(`/reports/management-accounts/${error.packId}`)} className="max-md:inline-flex max-md:min-h-11 max-md:items-center">Open the existing pack</Link>
          ) : null}
        </p>
      ) : null}
    </form>
  )
}

function PackList() {
  const company = useCompany()
  const link = useDocLink()
  const resource = useResource(`packs:${company.id}`, (signal) => reportsApi.packs(company.id, signal))
  const columns: RowColumn<PackHeader>[] = [
    {
      key: 'month',
      header: 'Month',
      rowHeader: true,
      cell: (pack) => <Link to={link(`/reports/management-accounts/${pack.id}`)} className="max-md:inline-flex max-md:min-h-11 max-md:items-center">{monthLabel(pack.period)}</Link>,
    },
    { key: 'status', header: 'Status', cell: (pack) => <PackStatusChip status={pack.status} /> },
    { key: 'prepared', header: 'Prepared by', cell: (pack) => pack.prepared_by?.full_name ?? '-' },
    { key: 'issued', header: 'Issued', cell: (pack) => (pack.issued_by ? `${pack.issued_by.full_name}${pack.issued_at ? `, ${formatTimestamp(pack.issued_at)}` : ''}` : 'Not issued') },
  ]
  return (
    <ResourceView resource={resource} what="management accounts packs" rows={4}>
      {(page) =>
        page.total === 0 ? (
          <EmptyState title="No management accounts packs yet">A pack for a month collects the key figures, statements, projects, budget variance and forecast, with commentary, for review and issue.</EmptyState>
        ) : (
          <div className="space-y-2">
            <p className="meta">{plural(page.total, 'pack')}, newest month first.</p>
            <RowList label="Management accounts packs" rows={page.items} columns={columns} rowKey={(pack) => pack.id} />
          </div>
        )
      }
    </ResourceView>
  )
}

export function ManagementAccountsListPage() {
  const can = useCan()
  return (
    <>
      <PageHeader title="Management accounts">Monthly packs for review and issue. A pack is composed live from the ledger when it is opened, and an issued pack tells you if the ledger has changed since.</PageHeader>
      <RequirePermission permission={P_READ} what="management accounts">
        <div className="space-y-4">
          {can(P_PREPARE) ? <CreatePack /> : null}
          <PackList />
        </div>
      </RequirePermission>
    </>
  )
}

// ---- Pack page ---------------------------------------------------------------------------------------------------------------

/** Printing uses the browser: the shell, tabs, buttons and forms are hidden and the tables lose their scroll boxes. */
const PRINT_CSS = `
@media print {
  nav, header, [data-no-print] { display: none !important; }
  main { max-width: none !important; padding: 0 !important; }
  .table-region { overflow: visible !important; border: 0 !important; }
  section, li { break-inside: avoid; }
  a { color: inherit !important; text-decoration: none !important; }
  .panel { border-color: #999 !important; }
}
`

function Commentary({ pack, section, editable, onSaved }: { pack: Pack; section: PackSection; editable: boolean; onSaved: (pack: Pack, message: string) => void }) {
  const id = useId()
  const existing = section.comments.find((comment) => comment.line_code === null)
  const [text, setText] = useState(existing?.body ?? '')
  const [state, setState] = useState<{ tone: 'ok' | 'error'; message: string } | null>(null)
  const [busy, setBusy] = useState(false)

  async function save() {
    setBusy(true)
    setState(null)
    try {
      const saved = await reportsApi.saveComments(pack.id, [{ section: section.code, body: text.trim() }])
      onSaved(saved, text.trim() === '' ? `Commentary on ${section.title} removed.` : `Commentary on ${section.title} saved.`)
    } catch (failure) {
      setState({ tone: 'error', message: failure instanceof Error ? failure.message : 'The commentary could not be saved.' })
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="space-y-2" data-testid={`commentary-${section.code}`}>
      <h3 className="text-base font-semibold">Commentary</h3>
      {section.comments.length === 0 ? <p className="meta">No commentary on this section.</p> : null}
      {section.comments.length > 0 ? (
        <ul className="space-y-2" aria-label={`Commentary on ${section.title}`}>
          {section.comments.map((comment) => (
            <li key={comment.id} className="rounded-md border border-line bg-sunken p-2">
              <p className="whitespace-pre-wrap break-words">{comment.body}</p>
              <p className="meta">
                {comment.author?.full_name ?? 'Unknown'}, {formatTimestamp(comment.created_at)}
                {comment.line_code ? `, line ${comment.line_code}` : ''}
              </p>
            </li>
          ))}
        </ul>
      ) : null}
      {editable ? (
        <div data-no-print className="space-y-2">
          <label htmlFor={id} className="label">
            Commentary on {section.title}
          </label>
          <textarea id={id} className="field min-h-20 py-1" rows={3} maxLength={4000} value={text} onChange={(event) => setText(event.target.value)} />
          <button type="button" className="btn-secondary" disabled={busy || text.trim() === (existing?.body ?? '')} aria-label={`Save commentary on ${section.title}`} onClick={() => void save()}>
            Save commentary
          </button>
          {state ? (
            <p role="alert" className="text-danger-700">
              {state.message}
            </p>
          ) : null}
        </div>
      ) : null}
    </div>
  )
}

function SectionBody({ pack, section }: { pack: Pack; section: PackSection }) {
  const data = section.data
  const currency = pack.currency_code
  const lineLabels = (statementCode: string, line: string): string => {
    const source = statementCode === 'pl' ? pack.sections.profit_and_loss : statementCode === 'bs' ? pack.sections.balance_sheet : pack.sections.cash_flow
    const statement = source?.data as Statement | null | undefined
    return statement?.lines.find((entry) => entry.code === line)?.label ?? line.replaceAll('_', ' ')
  }
  if (data === null || data === undefined) {
    return <p className="meta" data-testid={`section-note-${section.code}`}>{section.note ?? 'Nothing to show for this section.'}</p>
  }
  switch (section.code) {
    case 'kpis':
      return <KpiSection data={data as Kpis} labelFor={lineLabels} />
    case 'profit_and_loss':
    case 'balance_sheet':
    case 'cash_flow':
      return <StatementView statement={data as Statement} />
    case 'trial_balance':
      return <TrialBalanceView tb={data as TrialBalance} />
    case 'project_profitability':
      return <ProjectsSection data={data as ProjectProfitability} />
    case 'budget_variance':
      return <VarianceSection data={data as BudgetVariance} currency={currency} labels={pack.labels.filter((label) => /budget/i.test(label))} />
    case 'forecast':
      return <ForecastSection data={data as ForecastOutturn} currency={currency} labels={pack.labels.filter((label) => /forecast|budget/i.test(label))} />
    default:
      return <p className="meta">This section is not shown on screen.</p>
  }
}

function PackBody({ initial }: { initial: Pack }) {
  const me = useMe()
  const company = useCompany()
  const { announce } = useAnnouncer()
  const [pack, setPack] = useState<Pack>(initial)
  const [notice, setNotice] = useState<{ tone: 'ok' | 'error'; message: string; focus?: boolean } | null>(null)
  const month = monthLabel(pack.period)
  const allowed = pack.allowed_actions
  const own = pack.prepared_by?.id === me.user.id

  function finished(next: Pack, message: string) {
    setPack(next)
    setNotice({ tone: 'ok', message, focus: true })
    announce(message)
  }

  const specs: Record<string, ActionSpec> = {
    submit: {
      label: 'Submit for review',
      title: `Submit the ${month} pack for review?`,
      description: 'It moves to review. Commentary can still be edited until the pack is issued.',
      confirmLabel: 'Submit for review',
      variant: 'primary',
      run: async () => {
        finished(await reportsApi.submitPack(pack.id), `The ${month} pack was submitted for review.`)
        return { message: `The ${month} pack was submitted for review.` }
      },
    },
    issue: {
      label: 'Issue pack',
      title: `Issue the ${month} pack?`,
      description: 'Issuing records the ledger fingerprint and freezes the pack and its commentary. It is recorded under your name.',
      confirmLabel: 'Issue pack',
      variant: 'primary',
      run: async () => {
        finished(await reportsApi.issuePack(pack.id), `The ${month} pack was issued.`)
        return { message: `The ${month} pack was issued.` }
      },
    },
    return: {
      label: 'Return pack',
      title: `Return the ${month} pack?`,
      description: 'The preparer sees your reason. A returned pack is final: a new pack for the month can then be created.',
      confirmLabel: 'Return pack',
      fields: [{ key: 'reason', label: 'Reason', type: 'textarea', required: true, min: 5, max: 500 }],
      run: async (values) => {
        finished(await reportsApi.returnPack(pack.id, values.reason ?? ''), `The ${month} pack was returned.`)
        return { message: `The ${month} pack was returned.` }
      },
    },
  }

  let workflowNote: ReactNode = null
  if (pack.status === 'in_review' && !allowed.includes('issue') && !allowed.includes('return')) {
    workflowNote = own ? (
      <Note testId="sod-note">You prepared this pack, so a different user must issue or return it (segregation of duties).</Note>
    ) : (
      <p className="meta">Waiting for a user who may issue or return it.</p>
    )
  } else if (pack.status === 'issued') {
    workflowNote = <p className="meta">This pack is issued and final. Its commentary is frozen.</p>
  } else if (pack.status === 'returned') {
    workflowNote = <p className="meta">This pack was returned and is final. A new pack for the month can be created.</p>
  }

  return (
    <div className="space-y-4">
      <style>{PRINT_CSS}</style>
      <ResultNotice result={notice} />
      {pack.ledger_change.changed ? (
        <Note testId="ledger-change-warning">{pack.ledger_change.message ?? `The ledger has changed since this pack was issued (${pack.ledger_change.entries_added} entries).`}</Note>
      ) : null}
      <DetailList>
        <Field term="Status">
          <PackStatusChip status={pack.status} />
        </Field>
        <Field term="Period">
          {month} ({pack.date_from} to {pack.date_to}), {formatFiscalYear(pack.fiscal_year, company.fiscal_year_start_month)}
        </Field>
        <Field term="Prepared by">{pack.prepared_by ? `${pack.prepared_by.full_name}${pack.prepared_at ? `, ${formatTimestamp(pack.prepared_at)}` : ''}` : '-'}</Field>
        {pack.submitted_by ? <Field term="Submitted by">{`${pack.submitted_by.full_name}${pack.submitted_at ? `, ${formatTimestamp(pack.submitted_at)}` : ''}`}</Field> : null}
        {pack.issued_by ? <Field term="Issued by">{`${pack.issued_by.full_name}${pack.issued_at ? `, ${formatTimestamp(pack.issued_at)}` : ''}`}</Field> : null}
        {pack.returned_by ? (
          <Field term="Returned by">
            {`${pack.returned_by.full_name}${pack.returned_at ? `, ${formatTimestamp(pack.returned_at)}` : ''}`}
            {pack.return_reason ? <span className="meta block font-normal">Reason: {pack.return_reason}</span> : null}
          </Field>
        ) : null}
        <Field term="Ledger fingerprint now">
          <span className="code" data-testid="ledger-fingerprint">
            {pack.ledger_fingerprint}
          </span>
        </Field>
        {pack.issued_fingerprint ? (
          <Field term="Ledger fingerprint when issued">
            <span className="code" data-testid="issued-fingerprint">
              {pack.issued_fingerprint}
            </span>
          </Field>
        ) : null}
      </DetailList>
      <p className="meta">The fingerprint is the count, the highest entry number and the total debits of the entity&apos;s ledger entries up to the pack date. It stores no balances.</p>
      <IntegrityBanner integrity={pack.integrity} currency={pack.currency_code} />
      <HonestyNotes labels={pack.labels} extra={[PRINT_STATEMENT]} />
      <div data-no-print className="space-y-2">
        {workflowNote}
        <ActionBar allowed={allowed} order={PACK_ACTION_ORDER} specs={specs} onDone={() => undefined} emptyText="">
          {allowed.includes('export') ? <ExportLink href={packExportUrl(pack.id)} label="Export ZIP of CSVs" testId="export-zip" /> : null}
          <button type="button" className="btn-secondary" onClick={() => window.print()}>
            Print / save as PDF
          </button>
        </ActionBar>
      </div>
      {pack.section_order.map((code) => {
        const section = pack.sections[code]
        if (!section) return null
        return (
          <section key={code} aria-labelledby={`pack-${code}`} className="space-y-3 border-t border-line pt-4" data-testid={`pack-section-${code}`}>
            <h2 id={`pack-${code}`}>{section.title}</h2>
            {section.note && section.data !== null && section.data !== undefined ? <p className="meta">{section.note}</p> : null}
            <SectionBody pack={pack} section={section} />
            <Commentary key={`${code}-${section.comments.map((comment) => comment.id).join(',')}`} pack={pack} section={section} editable={allowed.includes('comment')} onSaved={finished} />
            {allowed.includes('comment') ? <p className="meta" data-no-print>{PACK_SECTION_NOTE}</p> : null}
          </section>
        )
      })}
    </div>
  )
}

export function ManagementAccountPackPage() {
  const params = useParams()
  const company = useCompany()
  const location = useLocation()
  const id = Number(params.id)
  const resource = useResource(`pack:${id}`, (signal) => reportsApi.pack(id, signal))
  const notice = (location.state as { notice?: string } | null)?.notice
  return (
    <RequirePermission permission={P_READ} what="management accounts">
      <ResourceView resource={resource} what="the management accounts pack" rows={8}>
        {(pack) =>
          pack.company_id !== company.id ? (
            <>
              <PageHeader title="Management accounts" />
              <EmptyState title={`This pack belongs to ${pack.company_code}`}>It is not shown under {company.code}.</EmptyState>
              <p className="mt-3">
                <Link to={entityLink(pack.company_code, `/reports/management-accounts/${pack.id}`)}>Switch to {pack.company_code} to open this pack</Link>
              </p>
            </>
          ) : (
            <>
              <PageHeader title={`Management accounts, ${monthLabel(pack.period)}`}>
                {company.legal_name}. <Link to={entityLink(company.code, '/reports/management-accounts')}>All packs</Link>
              </PageHeader>
              {notice ? <ResultNotice result={{ tone: 'ok', message: notice }} /> : null}
              <PackBody initial={pack} />
            </>
          )
        }
      </ResourceView>
    </RequirePermission>
  )
}
