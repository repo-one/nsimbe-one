import { useId, useState, type FormEvent, type ReactNode } from 'react'
import { useParams } from 'react-router'
import { EmptyState } from '../../components/DataState'
import { PageHeader } from '../../components/PageHeader'
import { RequirePermission } from '../../components/RequirePermission'
import { formatDate, formatTimestamp } from '../../services/format'
import { formatCenti, parseCenti } from '../../services/quantity'
import { payrollApi } from '../../services/payrollApi'
import { COMPONENT_KEYS, type NetPayCandidate, type Payslip, type Run } from '../../types/workforce'
import { Figure, type RowColumn } from '../bank/bankUi'
import { useDocLink, type ActionSpec, type DetailContext } from '../documents/documentCommon'
import { ActionBar, Amount, BackLink, DetailList, DetailShell, Field, Note, ResultNotice } from '../documents/DocumentUi'
import { ErrorSummary, FormActions, FormField } from '../documents/FormKit'
import { summaryItems, useSubmission } from '../documents/formState'
import { ConfirmDialog } from '../gl/GlUi'
import { JournalRef, RowList, Statement } from '../projects/projectsUi'
import { COMPONENT_LABEL, FIGURE_LABEL, FIGURE_ORDER, figureTestKey } from './payrollCommon'
import { JournalLines, PayrollLink, RunStatusChip, ScopeWarning, StatusChain } from './payrollUi'

// ---- A button with a confirmation dialog -------------------------------------------------------------------------------

interface ConfirmButtonProps {
  label: string
  title: string
  description: string
  confirmLabel: string
  primary?: boolean
  run: () => Promise<string>
  onDone: (message: string) => void
}

/** One action of the run page that is not part of the action bar (net pay, adoption): button, then a confirmation. */
function ConfirmButton({ label, title, description, confirmLabel, primary, run, onDone }: ConfirmButtonProps) {
  const [open, setOpen] = useState(false)
  return (
    <>
      <button type="button" className={primary ? 'btn-primary' : 'btn-secondary'} onClick={() => setOpen(true)}>
        {label}
      </button>
      {open ? (
        <ConfirmDialog
          title={title}
          description={description}
          confirmLabel={confirmLabel}
          onCancel={() => setOpen(false)}
          onConfirm={async () => {
            const message = await run()
            setOpen(false)
            onDone(message)
          }}
        />
      ) : null}
    </>
  )
}

// ---- Overtime inputs ----------------------------------------------------------------------------------------------------

function OvertimeForm({ run, onDone }: { run: Run; onDone: (message: string) => void }) {
  const base = useId()
  const submission = useSubmission()
  const [drafts, setDrafts] = useState<Record<number, string>>(() => Object.fromEntries(run.payslips.map((slip) => [slip.employee_id, formatCenti(slip.overtime_hours_centi).replaceAll(',', '')])))
  const [errors, setErrors] = useState<Record<string, string>>({})
  const idOf = (slip: Payslip) => `${base}-${slip.employee_id}`

  async function save(event: FormEvent) {
    event.preventDefault()
    const found: Record<string, string> = {}
    const items: { employee_id: number; overtime_hours_centi: number }[] = []
    for (const slip of run.payslips) {
      const parsed = parseCenti(drafts[slip.employee_id] ?? '', 'overtime hours')
      if (parsed.ok) items.push({ employee_id: slip.employee_id, overtime_hours_centi: parsed.centi })
      else found[String(slip.employee_id)] = parsed.error
    }
    setErrors(found)
    if (Object.keys(found).length > 0) {
      submission.stop()
      return
    }
    await submission.run(async () => {
      await payrollApi.setInputs(run.id, { items })
      onDone('Overtime hours were saved. Calculate the payslips to apply them.')
    })
  }
  const shown = submission.tried ? errors : {}
  const items = summaryItems(
    run.payslips.map((slip) => ({ key: String(slip.employee_id), label: `Overtime hours for ${slip.employee_number}`, id: idOf(slip) })),
    shown,
    submission.problem?.message ?? null,
  )
  return (
    <form onSubmit={save} noValidate className="panel space-y-3 p-4 max-md:p-3" aria-label="Overtime hours">
      <h2>Overtime hours</h2>
      <p className="meta">Hours worked beyond standard hours, per employee, to 2 decimal places. They are paid at the rule set's overtime multiplier. After saving, calculate the payslips again.</p>
      <ErrorSummary items={items} attempt={submission.attempt} />
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
        {run.payslips.map((slip) => (
          <FormField key={slip.employee_id} id={idOf(slip)} label={`Overtime hours: ${slip.employee_name} (${slip.employee_number})`} required error={shown[String(slip.employee_id)]}>
            {(props) => <input {...props} className="field w-32" inputMode="decimal" value={drafts[slip.employee_id] ?? ''} onChange={(event) => setDrafts((current) => ({ ...current, [slip.employee_id]: event.target.value }))} />}
          </FormField>
        ))}
      </div>
      <FormActions busy={submission.busy} saveLabel="Save overtime hours" />
    </form>
  )
}

// ---- Payslips, totals, figures -----------------------------------------------------------------------------------------

const isCalculated = (run: Run) => run.payslips.length > 0 && run.payslips.every((slip) => slip.components.gross_pay_minor !== null)

function PayslipTable({ run }: { run: Run }) {
  const code = run.currency_code
  const columns: RowColumn<Payslip>[] = [
    {
      key: 'employee',
      header: 'Employee',
      rowHeader: true,
      cell: (row) => (
        <>
          <PayrollLink to={`/payroll/runs/${run.id}/payslips/${row.employee_id}`} className="code">
            {row.employee_number}
          </PayrollLink>
          <br />
          <span className="meta">
            {row.employee_name}, {row.job_title}
          </span>
        </>
      ),
    },
    { key: 'hours', header: 'Overtime hours', align: 'right', cell: (row) => <span className="num">{formatCenti(row.overtime_hours_centi)}</span> },
    ...COMPONENT_KEYS.map(
      (key): RowColumn<Payslip> => ({
        key,
        header: COMPONENT_LABEL[key],
        align: 'right',
        cell: (row) => {
          const value = row.components[key]
          return (
            <span data-testid={`pr-${row.employee_number}-${key}`}>
              {value === null ? <span className="meta">Not calculated</span> : <Amount minor={value} code={code} />}
            </span>
          )
        },
      }),
    ),
  ]
  return <RowList label="Payslips of this run" rows={run.payslips} columns={columns} rowKey={(row) => row.employee_id} testId="payslip-table" />
}

function Totals({ run }: { run: Run }) {
  const code = run.currency_code
  return (
    <section aria-labelledby="totals-heading" className="space-y-2">
      <h2 id="totals-heading">Totals of the run</h2>
      <dl aria-label="Totals of the run" className="panel p-4 max-md:p-3">
        {COMPONENT_KEYS.map((key) => (
          <Figure key={key} term={COMPONENT_LABEL[key]} testId={`pr-total-${key}`} strong={key === 'net_pay_minor' || key === 'employer_cost_minor'}>
            <Amount minor={run.totals[key]} code={code} />
          </Figure>
        ))}
      </dl>
      <h2 id="figures-heading" className="pt-2">
        Headline figures
      </h2>
      <p className="meta">The three balances are the ledger balances at {formatDate(run.figures_as_at)}, as credit balances.</p>
      <dl aria-labelledby="figures-heading" className="panel p-4 max-md:p-3">
        {FIGURE_ORDER.map((key) => (
          <Figure key={key} term={FIGURE_LABEL[key]} testId={`pr-figure-${figureTestKey(key, run.figures_as_at)}`}>
            <Amount minor={run.figures[key]} code={code} />
          </Figure>
        ))}
      </dl>
    </section>
  )
}

// ---- Journal ----------------------------------------------------------------------------------------------------------------

function JournalSection({ run }: { run: Run }) {
  const code = run.currency_code
  return (
    <section aria-labelledby="journal-heading" className="space-y-2">
      <h2 id="journal-heading">Payroll journal</h2>
      {run.journal ? (
        <p data-testid="run-journal">
          Posted by this run as <JournalRef id={run.journal.id} number={run.journal.journal_number} />, dated {formatDate(run.gl_date)}. The journal is aggregated by account and carries no project or counterparty dimension.
        </p>
      ) : null}
      {run.journal_preview ? (
        <div className="space-y-2" data-testid="journal-preview">
          <p className="meta">
            As the run would post it when approved, dated {formatDate(run.journal_preview.gl_date)}: {run.journal_preview.description}. Nothing is posted until the run is approved.
          </p>
          <JournalLines label="Payroll journal preview" lines={run.journal_preview.lines} code={code} />
          <p className="meta">
            Total Dr (debit) <Amount minor={run.journal_preview.totals.dr_functional_minor} code={code} />; total Cr (credit) <Amount minor={run.journal_preview.totals.cr_functional_minor} code={code} />.
          </p>
        </div>
      ) : null}
      {!run.journal && !run.journal_preview ? <p className="meta">The journal is shown once the payslips are calculated.</p> : null}
    </section>
  )
}

// ---- Net pay ------------------------------------------------------------------------------------------------------------------

function differenceText(difference: Record<string, unknown>): string {
  const parts = Object.entries(difference).map(([key, value]) => `${key.replaceAll('_', ' ')}: ${typeof value === 'string' || typeof value === 'number' ? String(value) : JSON.stringify(value)}`)
  return parts.join('; ')
}

function CandidateCard({ run, candidate, onDone }: { run: Run; candidate: NetPayCandidate; onDone: (message: string) => void }) {
  const code = run.currency_code
  const canAdopt = run.allowed_actions.includes('adopt_net_pay') && candidate.adoptable
  const name = candidate.journal_number ?? `journal ${candidate.journal_id}`
  return (
    <article className="panel space-y-3 p-4 max-md:p-3" aria-label={`Existing journal ${name}`} data-testid={`candidate-${candidate.journal_id}`}>
      <h3 className="text-base font-semibold">
        Existing manual journal <JournalRef id={candidate.journal_id} number={candidate.journal_number} />
      </h3>
      <p className="meta">
        Dated {formatDate(candidate.gl_date)}
        {candidate.reference ? `, reference ${candidate.reference}` : ''}: {candidate.description}
      </p>
      <p>
        {candidate.adoptable ? (
          <strong>It matches this run's net pay exactly, so it can be adopted instead of posting a second net pay journal.</strong>
        ) : (
          <strong>It does not match this run's net pay, so it cannot be adopted.</strong>
        )}
      </p>
      {candidate.differences.length > 0 ? (
        <ul className="list-disc space-y-1 pl-5" aria-label="Differences from the run's net pay">
          {candidate.differences.map((difference, index) => (
            <li key={index}>{differenceText(difference)}</li>
          ))}
        </ul>
      ) : null}
      {candidate.blocks_posting && !candidate.adoptable ? <Note tone="warn">This journal already carries the net pay, so the run cannot post a second one. Correct or reverse the journal first.</Note> : null}
      <div className="grid gap-4 md:grid-cols-2">
        <div className="min-w-0 space-y-2">
          <h4 className="font-semibold">Existing journal</h4>
          <JournalLines label={`Lines of existing journal ${name}`} lines={candidate.lines} code={code} />
        </div>
        <div className="min-w-0 space-y-2">
          <h4 className="font-semibold">This run's net pay journal</h4>
          {run.net_pay_preview ? <JournalLines label="Lines of this run's net pay journal" lines={run.net_pay_preview.lines} code={code} /> : <p className="meta">No preview was sent.</p>}
        </div>
      </div>
      {canAdopt ? (
        <ConfirmButton
          primary
          label={`Adopt ${name} as the net pay journal`}
          title={`Adopt ${name}?`}
          description="The existing journal is linked to this run as its net pay journal. Nothing new is posted, and the run becomes paid. This cannot be undone."
          confirmLabel="Adopt journal"
          run={async () => {
            await payrollApi.adoptNetPay(run.id, candidate.journal_id)
            return `Journal ${name} was adopted as the net pay journal of ${run.run_number}.`
          }}
          onDone={onDone}
        />
      ) : null}
    </article>
  )
}

function NetPaySection({ run, onDone }: { run: Run; onDone: (message: string) => void }) {
  const code = run.currency_code
  const blocked = run.net_pay_candidates.some((candidate) => candidate.blocks_posting)
  return (
    <section aria-labelledby="net-pay-heading" className="space-y-3">
      <h2 id="net-pay-heading">Net pay</h2>
      {run.net_pay_journal ? (
        <p data-testid="run-net-pay-journal">
          {run.net_pay_mode === 'adopted' ? 'An existing manual journal was adopted as the net pay journal' : 'Posted by this run'}: <JournalRef id={run.net_pay_journal.id} number={run.net_pay_journal.journal_number} />.
          {run.adopted_by ? ` Adopted by ${run.adopted_by.full_name}.` : ''} Net pay of <Amount minor={run.totals.net_pay_minor} code={code} /> is settled.
        </p>
      ) : run.status === 'approved' ? (
        <div className="space-y-3">
          <p>
            Net pay to pay out: <Amount minor={run.totals.net_pay_minor} code={code} />, from {run.bank_account.code} (account {run.bank_account.gl_account_code}).
          </p>
          {run.net_pay_candidates.map((candidate) => (
            <CandidateCard key={candidate.journal_id} run={run} candidate={candidate} onDone={onDone} />
          ))}
          {run.net_pay_candidates.length === 0 && run.net_pay_preview ? (
            <div className="space-y-2" data-testid="net-pay-preview">
              <p className="meta">As the run would post it: Dr (debit) net wages payable 2230 and Cr (credit) the bank account, dated {formatDate(run.net_pay_preview.gl_date)}.</p>
              <JournalLines label="Net pay journal preview" lines={run.net_pay_preview.lines} code={code} />
            </div>
          ) : null}
          {run.allowed_actions.includes('pay') && !blocked ? (
            <p>
              <ConfirmButton
                primary
                label="Post net pay"
                title="Post net pay?"
                description={`Posts the net pay journal for ${run.run_number} (Dr 2230, Cr ${run.bank_account.gl_account_code}) and makes the run paid. This cannot be undone.`}
                confirmLabel="Post net pay"
                run={async () => {
                  await payrollApi.pay(run.id)
                  return `Net pay of ${run.run_number} was posted.`
                }}
                onDone={onDone}
              />
            </p>
          ) : null}
          {run.net_pay_candidates.length > 0 && !run.allowed_actions.includes('adopt_net_pay') && !run.allowed_actions.includes('pay') ? <p className="meta">Waiting for a user who may adopt or post the net pay.</p> : null}
        </div>
      ) : (
        <p className="meta">Net pay is settled after the run is approved: either the run posts it, or an existing manual journal for exactly this amount is adopted.</p>
      )}
    </section>
  )
}

// ---- The page ------------------------------------------------------------------------------------------------------------------

function RunView({ run, context }: { run: Run; context: DetailContext }) {
  const link = useDocLink()
  const specs: Record<string, ActionSpec | undefined> = {
    calculate: {
      label: 'Calculate payslips',
      title: `Calculate ${run.run_number}?`,
      description: 'Calculates every payslip from the salaries, allowances, deductions and overtime hours, using the entity rule set. It can be repeated until the run is submitted.',
      confirmLabel: 'Calculate',
      run: async () => {
        await payrollApi.calculate(run.id)
        return { message: `The payslips of ${run.run_number} were calculated.` }
      },
    },
    submit: {
      label: 'Submit for approval',
      title: `Submit ${run.run_number} for approval?`,
      description: 'After submission the payslips are frozen and someone else must approve the run.',
      confirmLabel: 'Submit',
      variant: 'primary',
      run: async () => {
        await payrollApi.submit(run.id)
        return { message: `${run.run_number} was submitted for approval.` }
      },
    },
    approve: {
      label: 'Approve and post payroll journal',
      title: `Approve ${run.run_number}?`,
      description: `Approval is recorded under your name and posts the payroll journal dated ${formatDate(run.gl_date)}. It cannot be undone.`,
      confirmLabel: 'Approve',
      variant: 'primary',
      run: async () => {
        await payrollApi.approve(run.id)
        return { message: `${run.run_number} was approved and its payroll journal was posted.` }
      },
    },
    reject: {
      label: 'Reject',
      title: `Reject ${run.run_number}?`,
      description: 'The run returns to draft and the preparer sees your reason.',
      confirmLabel: 'Reject',
      fields: [{ key: 'reason', label: 'Reason', type: 'textarea', required: true, min: 3, max: 500 }],
      run: async (values) => {
        await payrollApi.reject(run.id, values.reason ?? '')
        return { message: `${run.run_number} was rejected and returned to draft.` }
      },
    },
  }
  const own = run.status === 'pending_approval' && run.allowed_actions.every((action) => action !== 'approve' && action !== 'reject')
  return (
    <>
      <PageHeader title={`Payroll run ${run.run_number}`}>
        {run.pay_group}, {formatDate(run.pay_period_start)} to {formatDate(run.pay_period_end)}. All rules are illustrative.
      </PageHeader>
      <div className="space-y-5">
        <BackLink to={link('/payroll/runs')}>Back to payroll runs</BackLink>
        <ResultNotice result={context.result} />
        <ScopeWarning value={run.scope_warning} />
        <div className="flex flex-wrap items-center gap-3">
          <RunStatusChip status={run.status} />
        </div>
        {run.last_rejection ? (
          <Note testId="last-rejection">
            Rejected by {run.last_rejection.by.full_name} on {formatTimestamp(run.last_rejection.at)}. Reason: {run.last_rejection.reason}
          </Note>
        ) : null}
        <StatusChain status={run.status} />
        <section aria-labelledby="run-details-heading">
          <h2 id="run-details-heading">Run details</h2>
          <DetailList>
            <Field term="Pay group">
              <span className="code">{run.pay_group}</span>
            </Field>
            <Field term="Pay period">
              {formatDate(run.pay_period_start)} to {formatDate(run.pay_period_end)}
            </Field>
            <Field term="Pay date">{formatDate(run.pay_date)}</Field>
            <Field term="GL date">{formatDate(run.gl_date)}</Field>
            <Field term="Employees">{run.employee_count}</Field>
            <Field term="Rule set">
              <PayrollLink to="/payroll/rules" className="code">
                {run.rule_set_code}
              </PayrollLink>{' '}
              <span className="meta">illustrative</span>
            </Field>
            <Field term="Net pay paid from">
              {run.bank_account.code} {run.bank_account.name} (account {run.bank_account.gl_account_code})
            </Field>
            <Field term="Prepared by">{run.prepared_by.full_name}</Field>
            {run.submitted_by ? <Field term="Submitted by">{run.submitted_by.full_name}</Field> : null}
            {run.approved_by ? <Field term="Approved by">{run.approved_by.full_name}</Field> : null}
            {run.adopted_by ? <Field term="Net pay journal adopted by">{run.adopted_by.full_name}</Field> : null}
          </DetailList>
        </section>
        {own ? <Note testId="sod-note">You cannot approve or reject this run: its preparer, and any user without payroll approval, may not (segregation of duties). A different user must decide it.</Note> : null}
        <ActionBar allowed={run.allowed_actions} order={['calculate', 'submit', 'approve', 'reject']} specs={specs} onDone={context.done} emptyText="" />
        {run.allowed_actions.includes('set_inputs') ? <OvertimeForm run={run} onDone={context.done} /> : null}
        <section aria-labelledby="payslips-heading" className="space-y-2">
          <h2 id="payslips-heading">Payslips</h2>
          {run.payslips.length === 0 ? <EmptyState title="No employees on this run">The run has no employees yet.</EmptyState> : <PayslipTable run={run} />}
          {!isCalculated(run) ? <p className="meta">The payslips have not been calculated yet.</p> : null}
        </section>
        {isCalculated(run) ? <Totals run={run} /> : null}
        <JournalSection run={run} />
        <NetPaySection run={run} onDone={context.done} />
        <section aria-labelledby="related-heading" className="space-y-2">
          <h2 id="related-heading">Related</h2>
          <ul className="list-disc space-y-1 pl-5">
            <li>
              <PayrollLink to={`/payroll/runs/${run.id}/allocation`}>Cost allocation of this run</PayrollLink> (memo, not posted)
            </li>
            <li>
              <PayrollLink to="/payroll/liabilities">PAYE and NIC, pension, net wages and loan balances</PayrollLink>
            </li>
          </ul>
        </section>
        <Statement>The payroll journal carries no project or counterparty dimension, so it does not change any project's actual cost. The split of employer cost to projects is a memo allocation only.</Statement>
      </div>
    </>
  )
}

function Guard({ children }: { children: ReactNode }) {
  return (
    <RequirePermission permission="payroll.read" what="payroll runs">
      {children}
    </RequirePermission>
  )
}

export function RunDetailPage() {
  const id = Number(useParams().id)
  if (!Number.isInteger(id) || id <= 0) {
    return (
      <EmptyState title="Payroll run not found">
        That address is not a payroll run. <PayrollLink to="/payroll/runs">Back to payroll runs</PayrollLink>
      </EmptyState>
    )
  }
  return (
    <Guard>
      <DetailShell id={id} what="payroll run" load={(runId, signal) => payrollApi.run(runId, signal)}>
        {(run, context) => <RunView run={run} context={context} />}
      </DetailShell>
    </Guard>
  )
}
