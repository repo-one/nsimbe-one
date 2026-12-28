import { createContext, useContext } from 'react'
import { useSearchParams } from 'react-router'
import { isIsoDate } from '../../services/dates'
import type { ProjectFigureKey, WorkflowStatus } from '../../types/projects'
import { TODAY, useDateField, type DateField } from '../treasury/treasuryCommon'

/** The wording the reader must see on Project Finance screens (PART 8.5): the screens own it, the server does not have to send it. */
export const POC_STATEMENT =
  'Illustrative only, not a full IFRS 15 implementation. Cost-to-cost percentage of completion: % complete = actual cost to date divided by revised estimated total cost (EAC), capped at 100%. Earned revenue = revised contract value x % complete, rounded half up to the minor unit. No cost is excluded from progress: wasted cost and uninstalled materials are not modelled.'

export const COMMITTED_STATEMENT =
  'Committed cost is approved purchase-order value not yet invoiced. It is not in the ledger and is never part of actual cost. "Actual plus committed" is a labelled sum only.'

export const NOT_POSTED_STATEMENT =
  'The onerous-contract provision and the work-in-progress valuation are shown for information only. No journal is posted for them.'

/** The wording of a pending variation: it changes nothing until it is approved. */
export const NOT_APPROVED_LABEL = 'Not approved — not in the forecast'

export const TAKE_ON_LABEL = 'Brought forward at go-live (30 Sep 2026) — not posted to this ledger'

/** The label the server sends with a take-on, or the fixed wording when it sent none. */
export const takeOnLabel = (fromServer?: string | null): string => (fromServer && fromServer.trim() !== '' ? fromServer : TAKE_ON_LABEL)

export const CATEGORY_MAPPING_STATEMENT =
  'Cost categories are fixed by account code: materials 5100; subcontract 5200; labour 6000, 6010, 6020, 6100 and 6110; plant and preliminaries 6300, 6700 and 6800; other is every other cost of sales or expense account. Contingency exists in budgets and forecasts only.'

export const reportingCurrencyStatement = (code: string): string => `Every figure is in ${code}, the functional currency of this entity.`

export const STATUS_LABEL: Record<WorkflowStatus, string> = { pending_approval: 'Awaiting approval', approved: 'Approved', rejected: 'Rejected' }

export const PROJECT_STATUS_LABEL: Record<string, string> = { active: 'Active', completed: 'Completed', on_hold: 'On hold' }

/** How each of the 24 figures is shown. `pct` and `pp` are 2 dp text from the server. */
export type FigureKind = 'money' | 'pct' | 'pp' | 'flag'

export const FIGURE_KIND: Record<ProjectFigureKey, FigureKind> = {
  contract_value_minor: 'money',
  original_budget_minor: 'money',
  original_margin_minor: 'money',
  original_margin_pct: 'pct',
  actual_cost_to_date_minor: 'money',
  open_commitments_minor: 'money',
  actual_plus_committed_minor: 'money',
  actual_plus_committed_over_original_budget_minor: 'money',
  overrun_flag: 'flag',
  uncommitted_estimate_to_complete_minor: 'money',
  revised_estimated_total_cost_eac_minor: 'money',
  cost_to_complete_etc_minor: 'money',
  forecast_overrun_vs_budget_minor: 'money',
  forecast_overrun_pct_of_budget_pct: 'pct',
  revised_forecast_margin_minor: 'money',
  revised_margin_pct: 'pct',
  margin_erosion_minor: 'money',
  margin_erosion_pp: 'pp',
  onerous_contract_provision_minor: 'money',
  percent_complete_cost_to_cost_pct: 'pct',
  earned_revenue_to_date_minor: 'money',
  earned_margin_to_date_minor: 'money',
  billed_to_date_minor: 'money',
  contract_asset_under_billed_minor: 'money',
}

export const FIGURE_LABEL: Record<ProjectFigureKey, string> = {
  contract_value_minor: 'Contract value (original)',
  original_budget_minor: 'Original budget',
  original_margin_minor: 'Original margin',
  original_margin_pct: 'Original margin, % of contract value',
  actual_cost_to_date_minor: 'Actual cost to date',
  open_commitments_minor: 'Open commitments',
  actual_plus_committed_minor: 'Actual plus committed',
  actual_plus_committed_over_original_budget_minor: 'Actual plus committed, against the original budget',
  overrun_flag: 'Overrun flag',
  uncommitted_estimate_to_complete_minor: 'Uncommitted estimate to complete',
  revised_estimated_total_cost_eac_minor: 'Estimate at completion (EAC)',
  cost_to_complete_etc_minor: 'Cost to complete (ETC)',
  forecast_overrun_vs_budget_minor: 'Forecast overrun against the original budget',
  forecast_overrun_pct_of_budget_pct: 'Forecast overrun, % of the original budget',
  revised_forecast_margin_minor: 'Revised forecast margin',
  revised_margin_pct: 'Revised margin, % of revised contract value',
  margin_erosion_minor: 'Margin erosion',
  margin_erosion_pp: 'Margin erosion, percentage points',
  onerous_contract_provision_minor: 'Onerous-contract provision (not posted)',
  percent_complete_cost_to_cost_pct: '% complete (cost-to-cost)',
  earned_revenue_to_date_minor: 'Earned revenue to date',
  earned_margin_to_date_minor: 'Earned margin to date',
  billed_to_date_minor: 'Billed to date',
  contract_asset_under_billed_minor: 'Contract position (earned less billed)',
}

/** The tabs of a project page. */
export const PROJECT_TABS = [
  { path: 'summary', label: 'Summary' },
  { path: 'costs', label: 'Costs' },
  { path: 'commitments', label: 'Commitments' },
  { path: 'billing', label: 'Billing and WIP' },
  { path: 'variations', label: 'Variations' },
  { path: 'forecasts', label: 'Forecasts' },
  { path: 'budget', label: 'Budget' },
  { path: 'retention', label: 'Retention' },
] as const

/** The project of the page: its numeric id and the label the headings use ("BTH - Birmingham Transport Hub", or "Project 7" until it is known). */
export interface ProjectInfo {
  id: number
  label: string
}

export const ProjectContext = createContext<ProjectInfo | null>(null)

export function useProject(): ProjectInfo {
  const value = useContext(ProjectContext)
  if (!value) throw new Error('useProject used outside a project page')
  return value
}

/** The as-at date of a figure page. It is held in the URL (`?as_at=`) so a view can be shared; default today. */
export function useAsAt(): DateField {
  const [params, setParams] = useSearchParams()
  const fromUrl = params.get('as_at')
  const field = useDateField(fromUrl !== null && isIsoDate(fromUrl) ? fromUrl : TODAY())
  return {
    ...field,
    onChange: (text) => {
      field.onChange(text)
      if (isIsoDate(text)) {
        setParams(
          (previous) => {
            const next = new URLSearchParams(previous)
            next.set('as_at', text)
            return next
          },
          { replace: true },
        )
      }
    },
  }
}
