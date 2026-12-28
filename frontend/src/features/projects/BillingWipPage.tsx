import { useEffect, useId, useState, type FormEvent } from 'react'
import { useLocation } from 'react-router'
import { PageHeader } from '../../components/PageHeader'
import { EmptyState, ResourceView } from '../../components/DataState'
import { RequirePermission } from '../../components/RequirePermission'
import { useCan } from '../../app/permissions'
import { useResource } from '../../hooks/useResource'
import { api } from '../../services/api'
import { formatDate } from '../../services/format'
import { projectsApi } from '../../services/projectsApi'
import type { FinancialPeriod } from '../../types/api'
import type { Billing, BillingLine, ProjectFinance, RevenueLine, WipValuation } from '../../types/projects'
import { Figure, type RowColumn } from '../bank/bankUi'
import { useCompany, useDocLink } from '../documents/documentCommon'
import { Amount, GuardedLink, StatusBadge } from '../documents/DocumentUi'
import { ErrorSummary, FormActions, FormField } from '../documents/FormKit'
import { summaryItems, useSubmission } from '../documents/formState'
import { useMoneyText } from '../treasury/treasuryCommon'
import { DateInput } from '../treasury/treasuryUi'
import { NOT_POSTED_STATEMENT, POC_STATEMENT, TAKE_ON_LABEL, reportingCurrencyStatement, useAsAt, useProject } from './projectsCommon'
import { positionWords } from './projectsMath'
import { JournalRef, Pct, ProjectLink, RecordActions, Statement, WorkflowMeta, NoticeLine, RowList } from './projectsUi'
import { useNotice } from './useNotice'

function BillingLinesTable({ billing }: { billing: Billing }) {
  const link = useDocLink()
  const code = billing.currency_code
  const columns: RowColumn<BillingLine>[] = [
    {
      key: 'source',
      header: 'Source',
      rowHeader: true,
      cell: (row) =>
        row.source === 'take_on' || row.invoice_id === null ? (
          <span data-testid="billing-take-on-line">
            {TAKE_ON_LABEL}
            {row.take_on_id !== null ? (
              <>
                {' '}
                <ProjectLink to={`/projects/${billing.project_id}/budget`} hash={`take-on-${row.take_on_id}`}>View the take-on record</ProjectLink>
              </>
            ) : null}
          </span>
        ) : (
          <GuardedLink permission="ar.read" to={link(`/ar/invoices/${row.invoice_id}`)} className="code">
            {row.invoice_number}
          </GuardedLink>
        ),
    },
    { key: 'date', header: 'Date', cell: (row) => <span className="num whitespace-nowrap">{formatDate(row.invoice_date)}</span> },
    { key: 'customer', header: 'Customer', cell: (row) => row.customer_code ?? <span className="meta">None</span> },
    { key: 'reference', header: 'Reference', cell: (row) => row.reference ?? <span className="meta">None</span> },
    { key: 'amount', header: 'Billed', align: 'right', cell: (row) => <Amount minor={row.amount_minor} code={code} /> },
  ]
  return <RowList label="Billing lines" rows={billing.lines} columns={columns} rowKey={(row) => `${row.source}:${row.invoice_id ?? row.take_on_id}:${row.amount_minor}`} testId="billing-lines" />
}

/** The ledger lines behind the "Revenue posted in the ledger" figure; the Summary links here (#ledger-revenue-lines). */
export const LEDGER_REVENUE_ANCHOR = 'ledger-revenue-lines'

function RevenueLinesSection({ billing }: { billing: Billing }) {
  const code = billing.currency_code
  const total = billing.revenue_lines.reduce((sum, line) => sum + line.amount_minor, 0)
  const columns: RowColumn<RevenueLine>[] = [
    { key: 'date', header: 'GL date', rowHeader: true, cell: (row) => <span className="num whitespace-nowrap">{formatDate(row.gl_date)}</span> },
    { key: 'journal', header: 'Journal', cell: (row) => <JournalRef id={row.journal_id} number={row.journal_number} /> },
    { key: 'line', header: 'Line', cell: (row) => <span className="num">{row.line_number}</span> },
    {
      key: 'account',
      header: 'Account',
      cell: (row) => (
        <>
          <span className="code">{row.account_code}</span> {row.account_name}
        </>
      ),
    },
    { key: 'description', header: 'Description', cell: (row) => row.description ?? <span className="meta">None</span> },
    { key: 'amount', header: 'Revenue (credit less debit)', align: 'right', cell: (row) => <Amount minor={row.amount_minor} code={code} /> },
  ]
  return (
    <section id={LEDGER_REVENUE_ANCHOR} aria-labelledby="ledger-revenue-heading" className="space-y-2" data-testid="ledger-revenue-lines">
      <h3 id="ledger-revenue-heading">Ledger lines behind the revenue posted</h3>
      {billing.revenue_lines.length === 0 ? (
        <EmptyState title={`No revenue posted to the ledger for this project at ${formatDate(billing.as_at)}`}>Revenue lines of account 4000 that carry this project appear here.</EmptyState>
      ) : (
        <>
          <RowList label="Revenue ledger lines" rows={billing.revenue_lines} columns={columns} rowKey={(row) => `${row.journal_id}:${row.line_number}`} testId="revenue-lines" />
          <dl aria-label="Revenue lines total" className="panel p-4">
            <Figure term="Total of these lines" testId="revenue-lines-total" strong>
              <Amount minor={total} code={code} />
            </Figure>
          </dl>
        </>
      )}
    </section>
  )
}

function BillingSection({ asAt }: { asAt: string }) {
  const project = useProject()
  const company = useCompany()
  const billing = useResource(`pf-billing:${company.id}:${project.id}:${asAt}`, (signal) => projectsApi.billing(project.id, asAt, signal))
  const { hash } = useLocation()
  const loaded = billing.status === 'success'
  useEffect(() => {
    if (loaded && hash === `#${LEDGER_REVENUE_ANCHOR}`) document.getElementById(LEDGER_REVENUE_ANCHOR)?.scrollIntoView?.()
  }, [loaded, hash])
  const finance = useResource(`pf-billing-finance:${company.id}:${project.id}:${asAt}`, (signal) => projectsApi.finance(project.id, asAt, signal))
  return (
    <section aria-labelledby="billing-heading" className="space-y-3">
      <h2 id="billing-heading">Billing and contract position</h2>
      <ResourceView resource={billing} what="billing" rows={4}>
        {(data) => (
          <div className="space-y-3">
            <p className="meta">
              As at {formatDate(data.as_at)}. {reportingCurrencyStatement(data.currency_code)} {data.note}
            </p>
            <dl aria-label="Billing totals" className="panel p-4">
              <Figure term="Billed to date" testId="billed-total" strong>
                <Amount minor={data.billed_minor} code={data.currency_code} />
              </Figure>
              <Figure term="Brought forward at go-live" testId="billed-take-on">
                <Amount minor={data.take_on_billed_minor} code={data.currency_code} />
              </Figure>
              <Figure term="Approved customer invoices" testId="billed-invoiced">
                <Amount minor={data.invoiced_minor} code={data.currency_code} />
              </Figure>
              <Figure term="Revenue posted in the ledger (4000), shown separately" testId="billed-ledger-revenue">
                <Amount minor={data.ledger_revenue_minor} code={data.currency_code} />
              </Figure>
            </dl>
            <RevenueLinesSection billing={data} />
            {data.take_on_billed_minor > 0 ? <Statement>{TAKE_ON_LABEL}: the billing brought forward is a sub-ledger record, not a ledger entry.</Statement> : null}
            {data.lines.length === 0 ? <EmptyState title="Nothing billed yet">Approved customer invoices that carry this project appear here.</EmptyState> : <BillingLinesTable billing={data} />}
          </div>
        )}
      </ResourceView>
      <ResourceView resource={finance} what="the contract position" rows={3}>
        {(data) => <ContractPosition data={data} />}
      </ResourceView>
    </section>
  )
}

function ContractPosition({ data }: { data: ProjectFinance }) {
  const text = useMoneyText()
  const f = data.figures
  const code = data.currency_code
  return (
    <div className="space-y-2">
      <dl aria-label="Contract position" className="panel p-4">
        <Figure term="% complete (cost-to-cost)" testId="bw-percent-complete">
          <Pct value={f.percent_complete_cost_to_cost_pct} reason={data.reasons.percent_complete_cost_to_cost_pct} />
        </Figure>
        <Figure term="Earned revenue to date" testId="bw-earned">
          {f.earned_revenue_to_date_minor === null ? 'Not defined' : <Amount minor={f.earned_revenue_to_date_minor} code={code} />}
        </Figure>
        <Figure term="Billed to date" testId="bw-billed">
          <Amount minor={f.billed_to_date_minor} code={code} />
        </Figure>
        <Figure term="Contract position (earned less billed)" testId="bw-position" strong>
          {f.contract_asset_under_billed_minor === null ? (
            <span>Not defined{data.reasons.contract_asset_under_billed_minor ? <span className="meta block font-normal">{data.reasons.contract_asset_under_billed_minor}</span> : null}</span>
          ) : (
            positionWords(f.contract_asset_under_billed_minor, (minor) => text(minor, code))
          )}
        </Figure>
      </dl>
      <Statement testId="poc-statement">{POC_STATEMENT}</Statement>
    </div>
  )
}

// ---- WIP valuations ---------------------------------------------------------------------------------------------

function WipPrepareForm({ onDone }: { onDone: (message: string) => void }) {
  const base = useId()
  const company = useCompany()
  const project = useProject()
  const submission = useSubmission()
  const [periodId, setPeriodId] = useState('')
  const [error, setError] = useState<string | undefined>()
  const periods = useResource(`wip-periods:${company.id}`, (signal) => api.financialPeriods(company.id, undefined, signal))
  const valued = (list: FinancialPeriod[]) => list.filter((period) => period.status !== 'future').sort((a, b) => b.start_date.localeCompare(a.start_date))

  async function save(event: FormEvent) {
    event.preventDefault()
    if (periodId === '') {
      setError('Choose the period to value.')
      submission.stop()
      return
    }
    setError(undefined)
    await submission.run(
      async () => {
        await projectsApi.prepareWip(project.id, { period_id: Number(periodId) })
        onDone('The valuation was prepared and now waits for approval. Nothing was posted.')
      },
      { codeToField: { wip_exists: 'period', period_not_valued: 'period', wip_not_computable: 'period' } },
    )
  }
  const shown = error ?? submission.problem?.fields.period
  const items = summaryItems([{ key: 'period', label: 'Period', id: `${base}-period` }], submission.tried && shown ? { period: shown } : {}, submission.problem?.message ?? null)
  return (
    <ResourceView resource={periods} what="periods" rows={2}>
      {(list) => (
        <form onSubmit={save} noValidate className="panel space-y-3 p-4">
          <h3 className="text-base font-semibold">Prepare a valuation</h3>
          <ErrorSummary items={items} attempt={submission.attempt} />
          <FormField id={`${base}-period`} label="Period" required hint="The valuation uses the figures at the end of the period. A period that has not started cannot be valued." error={submission.tried ? shown : undefined}>
            {(props) => (
              <select {...props} className="field w-64" value={periodId} onChange={(event) => setPeriodId(event.target.value)}>
                <option value="">Choose a period</option>
                {valued(list).map((period) => (
                  <option key={period.id} value={period.id}>
                    {period.name}
                  </option>
                ))}
              </select>
            )}
          </FormField>
          <FormActions busy={submission.busy} saveLabel="Prepare valuation" />
        </form>
      )}
    </ResourceView>
  )
}

function WipCard({ wip, onDone }: { wip: WipValuation; onDone: (message: string) => void }) {
  const text = useMoneyText()
  const code = wip.currency_code
  return (
    <article className="panel space-y-3 p-4 max-md:p-3" aria-label={`Valuation for ${wip.period_name}`} data-testid={`wip-${wip.id}`}>
      <div className="flex flex-wrap items-center gap-3">
        <h3 className="text-base font-semibold">
          {wip.period_name}, valued at {formatDate(wip.valuation_date)}
        </h3>
        <StatusBadge status={wip.status} />
      </div>
      <dl aria-label={`Valuation figures for ${wip.period_name}`}>
        <Figure term="Revised contract value">
          <Amount minor={wip.contract_value_minor} code={code} />
        </Figure>
        <Figure term="Actual cost">
          <Amount minor={wip.actual_minor} code={code} />
        </Figure>
        <Figure term="Estimate at completion">
          <Amount minor={wip.eac_minor} code={code} />
        </Figure>
        <Figure term="% complete (cost-to-cost)">
          {wip.percent_complete === null ? (
            <span data-testid={`wip-percent-${wip.id}`}>
              -<span className="meta block font-normal">Not defined: the estimate at completion is 0.</span>
            </span>
          ) : (
            <Pct value={wip.percent_complete} />
          )}
        </Figure>
        <Figure term="Earned revenue">
          <Amount minor={wip.earned_revenue_minor} code={code} />
        </Figure>
        <Figure term="Billed">
          <Amount minor={wip.billed_minor} code={code} />
        </Figure>
        <Figure term="Contract position" testId={`wip-position-${wip.id}`} strong>
          {positionWords(wip.contract_position_minor, (minor) => text(minor, code))}
        </Figure>
        <Figure term="Onerous-contract provision (not posted)">
          <Amount minor={wip.onerous_provision_minor} code={code} />
        </Figure>
      </dl>
      <p className="meta">Not posted: no work-in-progress journal exists for this valuation.</p>
      <WorkflowMeta record={wip} />
      <RecordActions
        noun={`valuation for ${wip.period_name}`}
        status={wip.status}
        allowed={wip.allowed_actions}
        preparedBy={wip.prepared_by}
        onApprove={() => projectsApi.approveWip(wip.id)}
        onReject={(reason) => projectsApi.rejectWip(wip.id, reason)}
        onDone={onDone}
      />
    </article>
  )
}

function WipSection() {
  const company = useCompany()
  const project = useProject()
  const can = useCan()
  const notice = useNotice()
  const resource = useResource(`pf-wip:${company.id}:${project.id}`, (signal) => projectsApi.wipList(company.id, undefined, signal))
  const [preparing, setPreparing] = useState(false)
  const done = (message: string) => {
    notice.show(message)
    setPreparing(false)
    resource.retry()
  }
  return (
    <section aria-labelledby="wip-heading" className="space-y-3">
      <h2 id="wip-heading">Work-in-progress valuations</h2>
      <Statement testId="wip-not-posted">{NOT_POSTED_STATEMENT}</Statement>
      <NoticeLine notice={notice} />
      {can('projects.wip.prepare') ? (
        <div className="space-y-3">
          {preparing ? null : (
            <p>
              <button type="button" className="btn-primary" onClick={() => setPreparing(true)}>
                Prepare a valuation
              </button>
            </p>
          )}
          {preparing ? <WipPrepareForm onDone={done} /> : null}
        </div>
      ) : null}
      <ResourceView resource={resource} what="valuations" rows={3}>
        {(page) => {
          const items = page.items.filter((wip) => wip.project_id === project.id)
          return items.length === 0 ? (
            <EmptyState title="No valuations yet">A valuation stores the revenue figures of this project at the end of a period, so it can be approved and kept.</EmptyState>
          ) : (
            <div className="space-y-3">
              {items.map((wip) => (
                <WipCard key={wip.id} wip={wip} onDone={done} />
              ))}
            </div>
          )
        }}
      </ResourceView>
    </section>
  )
}

export function BillingWipPage() {
  const project = useProject()
  const asAt = useAsAt()
  return (
    <>
      <PageHeader title={`${project.label}: Billing and WIP`}>What has been billed, how much revenue the work has earned, the contract position and the stored work-in-progress valuations.</PageHeader>
      <RequirePermission permission="projects.finance.read" what="project billing">
        <div className="space-y-6">
          <DateInput label="As at" field={asAt} />
          <BillingSection asAt={asAt.valid} />
          <WipSection />
        </div>
      </RequirePermission>
    </>
  )
}
