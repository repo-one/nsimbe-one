import { useId, useState, type ReactNode } from 'react'
import { Link, useLocation } from 'react-router'
import { ResourceView } from '../../components/DataState'
import { AlertIcon, CheckIcon } from '../../components/icons'
import { useResource } from '../../hooks/useResource'
import { formatDate } from '../../services/format'
import { timesheetsApi } from '../../services/timesheetsApi'
import type { RowColumn } from '../bank/bankUi'
import { useDocLink } from '../documents/documentCommon'
import { Amount, GuardedLink, Note } from '../documents/DocumentUi'
import type { CostFlow, CostFlowActualLine, CostFlowJournal, CostFlowJournalLine } from '../../types/workforce'
import { DrCr, JournalRef, RowList } from '../projects/projectsUi'

/** One labelled figure of the cost flow. The test id sits on the value, so it holds exactly the figure. */
function FigureRow({ term, testId, children, note }: { term: string; testId: string; children: ReactNode; note?: string }) {
  return (
    <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-0.5 border-b border-line py-1.5 last:border-b-0">
      <dt className="text-sm text-ink-700">{term}</dt>
      <dd className="num min-w-0 break-words text-right font-medium">
        <span data-testid={testId}>{children}</span>
        {note ? <span className="meta block font-normal">{note}</span> : null}
      </dd>
    </div>
  )
}

function journalColumns(code: string): RowColumn<CostFlowJournalLine>[] {
  return [
    { key: 'line', header: 'Line', rowHeader: true, cell: (row) => <span className="num">{row.line}</span> },
    { key: 'account', header: 'Account', cell: (row) => <span className="code">{row.account}</span> },
    { key: 'side', header: 'Debit or credit', cell: (row) => (row.side === 'Dr' ? 'Dr (debit)' : 'Cr (credit)') },
    { key: 'amount', header: 'Amount', align: 'right', cell: (row) => <Amount minor={row.transaction_amount_minor} code={row.currency_code || code} /> },
    {
      key: 'dimension',
      header: 'Carries',
      cell: (row) =>
        row.project ? (
          <>Project {row.project}</>
        ) : row.counterparty_code ? (
          <>
            {row.counterparty_type} {row.counterparty_code}
          </>
        ) : row.bank_ref ? (
          <>Bank line {row.bank_ref}</>
        ) : (
          <span className="meta">No dimension</span>
        ),
    },
  ]
}

function JournalBlock({ journal, testId, linkTestId, code }: { journal: CostFlowJournal; testId: string; linkTestId: string; code: string }) {
  return (
    <div className="space-y-2" data-testid={testId}>
      <p>
        <span data-testid={linkTestId}>
          <JournalRef id={journal.journal_id} number={journal.journal_number} />
        </span>{' '}
        <span className="meta">dated {formatDate(journal.gl_date)}, {journal.status}</span>
      </p>
      <RowList label={`Lines of ${journal.journal_number ?? 'the journal'}`} rows={journal.lines} columns={journalColumns(code)} rowKey={(row) => row.line} />
      <p className="meta">
        Total debits <Amount minor={journal.total_debit_minor} code={code} /> and total credits <Amount minor={journal.total_credit_minor} code={code} />.
      </p>
    </div>
  )
}

function actualColumns(code: string): RowColumn<CostFlowActualLine>[] {
  return [
    {
      key: 'source',
      header: 'Journal',
      rowHeader: true,
      cell: (row) => (
        <>
          {row.journal_id !== null ? <JournalRef id={row.journal_id} number={row.journal_number} /> : <span className="code">{row.journal_number}</span>}
          {row.line_number !== null ? <span className="meta"> line {row.line_number}</span> : null}
        </>
      ),
    },
    { key: 'date', header: 'GL date', cell: (row) => (row.gl_date ? <span className="num whitespace-nowrap">{formatDate(row.gl_date)}</span> : '') },
    { key: 'project', header: 'Project', cell: (row) => row.project_code },
    { key: 'category', header: 'Project cost category', cell: (row) => row.category },
    { key: 'account', header: 'Account', cell: (row) => (row.account_code ? <span className="code">{row.account_code}</span> : '') },
    { key: 'amount', header: 'Amount', align: 'right', cell: (row) => <DrCr minor={row.amount_minor} code={code} /> },
  ]
}

function Step({ n, name, title, done, children }: { n: number; name: string; title: string; done: boolean; children: ReactNode }) {
  return (
    <li className="panel space-y-2 p-3" data-testid={`flow-step-${name}`} data-done={done}>
      <h3 className="flex items-center gap-2 text-base">
        {done ? <CheckIcon className="size-5 shrink-0" /> : <AlertIcon className="size-5 shrink-0" />}
        <span>
          {n}. {title} <span className="meta font-normal">({done ? 'Done' : 'Not yet'})</span>
        </span>
      </h3>
      {children}
    </li>
  )
}

function CostFlowBody({ flow }: { flow: CostFlow }) {
  const docLink = useDocLink()
  const code = flow.timesheet.currency_code
  const f = flow.figures
  const { links, reconciliation: recon, disputed } = flow
  const contingent = disputed.contingent_liability
  return (
    <div className="space-y-4">
      <Note tone="info" testId="wf-note">
        {flow.note} Read-only: opening this view posts nothing and changes no journal. {flow.journals_referencing.count} journal{flow.journals_referencing.count === 1 ? '' : 's'} reference this timesheet.
      </Note>

      <dl aria-label="Cost flow figures" className="panel p-4" data-testid="wf-figures">
        <FigureRow term="Hours submitted" testId="wf-b-hours_submitted">
          {f.hours_submitted} h
        </FigureRow>
        <FigureRow term="Hours approved" testId="wf-b-hours_approved">
          {f.hours_approved} h
        </FigureRow>
        <FigureRow term="Hours disputed" testId="wf-b-hours_disputed">
          {f.hours_disputed} h
        </FigureRow>
        <FigureRow term="Submitted value" testId="wf-b-submitted_value_not_posted_minor" note="Not posted">
          <Amount minor={f.submitted_value_not_posted_minor} code={code} />
        </FigureRow>
        <FigureRow term="Approved hours payable" testId="wf-b-approved_hours_payable_minor" note="Approved hours multiplied by the hourly rate">
          <Amount minor={f.approved_hours_payable_minor} code={code} />
        </FigureRow>
        <FigureRow term="Disputed value" testId="wf-b-disputed_value_not_posted_minor" note="Not posted and not payable">
          <Amount minor={f.disputed_value_not_posted_minor} code={code} />
        </FigureRow>
        <FigureRow term="Project subcontractor cost from this timesheet" testId="wf-b-project_lct_subcontractor_cost_minor" note={`Actual cost of project ${flow.project_actual.project_code}, category subcontract`}>
          <Amount minor={f.project_lct_subcontractor_cost_minor} code={code} />
        </FigureRow>
        <FigureRow term="Amount paid" testId="wf-b-amount_paid_minor">
          <Amount minor={f.amount_paid_minor} code={code} />
        </FigureRow>
        <FigureRow term="Contractor balance after payment" testId="wf-b-contractor_balance_after_payment_minor">
          {f.contractor_balance_after_payment_minor === null ? <span>Not known until the invoice is posted</span> : <Amount minor={f.contractor_balance_after_payment_minor} code={code} />}
        </FigureRow>
        <FigureRow term="Timesheet status" testId="wf-b-timesheet_status">
          {f.timesheet_status}
        </FigureRow>
      </dl>

      <section aria-labelledby="wf-steps" className="space-y-2">
        <h3 id="wf-steps" className="text-base">
          Where the cost goes
        </h3>
        <ol className="space-y-2" aria-label="Cost flow steps">
          <Step n={1} name="timesheet" title="Approved timesheet" done>
            <p>
              <span className="code">{flow.timesheet.number}</span>, {flow.timesheet.contractor_name} on {flow.timesheet.assignment_number}, project {flow.timesheet.project_code}: {flow.hours.approved} approved hours at{' '}
              <Amount minor={flow.timesheet.hourly_rate_minor} code={code} /> an hour.
            </p>
          </Step>
          <Step n={2} name="self_bill" title="Self-billed invoice" done={flow.self_bill !== null}>
            {flow.self_bill && links.self_bill ? (
              <p>
                <Link to={docLink(`/ap/invoices/${links.self_bill.id}`)} className="code" data-testid="flow-link-self_bill">
                  {flow.self_bill.number}
                </Link>{' '}
                <span className="meta">dated {formatDate(flow.self_bill.invoice_date)}, {flow.self_bill.status}</span>, total <Amount minor={flow.self_bill.total_minor} code={code} />, approved hours only.
              </p>
            ) : (
              <p className="meta">No self-billed invoice has been created for this timesheet yet.</p>
            )}
          </Step>
          <Step n={3} name="b_j1" title="Journal posted on approval of the invoice" done={flow.b_j1 !== null}>
            {flow.b_j1 ? (
              <JournalBlock journal={flow.b_j1} testId="flow-b_j1" linkTestId="flow-link-b_j1" code={code} />
            ) : (
              <p className="meta">Nothing is posted until the self-billed invoice is approved.</p>
            )}
          </Step>
          <Step n={4} name="project_actual" title="Project actual cost" done={flow.project_actual.lines.length > 0}>
            {links.project_actual_costs ? (
              <p>
                <GuardedLink permission="projects.finance.read" to={docLink(`/projects/${links.project_actual_costs.id}/costs`)}>
                  <span data-testid="flow-link-project_actual_costs">Open the costs page of project {links.project_actual_costs.number ?? flow.project_actual.project_code}</span>
                </GuardedLink>{' '}
                <span className="meta">(as at {formatDate(flow.project_actual.as_at)})</span>
              </p>
            ) : null}
            {flow.project_actual.lines.length > 0 ? (
              <RowList label="Project actual cost lines from this timesheet" rows={flow.project_actual.lines} columns={actualColumns(code)} rowKey={(row) => `${row.journal_id}:${row.line_number}`} testId="flow-project-lines" />
            ) : (
              <p className="meta">No project actual cost line exists for this timesheet yet.</p>
            )}
            <p className="meta">
              From this timesheet: <Amount minor={flow.project_actual.from_this_timesheet_minor} code={code} />.
            </p>
          </Step>
          <Step n={5} name="payment" title="Payment" done={flow.payment !== null}>
            {flow.payment ? (
              <p>
                <Link to={docLink('/ap/payment-batches', { search: flow.payment.number })} className="code" data-testid="flow-link-payment">
                  {flow.payment.number}
                </Link>{' '}
                <span className="meta">
                  {flow.payment.payment_date ? `paid ${formatDate(flow.payment.payment_date)}` : 'not yet paid'}
                  {flow.payment.batch_number ? `, batch ${flow.payment.batch_number}` : ''}
                </span>
                , <Amount minor={flow.payment.amount_minor} code={flow.payment.currency_code} />.
              </p>
            ) : (
              <p className="meta">No payment has been made for this timesheet yet.</p>
            )}
          </Step>
          <Step n={6} name="b_j2" title="Journal posted on payment" done={flow.b_j2 !== null}>
            {flow.b_j2 ? (
              <JournalBlock journal={flow.b_j2} testId="flow-b_j2" linkTestId="flow-link-b_j2" code={code} />
            ) : (
              <p className="meta">Nothing is posted until the payment is made.</p>
            )}
          </Step>
        </ol>
      </section>

      <section aria-labelledby="wf-recon" className="space-y-2">
        <h3 id="wf-recon" className="text-base">
          Reconciliation
        </h3>
        <p className="meta">Approved hours multiplied by the rate should equal the self-billed invoice total, the 5200 line of the journal, the project actual cost from this timesheet and the amount paid.</p>
        <dl aria-label="Cost flow reconciliation" className="panel p-4">
          <FigureRow term="Approved hours times rate" testId="wf-recon-approved_hours_x_rate_minor">
            <Amount minor={recon.approved_hours_x_rate_minor} code={code} />
          </FigureRow>
          <FigureRow term="Self-billed invoice total" testId="wf-recon-self_bill_total_minor">
            {recon.self_bill_total_minor === null ? 'None yet' : <Amount minor={recon.self_bill_total_minor} code={code} />}
          </FigureRow>
          <FigureRow term="5200 line of the journal" testId="wf-recon-journal_5200_line_minor">
            {recon.journal_5200_line_minor === null ? 'None yet' : <Amount minor={recon.journal_5200_line_minor} code={code} />}
          </FigureRow>
          <FigureRow term="Project actual cost from this timesheet" testId="wf-recon-project_actual_from_timesheet_minor">
            {recon.project_actual_from_timesheet_minor === null ? 'None yet' : <Amount minor={recon.project_actual_from_timesheet_minor} code={code} />}
          </FigureRow>
          <FigureRow term="Amount paid" testId="wf-recon-amount_paid_minor">
            {recon.amount_paid_minor === null ? 'None yet' : <Amount minor={recon.amount_paid_minor} code={code} />}
          </FigureRow>
        </dl>
        {recon.reconciled ? (
          <p className="flex items-center gap-2 font-semibold" data-testid="wf-recon-result">
            <CheckIcon className="size-5" />
            Reconciled: all five figures agree.
          </p>
        ) : (
          <p className="flex items-start gap-2 font-semibold" data-testid="wf-recon-result">
            <AlertIcon className="mt-0.5 size-5" />
            <span>
              Not reconciled yet{recon.missing.length > 0 ? `: ${recon.missing.join(', ')} not available` : ''}
              {recon.difference_minor !== 0 ? (
                <>
                  ; the largest difference is <Amount minor={recon.difference_minor} code={code} />
                </>
              ) : null}
              .
            </span>
          </p>
        )}
      </section>

      <section aria-labelledby="wf-disputed" className="panel space-y-2 border-warn-700 p-4" data-testid="wf-disputed">
        <h3 id="wf-disputed" className="text-base">
          Disputed hours: contingent liability, disclosed and not provided
        </h3>
        {contingent ? (
          <>
            <p data-testid="wf-contingent-statement">{contingent.statement}</p>
            <p>
              {contingent.hours_disputed} h disputed, valued at <Amount minor={contingent.amount_minor} code={contingent.currency_code} />. Recognition: disclosed, not provided ({contingent.standard}).
            </p>
            <p data-testid="wf-dispute-reason">
              <span className="meta">Reason for the dispute: </span>
              {contingent.dispute_reason ?? 'None recorded'}
            </p>
          </>
        ) : (
          <p className="meta">No hours are disputed on this timesheet.</p>
        )}
        {disputed.has_no_books_effect ? (
          <p className="flex items-start gap-2" data-testid="wf-no-books-effect">
            <CheckIcon className="mt-0.5 size-5 shrink-0" />
            <span>
              The disputed hours have no effect on the books: no journal line, ledger entry, accrual ({disputed.accrual_2150_entries} entries in 2150), payable or payment exists for them. Posted to 5200 above the approved value:{' '}
              <Amount minor={disputed.posted_5200_over_approved_minor} code={code} />; payable above the approved value: <Amount minor={disputed.payable_2100_over_approved_minor} code={code} />; paid above the approved value:{' '}
              <Amount minor={disputed.paid_over_approved_minor} code={code} />.
            </span>
          </p>
        ) : (
          <p className="flex items-start gap-2 font-semibold" data-testid="wf-books-effect">
            <AlertIcon className="mt-0.5 size-5 shrink-0" />
            <span>The books carry more than the approved hours: investigate before relying on this timesheet.</span>
          </p>
        )}
      </section>
    </div>
  )
}

/**
 * "Cost flow" on a timesheet: every scenario-B figure, and the chain from the approved hours to the self-billed invoice, its
 * journal, the project actual cost, the payment and its journal. It loads only when opened (or when the address ends `#cost-flow`).
 */
export function CostFlowSection({ timesheetId }: { timesheetId: number }) {
  const location = useLocation()
  const [open, setOpen] = useState(location.hash === '#cost-flow')
  const panel = useId()
  return (
    <section aria-labelledby="cost-flow-heading" className="space-y-3" id="cost-flow" data-testid="cost-flow-section">
      <h2 id="cost-flow-heading">Cost flow</h2>
      <p className="meta">How the approved hours reach the ledger and the project: self-billed invoice, journal, project actual cost, payment and its journal.</p>
      <button type="button" className="btn-secondary" aria-expanded={open} aria-controls={panel} onClick={() => setOpen((value) => !value)}>
        {open ? 'Hide cost flow' : 'Show cost flow'}
      </button>
      <div id={panel}>{open ? <CostFlowLoader timesheetId={timesheetId} /> : null}</div>
    </section>
  )
}

function CostFlowLoader({ timesheetId }: { timesheetId: number }) {
  const resource = useResource(`cost-flow:${timesheetId}`, (signal) => timesheetsApi.costFlow(timesheetId, signal))
  return (
    <ResourceView resource={resource} what="the cost flow" rows={6}>
      {(flow) => <CostFlowBody flow={flow} />}
    </ResourceView>
  )
}
