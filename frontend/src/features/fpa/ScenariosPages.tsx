import { useId, useState, type FormEvent } from 'react'
import { Link, useNavigate, useParams } from 'react-router'
import { useCan } from '../../app/permissions'
import { EmptyState, ResourceView } from '../../components/DataState'
import { PageHeader } from '../../components/PageHeader'
import { RequirePermission } from '../../components/RequirePermission'
import { useResource } from '../../hooks/useResource'
import { formatTimestamp } from '../../services/format'
import { fpaApi } from '../../services/fpaApi'
import type { AssumptionInput, Driver, ForecastHeader, Scenario, ScenarioAccount, ScenarioHeader, ScenarioMonthProfit } from '../../types/fpa'
import type { RowColumn } from '../bank/bankUi'
import { useCompany, useDocLink, type DetailResult } from '../documents/documentCommon'
import { ResultNotice } from '../documents/DocumentUi'
import { ErrorSummary, FormActions, FormField } from '../documents/FormKit'
import { summaryItems, useSubmission } from '../documents/formState'
import { ConfirmDialog } from '../gl/GlUi'
import { RowList } from '../projects/projectsUi'
import { useNotice } from '../projects/useNotice'
import { useMoney } from '../reporting/reportingCommon'
import { HonestyNotes, Money } from '../reporting/reportingUi'
import { DRIVER_LABEL, DRIVERS, NOT_BUILT, P_FORECASTS_MANAGE, P_FORECASTS_READ, percentageProblem, shortMonth } from './fpaCommon'

/** The wording of the scenario label if the API ever sent none: the API's own `label` is always shown first. */
function labelsOf(items: readonly { label: string }[]): string[] {
  return [...new Set(items.map((item) => item.label))]
}

// ---- List and create -----------------------------------------------------------------------------------------------------

function ScenarioForm({ versions, onCancel }: { versions: ForecastHeader[]; onCancel: () => void }) {
  const base = useId()
  const company = useCompany()
  const link = useDocLink()
  const navigate = useNavigate()
  const submission = useSubmission()
  const [name, setName] = useState('')
  const [versionId, setVersionId] = useState(String(versions[0]?.id ?? ''))
  const [errors, setErrors] = useState<Record<string, string>>({})
  const ids = { name: `${base}-name`, version: `${base}-version` }
  async function save(event: FormEvent) {
    event.preventDefault()
    const found: Record<string, string> = {}
    if (name.trim() === '') found.name = 'Enter a name, for example "Revenue down 5%".'
    if (versionId === '') found.version = 'Choose a forecast version.'
    setErrors(found)
    if (Object.keys(found).length > 0) {
      submission.stop()
      return
    }
    await submission.run(
      async () => {
        const created = await fpaApi.createScenario({ company_id: company.id, base_version_id: Number(versionId), name: name.trim() })
        navigate(link(`/fpa/scenarios/${created.id}`))
      },
      { locToField: (loc) => String(loc[0] ?? '') },
    )
  }
  const shown = { ...errors, ...(submission.problem?.fields ?? {}) }
  const show = (key: string) => (submission.tried ? shown[key] : undefined)
  const items = summaryItems(
    [
      { key: 'name', label: 'Name', id: ids.name },
      { key: 'version', label: 'Base forecast version', id: ids.version },
    ],
    submission.tried ? shown : {},
    submission.problem?.message ?? null,
  )
  return (
    <form className="panel space-y-3 p-4" aria-label="New scenario" onSubmit={(event) => void save(event)} noValidate>
      <h2 className="text-base font-semibold">New what-if scenario</h2>
      <ErrorSummary items={items} attempt={submission.attempt} />
      <div className="grid gap-3 sm:grid-cols-2">
        <FormField id={ids.name} label="Name" required error={show('name')}>
          {(props) => <input {...props} className="field" value={name} maxLength={150} onChange={(event) => setName(event.target.value)} />}
        </FormField>
        <FormField id={ids.version} label="Base forecast version" required error={show('version')}>
          {(props) => (
            <select {...props} className="field" value={versionId} onChange={(event) => setVersionId(event.target.value)}>
              {versions.map((version) => (
                <option key={version.id} value={version.id}>
                  {version.code} - {version.name} ({version.status})
                </option>
              ))}
            </select>
          )}
        </FormField>
      </div>
      <FormActions busy={submission.busy} saveLabel="Create scenario">
        <button type="button" className="btn-secondary" onClick={onCancel}>
          Cancel
        </button>
      </FormActions>
    </form>
  )
}

function ScenariosListBody() {
  const company = useCompany()
  const link = useDocLink()
  const can = useCan()
  const [creating, setCreating] = useState(false)
  const resource = useResource(`scenarios:${company.id}`, (signal) => fpaApi.scenarios(company.id, signal))
  const versions = useResource(`scenario-versions:${company.id}`, (signal) => fpaApi.forecasts(company.id, signal))
  const columns: RowColumn<ScenarioHeader>[] = [
    {
      key: 'code',
      header: 'Scenario',
      rowHeader: true,
      cell: (scenario) => (
        <Link to={link(`/fpa/scenarios/${scenario.id}`)} className="code max-md:inline-flex max-md:min-h-11 max-md:items-center">
          {scenario.code}
        </Link>
      ),
    },
    { key: 'name', header: 'Name', cell: (scenario) => scenario.name },
    { key: 'base', header: 'Base forecast version', cell: (scenario) => <span className="code max-md:inline-flex max-md:min-h-11 max-md:items-center">{scenario.base_version_code}</span> },
    { key: 'by', header: 'Created by', cell: (scenario) => scenario.created_by?.full_name ?? '-' },
    { key: 'at', header: 'Created', cell: (scenario) => formatTimestamp(scenario.created_at) },
  ]
  return (
    <div className="space-y-4">
      {can(P_FORECASTS_MANAGE) ? (
        creating && versions.data ? (
          <ScenarioForm versions={versions.data.items} onCancel={() => setCreating(false)} />
        ) : (
          <div>
            <button type="button" className="btn-primary" disabled={versions.status !== 'success' || versions.data?.total === 0} onClick={() => setCreating(true)}>
              New scenario
            </button>
            {versions.data?.total === 0 ? <p className="meta mt-1">A scenario needs a forecast version to start from.</p> : null}
          </div>
        )
      ) : null}
      <ResourceView resource={resource} what="scenarios" rows={4}>
        {(page) =>
          page.total === 0 ? (
            <EmptyState title="No scenarios yet">{can(P_FORECASTS_MANAGE) ? 'Create a scenario on a forecast version, then set its drivers.' : 'No scenario has been prepared for this entity.'}</EmptyState>
          ) : (
            <div className="space-y-3">
              <HonestyNotes labels={labelsOf(page.items)} />
              <RowList label="Scenarios" rows={page.items} columns={columns} rowKey={(scenario) => scenario.id} testId="scenario-list" />
            </div>
          )
        }
      </ResourceView>
      <p className="meta">{NOT_BUILT}</p>
    </div>
  )
}

export function ScenariosListPage() {
  return (
    <>
      <PageHeader title="Scenarios">A what-if scenario applies percentage drivers to a forecast version and shows the result beside it. It is never posted, never approved and never stored as figures.</PageHeader>
      <RequirePermission permission={P_FORECASTS_READ} what="scenarios">
        <ScenariosListBody />
      </RequirePermission>
    </>
  )
}

// ---- One scenario --------------------------------------------------------------------------------------------------------

interface DriverDraft {
  pct: string
  from: string
  note: string
}

function DriversForm({ scenario, onSaved }: { scenario: Scenario; onSaved: (next: Scenario) => void }) {
  const base = useId()
  const forecastMonths = scenario.months.filter((month) => month.source === 'forecast').map((month) => month.period)
  const initial = (driver: Driver): DriverDraft => {
    const existing = scenario.assumptions.find((assumption) => assumption.driver === driver)
    return { pct: existing?.value_pct ?? '', from: existing?.from_period ?? (forecastMonths[0] ?? ''), note: existing?.note ?? '' }
  }
  const [drafts, setDrafts] = useState<Record<Driver, DriverDraft>>({
    revenue_pct: initial('revenue_pct'),
    cost_of_sales_pct: initial('cost_of_sales_pct'),
    payroll_pct: initial('payroll_pct'),
    overheads_pct: initial('overheads_pct'),
  })
  const [errors, setErrors] = useState<Partial<Record<Driver, string>>>({})
  const [outcome, setOutcome] = useState<DetailResult>(null)
  const [busy, setBusy] = useState(false)
  const set = (driver: Driver, patch: Partial<DriverDraft>) => setDrafts((previous) => ({ ...previous, [driver]: { ...previous[driver], ...patch } }))

  async function save(event: FormEvent) {
    event.preventDefault()
    const found: Partial<Record<Driver, string>> = {}
    const assumptions: AssumptionInput[] = []
    for (const { driver } of DRIVERS) {
      const draft = drafts[driver]
      if (draft.pct.trim() === '') continue
      const problem = percentageProblem(draft.pct)
      if (problem) found[driver] = problem
      else assumptions.push({ driver, value_pct: draft.pct.trim(), from_period: draft.from, ...(draft.note.trim() ? { note: draft.note.trim() } : {}) })
    }
    setErrors(found)
    setOutcome(null)
    if (Object.keys(found).length > 0) return
    setBusy(true)
    try {
      onSaved(await fpaApi.setAssumptions(scenario.id, assumptions))
    } catch (error) {
      setOutcome({ tone: 'error', message: error instanceof Error ? error.message : 'That did not work. Try again.' })
    } finally {
      setBusy(false)
    }
  }

  const items = summaryItems(
    DRIVERS.map(({ driver, label }) => ({ key: driver, label, id: `${base}-${driver}-pct` })),
    errors as Record<string, string>,
    null,
  )
  return (
    <form className="panel space-y-3 p-4" aria-label="Scenario drivers" onSubmit={(event) => void save(event)} noValidate>
      <h2 className="text-base font-semibold">Drivers</h2>
      <p className="meta">Each driver changes the forecast months of its accounts from the chosen month: new amount = base amount x (100 + percentage) / 100, rounded half-up once per account and month. Actual months never change. Leave a percentage empty to leave that driver out. Percentages have exactly 2 decimals, from -100.00 to 1000.00.</p>
      <ErrorSummary items={items} attempt={items.length} />
      <div className="space-y-3">
        {DRIVERS.map(({ driver, label, hint }) => (
          <fieldset key={driver} className="grid gap-3 rounded-md border border-line p-3 sm:grid-cols-[1fr_1fr_2fr]">
            <legend className="px-1 font-semibold">
              {label} <span className="meta font-normal">({hint})</span>
            </legend>
            <FormField id={`${base}-${driver}-pct`} label={`${label} change %`} required={false} error={errors[driver]}>
              {(props) => <input {...props} className="field" inputMode="decimal" value={drafts[driver].pct} placeholder="5.00" onChange={(event) => set(driver, { pct: event.target.value })} />}
            </FormField>
            <FormField id={`${base}-${driver}-from`} label={`${label} from month`} required={false}>
              {(props) => (
                <select {...props} className="field" value={drafts[driver].from} onChange={(event) => set(driver, { from: event.target.value })}>
                  {forecastMonths.map((month) => (
                    <option key={month} value={month}>
                      {shortMonth(month)}
                    </option>
                  ))}
                </select>
              )}
            </FormField>
            <FormField id={`${base}-${driver}-note`} label={`${label} note`} required={false}>
              {(props) => <input {...props} className="field" maxLength={300} value={drafts[driver].note} onChange={(event) => set(driver, { note: event.target.value })} />}
            </FormField>
          </fieldset>
        ))}
      </div>
      <ResultNotice result={outcome} />
      <FormActions busy={busy} saveLabel="Apply drivers" />
    </form>
  )
}

function CreateVersionDialog({ scenario, onCancel }: { scenario: Scenario; onCancel: () => void }) {
  const base = useId()
  const link = useDocLink()
  const navigate = useNavigate()
  const [name, setName] = useState(`${scenario.name} version`)
  return (
    <ConfirmDialog
      title="Create forecast version from this scenario?"
      description="A new draft forecast version is created with the scenario's forecast-month amounts. Nothing is posted. The draft then follows the normal submit and approve workflow."
      confirmLabel="Create draft version"
      onCancel={onCancel}
      onConfirm={async () => {
        if (name.trim() === '') throw new Error('Enter a name for the new version.')
        const created = await fpaApi.createVersion(scenario.id, name.trim())
        navigate(link(`/fpa/forecasts/${created.id}`))
      }}
    >
      <FormField id={`${base}-name`} label="Name of the new version" required>
        {(props) => <input {...props} className="field" value={name} maxLength={150} onChange={(event) => setName(event.target.value)} />}
      </FormField>
    </ConfirmDialog>
  )
}

function ProfitImpact({ scenario }: { scenario: Scenario }) {
  const money = useMoney()
  const impact = scenario.profit.impact_minor
  const words = impact === 0 ? 'No change in full-year profit.' : impact > 0 ? `Full-year profit improves by ${money(impact, scenario.currency_code)}.` : `Full-year profit falls by ${money(-impact, scenario.currency_code)}.`
  return (
    <section aria-labelledby="impact-title" className="panel space-y-2 p-4" data-testid="profit-impact">
      <h2 id="impact-title" className="text-base font-semibold">
        Profit impact, full year
      </h2>
      <dl className="grid gap-x-6 gap-y-1 sm:grid-cols-[max-content_1fr]">
        <dt className="meta">Base forecast profit</dt>
        <dd><Money minor={scenario.profit.base_minor} code={scenario.currency_code} testId="impact-base" /></dd>
        <dt className="meta">Scenario profit</dt>
        <dd><Money minor={scenario.profit.scenario_minor} code={scenario.currency_code} testId="impact-scenario" /></dd>
        <dt className="meta">Profit impact</dt>
        <dd><Money minor={impact} code={scenario.currency_code} testId="impact-difference" strong /></dd>
      </dl>
      <p data-testid="impact-words" className="font-medium">{words}</p>
      <p className="meta">Profit uses presentation signs: income is positive and costs are negative.</p>
    </section>
  )
}

function ScenarioBody({ initial }: { initial: Scenario }) {
  const link = useDocLink()
  const notice = useNotice()
  const [scenario, setScenario] = useState(initial)
  const [creating, setCreating] = useState(false)
  const code = scenario.currency_code
  const drivers = Object.entries(scenario.by_driver)

  const accountColumns: RowColumn<ScenarioAccount>[] = [
    { key: 'account', header: 'Account', rowHeader: true, cell: (row) => <><span className="code max-md:inline-flex max-md:min-h-11 max-md:items-center">{row.account_code}</span> {row.account_name}</> },
    { key: 'driver', header: 'Driver', cell: (row) => (row.driver ? DRIVER_LABEL[row.driver] : 'None applies') },
    { key: 'base', header: 'Base, full year', align: 'right', cell: (row) => <Money minor={row.base_total_minor} code={code} testId={`sc-base-${row.account_code}`} /> },
    { key: 'scenario', header: 'Scenario, full year', align: 'right', cell: (row) => <Money minor={row.scenario_total_minor} code={code} testId={`sc-scenario-${row.account_code}`} /> },
    { key: 'difference', header: 'Difference', align: 'right', cell: (row) => <Money minor={row.difference_minor} code={code} testId={`sc-diff-${row.account_code}`} /> },
  ]
  const monthColumns: RowColumn<ScenarioMonthProfit>[] = [
    { key: 'month', header: 'Month', rowHeader: true, cell: (row) => shortMonth(row.period) },
    { key: 'source', header: 'Source', cell: (row) => (row.source === 'actual' ? 'actual (ledger)' : 'forecast') },
    { key: 'base', header: 'Base profit', align: 'right', cell: (row) => <Money minor={row.base_profit_minor} code={code} /> },
    { key: 'scenario', header: 'Scenario profit', align: 'right', cell: (row) => <Money minor={row.scenario_profit_minor} code={code} /> },
    { key: 'impact', header: 'Impact', align: 'right', cell: (row) => <Money minor={row.profit_impact_minor} code={code} /> },
  ]
  const driverColumns: RowColumn<[string, { base_minor: number; scenario_minor: number; impact_minor: number }]>[] = [
    { key: 'driver', header: 'Driver', rowHeader: true, cell: ([key]) => (key === 'no_driver' ? 'No driver applies' : (DRIVER_LABEL[key as Driver] ?? key)) },
    { key: 'base', header: 'Base', align: 'right', cell: ([, row]) => <Money minor={row.base_minor} code={code} /> },
    { key: 'scenario', header: 'Scenario', align: 'right', cell: ([, row]) => <Money minor={row.scenario_minor} code={code} /> },
    { key: 'impact', header: 'Profit impact', align: 'right', cell: ([, row]) => <Money minor={row.impact_minor} code={code} /> },
  ]
  return (
    <div className="space-y-4">
      <Link to={link('/fpa/scenarios')} className="max-md:inline-flex max-md:min-h-11 max-md:items-center">Back to scenarios</Link>
      <section aria-labelledby="scenario-title" className="panel space-y-3 p-4">
        <div className="flex flex-wrap items-center gap-3">
          <h2 id="scenario-title" className="text-lg font-semibold">
            {scenario.name}
          </h2>
          <span className="code max-md:inline-flex max-md:min-h-11 max-md:items-center">{scenario.code}</span>
          <span className="meta">
            Base: {scenario.base_version.code} ({scenario.base_version.name}), actuals through {shortMonth(scenario.base_version.actuals_through)}. {code}.
          </span>
        </div>
        <HonestyNotes labels={scenario.labels} />
        {scenario.allowed_actions.includes('create_version') ? (
          <div>
            <button type="button" className="btn-primary" onClick={() => setCreating(true)}>
              Create forecast version from scenario
            </button>
          </div>
        ) : null}
        <ResultNotice result={notice.result} />
        {creating ? <CreateVersionDialog scenario={scenario} onCancel={() => setCreating(false)} /> : null}
      </section>

      {scenario.allowed_actions.includes('edit_assumptions') ? (
        <DriversForm
          key={JSON.stringify(scenario.assumptions)}
          scenario={scenario}
          onSaved={(next) => {
            setScenario(next)
            notice.show('The drivers were applied. The result below is recomputed live; nothing was posted.')
          }}
        />
      ) : (
        <section aria-labelledby="drivers-title" className="space-y-2">
          <h2 id="drivers-title" className="text-base font-semibold">
            Drivers
          </h2>
          {scenario.assumptions.length === 0 ? (
            <p className="meta">No drivers are set, so the scenario equals its base.</p>
          ) : (
            <ul className="list-inside list-disc">
              {scenario.assumptions.map((assumption) => (
                <li key={assumption.driver}>
                  {DRIVER_LABEL[assumption.driver]} {assumption.value_pct}% from {shortMonth(assumption.from_period)}
                  {assumption.note ? ` (${assumption.note})` : ''}
                </li>
              ))}
            </ul>
          )}
        </section>
      )}

      <ProfitImpact scenario={scenario} />

      <section aria-labelledby="sc-accounts" className="space-y-2">
        <h2 id="sc-accounts" className="text-base font-semibold">
          Base and scenario side by side, by account
        </h2>
        <p className="meta">Full-year amounts, normal-side: income and costs are both positive. Actual months are the ledger&apos;s and are the same in both columns.</p>
        <RowList label="Base against scenario by account" rows={scenario.accounts} columns={accountColumns} rowKey={(row) => row.account_code} testId="scenario-accounts" />
      </section>

      {drivers.length > 0 ? (
        <section aria-labelledby="sc-drivers" className="space-y-2">
          <h2 id="sc-drivers" className="text-base font-semibold">
            Effect of each driver
          </h2>
          <RowList label="Effect of each driver" rows={drivers} columns={driverColumns} rowKey={([key]) => key} />
        </section>
      ) : null}

      <section aria-labelledby="sc-months" className="space-y-2">
        <h2 id="sc-months" className="text-base font-semibold">
          Profit by month
        </h2>
        <RowList label="Profit by month, base against scenario" rows={scenario.profit.by_month} columns={monthColumns} rowKey={(row) => row.period} testId="scenario-months" />
      </section>
      <ul className="meta list-inside list-disc">
        {scenario.notes.map((text) => (
          <li key={text}>{text}</li>
        ))}
      </ul>
    </div>
  )
}

function ScenarioDetailPageLoader() {
  const { id } = useParams()
  const rowId = Number(id)
  const resource = useResource(`scenario:${rowId}`, (signal) => fpaApi.scenario(rowId, signal))
  return (
    <ResourceView resource={resource} what="the scenario" rows={6}>
      {(scenario) => <ScenarioBody key={scenario.id} initial={scenario} />}
    </ResourceView>
  )
}

export function ScenarioDetailPage() {
  return (
    <>
      <PageHeader title="Scenario">One what-if scenario: its drivers, the result beside the base forecast and the profit impact.</PageHeader>
      <RequirePermission permission={P_FORECASTS_READ} what="forecasts">
        <ScenarioDetailPageLoader />
      </RequirePermission>
    </>
  )
}
