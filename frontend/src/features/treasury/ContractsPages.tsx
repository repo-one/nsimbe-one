import { useId, useState, type FormEvent } from 'react'
import { Link, useNavigate, useParams } from 'react-router'
import { useCan } from '../../app/permissions'
import { EmptyState, ResourceView } from '../../components/DataState'
import { PlusIcon } from '../../components/icons'
import { PageHeader } from '../../components/PageHeader'
import { RequirePermission } from '../../components/RequirePermission'
import { useAnnouncer } from '../../hooks/useAnnouncer'
import { useResource } from '../../hooks/useResource'
import { isIsoDate } from '../../services/dates'
import { formatDate, formatTimestamp, plural } from '../../services/format'
import { arApi } from '../../services/arApi'
import { glApi } from '../../services/glApi'
import { formatMoney } from '../../services/money'
import { treasuryApi } from '../../services/treasuryApi'
import type { BillingBasis, Contract, ContractFxSummary, ContractInput, ContractMilestone, ContractSummary, CurrencyInfo } from '../../types/treasury'
import type { CustomerSummary } from '../../types/ar'
import type { ProjectRef } from '../../types/gl'
import { useCompany, useCurrencyFor, useDocLink, type DetailContext } from '../documents/documentCommon'
import { Amount, BackLink, DetailList, DetailShell, Field, GuardedLink, ResultNotice, StatusBadge } from '../documents/DocumentUi'
import { ErrorSummary, FormActions, FormField } from '../documents/FormKit'
import { summaryItems, useSubmission, type FieldErrors } from '../documents/formState'
import { ConfirmDialog } from '../gl/GlUi'
import { parseDefectsMonths, parseReleaseShare, parseRetentionRate } from '../projects/projectsMath'
import { Figure, type RowColumn } from '../bank/bankUi'
import { RowList } from '../projects/projectsUi'
import { StatusList } from './StatusList'
import { EntityGate } from './TreasuryLayout'
import { CONTRACT_FIGURES, PAGE_SIZE, TODAY, useDateField } from './treasuryCommon'
import { milestoneTotals, parsePositiveAmount, parseShare, shareText, type MilestoneDraft } from './treasuryMath'
import { DateInput, GainLoss, SyntheticNote } from './treasuryUi'

// ---- List ----------------------------------------------------------------------------------------------------------

function ContractsTable({ rows }: { rows: ContractSummary[] }) {
  const link = useDocLink()
  const columns: RowColumn<ContractSummary>[] = [
    {
      key: 'number',
      header: 'Contract',
      rowHeader: true,
      cell: (row) => (
        <Link to={link(`/treasury/contracts/${row.id}`)} className="code">
          {row.contract_number}
        </Link>
      ),
    },
    { key: 'title', header: 'Title', cell: (row) => row.title },
    {
      key: 'customer',
      header: 'Customer',
      cell: (row) => (
        <>
          <span className="code">{row.customer.code}</span> {row.customer.name}
        </>
      ),
    },
    { key: 'project', header: 'Project', cell: (row) => (row.project ? <span className="code">{row.project.code}</span> : <span className="meta">None</span>) },
    { key: 'value', header: 'Contract value', align: 'right', cell: (row) => <Amount minor={row.contract_value_minor} code={row.currency_code} /> },
    { key: 'signed', header: 'Signed', cell: (row) => <span className="num whitespace-nowrap">{formatDate(row.signed_on)}</span> },
    { key: 'rate', header: 'Signing rate', align: 'right', cell: (row) => <span className="num">{row.signing_rate}</span> },
    { key: 'milestones', header: 'Milestones invoiced', align: 'right', cell: (row) => `${row.milestones_linked_count} of ${row.milestones_count}` },
  ]
  return <RowList label="Customer contracts" rows={rows} columns={columns} rowKey={(row) => row.id} />
}

function ContractsBody() {
  const company = useCompany()
  const can = useCan()
  const link = useDocLink()
  return (
    <>
      {can('contracts.manage') ? (
        <p className="mb-3">
          <Link to={link('/treasury/contracts/new')} className="btn-primary no-underline hover:text-white">
            <PlusIcon />
            Register a contract
          </Link>
        </p>
      ) : null}
      <StatusList
        keyPrefix={`contracts:${company.id}`}
        what="contracts"
        singular="contract"
        statuses={[]}
        load={(_status, offset, signal) => treasuryApi.contracts({ companyId: company.id, limit: PAGE_SIZE, offset }, signal)}
        emptyText="A registered customer contract is listed here."
      >
        {(rows) => <ContractsTable rows={rows} />}
      </StatusList>
    </>
  )
}

function ContractsPageInner() {
  const company = useCompany()
  return (
    <>
      <PageHeader title="Contracts">
        The customer contracts of {company.legal_name} with their milestones. A foreign-currency contract keeps the rate of its signing date, so its exposure can be followed. This is the minimal register of Day 5; revenue recognition comes later.
      </PageHeader>
      <SyntheticNote />
      <RequirePermission permission="contracts.read" what="contracts">
        <ContractsBody />
      </RequirePermission>
    </>
  )
}

export function ContractsPage() {
  return (
    <EntityGate title="Contracts" entryPath="/treasury/contracts">
      <ContractsPageInner />
    </EntityGate>
  )
}

// ---- Register a contract --------------------------------------------------------------------------------------------

const NUMBER_PATTERN = /^CT-(UK|EU|ME)-\d{4}-\d{3}$/
type ContractMilestoneDraft = MilestoneDraft & { plannedOn: string }
const blankMilestone = (): ContractMilestoneDraft => ({ code: '', description: '', share: '', amount: '', plannedOn: '' })
const isBlankMilestone = (row: ContractMilestoneDraft): boolean => row.code.trim() === '' && row.description.trim() === '' && row.share.trim() === '' && row.amount.trim() === '' && row.plannedOn === ''
const BILLING_BASIS_LABEL: Record<BillingBasis, string> = { milestones: 'Milestones', applications: 'Interim applications' }

interface FormLoads {
  customers: CustomerSummary[]
  projects: ProjectRef[]
  currencies: CurrencyInfo[]
}

function ContractForm({ customers, projects, currencies }: FormLoads) {
  const base = useId()
  const company = useCompany()
  const link = useDocLink()
  const navigate = useNavigate()
  const { announce } = useAnnouncer()
  const submission = useSubmission()
  const functional = company.functional_currency.code
  const [number, setNumber] = useState('')
  const [customerId, setCustomerId] = useState('')
  const [projectId, setProjectId] = useState('')
  const [title, setTitle] = useState('')
  const [currency, setCurrency] = useState(functional)
  const [value, setValue] = useState('')
  const [signedOn, setSignedOn] = useState('')
  const [basis, setBasis] = useState<BillingBasis>('milestones')
  const [retentionRate, setRetentionRate] = useState('0.00')
  const [release1Share, setRelease1Share] = useState('50.00')
  const [defectsMonths, setDefectsMonths] = useState('12')
  const [expectedCompletion, setExpectedCompletion] = useState('')
  const [milestones, setMilestones] = useState<ContractMilestoneDraft[]>([blankMilestone()])
  const [errors, setErrors] = useState<FieldErrors>({})
  const ids = { number: `${base}-number`, customer: `${base}-customer`, project: `${base}-project`, title: `${base}-title`, currency: `${base}-currency`, value: `${base}-value`, signed: `${base}-signed`, basis: `${base}-basis`, retentionRate: `${base}-retention-rate`, release1Share: `${base}-release-share`, defects: `${base}-defects`, expected: `${base}-expected` }
  const units = currencies.find((entry) => entry.code === currency)?.minor_units ?? 2
  const parsedValue = parsePositiveAmount(value, units)
  // Interim applications may have no milestones at all: blank rows are ignored; any row that is filled in follows the Day 5 rules.
  const rows = basis === 'applications' ? milestones.filter((row) => !isBlankMilestone(row)) : milestones
  const totals = milestoneTotals(rows, units)
  const fmt = useCurrencyFor()(currency)
  const checkAgreement = rows.length > 0
  const amountsAgree = parsedValue.ok && totals.allParsed && totals.amountMinor === parsedValue.value
  const sharesAgree = totals.allParsed && totals.shareCenti === 10000

  const setRow = (index: number, change: Partial<ContractMilestoneDraft>) => setMilestones((rows) => rows.map((row, position) => (position === index ? { ...row, ...change } : row)))

  async function save(event: FormEvent) {
    event.preventDefault()
    const found: FieldErrors = {}
    if (!NUMBER_PATTERN.test(number.trim())) found.number = 'Use the form CT-UK-2026-001 (UK, EU or ME, the year and three digits).'
    if (customerId === '') found.customer = 'Choose the customer.'
    if (title.trim() === '') found.title = 'Enter the contract title.'
    if (!parsedValue.ok) found.value = parsedValue.error
    if (!isIsoDate(signedOn)) found.signed = 'Enter the date the contract was signed.'
    const codes = new Set<string>()
    const rate = parseRetentionRate(retentionRate)
    const firstShare = parseReleaseShare(release1Share)
    const defects = parseDefectsMonths(defectsMonths)
    if (!rate.ok) found.retentionRate = rate.error
    if (!firstShare.ok) found.release1Share = firstShare.error
    if (!defects.ok) found.defects = defects.error
    milestones.forEach((row, index) => {
      if (basis === 'applications' && isBlankMilestone(row)) return
      if (row.code.trim() === '') found[`code${index}`] = 'Enter a code.'
      else if (codes.has(row.code.trim())) found[`code${index}`] = 'This code is used by another milestone.'
      codes.add(row.code.trim())
      if (row.description.trim() === '') found[`description${index}`] = 'Enter a description.'
      const share = parseShare(row.share)
      if (!share.ok) found[`share${index}`] = share.error
      const amount = parsePositiveAmount(row.amount, units)
      if (!amount.ok) found[`amount${index}`] = amount.error
    })
    if (checkAgreement && parsedValue.ok && totals.allParsed && !amountsAgree) found.amounts = 'The milestone amounts must add up to the contract value.'
    if (checkAgreement && totals.allParsed && !sharesAgree) found.shares = 'The milestone shares must add up to 100.00.'
    setErrors(found)
    if (Object.keys(found).length > 0 || !parsedValue.ok || !rate.ok || !firstShare.ok || !defects.ok) {
      submission.stop()
      return
    }
    const input: ContractInput = {
      company_id: company.id,
      contract_number: number.trim(),
      customer_id: Number(customerId),
      project_id: projectId === '' ? null : Number(projectId),
      title: title.trim(),
      currency_code: currency,
      contract_value_minor: parsedValue.value,
      signed_on: signedOn,
      billing_basis: basis,
      retention_rate: rate.value,
      retention_release_1_share: firstShare.value,
      defects_period_months: defects.value,
      ...(expectedCompletion === '' ? {} : { expected_completion_on: expectedCompletion }),
      milestones: rows.map((row) => ({
        code: row.code.trim(),
        description: row.description.trim(),
        share_percent: shareText((parseShare(row.share) as { value: number }).value),
        amount_minor: (parsePositiveAmount(row.amount, units) as { value: number }).value,
        ...(row.plannedOn === '' ? {} : { planned_on: row.plannedOn }),
      })),
    }
    await submission.run(
      async () => {
        const created = await treasuryApi.createContract(input)
        const message = `Contract ${created.contract_number} registered. The signing rate ${created.signing_rate} was looked up for ${formatDate(created.signed_on)}.`
        announce(message)
        void navigate(link(`/treasury/contracts/${created.id}`), { state: { notice: message } })
      },
      { codeToField: { duplicate_contract: 'number', rate_not_found: 'signed' } },
    )
  }

  const shown = { ...errors, ...(submission.problem?.fields ?? {}) }
  const show = (key: string) => (submission.tried ? shown[key] : undefined)
  const fieldList = [
    { key: 'number', label: 'Contract number', id: ids.number },
    { key: 'customer', label: 'Customer', id: ids.customer },
    { key: 'title', label: 'Title', id: ids.title },
    { key: 'value', label: 'Contract value', id: ids.value },
    { key: 'signed', label: 'Signed on', id: ids.signed },
    { key: 'retentionRate', label: 'Retention rate', id: ids.retentionRate },
    { key: 'release1Share', label: 'Released on practical completion', id: ids.release1Share },
    { key: 'defects', label: 'Defects period', id: ids.defects },
    ...milestones.flatMap((_, index) => ['code', 'description', 'share', 'amount'].map((key) => ({ key: `${key}${index}`, label: `Milestone ${index + 1} ${key}`, id: `${base}-${key}${index}` }))),
  ]
  const items = summaryItems(fieldList, submission.tried ? shown : {}, submission.problem?.message ?? null)

  return (
    <form onSubmit={save} noValidate className="space-y-4">
      <ErrorSummary items={items} attempt={submission.attempt} />
      <section aria-labelledby={`${base}-contract`} className="panel space-y-3 p-4">
        <h2 id={`${base}-contract`}>Contract</h2>
        <div className="grid gap-3 sm:grid-cols-2">
          <FormField id={ids.number} label="Contract number" required hint="For example CT-UK-2026-001." error={show('number')}>
            {(props) => <input {...props} className="field" maxLength={20} value={number} onChange={(event) => setNumber(event.target.value)} />}
          </FormField>
          <FormField id={ids.title} label="Title" required error={show('title')}>
            {(props) => <input {...props} className="field" maxLength={200} value={title} onChange={(event) => setTitle(event.target.value)} />}
          </FormField>
          <FormField id={ids.customer} label="Customer" required error={show('customer')}>
            {(props) => (
              <select
                {...props}
                className="field"
                value={customerId}
                onChange={(event) => {
                  setCustomerId(event.target.value)
                  const customer = customers.find((entry) => String(entry.id) === event.target.value)
                  if (customer) setCurrency(customer.currency_code)
                }}
              >
                <option value="">Choose a customer</option>
                {customers.map((customer) => (
                  <option key={customer.id} value={customer.id}>
                    {customer.code} - {customer.name} ({customer.currency_code})
                  </option>
                ))}
              </select>
            )}
          </FormField>
          <FormField id={ids.project} label="Project" required={false}>
            {(props) => (
              <select {...props} className="field" value={projectId} onChange={(event) => setProjectId(event.target.value)}>
                <option value="">No project</option>
                {projects.map((project) => (
                  <option key={project.id} value={project.id}>
                    {project.code} - {project.name}
                  </option>
                ))}
              </select>
            )}
          </FormField>
          <FormField id={ids.currency} label="Currency" required hint="It must be the customer's currency to link its invoices.">
            {(props) => (
              <select {...props} className="field" value={currency} onChange={(event) => setCurrency(event.target.value)}>
                {currencies.map((entry) => (
                  <option key={entry.code} value={entry.code}>
                    {entry.code}
                  </option>
                ))}
              </select>
            )}
          </FormField>
          <FormField id={ids.value} label="Contract value" required hint={`In ${currency}, for example 1,000,000.00.`} error={show('value')}>
            {(props) => <input {...props} className="field" inputMode="decimal" value={value} onChange={(event) => setValue(event.target.value)} />}
          </FormField>
          <FormField id={ids.signed} label="Signed on" required hint={currency === functional ? 'A contract in the functional currency has a signing rate of 1.0000.' : 'The signing rate is looked up for this date, not typed.'} error={show('signed')}>
            {(props) => <input {...props} type="date" className="field" value={signedOn} onChange={(event) => setSignedOn(event.target.value)} />}
          </FormField>
        </div>
      </section>

      <section aria-labelledby={`${base}-terms`} className="panel space-y-3 p-4">
        <h2 id={`${base}-terms`}>Billing and retention terms</h2>
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          <FormField id={ids.basis} label="Billing basis" required hint={basis === 'applications' ? 'Interim applications: milestones are optional.' : 'Milestones: at least one milestone, adding up to the contract value.'}>
            {(props) => (
              <select {...props} className="field" value={basis} onChange={(event) => setBasis(event.target.value as BillingBasis)}>
                {(Object.keys(BILLING_BASIS_LABEL) as BillingBasis[]).map((value) => (
                  <option key={value} value={value}>
                    {BILLING_BASIS_LABEL[value]}
                  </option>
                ))}
              </select>
            )}
          </FormField>
          <FormField id={ids.retentionRate} label="Retention rate (%)" required hint="0.00 to 20.00. Enter 0 for a contract without retention." error={show('retentionRate')}>
            {(props) => <input {...props} className="field" inputMode="decimal" maxLength={5} value={retentionRate} onChange={(event) => setRetentionRate(event.target.value)} />}
          </FormField>
          <FormField id={ids.release1Share} label="Released on practical completion (%)" required hint="The share of the retention released at practical completion; the rest is released after the defects period." error={show('release1Share')}>
            {(props) => <input {...props} className="field" inputMode="decimal" maxLength={5} value={release1Share} onChange={(event) => setRelease1Share(event.target.value)} />}
          </FormField>
          <FormField id={ids.defects} label="Defects period (months)" required hint="0 to 60." error={show('defects')}>
            {(props) => <input {...props} className="field" inputMode="numeric" maxLength={2} value={defectsMonths} onChange={(event) => setDefectsMonths(event.target.value)} />}
          </FormField>
          <FormField id={ids.expected} label="Expected practical completion" required={false} hint="Used to date the retention release.">
            {(props) => <input {...props} type="date" className="field w-44" value={expectedCompletion} onChange={(event) => setExpectedCompletion(event.target.value)} />}
          </FormField>
        </div>
      </section>

      <section aria-labelledby={`${base}-milestones`} className="panel space-y-3 p-4">
        <h2 id={`${base}-milestones`}>Milestones{basis === 'applications' ? ' (optional)' : ''}</h2>
        <p className="meta">The milestone amounts must add up to the contract value and the shares to 100.00.{basis === 'applications' ? ' With interim applications you may leave the milestones empty.' : ''}</p>
        {milestones.map((row, index) => {
          const n = index + 1
          return (
            <fieldset key={index} className="space-y-2 rounded-md border border-line p-3">
              <legend className="px-1 font-semibold">Milestone {n}</legend>
              <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
                <FormField id={`${base}-code${index}`} label={`Milestone ${n} code`} required error={show(`code${index}`)}>
                  {(props) => <input {...props} className="field" maxLength={20} value={row.code} onChange={(event) => setRow(index, { code: event.target.value })} />}
                </FormField>
                <FormField id={`${base}-description${index}`} label={`Milestone ${n} description`} required error={show(`description${index}`)}>
                  {(props) => <input {...props} className="field" maxLength={200} value={row.description} onChange={(event) => setRow(index, { description: event.target.value })} />}
                </FormField>
                <FormField id={`${base}-share${index}`} label={`Milestone ${n} share (%)`} required error={show(`share${index}`)}>
                  {(props) => <input {...props} className="field" inputMode="decimal" maxLength={6} value={row.share} onChange={(event) => setRow(index, { share: event.target.value })} />}
                </FormField>
                <FormField id={`${base}-amount${index}`} label={`Milestone ${n} amount`} required error={show(`amount${index}`)}>
                  {(props) => <input {...props} className="field" inputMode="decimal" value={row.amount} onChange={(event) => setRow(index, { amount: event.target.value })} />}
                </FormField>
                <FormField id={`${base}-planned${index}`} label={`Milestone ${n} planned date`} required={false}>
                  {(props) => <input {...props} type="date" className="field" value={row.plannedOn} onChange={(event) => setRow(index, { plannedOn: event.target.value })} />}
                </FormField>
              </div>
              {milestones.length > 1 ? (
                <button type="button" className="btn-secondary" onClick={() => setMilestones((rows) => rows.filter((_, position) => position !== index))}>
                  Remove milestone {n}
                </button>
              ) : null}
            </fieldset>
          )
        })}
        <p>
          <button type="button" className="btn-secondary" onClick={() => setMilestones((rows) => [...rows, blankMilestone()])}>
            <PlusIcon />
            Add a milestone
          </button>
        </p>
        <dl aria-label="Milestone totals" data-testid="milestone-totals">
          <Figure term="Milestone amounts add up to" testId="amounts-total">
            {formatMoney(totals.amountMinor, fmt)}
            {parsedValue.ok ? <span className="meta"> of {formatMoney(parsedValue.value, fmt)}: {!checkAgreement ? 'no milestones entered' : amountsAgree ? 'they agree' : 'they do not agree yet'}</span> : null}
          </Figure>
          <Figure term="Milestone shares add up to" testId="shares-total">
            {shareText(totals.shareCenti)}%<span className="meta"> of 100.00%: {!checkAgreement ? 'no milestones entered' : sharesAgree ? 'they agree' : 'they do not agree yet'}</span>
          </Figure>
        </dl>
      </section>

      <FormActions busy={submission.busy} saveLabel="Register contract">
        <Link to={link('/treasury/contracts')} className="btn-secondary no-underline">
          Cancel
        </Link>
      </FormActions>
    </form>
  )
}

function ContractFormLoader() {
  const company = useCompany()
  const customers = useResource(`contract-customers:${company.id}`, (signal) => arApi.customers({ companyId: company.id, limit: 100, offset: 0 }, signal))
  const projects = useResource(`contract-projects:${company.id}`, (signal) => glApi.projects(company.id, signal))
  const currencies = useResource('treasury-currencies', (signal) => treasuryApi.currencies(signal))
  return (
    <ResourceView resource={customers} what="customers">
      {(customerPage) => (
        <ResourceView resource={projects} what="projects">
          {(projectList) => (
            <ResourceView resource={currencies} what="currencies">
              {(currencyList) => <ContractForm customers={customerPage.items.filter((customer) => customer.is_active)} projects={projectList} currencies={currencyList} />}
            </ResourceView>
          )}
        </ResourceView>
      )}
    </ResourceView>
  )
}

export function ContractNewPage() {
  return (
    <EntityGate title="Register a contract" entryPath="/treasury/contracts/new">
      <PageHeader title="Register a contract">Record a customer contract and its milestones. The signing rate is looked up for the signed date and stored; it cannot be typed.</PageHeader>
      <SyntheticNote />
      <RequirePermission permission="contracts.manage" what="registering a contract">
        <ContractFormLoader />
      </RequirePermission>
    </EntityGate>
  )
}

// ---- Detail ------------------------------------------------------------------------------------------------------------

function LinkInvoiceDialog({ contract, milestone, onCancel, onDone }: { contract: Contract; milestone: ContractMilestone; onCancel: () => void; onDone: (message: string) => void }) {
  const id = useId()
  const [chosen, setChosen] = useState('')
  const candidates = useResource(`link-candidates:${contract.id}:${milestone.id}`, (signal) => treasuryApi.invoiceCandidates(contract.company_id, contract.customer.code, signal))
  return (
    <ConfirmDialog
      title={`Link an invoice to milestone ${milestone.code}`}
      description={`The invoice must be approved, for the same customer and currency, and its gross amount must equal the milestone amount. A link cannot be changed afterwards.`}
      confirmLabel="Link invoice"
      onCancel={onCancel}
      onConfirm={async () => {
        if (chosen === '') throw new Error('Choose the invoice to link.')
        await treasuryApi.linkInvoice(contract.id, milestone.id, Number(chosen))
        onDone(`An invoice was linked to milestone ${milestone.code} of ${contract.contract_number}.`)
      }}
    >
      <ResourceView resource={candidates} what="customer invoices">
        {(page) => {
          const matches = page.items.filter((invoice) => invoice.customer.id === contract.customer.id && invoice.currency_code === contract.currency_code && invoice.gross_minor === milestone.amount_minor)
          return matches.length === 0 ? (
            <p>No approved invoice of {contract.customer.name} in {contract.currency_code} matches the milestone amount.</p>
          ) : (
            <div>
              <label htmlFor={id} className="label">
                Invoice <span className="font-normal text-ink-600">(required)</span>
              </label>
              <select id={id} className="field" aria-required="true" value={chosen} onChange={(event) => setChosen(event.target.value)}>
                <option value="">Choose an invoice</option>
                {matches.map((invoice) => (
                  <option key={invoice.id} value={invoice.id}>
                    {invoice.invoice_number}, dated {formatDate(invoice.invoice_date)}
                  </option>
                ))}
              </select>
            </div>
          )
        }}
      </ResourceView>
    </ConfirmDialog>
  )
}

function MilestonesTable({ contract, onLink }: { contract: Contract; onLink: (milestone: ContractMilestone) => void }) {
  const link = useDocLink()
  const canLink = contract.allowed_actions.includes('link_invoice')
  const columns: RowColumn<ContractMilestone>[] = [
    { key: 'code', header: 'Milestone', rowHeader: true, cell: (row) => <span className="code">{row.code}</span> },
    { key: 'description', header: 'Description', cell: (row) => row.description },
    { key: 'share', header: 'Share', align: 'right', cell: (row) => <span className="num">{row.share_percent}%</span> },
    { key: 'amount', header: 'Amount', align: 'right', cell: (row) => <Amount minor={row.amount_minor} code={contract.currency_code} /> },
    { key: 'planned', header: 'Planned', cell: (row) => (row.planned_on ? <span className="num whitespace-nowrap">{formatDate(row.planned_on)}</span> : <span className="meta">Not set</span>) },
    {
      key: 'invoice',
      header: 'Invoice',
      cell: (row) =>
        row.customer_invoice ? (
          <>
            <Link to={link(`/ar/invoices/${row.customer_invoice.id}`)} className="code">
              {row.customer_invoice.invoice_number}
            </Link>
            {row.linked_by ? (
              <>
                <br />
                <span className="meta">
                  Linked by {row.linked_by.full_name}
                  {row.linked_at ? `, ${formatTimestamp(row.linked_at)}` : ''}
                </span>
              </>
            ) : null}
          </>
        ) : (
          <span className="meta">Not invoiced</span>
        ),
    },
    ...(canLink
      ? [
          {
            key: 'action',
            header: 'Action',
            cell: (row: ContractMilestone) =>
              row.customer_invoice ? null : (
                <button type="button" className="btn-secondary" aria-label={`Link invoice to milestone ${row.code}`} onClick={() => onLink(row)}>
                  Link invoice
                </button>
              ),
          },
        ]
      : []),
  ]
  return <RowList label="Contract milestones" rows={contract.milestones} columns={columns} rowKey={(row) => row.id} />
}

function FxSummarySection({ contract }: { contract: Contract }) {
  const asAt = useDateField(TODAY())
  const resource = useResource(`fx-summary:${contract.id}:${asAt.valid}`, (signal) => treasuryApi.contractFxSummary(contract.id, asAt.valid, signal))
  return (
    <section aria-labelledby="fx-summary-heading" className="space-y-3">
      <h2 id="fx-summary-heading">Foreign exchange summary</h2>
      <p className="meta">Worked out from the ledger, the sub-ledger and the rates at the as-at date.</p>
      <DateInput label="As at" field={asAt} />
      <ResourceView resource={resource} what="the foreign exchange summary" rows={8}>
        {(summary) => <FxSummaryFigures summary={summary} />}
      </ResourceView>
    </section>
  )
}

function FxSummaryFigures({ summary }: { summary: ContractFxSummary }) {
  return (
    <div className="panel p-4" data-testid="fx-summary">
      <p className="meta">
        As at {formatDate(summary.as_at)}. Signing rate <span className="num">{summary.signing_rate}</span>; closing rate <span className="num">{summary.closing_rate}</span> ({summary.functional_currency} per 1 {summary.currency_code}).
      </p>
      <dl aria-label="Contract foreign exchange figures" className="mt-2">
        {CONTRACT_FIGURES.map((spec) => {
          const code = spec.currency === 'contract' ? summary.currency_code : summary.functional_currency
          const minor = summary[spec.key]
          return (
            <Figure key={spec.key} term={`${spec.label} (${code})`} testId={`figure-${spec.key}`} strong={spec.gainLoss}>
              {spec.gainLoss ? <GainLoss minor={minor} code={code} /> : <Amount minor={minor} code={code} />}
              {spec.note ? <span className="meta block text-right font-normal">{spec.note}</span> : null}
            </Figure>
          )
        })}
      </dl>
    </div>
  )
}

function ContractView({ contract, context }: { contract: Contract; context: DetailContext }) {
  const link = useDocLink()
  const [linking, setLinking] = useState<ContractMilestone | null>(null)
  const code = contract.currency_code
  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center gap-3">
        <h2 className="code text-lg" data-testid="contract-number">
          {contract.contract_number}
        </h2>
        <StatusBadge status={contract.status} />
      </div>
      <ResultNotice result={context.result} />
      <SyntheticNote />
      <section aria-labelledby="contract-details" className="panel p-4 max-md:p-3">
        <h2 id="contract-details">{contract.title}</h2>
        <DetailList>
          <Field term="Customer">
            <span className="code">{contract.customer.code}</span> {contract.customer.name}
          </Field>
          <Field term="Project">{contract.project ? `${contract.project.code} - ${contract.project.name}` : 'None'}</Field>
          <Field term="Contract value">
            <Amount minor={contract.contract_value_minor} code={code} />
          </Field>
          <Field term="Signed on">
            <span className="num">{formatDate(contract.signed_on)}</span>
          </Field>
          <Field term="Signing rate">
            <span className="num" data-testid="signing-rate">
              {contract.signing_rate}
            </span>{' '}
            (looked up for the signed date)
          </Field>
          <Field term="Billing basis">
            <span data-testid="billing-basis">{BILLING_BASIS_LABEL[contract.billing_basis]}</span>
          </Field>
          <Field term="Retention">
            <span data-testid="retention-terms">
              {contract.retention_rate}% held; {contract.retention_release_1_share}% released on practical completion, the rest after a defects period of {contract.defects_period_months} {contract.defects_period_months === 1 ? 'month' : 'months'}
            </span>
          </Field>
          <Field term="Expected practical completion">
            <span className="num" data-testid="expected-completion">
              {contract.expected_completion_on ? formatDate(contract.expected_completion_on) : 'Not set'}
            </span>
          </Field>
          <Field term="Registered by">
            {contract.created_by.full_name}, {formatTimestamp(contract.created_at)}
          </Field>
        </DetailList>
        {contract.project ? (
          <p className="mt-3" data-testid="project-links">
            Project finance:{' '}
            <GuardedLink permission="projects.finance.read" to={link(`/projects/${contract.project.id}/summary`)}>
              {contract.project.code} summary
            </GuardedLink>
            {contract.retention_rate !== '0.00' ? (
              <>
                {', '}
                <GuardedLink permission="projects.finance.read" to={link(`/projects/${contract.project.id}/retention`)}>
                  retention schedule
                </GuardedLink>
              </>
            ) : null}
          </p>
        ) : null}
      </section>
      <section aria-labelledby="milestones-heading" className="space-y-2">
        <h2 id="milestones-heading">Milestones ({plural(contract.milestones_linked_count, 'invoice')} linked of {contract.milestones_count})</h2>
        {contract.milestones.length === 0 ? <EmptyState title="No milestones">This contract is billed on interim applications, so it has no milestones.</EmptyState> : <MilestonesTable contract={contract} onLink={setLinking} />}
      </section>
      <FxSummarySection contract={contract} />
      {linking ? (
        <LinkInvoiceDialog
          contract={contract}
          milestone={linking}
          onCancel={() => setLinking(null)}
          onDone={(message) => {
            setLinking(null)
            context.done(message)
          }}
        />
      ) : null}
      <BackLink to={link('/treasury/contracts')}>Back to contracts</BackLink>
    </div>
  )
}

export function ContractDetailPage() {
  const id = Number(useParams().id)
  return (
    <EntityGate title="Contract" entryPath="/treasury/contracts">
      <PageHeader title="Contract">A customer contract, its milestones, the invoices linked to them and its foreign exchange summary.</PageHeader>
      <RequirePermission permission="contracts.read" what="contracts">
        {Number.isInteger(id) && id > 0 ? (
          <DetailShell key={id} id={id} what="contract" load={(value, signal) => treasuryApi.contract(value, signal)}>
            {(contract, context) => <ContractView contract={contract} context={context} />}
          </DetailShell>
        ) : (
          <EmptyState title="Contract not found">That address is not a contract.</EmptyState>
        )}
      </RequirePermission>
    </EntityGate>
  )
}
