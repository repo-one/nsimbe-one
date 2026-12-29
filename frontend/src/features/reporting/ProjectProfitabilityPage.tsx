import type { ReactNode } from 'react'
import { Link } from 'react-router'
import { EmptyState, ResourceView } from '../../components/DataState'
import { AlertIcon, CheckIcon } from '../../components/icons'
import { PageHeader } from '../../components/PageHeader'
import { RequirePermission } from '../../components/RequirePermission'
import { useAnnouncement } from '../../hooks/useAnnouncer'
import { useResource } from '../../hooks/useResource'
import { formatDate, plural } from '../../services/format'
import { exportUrl, reportsApi } from '../../services/reportsApi'
import type { ProjectProfitability, ProjectProfitabilityRow } from '../../types/reporting'
import { Chip, Figure } from '../bank/bankUi'
import { useCompany, useDocLink } from '../documents/documentCommon'
import { DateInput } from '../treasury/treasuryUi'
import { FIGURE_KIND, FIGURE_LABEL, PROJECT_STATUS_LABEL } from '../projects/projectsCommon'
import { P_PROJECTS, useDefaultRange, useUrlDate } from './reportingCommon'
import { Controls, ExportLink, HonestyNotes, Money } from './reportingUi'

/** The scenario-F figure keys that are work-in-progress arithmetic: shown under the illustrative label, never mixed with posted figures. */
const WIP_KEYS = ['percent_complete_cost_to_cost_pct', 'earned_revenue_to_date_minor', 'earned_margin_to_date_minor', 'billed_to_date_minor', 'contract_asset_under_billed_minor', 'onerous_contract_provision_minor'] as const
const WIP_SET = new Set<string>(WIP_KEYS)

/** The 24 figure keys in the order the Day 6 summary uses, minus the WIP ones. */
const LEDGER_KEYS = (Object.keys(FIGURE_KIND) as (keyof typeof FIGURE_KIND)[]).filter((key) => !WIP_SET.has(key))

const BREAKDOWN_LABEL: Record<string, string> = {
  materials: 'Materials',
  subcontract: 'Subcontract',
  labour: 'Labour',
  plant_and_preliminaries: 'Plant and preliminaries',
  other: 'Other',
  contingency: 'Contingency',
}

const EXTRA_LABEL: Record<string, string> = {
  current_budget_minor: 'Current budget (with approved variations)',
  actual_plus_committed_over_current_budget_minor: 'Actual plus committed, against the current budget',
}

function FigureValue({ item, figure, currency }: { item: ProjectProfitabilityRow; figure: string; currency: string }) {
  const value = item.figures[figure]
  const testId = `rp-${item.project_code}-${figure}`
  const kind = FIGURE_KIND[figure as keyof typeof FIGURE_KIND] ?? 'money'
  if (value === null || value === undefined) {
    return (
      <span data-testid={testId}>
        Not defined
        {item.reasons[figure] ? <span className="meta block font-normal">{item.reasons[figure]}</span> : null}
      </span>
    )
  }
  if (kind === 'flag') {
    return (
      <span data-testid={testId} data-value={String(value)}>
        {value ? 'Overrun: actual plus committed is over the original budget' : 'Within the original budget'}
      </span>
    )
  }
  if (kind === 'pct') return <span className="num" data-testid={testId}>{`${String(value)}%`}</span>
  if (kind === 'pp') return <span className="num" data-testid={testId}>{`${String(value)} percentage points`}</span>
  return <Money minor={Number(value)} code={currency} testId={testId} />
}

function Block({ title, note, children, footer, testId }: { title: string; note?: ReactNode; children: ReactNode; footer?: ReactNode; testId?: string }) {
  return (
    <section aria-label={title} className="panel p-3" data-testid={testId}>
      <h3 className="text-base font-semibold">{title}</h3>
      {note ? <p className="meta mt-1">{note}</p> : null}
      <dl className="mt-2">{children}</dl>
      {footer}
    </section>
  )
}

function ProjectSection({ item, currency }: { item: ProjectProfitabilityRow; currency: string }) {
  const link = useDocLink()
  const tie = item.tie_out
  return (
    <section aria-labelledby={`project-${item.project_id}`} className="space-y-3" data-testid={`project-${item.project_code}`}>
      <div className="flex flex-wrap items-center gap-3">
        <h2 id={`project-${item.project_id}`}>
          <Link to={link(item.link)} className="code max-md:inline-flex max-md:min-h-11 max-md:items-center" data-testid={`project-link-${item.project_code}`}>
            {item.project_code}
          </Link>{' '}
          {item.project_name}
        </h2>
        <Chip label={PROJECT_STATUS_LABEL[item.status] ?? item.status} tone={item.status === 'active' ? 'ok' : item.status === 'on_hold' ? 'proposed' : 'closed'} />
      </div>
      {item.flags.length > 0 ? (
        <ul className="list-inside list-disc text-sm" aria-label={`Flags for ${item.project_code}`}>
          {item.flags.map((flag) => (
            <li key={flag}>{flag}</li>
          ))}
        </ul>
      ) : null}
      <div className="grid gap-3 lg:grid-cols-2">
        <Block title="Cost, commitments and forecast" note="Actual cost is posted to the ledger. Open commitments are approved orders that are not in the ledger, shown beside actual cost and never inside it.">
          {[...LEDGER_KEYS, ...Object.keys(EXTRA_LABEL).filter((key) => key in item.figures)].map((key) => (
            <Figure key={key} term={FIGURE_LABEL[key as keyof typeof FIGURE_LABEL] ?? EXTRA_LABEL[key] ?? key}>
              <FigureValue item={item} figure={key} currency={currency} />
            </Figure>
          ))}
        </Block>
        <div className="space-y-3">
          <Block title="Actual cost by category" testId={`breakdown-actual-${item.project_code}`}>
            {Object.entries(item.actual_cost_breakdown).map(([category, minor]) => (
              <Figure key={category} term={BREAKDOWN_LABEL[category] ?? category}>
                <Money minor={minor} code={currency} testId={`rp-${item.project_code}-actual_cost_breakdown-${category}`} />
              </Figure>
            ))}
          </Block>
          <Block title="Open commitments by category" testId={`breakdown-committed-${item.project_code}`}>
            {Object.entries(item.open_commitments_breakdown).map(([category, minor]) => (
              <Figure key={category} term={BREAKDOWN_LABEL[category] ?? category}>
                <Money minor={minor} code={currency} testId={`rp-${item.project_code}-open_commitments_breakdown-${category}`} />
              </Figure>
            ))}
          </Block>
          <Block
            title="Work in progress (illustrative)"
            note={item.wip.label}
            testId={`wip-${item.project_code}`}
            footer={
              <>
                {item.wip.revenue_method ? <p className="meta mt-2">{item.wip.revenue_method}</p> : null}
                {item.wip.not_posted ? <p className="meta mt-1">{item.wip.not_posted}</p> : null}
              </>
            }
          >
            {WIP_KEYS.map((key) => (
              <Figure key={key} term={FIGURE_LABEL[key]}>
                <FigureValue item={item} figure={key} currency={currency} />
              </Figure>
            ))}
          </Block>
          <Block title="Pre-ledger take-on" note={item.take_on.label} testId={`take-on-${item.project_code}`}>
            <Figure term="Actual cost brought forward">
              <Money minor={item.take_on.actual_cost_minor} code={currency} testId={`rp-${item.project_code}-take_on-actual_cost`} />
            </Figure>
            <Figure term="Billed brought forward">
              <Money minor={item.take_on.billed_minor} code={currency} testId={`rp-${item.project_code}-take_on-billed`} />
            </Figure>
          </Block>
          <Block title="Ledger tie-out" note="Posted cost and revenue in the ledger against the Day 6 project figures." testId={`tie-out-${item.project_code}`}>
            <Figure term="Posted actual cost (ledger)">
              <Money minor={tie.posted_actual_cost_minor} code={currency} />
            </Figure>
            <Figure term="Project actual cost from the ledger side">
              <Money minor={tie.day6_ledger_cost_minor} code={currency} />
            </Figure>
            <Figure term="Cost difference">
              <Money minor={tie.cost_difference_minor} code={currency} />
            </Figure>
            <Figure term="Posted revenue (ledger)">
              <Money minor={tie.posted_revenue_minor} code={currency} />
            </Figure>
            <Figure term="Project revenue from the ledger side">
              <Money minor={tie.day6_ledger_revenue_minor} code={currency} />
            </Figure>
            <Figure term="Revenue difference">
              <Money minor={tie.revenue_difference_minor} code={currency} />
            </Figure>
            <Figure term="Result">
              <span data-testid={`rp-${item.project_code}-tie_out-agrees`}>{tie.agrees ? 'Agrees' : 'Does not agree'}</span>
            </Figure>
          </Block>
        </div>
      </div>
    </section>
  )
}

function Report({ data, asAt }: { data: ProjectProfitability; asAt: string }) {
  const company = useCompany()
  const disagree = data.items.filter((item) => !item.tie_out.agrees).length
  return (
    <div className="space-y-4">
      <p className="meta">
        Project profitability of {company.legal_name} as at {formatDate(data.as_at)}: {plural(data.total, 'project')}. Every amount is in {data.currency_code}, the functional currency of this entity. Negative amounts are in brackets.
      </p>
      <p
        data-testid="tie-out-summary"
        role={data.tie_out_agrees ? undefined : 'alert'}
        className={`flex items-center gap-2 rounded-md border p-3 font-semibold ${data.tie_out_agrees ? 'border-ok-700 bg-ok-50 text-ok-700' : 'border-danger-700 bg-danger-50 text-danger-700'}`}
      >
        {data.tie_out_agrees ? <CheckIcon className="size-5" /> : <AlertIcon className="size-5" />}
        {data.tie_out_agrees ? 'Ledger tie-out agrees for every project.' : `Ledger tie-out does not agree for ${plural(disagree, 'project')}.`}
      </p>
      <HonestyNotes labels={Object.values(data.labels)} policies={data.honesty} extra={data.notes} />
      {data.allowed_actions?.includes('export') ? (
        <div className="flex flex-wrap gap-2">
          <ExportLink href={exportUrl('project-profitability', company.id, { as_at: asAt })} label="Export project profitability (CSV)" testId="export-csv" />
        </div>
      ) : null}
      {data.total === 0 ? (
        <EmptyState title="No projects in this entity">Projects of {company.legal_name} appear here with their cost, commitments, forecast and margin.</EmptyState>
      ) : (
        data.items.map((item) => <ProjectSection key={item.project_id} item={item} currency={data.currency_code} />)
      )}
    </div>
  )
}

function ProjectsBody() {
  const company = useCompany()
  const range = useDefaultRange()
  const asAt = useUrlDate('as_at', range.to)
  const resource = useResource(`project-profitability:${company.id}:${asAt.valid}`, (signal) => reportsApi.projectProfitability(company.id, asAt.valid, signal))
  useAnnouncement(resource.data ? `Project profitability as at ${formatDate(asAt.valid)}: ${plural(resource.data.total, 'project')}.` : null)
  return (
    <div className="space-y-4">
      <Controls label="Project profitability selection">
        <DateInput label="As at" field={asAt} />
      </Controls>
      <ResourceView resource={resource} what="project profitability" rows={8}>
        {(data) => <Report data={data} asAt={asAt.valid} />}
      </ResourceView>
    </div>
  )
}

export function ProjectProfitabilityPage() {
  return (
    <>
      <PageHeader title="Project profitability">One section per project: posted cost against commitments, forecast margin and the ledger tie-out. Project figures are the Day 6 project finance figures, not a second calculation.</PageHeader>
      <RequirePermission permission={P_PROJECTS} what="project profitability">
        <ProjectsBody />
      </RequirePermission>
    </>
  )
}
