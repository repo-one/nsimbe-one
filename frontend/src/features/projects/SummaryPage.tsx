import type { ReactNode } from 'react'
import { Link } from 'react-router'
import { RequirePermission } from '../../components/RequirePermission'
import { PageHeader } from '../../components/PageHeader'
import { ResourceView } from '../../components/DataState'
import { AlertIcon, CheckIcon } from '../../components/icons'
import { useResource } from '../../hooks/useResource'
import { formatDate } from '../../services/format'
import { projectsApi } from '../../services/projectsApi'
import type { BudgetCategory, CostCategory, ProjectFigureKey, ProjectFinance } from '../../types/projects'
import { Figure } from '../bank/bankUi'
import { useCompany, useDocLink } from '../documents/documentCommon'
import { Amount, GuardedLink } from '../documents/DocumentUi'
import { useMoneyText } from '../treasury/treasuryCommon'
import { DateInput } from '../treasury/treasuryUi'
import {
  COMMITTED_STATEMENT,
  FIGURE_KIND,
  FIGURE_LABEL,
  NOT_POSTED_STATEMENT,
  POC_STATEMENT,
  reportingCurrencyStatement,
  TAKE_ON_LABEL,
  useAsAt,
  useProject,
} from './projectsCommon'
import { CATEGORY_LABEL, COST_CATEGORY_ORDER, BUDGET_CATEGORY_ORDER, positionWords, varianceWords } from './projectsMath'
import { Pct, Statement } from './projectsUi'

/** One of the 24 figures, with the stable test id `pf-<key>`. A figure the server could not compute says so and why. */
function F({ data, k, extra }: { data: ProjectFinance; k: ProjectFigureKey; extra?: ReactNode }) {
  const code = data.currency_code
  const text = useMoneyText()
  const value = data.figures[k]
  const reason = data.reasons[k]
  const kind = FIGURE_KIND[k]
  let shown: ReactNode
  if (kind === 'flag') {
    shown =
      value === true ? (
        <span className="inline-flex items-center gap-1">
          <AlertIcon className="size-4" />
          Yes: actual plus committed is over the original budget
        </span>
      ) : (
        <span className="inline-flex items-center gap-1">
          <CheckIcon className="size-4" />
          No: actual plus committed is within the original budget
        </span>
      )
  } else if (kind === 'pct' || kind === 'pp') {
    shown = <Pct value={value as string | null} reason={reason} unit={kind === 'pp' ? ' percentage points' : '%'} />
  } else if (value === null) {
    shown = (
      <span>
        Not defined{reason ? <span className="meta block font-normal">{reason}</span> : null}
      </span>
    )
  } else {
    shown = <Amount minor={value as number} code={code} />
  }
  let words: string | null = null
  if (k === 'actual_plus_committed_over_original_budget_minor' || k === 'forecast_overrun_vs_budget_minor') words = varianceWords(value as number, (minor) => text(minor, code))
  if (k === 'contract_asset_under_billed_minor' && typeof value === 'number') words = positionWords(value, (minor) => text(minor, code))
  return (
    <Figure term={FIGURE_LABEL[k]} testId={`pf-${k}`} strong={k === 'revised_forecast_margin_minor' || k === 'revised_estimated_total_cost_eac_minor'}>
      {shown}
      {words ? <span className="meta block text-right font-normal">{words}</span> : null}
      {extra}
    </Figure>
  )
}

function Breakdown({ label, testPrefix, amounts, categories, code, hideZero }: { label: string; testPrefix: string; amounts: Partial<Record<BudgetCategory, number>>; categories: readonly BudgetCategory[]; code: string; hideZero: (category: BudgetCategory) => boolean }) {
  const shown = categories.filter((category) => !(hideZero(category) && (amounts[category] ?? 0) === 0))
  if (shown.length === 0) return null
  return (
    <dl aria-label={label} className="ml-3 border-l border-line pl-3">
      {shown.map((category) => (
        <Figure key={category} term={CATEGORY_LABEL[category]} testId={`${testPrefix}-${category}`}>
          <Amount minor={amounts[category] ?? 0} code={code} />
        </Figure>
      ))}
    </dl>
  )
}

/** One chain step. It holds lists of figures (each its own `dl`) and breakdowns: no list sits inside another. */
function Step({ number, title, children, note }: { number: number; title: string; children: ReactNode; note?: ReactNode }) {
  return (
    <li>
      <section aria-labelledby={`step-${number}`} className="panel space-y-2 p-4 max-md:p-3">
        <h2 id={`step-${number}`}>{number}. {title}</h2>
        {children}
        {note}
      </section>
    </li>
  )
}

function Figures({ label, children }: { label: string; children: ReactNode }) {
  return <dl aria-label={label}>{children}</dl>
}

function SummaryFigures({ data }: { data: ProjectFinance }) {
  const link = useDocLink()
  const text = useMoneyText()
  const code = data.currency_code
  const costOrder: CostCategory[] = COST_CATEGORY_ORDER
  const pendingNote = 'A variation that is not approved is not counted here: it is shown on the Variations tab as "Not approved — not in the forecast".'
  return (
    <div className="space-y-4">
      <p className="meta">
        As at {formatDate(data.as_at)}. {reportingCurrencyStatement(code)}
      </p>
      {data.contracts.length > 0 ? (
        <p className="meta">
          Contract{data.contracts.length === 1 ? '' : 's'}:{' '}
          {data.contracts.map((contract, index) => (
            <span key={contract.contract_id}>
              {index > 0 ? ', ' : ''}
              <GuardedLink permission="contracts.read" to={link(`/treasury/contracts/${contract.contract_id}`)} className="code">
                {contract.contract_number}
              </GuardedLink>
            </span>
          ))}
        </p>
      ) : null}
      {data.flags.length > 0 ? (
        <ul className="space-y-2" aria-label="Notices about these figures" data-testid="project-flags">
          {data.flags.map((flag) => (
            <li key={flag}>
              <Statement tone="warn">{flag}</Statement>
            </li>
          ))}
        </ul>
      ) : null}
      <ol className="space-y-4" aria-label="Project profitability, from budget to forecast margin">
        <Step number={1} title="Budget">
          <Figures label="Budget">
            <F data={data} k="contract_value_minor" />
            <F data={data} k="original_budget_minor" />
            <F data={data} k="original_margin_minor" />
            <F data={data} k="original_margin_pct" />
            <Figure term="Current budget (original plus approved variations' cost change)" testId="pf-current_budget_minor">
              <Amount minor={data.current_budget_minor} code={code} />
            </Figure>
          </Figures>
        </Step>
        <Step number={2} title="Commitments" note={<Statement testId="committed-statement">{COMMITTED_STATEMENT}</Statement>}>
          <Figures label="Commitments">
            <F data={data} k="open_commitments_minor" />
          </Figures>
          <Breakdown label="Open commitments by category" testPrefix="pf-breakdown-commitments" amounts={data.open_commitments_breakdown} categories={costOrder} code={code} hideZero={() => true} />
        </Step>
        <Step number={3} title="Actual cost" note={data.actual_take_on_minor > 0 ? <Statement testId="take-on-statement">{TAKE_ON_LABEL}: part of actual cost to date was brought forward at go-live and is not a ledger entry.</Statement> : undefined}>
          <Figures label="Actual cost to date">
            <F data={data} k="actual_cost_to_date_minor" />
          </Figures>
          <Breakdown label="Actual cost by category" testPrefix="pf-breakdown-actual" amounts={data.actual_cost_breakdown} categories={costOrder} code={code} hideZero={(category) => category === 'other'} />
          <Figures label="Actual cost by origin, and against budget">
            <Figure term="Of which brought forward at go-live" testId="pf-actual-take-on">
              <Amount minor={data.actual_take_on_minor} code={code} />
            </Figure>
            <Figure term="Of which posted in the ledger" testId="pf-actual-ledger">
              <Amount minor={data.actual_ledger_minor} code={code} />
            </Figure>
            <F data={data} k="actual_plus_committed_minor" extra={<span className="meta block text-right font-normal">A labelled sum, not actual cost</span>} />
            <F data={data} k="actual_plus_committed_over_original_budget_minor" />
            <F data={data} k="overrun_flag" />
            {data.figures.actual_plus_committed_over_current_budget_minor !== undefined ? (
              <Figure term="Actual plus committed, against the current budget" testId="pf-actual_plus_committed_over_current_budget_minor">
                <Amount minor={data.figures.actual_plus_committed_over_current_budget_minor} code={code} />
                <span className="meta block text-right font-normal">{varianceWords(data.figures.actual_plus_committed_over_current_budget_minor, (minor) => text(minor, code))}</span>
              </Figure>
            ) : null}
          </Figures>
        </Step>
        <Step number={4} title="Revenue" note={<Statement testId="poc-statement">{POC_STATEMENT}</Statement>}>
          <Figures label="Revenue">
            <F data={data} k="billed_to_date_minor" />
            <Figure term="Of which brought forward at go-live" testId="pf-billed-take-on">
              <Amount minor={data.billed_take_on_minor} code={code} />
            </Figure>
            <Figure term="Of which invoiced in the ledger period" testId="pf-billed-invoiced">
              <Amount minor={data.billed_invoiced_minor} code={code} />
            </Figure>
            <F data={data} k="percent_complete_cost_to_cost_pct" />
            <F data={data} k="earned_revenue_to_date_minor" />
            <F data={data} k="earned_margin_to_date_minor" />
            <F data={data} k="contract_asset_under_billed_minor" />
            <Figure term="Revenue posted in the ledger (account 4000), shown separately" testId="pf-ledger-revenue">
              <Amount minor={data.ledger_revenue_minor} code={code} />
              <span className="block text-right font-normal">
                <Link to={`${link(`/projects/${data.project_id}/billing`, { as_at: data.as_at })}#ledger-revenue-lines`}>View the ledger lines behind this revenue</Link>
              </span>
            </Figure>
          </Figures>
        </Step>
        <Step number={5} title="Variations" note={<p className="meta">{pendingNote}</p>}>
          <Figures label="Variations">
            <Figure term="Revised contract value" testId="pf-contract-value-revised">
              <Amount minor={data.contract_value_revised_minor} code={code} />
            </Figure>
            <Figure term="Approved variations: revenue change" testId="pf-variation-revenue-change">
              <Amount minor={data.variation_revenue_change_minor} code={code} />
            </Figure>
            <Figure term="Approved variations: cost change in the current budget" testId="pf-variation-cost-change">
              <Amount minor={data.variation_cost_change_minor} code={code} />
            </Figure>
          </Figures>
        </Step>
        <Step number={6} title="Forecast margin" note={<Statement testId="not-posted-statement">{NOT_POSTED_STATEMENT}</Statement>}>
          <Figures label="Forecast to complete">
            <F data={data} k="uncommitted_estimate_to_complete_minor" />
          </Figures>
          <Breakdown label="Uncommitted estimate by category" testPrefix="pf-breakdown-uncommitted" amounts={data.uncommitted_breakdown} categories={BUDGET_CATEGORY_ORDER} code={code} hideZero={() => true} />
          <Figures label="Forecast margin">
            <F data={data} k="revised_estimated_total_cost_eac_minor" />
            <F data={data} k="cost_to_complete_etc_minor" />
            <F data={data} k="forecast_overrun_vs_budget_minor" />
            <F data={data} k="forecast_overrun_pct_of_budget_pct" />
            <F data={data} k="revised_forecast_margin_minor" />
            <F data={data} k="revised_margin_pct" />
            <F data={data} k="margin_erosion_minor" />
            <F data={data} k="margin_erosion_pp" />
            <F data={data} k="onerous_contract_provision_minor" />
          </Figures>
        </Step>
      </ol>
      <p className="meta" data-testid="forecast-source">
        {data.forecast_id !== null && data.forecast_date ? `Uncommitted estimate from the approved forecast dated ${formatDate(data.forecast_date)}.` : 'No approved forecast on or before this date: the uncommitted estimate is 0.'}
      </p>
      <p className="meta">
        Each figure can be traced: <Link to={link(`/projects/${data.project_id}/costs`)}>actual cost lines and journals</Link>, <Link to={link(`/projects/${data.project_id}/commitments`)}>purchase-order lines</Link>, <Link to={link(`/projects/${data.project_id}/billing`)}>billing</Link>, <Link to={link(`/projects/${data.project_id}/variations`)}>variations</Link>, <Link to={link(`/projects/${data.project_id}/forecasts`)}>forecasts</Link> and <Link to={link(`/projects/${data.project_id}/budget`)}>budget</Link>.
      </p>
    </div>
  )
}

function SummaryBody({ asAt }: { asAt: string }) {
  const project = useProject()
  const company = useCompany()
  const resource = useResource(`pf-summary:${company.id}:${project.id}:${asAt}`, (signal) => projectsApi.finance(project.id, asAt, signal))
  return (
    <ResourceView resource={resource} what="the project summary" rows={8}>
      {(data) => <SummaryFigures data={data} />}
    </ResourceView>
  )
}

export function SummaryPage() {
  const project = useProject()
  const asAt = useAsAt()
  return (
    <>
      <PageHeader title={`${project.label}: Summary`}>The profitability chain of the project, from budget through commitments, actual cost, revenue and variations to forecast margin.</PageHeader>
      <RequirePermission permission="projects.finance.read" what="project finance">
        <div className="space-y-4">
          <DateInput label="As at" field={asAt} />
          <SummaryBody asAt={asAt.valid} />
        </div>
      </RequirePermission>
    </>
  )
}
