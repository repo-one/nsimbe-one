import { useEffect, useId, useMemo, useRef, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router'
import { EmptyState, ErrorState, ResourceView } from '../../components/DataState'
import { AlertIcon, CheckIcon, CloseIcon, PlusIcon } from '../../components/icons'
import { PageHeader } from '../../components/PageHeader'
import { PeriodStatus } from '../../components/PeriodStatus'
import { RequirePermission } from '../../components/RequirePermission'
import { useAnnouncer } from '../../hooks/useAnnouncer'
import { useResource } from '../../hooks/useResource'
import { ApiError } from '../../services/api'
import { asJournalRejection, glApi } from '../../services/glApi'
import type { CurrencyFormat } from '../../services/money'
import type { Company, CostCentre, FinancialPeriod } from '../../types/api'
import type { Account, Journal, JournalRejection, ProjectRef } from '../../types/gl'
import { JournalLinesTable, RejectionReasons, WrongEntity } from './GlUi'
import { useCurrencyFor, useGlCompany, useGlLink } from './glCommon'
import {
  JOURNAL_TYPES,
  balanceStatus,
  buildInput,
  computeTotals,
  emptyForm,
  formFromJournal,
  hasErrors,
  newLine,
  signedImbalance,
  validateForm,
  type FormLine,
  type FormState,
} from './journalForm'
import { formatMoney } from '../../services/money'

interface RefData {
  accounts: Account[]
  projects: ProjectRef[]
  costCentres: CostCentre[]
  periods: FinancialPeriod[] | null
}

function PeriodNote({ glDate, periods }: { glDate: string; periods: FinancialPeriod[] | null }) {
  if (periods === null || glDate === '') return null
  const period = periods.find((candidate) => candidate.start_date <= glDate && glDate <= candidate.end_date)
  if (!period) {
    return (
      <p className="meta mt-1" data-testid="period-note">
        No financial period contains this date. The server will reject the journal.
      </p>
    )
  }
  return (
    <p className="meta mt-1 flex flex-wrap items-center gap-2" data-testid="period-note">
      Period: <span className="font-medium text-ink-900">{period.name}</span>
      <PeriodStatus status={period.status} />
      {period.status !== 'open' ? <span>Journals can only be approved in an open period.</span> : null}
    </p>
  )
}

interface JournalFormProps {
  company: Company
  data: RefData
  existing: Journal | null
}

function JournalForm({ company, data, existing }: JournalFormProps) {
  const currencyFor = useCurrencyFor()
  // An existing journal is always handled in its own company and currency, never the selected entity's.
  const companyId = existing?.company_id ?? company.id
  const currency: CurrencyFormat = existing ? currencyFor(existing.currency_code) : company.functional_currency
  const minorUnits = currency.minor_units
  const navigate = useNavigate()
  const link = useGlLink()
  const { announce } = useAnnouncer()
  const base = useId()
  const [form, setForm] = useState<FormState>(() => (existing ? formFromJournal(existing, minorUnits) : emptyForm()))
  const [attempted, setAttempted] = useState(false)
  // Counts every save attempt, so the error summary takes focus on each failed one (B2-P4-7).
  const [attempts, setAttempts] = useState(0)
  const [saving, setSaving] = useState<'save' | 'submit' | null>(null)
  const [serverError, setServerError] = useState<string | null>(null)
  const [rejection, setRejection] = useState<JournalRejection | null>(null)
  const [savedId, setSavedId] = useState<number | null>(existing?.id ?? null)
  const summary = useRef<HTMLDivElement>(null)
  const addButton = useRef<HTMLButtonElement>(null)
  const focusKey = useRef<string | null>(null)

  const { errors, amounts } = useMemo(() => validateForm(form, data.accounts, minorUnits), [form, data.accounts, minorUnits])
  const totals = useMemo(() => computeTotals(form.lines, minorUnits), [form.lines, minorUnits])
  const balance = balanceStatus(totals, currency)
  const showErrors = attempted && hasErrors(errors)

  useEffect(() => {
    if (attempts > 0 && showErrors && summary.current) summary.current.focus()
    // Once per attempt (not on every edit that changes the errors).
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [attempts])

  // After "Add line", move focus to the new line's account field.
  const lineCount = form.lines.length
  useEffect(() => {
    if (!focusKey.current) return
    document.getElementById(`${base}-${focusKey.current}-account`)?.focus()
    focusKey.current = null
  }, [lineCount, base])

  function setField<K extends keyof FormState>(key: K, value: FormState[K]) {
    setForm((current) => ({ ...current, [key]: value }))
  }
  function setLine(key: string, patch: Partial<FormLine>) {
    setForm((current) => ({ ...current, lines: current.lines.map((line) => (line.key === key ? { ...line, ...patch } : line)) }))
  }
  function addLine() {
    const line = newLine()
    setForm((current) => ({ ...current, lines: [...current.lines, line] }))
    focusKey.current = line.key
  }
  function removeLine(key: string) {
    setForm((current) => ({ ...current, lines: current.lines.filter((line) => line.key !== key) }))
    addButton.current?.focus()
  }

  /** Validates and saves; returns the saved journal or null when nothing was saved. */
  async function save(): Promise<Journal | null> {
    setAttempted(true)
    setAttempts((value) => value + 1)
    setServerError(null)
    if (hasErrors(errors)) return null
    const input = buildInput(form, companyId, data.accounts, amounts)
    try {
      const saved = savedId === null ? await glApi.createJournal(input) : await glApi.updateJournal(savedId, input)
      setSavedId(saved.id)
      return saved
    } catch (error) {
      setServerError(error instanceof Error ? error.message : 'The journal could not be saved.')
      return null
    }
  }

  async function onSaveDraft() {
    setSaving('save')
    const saved = await save()
    setSaving(null)
    if (saved) {
      announce(`Draft saved as ${saved.display_number}.`)
      void navigate(link(`/gl/journals/${saved.id}`), { state: { notice: `Draft saved as ${saved.display_number}.` } })
    }
  }

  async function onSubmit() {
    setSaving('submit')
    const saved = await save()
    if (!saved) {
      setSaving(null)
      return
    }
    try {
      const submitted = await glApi.submit(saved.id)
      announce(`Journal ${submitted.display_number} submitted for approval.`)
      void navigate(link(`/gl/journals/${submitted.id}`), { state: { notice: `Journal ${submitted.display_number} submitted for approval.` } })
    } catch (error) {
      const rejected = asJournalRejection(error)
      if (rejected) {
        setRejection(rejected)
        announce(`Journal rejected. ${rejected.reasons[0]?.message ?? rejected.message}`)
      } else {
        setServerError(
          error instanceof ApiError
            ? `The draft was saved, but it could not be submitted: ${error.message}`
            : 'The draft was saved, but it could not be submitted.',
        )
      }
    }
    setSaving(null)
  }

  if (rejection) {
    const journal = rejection.journal
    const panelCurrency = journal ? currencyFor(journal.currency_code) : currency
    const imbalance = signedImbalance(rejection.imbalance_minor, journal)
    return (
      <section aria-labelledby="rejected-heading" className="space-y-4">
        <div role="alert" className="panel border-danger-700 bg-danger-50 p-4 text-danger-700">
          <h2 id="rejected-heading" className="flex items-center gap-2">
            <AlertIcon className="size-5" />
            {journal ? `Journal ${journal.display_number} was rejected` : 'The journal was rejected'}
          </h2>
          <p className="mt-1">The server checked the journal and recorded this rejection. Nothing reached the ledger.</p>
          <div className="mt-2">
            <RejectionReasons reasons={rejection.reasons} imbalanceMinor={imbalance} currency={panelCurrency} />
          </div>
        </div>
        {journal ? <JournalLinesTable journal={journal} currency={panelCurrency} /> : null}
        <p className="flex flex-wrap gap-3">
          {journal ? <Link to={link(`/gl/journals/${journal.id}`)}>View rejected journal {journal.display_number}</Link> : null}
          <Link to={link('/gl/journals/new')} reloadDocument>
            Start a new journal
          </Link>
        </p>
      </section>
    )
  }

  const summaryItems: { id: string; message: string }[] = []
  if (showErrors) {
    if (errors.glDate) summaryItems.push({ id: `${base}-date`, message: `GL date: ${errors.glDate}` })
    if (errors.description) summaryItems.push({ id: `${base}-description`, message: `Description: ${errors.description}` })
    if (errors.reference) summaryItems.push({ id: `${base}-reference`, message: `Reference: ${errors.reference}` })
    form.lines.forEach((line, index) => {
      const lineErrors = errors.perLine[line.key]
      if (!lineErrors) return
      if (lineErrors.account) summaryItems.push({ id: `${base}-${line.key}-account`, message: `Line ${index + 1} account: ${lineErrors.account}` })
      if (lineErrors.debit) summaryItems.push({ id: `${base}-${line.key}-debit`, message: `Line ${index + 1} debit: ${lineErrors.debit}` })
      if (lineErrors.credit) summaryItems.push({ id: `${base}-${line.key}-credit`, message: `Line ${index + 1} credit: ${lineErrors.credit}` })
      if (lineErrors.counterparty) summaryItems.push({ id: `${base}-${line.key}-counterparty`, message: `Line ${index + 1} counterparty: ${lineErrors.counterparty}` })
    })
  }

  const fieldError = (id: string, message: string | undefined) =>
    showErrors && message ? (
      <p id={`${id}-error`} className="mt-1 text-[0.8125rem] text-danger-700">
        {message}
      </p>
    ) : null
  const describedBy = (id: string, message: string | undefined) => (showErrors && message ? `${id}-error` : undefined)

  return (
    <form
      noValidate
      aria-label={existing ? `Edit draft ${existing.display_number}` : 'New journal'}
      // Enter in a field does nothing: only the explicit "Submit for approval" button submits.
      onSubmit={(event) => event.preventDefault()}
      className="space-y-4"
    >
      {summaryItems.length > 0 ? (
        <div ref={summary} tabIndex={-1} role="alert" className="panel border-danger-700 bg-danger-50 p-4 text-danger-700">
          <h2 className="text-base">There is a problem with this journal</h2>
          <ul className="mt-1 list-disc pl-5">
            {summaryItems.map((item) => (
              <li key={`${item.id}-${item.message}`}>
                <a
                  href={`#${item.id}`}
                  onClick={(event) => {
                    event.preventDefault()
                    document.getElementById(item.id)?.focus()
                  }}
                >
                  {item.message}
                </a>
              </li>
            ))}
          </ul>
        </div>
      ) : null}
      {serverError ? (
        <p role="alert" className="panel flex items-start gap-2 border-danger-700 bg-danger-50 p-3 text-danger-700">
          <AlertIcon className="mt-0.5 size-5" />
          {serverError}
        </p>
      ) : null}

      <section aria-labelledby={`${base}-header`} className="panel grid gap-4 p-4 md:grid-cols-2">
        <h2 id={`${base}-header`} className="md:col-span-2">
          Journal header
        </h2>
        <div>
          <label htmlFor={`${base}-date`} className="label">
            GL date
          </label>
          <input
            id={`${base}-date`}
            type="date"
            className="field"
            value={form.glDate}
            onChange={(event) => setField('glDate', event.target.value)}
            aria-invalid={showErrors && errors.glDate ? true : undefined}
            aria-describedby={describedBy(`${base}-date`, errors.glDate)}
          />
          {fieldError(`${base}-date`, errors.glDate)}
          <PeriodNote glDate={form.glDate} periods={data.periods} />
        </div>
        <div>
          <label htmlFor={`${base}-type`} className="label">
            Journal type
          </label>
          <select
            id={`${base}-type`}
            className="field"
            value={form.journalType}
            onChange={(event) => setField('journalType', event.target.value as FormState['journalType'])}
          >
            {JOURNAL_TYPES.map((type) => (
              <option key={type.value} value={type.value}>
                {type.label}
              </option>
            ))}
          </select>
        </div>
        <div className="md:col-span-2">
          <label htmlFor={`${base}-description`} className="label">
            Description
          </label>
          <input
            id={`${base}-description`}
            type="text"
            className="field"
            maxLength={500}
            value={form.description}
            onChange={(event) => setField('description', event.target.value)}
            aria-invalid={showErrors && errors.description ? true : undefined}
            aria-describedby={describedBy(`${base}-description`, errors.description)}
          />
          {fieldError(`${base}-description`, errors.description)}
        </div>
        <div>
          <label htmlFor={`${base}-reference`} className="label">
            Reference (optional)
          </label>
          <input
            id={`${base}-reference`}
            type="text"
            className="field"
            maxLength={50}
            value={form.reference}
            onChange={(event) => setField('reference', event.target.value)}
            aria-invalid={showErrors && errors.reference ? true : undefined}
            aria-describedby={describedBy(`${base}-reference`, errors.reference)}
          />
          {fieldError(`${base}-reference`, errors.reference)}
        </div>
      </section>

      <section aria-labelledby={`${base}-lines`} className="space-y-2">
        <h2 id={`${base}-lines`}>Lines</h2>
        <p className="meta">Each line has either a debit or a credit. Amounts are in {currency.code}.</p>
        <div className="table-region" role="region" aria-label="Journal lines" tabIndex={0}>
          <table className="table">
            <caption className="sr-only">Journal lines</caption>
            <thead>
              <tr>
                <th scope="col">#</th>
                <th scope="col">Account</th>
                <th scope="col" className="text-right">
                  Debit
                </th>
                <th scope="col" className="text-right">
                  Credit
                </th>
                <th scope="col">Project</th>
                <th scope="col">Cost centre</th>
                <th scope="col">Counterparty</th>
                <th scope="col">Reference</th>
                <th scope="col">Description</th>
                <th scope="col">
                  <span className="sr-only">Remove line</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {form.lines.map((line, index) => {
                const n = index + 1
                const lineErrors = errors.perLine[line.key] ?? {}
                const account = data.accounts.find((candidate) => candidate.code === line.accountCode)
                const accountId = `${base}-${line.key}-account`
                const debitId = `${base}-${line.key}-debit`
                const creditId = `${base}-${line.key}-credit`
                const cpId = `${base}-${line.key}-counterparty`
                return (
                  <tr key={line.key}>
                    <td className="num">{n}</td>
                    <td className="min-w-56">
                      <select
                        id={accountId}
                        className="field"
                        aria-label={`Line ${n} account`}
                        value={line.accountCode}
                        onChange={(event) => setLine(line.key, { accountCode: event.target.value })}
                        aria-invalid={showErrors && lineErrors.account ? true : undefined}
                        aria-describedby={describedBy(accountId, lineErrors.account)}
                      >
                        <option value="">Choose account</option>
                        {data.accounts.map((entry) => (
                          <option key={entry.id} value={entry.code}>
                            {entry.code} - {entry.name}
                          </option>
                        ))}
                      </select>
                      {fieldError(accountId, lineErrors.account)}
                    </td>
                    <td className="min-w-36">
                      <input
                        id={debitId}
                        type="text"
                        inputMode="decimal"
                        autoComplete="off"
                        className="field num text-right"
                        aria-label={`Line ${n} debit`}
                        value={line.debit}
                        onChange={(event) => setLine(line.key, { debit: event.target.value })}
                        aria-invalid={showErrors && lineErrors.debit ? true : undefined}
                        aria-describedby={describedBy(debitId, lineErrors.debit)}
                      />
                      {fieldError(debitId, lineErrors.debit)}
                    </td>
                    <td className="min-w-36">
                      <input
                        id={creditId}
                        type="text"
                        inputMode="decimal"
                        autoComplete="off"
                        className="field num text-right"
                        aria-label={`Line ${n} credit`}
                        value={line.credit}
                        onChange={(event) => setLine(line.key, { credit: event.target.value })}
                        aria-invalid={showErrors && lineErrors.credit ? true : undefined}
                        aria-describedby={describedBy(creditId, lineErrors.credit)}
                      />
                      {fieldError(creditId, lineErrors.credit)}
                    </td>
                    <td className="min-w-40">
                      <select
                        className="field"
                        aria-label={`Line ${n} project`}
                        value={line.projectCode}
                        onChange={(event) => setLine(line.key, { projectCode: event.target.value })}
                      >
                        <option value="">None</option>
                        {data.projects.map((project) => (
                          <option key={project.id} value={project.code}>
                            {project.code} - {project.name}
                          </option>
                        ))}
                      </select>
                    </td>
                    <td className="min-w-40">
                      <select
                        className="field"
                        aria-label={`Line ${n} cost centre`}
                        value={line.costCentreCode}
                        onChange={(event) => setLine(line.key, { costCentreCode: event.target.value })}
                      >
                        <option value="">None</option>
                        {data.costCentres
                          .filter((centre) => centre.is_active)
                          .map((centre) => (
                            <option key={centre.id} value={centre.code}>
                              {centre.code} - {centre.name}
                            </option>
                          ))}
                      </select>
                    </td>
                    <td className="min-w-40">
                      {account?.control_type ? (
                        <>
                          <input
                            id={cpId}
                            type="text"
                            className="field"
                            maxLength={30}
                            aria-label={`Line ${n} counterparty (${account.control_type} code, required)`}
                            aria-required="true"
                            value={line.counterpartyCode}
                            onChange={(event) => setLine(line.key, { counterpartyCode: event.target.value })}
                            aria-invalid={showErrors && lineErrors.counterparty ? true : undefined}
                            aria-describedby={describedBy(cpId, lineErrors.counterparty)}
                          />
                          <p className="meta mt-1">Required: {account.control_type} account</p>
                          {fieldError(cpId, lineErrors.counterparty)}
                        </>
                      ) : (
                        <span className="meta">Not needed</span>
                      )}
                    </td>
                    <td className="min-w-36">
                      <input
                        type="text"
                        className="field"
                        maxLength={50}
                        aria-label={`Line ${n} reference`}
                        value={line.reference}
                        onChange={(event) => setLine(line.key, { reference: event.target.value })}
                      />
                    </td>
                    <td className="min-w-48">
                      <input
                        type="text"
                        className="field"
                        maxLength={200}
                        aria-label={`Line ${n} description`}
                        value={line.description}
                        onChange={(event) => setLine(line.key, { description: event.target.value })}
                      />
                    </td>
                    <td>
                      <button
                        type="button"
                        className="btn-quiet"
                        aria-label={`Remove line ${n}`}
                        disabled={form.lines.length <= 2}
                        onClick={() => removeLine(line.key)}
                      >
                        <CloseIcon />
                      </button>
                    </td>
                  </tr>
                )
              })}
            </tbody>
            <tfoot>
              <tr>
                <th scope="row" colSpan={2} className="px-3 py-1.5 text-left font-semibold">
                  Totals
                </th>
                <td className="num px-3 py-1.5 text-right font-semibold" data-testid="total-debit">
                  {formatMoney(totals.debitMinor, currency)}
                </td>
                <td className="num px-3 py-1.5 text-right font-semibold" data-testid="total-credit">
                  {formatMoney(totals.creditMinor, currency)}
                </td>
                <td colSpan={6} />
              </tr>
            </tfoot>
          </table>
        </div>
        <div className="flex flex-wrap items-center gap-3">
          <button ref={addButton} type="button" className="btn-secondary" onClick={addLine}>
            <PlusIcon />
            Add line
          </button>
          <p
            role="status"
            data-testid="balance-status"
            className={`flex items-center gap-2 font-semibold ${balance.balanced ? 'text-ok-700' : 'text-danger-700'}`}
          >
            {balance.balanced ? <CheckIcon className="size-5" /> : <AlertIcon className="size-5" />}
            {balance.text}
          </p>
        </div>
        {totals.hasInvalid ? <p className="meta">Some amounts are not valid yet and are not counted in these totals.</p> : null}
      </section>

      <div className="flex flex-wrap gap-2">
        <button type="button" className="btn-secondary" disabled={saving !== null} onClick={() => void onSaveDraft()}>
          {saving === 'save' ? 'Saving...' : 'Save draft'}
        </button>
        <button type="button" className="btn-primary" disabled={saving !== null} onClick={() => void onSubmit()}>
          {saving === 'submit' ? 'Submitting...' : 'Submit for approval'}
        </button>
        <Link to={link(existing ? `/gl/journals/${existing.id}` : '/gl/journals')} className="btn-quiet no-underline">
          Cancel
        </Link>
      </div>
      <p className="meta">
        Submitting is never blocked by the balance check here: the server is the control. If it finds the journal unbalanced it records a
        rejection and shows you why.
      </p>
    </form>
  )
}

function FormLoader({ existingId }: { existingId: number | null }) {
  const company = useGlCompany()
  const accounts = useResource('accounts:active', (signal) => glApi.accounts(false, signal))
  const projects = useResource(`projects:${company.id}`, (signal) => glApi.projects(company.id, signal))
  const costCentres = useResource(`cost-centres:${company.id}`, (signal) => glApi.costCentres(company.id, signal))
  const periods = useResource(`periods:${company.id}:all`, (signal) => glApi.periods(company.id, signal))
  const journal = useResource(`journal-edit:${existingId ?? 'new'}`, (signal) =>
    existingId === null ? Promise.resolve(null) : glApi.journal(existingId, signal),
  )

  return (
    <ResourceView resource={accounts} what="accounts">
      {(accountList) => (
        <ResourceView resource={projects} what="projects">
          {(projectList) => (
            <ResourceView resource={journal} what="the journal">
              {(existing) => {
                if (existing && existing.company_id !== company.id) {
                  return <WrongEntity journalCompanyId={existing.company_id} journalId={existing.id} />
                }
                if (existing && !existing.allowed_actions.includes('edit')) {
                  return (
                    <EmptyState title={`${existing.display_number} cannot be edited`}>
                      Only a draft you prepared can be edited. Open the journal to see what you can do with it.
                    </EmptyState>
                  )
                }
                return (
                  <div className="space-y-3">
                    {costCentres.status === 'error' || costCentres.status === 'restricted' ? (
                      <ErrorState what="cost centres" message="Cost centre choices are unavailable, so that column is empty." onRetry={costCentres.retry} />
                    ) : null}
                    {costCentres.status === 'loading' || periods.status === 'loading' ? (
                      <p role="status" className="meta">
                        Loading cost centres and periods...
                      </p>
                    ) : (
                      <JournalForm
                        company={company}
                        existing={existing}
                        data={{
                          accounts: accountList,
                          projects: projectList,
                          costCentres: costCentres.data ?? [],
                          periods: periods.status === 'success' ? (periods.data ?? []) : null,
                        }}
                      />
                    )}
                  </div>
                )
              }}
            </ResourceView>
          )}
        </ResourceView>
      )}
    </ResourceView>
  )
}

export function JournalNewPage() {
  const company = useGlCompany()
  return (
    <>
      <PageHeader title="New journal">Prepare a manual journal in {company.code}. You can save it as a draft or submit it for approval.</PageHeader>
      <RequirePermission permission="gl.journals.prepare" what="journal preparation">
        <FormLoader existingId={null} />
      </RequirePermission>
    </>
  )
}

export function JournalEditPage() {
  const params = useParams()
  const id = Number(params.id)
  return (
    <>
      <PageHeader title="Edit draft journal">Change the draft, then save it or submit it for approval.</PageHeader>
      <RequirePermission permission="gl.journals.prepare" what="journal preparation">
        {Number.isInteger(id) && id > 0 ? (
          <FormLoader key={id} existingId={id} />
        ) : (
          <EmptyState title="Journal not found">There is no journal at this address.</EmptyState>
        )}
      </RequirePermission>
    </>
  )
}
