import { useId, useMemo, useState, type FormEvent } from 'react'
import { Link, useParams } from 'react-router'
import { useCan } from '../../app/permissions'
import { useMe } from '../../app/session-context'
import { EmptyState } from '../../components/DataState'
import { PlusIcon } from '../../components/icons'
import { PageHeader } from '../../components/PageHeader'
import { RequirePermission } from '../../components/RequirePermission'
import { apApi } from '../../services/apApi'
import { datePart } from '../../services/dates'
import { formatDate, formatTimestamp } from '../../services/format'
import { formatMoney } from '../../services/money'
import { centiToInputText, formatCenti } from '../../services/quantity'
import type { Timesheet, TimesheetAction, TimesheetStatus, TimesheetSummary } from '../../types/ap'
import { hoursText, useCompany, useCurrencyFor, useDocLink, type ActionSpec, type DetailContext } from '../documents/documentCommon'
import { DocumentList, type Column } from '../documents/DocumentList'
import { ActionBar, Amount, BackLink, DetailList, DetailShell, Field, JournalLinkText, Note, ResultNotice, StatusBadge } from '../documents/DocumentUi'
import { ErrorSummary, FormField } from '../documents/FormKit'
import { summaryItems } from '../documents/formState'
import { ConfirmDialog } from '../gl/GlUi'
import { CostFlowSection } from './CostFlowView'
import { computeApproval } from './timesheetMath'

const STATUS_FILTER: { value: TimesheetStatus; label: string }[] = [
  { value: 'submitted', label: 'Submitted' },
  { value: 'approved', label: 'Approved' },
  { value: 'partially_approved', label: 'Partly approved' },
  { value: 'rejected', label: 'Rejected' },
]

export function TimesheetsPage() {
  const company = useCompany()
  const can = useCan()
  const link = useDocLink()
  const columns: Column<TimesheetSummary>[] = [
    {
      key: 'number',
      header: 'Timesheet',
      rowHeader: true,
      sort: (row) => row.timesheet_number,
      cell: (row) => (
        <Link to={link(`/ap/timesheets/${row.id}`)} className="code">
          {row.timesheet_number}
        </Link>
      ),
    },
    {
      key: 'contractor',
      header: 'Contractor',
      sort: (row) => row.assignment.contractor.name,
      cell: (row) => (
        <>
          <span className="code">{row.assignment.contractor.code}</span> {row.assignment.contractor.name}
        </>
      ),
    },
    { key: 'assignment', header: 'Assignment', cell: (row) => <span className="code">{row.assignment.assignment_number}</span> },
    { key: 'project', header: 'Project', cell: (row) => row.assignment.project.code },
    {
      key: 'period',
      header: 'Period',
      sort: (row) => row.period_start,
      cell: (row) => (
        <span className="num whitespace-nowrap">
          {formatDate(row.period_start)} to {formatDate(row.period_end)}
        </span>
      ),
    },
    { key: 'status', header: 'Status', sort: (row) => row.status, cell: (row) => <StatusBadge status={row.status} /> },
    { key: 'submitted', header: 'Submitted hours', align: 'right', sort: (row) => row.hours_submitted_centi, cell: (row) => <span className="num">{row.hours_submitted}</span> },
    { key: 'approved', header: 'Approved hours', align: 'right', cell: (row) => <span className="num">{hoursText(row.hours_approved)}</span> },
    { key: 'disputed', header: 'Disputed hours', align: 'right', cell: (row) => <span className="num">{hoursText(row.hours_disputed)}</span> },
    {
      key: 'payable',
      header: 'Payable (approved hours)',
      align: 'right',
      sort: (row) => row.approved_payable_minor,
      cell: (row) => (row.hours_approved === null ? <span className="meta">Not decided</span> : <Amount minor={row.approved_payable_minor} code={row.currency_code} />),
    },
  ]
  return (
    <>
      <PageHeader title="Timesheets">
        Contractor timesheets for {company.legal_name}. Only approved hours are payable; disputed hours never reach the ledger.
      </PageHeader>
      <RequirePermission permission="contractors.read" what="timesheets">
        {can('timesheets.record') ? (
          <p className="mb-3">
            <Link to={link('/ap/timesheets/new')} className="btn-primary no-underline hover:text-white">
              <PlusIcon />
              Record timesheet
            </Link>
          </p>
        ) : null}
        <DocumentList
          what="timesheets"
          statuses={STATUS_FILTER}
          load={(params, signal) => apApi.timesheets(params, signal)}
          columns={columns}
          rowKey={(row) => row.id}
          totals={[
            { label: 'Submitted value (not posted)', read: (row) => ({ currency: row.currency_code, minor: row.submitted_value_minor }) },
            { label: 'Payable (approved hours)', read: (row) => ({ currency: row.currency_code, minor: row.approved_payable_minor }) },
            { label: 'Disputed value (not payable)', read: (row) => ({ currency: row.currency_code, minor: row.disputed_value_minor }) },
          ]}
          emptyHint="Timesheets you record will be listed here."
          searchHint="Timesheet number, contractor code or name."
        />
      </RequirePermission>
    </>
  )
}

// ---- Detail and approval --------------------------------------------------------------------

function useTimesheetSpecs(timesheet: Timesheet): Record<string, ActionSpec> {
  const link = useDocLink()
  const name = timesheet.timesheet_number
  return {
    reject: {
      label: 'Reject whole timesheet',
      title: `Reject timesheet ${name}?`,
      description: 'All hours are disputed and nothing is payable. The recorder will see your reason.',
      confirmLabel: 'Reject timesheet',
      fields: [{ key: 'reason', label: 'Reason', type: 'textarea', required: true, min: 5, max: 500, hint: '5 to 500 characters.' }],
      run: async (values) => {
        await apApi.rejectTimesheet(timesheet.id, values.reason ?? '')
        return { message: `Timesheet ${name} rejected.` }
      },
    },
    self_bill: {
      label: 'Create self-billed invoice',
      variant: 'primary',
      title: `Create the self-billed invoice for ${name}?`,
      description: `The invoice bills the ${timesheet.hours_approved ?? '0.00'} approved hours only; disputed hours are not billed. It is saved as a draft and goes through invoice approval like any other.`,
      confirmLabel: 'Create invoice',
      fields: [
        { key: 'invoice_date', label: 'Invoice date', type: 'date', required: true, initial: timesheet.approved_at ? datePart(timesheet.approved_at) : '' },
        { key: 'number', label: 'Invoice number', type: 'text', required: false, max: 50, hint: 'Left blank, the number matching the timesheet is assigned.' },
      ],
      run: async (values) => {
        const invoice = await apApi.selfBill(timesheet.id, values.invoice_date ?? '', values.number || undefined)
        return {
          message: `Self-billed invoice ${invoice.supplier_invoice_number} created as a draft for the ${timesheet.hours_approved ?? '0.00'} approved hours.`,
          navigateTo: link(`/ap/invoices/${invoice.id}`),
        }
      },
    },
  }
}

function ValueRow({ term, minor, code, testId, note }: { term: string; minor: number; code: string; testId: string; note?: string }) {
  return (
    <div>
      <dt className="meta">{term}</dt>
      <dd className="text-lg font-semibold" data-testid={testId}>
        <Amount minor={minor} code={code} />
        {note ? <span className="block text-[0.8125rem] font-medium text-ink-700">{note}</span> : null}
      </dd>
    </div>
  )
}

/** The approval controls: approved hours per week, disputed computed, reason when disputed, payable and disputed value. */
function ApprovalForm({ timesheet, formId, onApproved }: { timesheet: Timesheet; formId: string; onApproved: (message: string) => void }) {
  const base = useId()
  const currency = useCurrencyFor()(timesheet.currency_code)
  const rate = timesheet.assignment.hourly_rate_minor
  const [approved, setApproved] = useState<Record<number, string>>({})
  const [reason, setReason] = useState('')
  const [tried, setTried] = useState(false)
  const [attempt, setAttempt] = useState(0)
  const [confirming, setConfirming] = useState(false)
  const result = useMemo(() => computeApproval(timesheet.lines, approved, rate, reason), [timesheet.lines, approved, rate, reason])
  const shown = tried ? result.errors : {}
  const reasonRequired = result.hasDispute
  const summary = summaryItems(
    [
      ...timesheet.lines.map((line) => ({ key: `line.${line.id}`, label: `Week of ${formatDate(line.week_start)}`, id: `${base}-line-${line.id}` })),
      { key: 'reason', label: 'Dispute reason', id: `${base}-reason` },
    ],
    shown,
    null,
  )

  function review(event: FormEvent) {
    event.preventDefault()
    setTried(true)
    setAttempt((value) => value + 1)
    if (result.input) setConfirming(true)
  }

  async function approve() {
    if (!result.input) return
    const updated = await apApi.approveTimesheet(timesheet.id, result.input)
    onApproved(
      updated.status === 'approved'
        ? `Timesheet ${timesheet.timesheet_number} approved: ${updated.hours_approved ?? '0.00'} hours payable.`
        : `Timesheet ${timesheet.timesheet_number} partly approved: ${updated.hours_approved ?? '0.00'} hours payable, ${updated.hours_disputed ?? '0.00'} hours disputed.`,
    )
  }

  return (
    <>
    <form id={formId} onSubmit={review} noValidate className="panel space-y-4 p-4 max-md:p-3" aria-label="Approve timesheet">
      <h2>Approve hours</h2>
      <p className="meta">
        Enter the hours you approve for each week. The rest is disputed and needs a reason. Only approved hours are paid, at {formatMoney(rate, currency)} an hour.
      </p>
      <ErrorSummary items={summary} attempt={attempt} />
      <ol className="space-y-3">
        {timesheet.lines.map((line) => {
          const computed = result.lines.find((item) => item.id === line.id)
          const error = shown[`line.${line.id}`]
          const id = `${base}-line-${line.id}`
          return (
            <li key={line.id} className="panel grid grid-cols-2 gap-3 p-3 md:grid-cols-4 md:items-end" data-testid={`week-${line.week_start}`}>
              <p className="col-span-2 font-semibold md:col-span-1">Week of {formatDate(line.week_start)}</p>
              <p>
                <span className="meta block">Submitted</span>
                <span className="num font-medium">{line.hours} h</span>
              </p>
              <FormField id={id} label="Approved hours" required error={error}>
                {(props) => (
                  <input
                    {...props}
                    className="field num text-right"
                    inputMode="decimal"
                    value={approved[line.id] ?? centiToInputText(line.hours_centi)}
                    onChange={(event) => setApproved((current) => ({ ...current, [line.id]: event.target.value }))}
                  />
                )}
              </FormField>
              <p>
                <span className="meta block">Disputed</span>
                <span className="num font-medium" data-testid={`disputed-${line.week_start}`}>
                  {computed && computed.disputedCenti !== null ? `${formatCenti(computed.disputedCenti)} h` : '-'}
                </span>
              </p>
            </li>
          )
        })}
      </ol>

      <FormField
        id={`${base}-reason`}
        label="Dispute reason"
        required={reasonRequired}
        error={shown.reason}
        hint={reasonRequired ? 'Required because some hours are disputed. 5 to 500 characters.' : 'Only needed when you dispute hours.'}
      >
        {(props) => <textarea {...props} className="field min-h-20 py-1" rows={3} maxLength={500} value={reason} onChange={(event) => setReason(event.target.value)} />}
      </FormField>

      <dl className="grid grid-cols-2 gap-4 border-t border-line pt-3 md:grid-cols-3" aria-label="Approval summary" data-testid="approval-summary">
        <div>
          <dt className="meta">Hours submitted</dt>
          <dd className="num text-lg font-semibold" data-testid="sum-submitted">
            {formatCenti(result.submittedCenti)} h
          </dd>
        </div>
        <div>
          <dt className="meta">Hours approved</dt>
          <dd className="num text-lg font-semibold" data-testid="sum-approved">
            {formatCenti(result.approvedCenti)} h
          </dd>
        </div>
        <div>
          <dt className="meta">Hours disputed</dt>
          <dd className="num text-lg font-semibold" data-testid="sum-disputed">
            {formatCenti(result.disputedCenti)} h
          </dd>
        </div>
        <ValueRow term="Payable (approved hours x rate)" minor={result.payableMinor} code={timesheet.currency_code} testId="sum-payable" />
        <ValueRow term="Disputed value" minor={result.disputedValueMinor} code={timesheet.currency_code} testId="sum-disputed-value" note={result.disputedValueMinor > 0 ? 'Not payable' : undefined} />
      </dl>

    </form>

      {confirming ? (
        <ConfirmDialog
          title={`Approve ${formatCenti(result.approvedCenti)} of ${formatCenti(result.submittedCenti)} hours?`}
          description={`Payable: ${formatMoney(result.payableMinor, currency)} (${formatCenti(result.approvedCenti)} h at ${formatMoney(rate, currency)}). ${
            result.hasDispute ? `Disputed: ${formatCenti(result.disputedCenti)} h, ${formatMoney(result.disputedValueMinor, currency)}, not payable. ` : ''
          }You cannot change this decision afterwards.`}
          confirmLabel="Approve timesheet"
          onConfirm={approve}
          onCancel={() => setConfirming(false)}
        >
          {result.hasDispute ? (
            <p>
              <span className="meta block">Dispute reason</span>
              {reason.trim()}
            </p>
          ) : null}
        </ConfirmDialog>
      ) : null}
    </>
  )
}

const READ_ORDER: TimesheetAction[] = ['reject', 'self_bill']

function TimesheetView({ timesheet, context }: { timesheet: Timesheet; context: DetailContext }) {
  const me = useMe()
  const link = useDocLink()
  const specs = useTimesheetSpecs(timesheet)
  const formId = useId()
  const currency = timesheet.currency_code
  const canApprove = timesheet.allowed_actions.includes('approve')
  const decided = timesheet.status !== 'submitted'
  const assignment = timesheet.assignment
  const recordedByMe = me.user.id === timesheet.recorded_by.id
  const iAmApprover = me.user.id === assignment.approver.id

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-3">
        <h2 className="code text-lg" data-testid="timesheet-number">
          {timesheet.timesheet_number}
        </h2>
        <StatusBadge status={timesheet.status} />
      </div>
      <ResultNotice result={context.result} />
      {timesheet.status === 'submitted' && !canApprove ? (
        <Note tone="info">
          {recordedByMe
            ? `You recorded this timesheet; ${assignment.approver.full_name}, the named approver, must approve it.`
            : iAmApprover
              ? 'You are the named approver but cannot approve it from this account.'
              : `Only ${assignment.approver.full_name}, the named approver of ${assignment.assignment_number}, can approve this timesheet.`}
        </Note>
      ) : null}
      {timesheet.status === 'rejected' || timesheet.dispute_reason ? (
        <section aria-labelledby="dispute-heading" className="panel border-warn-700 bg-warn-50 p-4 text-warn-700">
          <h2 id="dispute-heading">{timesheet.status === 'rejected' ? 'Rejected' : 'Hours disputed'}</h2>
          <p className="mt-1" data-testid="dispute-reason">
            {timesheet.dispute_reason}
          </p>
        </section>
      ) : null}

      <ActionBar allowed={timesheet.allowed_actions} order={READ_ORDER} specs={specs} onDone={context.done} emptyText={canApprove ? '' : 'No actions are available to you on this timesheet right now.'}>
        {canApprove ? (
          <button type="submit" form={formId} className="btn-primary">
            Approve timesheet
          </button>
        ) : null}
      </ActionBar>

      <section aria-labelledby="timesheet-details" className="panel p-4 max-md:p-3">
        <h2 id="timesheet-details">Details</h2>
        <DetailList>
          <Field term="Contractor">
            <Link to={link(`/ap/contractors/${assignment.contractor.id}`)}>
              <span className="code">{assignment.contractor.code}</span> {assignment.contractor.name}
            </Link>
          </Field>
          <Field term="Assignment">
            <span className="code">{assignment.assignment_number}</span>, project {assignment.project.code} {assignment.project.name}
          </Field>
          <Field term="Hourly rate">
            <Amount minor={assignment.hourly_rate_minor} code={currency} />
          </Field>
          <Field term="Period">
            <span className="num">
              {formatDate(timesheet.period_start)} to {formatDate(timesheet.period_end)}
            </span>
          </Field>
          <Field term="Submitted by the contractor">
            <span className="num">{formatDate(timesheet.submitted_date)}</span>
          </Field>
          <Field term="Recorded by">
            {timesheet.recorded_by.full_name}, {formatTimestamp(timesheet.recorded_at)}
          </Field>
          <Field term="Named approver">{assignment.approver.full_name}</Field>
          {timesheet.approved_by ? (
            <Field term="Decided by">
              {timesheet.approved_by.full_name}
              {timesheet.approved_at ? `, ${formatTimestamp(timesheet.approved_at)}` : ''}
            </Field>
          ) : null}
          {timesheet.self_bill ? (
            <Field term="Self-billed invoice">
              <Link to={link(`/ap/invoices/${timesheet.self_bill.id}`)} className="code">
                {timesheet.self_bill.number}
              </Link>{' '}
              <StatusBadge status={timesheet.self_bill.status} />
            </Field>
          ) : null}
          {timesheet.journal ? (
            <Field term="Journal">
              <JournalLinkText journal={timesheet.journal} />
            </Field>
          ) : null}
        </DetailList>
      </section>

      {canApprove ? (
        <ApprovalForm timesheet={timesheet} formId={formId} onApproved={(message) => context.done(message)} />
      ) : (
        <>
          <section aria-labelledby="timesheet-hours" className="panel p-4 max-md:p-3">
            <h2 id="timesheet-hours">Hours and value</h2>
            <dl className="mt-3 grid grid-cols-2 gap-4 md:grid-cols-3">
              <div>
                <dt className="meta">Hours submitted</dt>
                <dd className="num text-lg font-semibold">{timesheet.hours_submitted} h</dd>
              </div>
              <div>
                <dt className="meta">Hours approved</dt>
                <dd className="num text-lg font-semibold" data-testid="hours-approved">
                  {decided ? `${hoursText(timesheet.hours_approved)} h` : 'Not decided'}
                </dd>
              </div>
              <div>
                <dt className="meta">Hours disputed</dt>
                <dd className="num text-lg font-semibold" data-testid="hours-disputed">
                  {decided ? `${hoursText(timesheet.hours_disputed)} h` : 'Not decided'}
                </dd>
              </div>
              <ValueRow term="Submitted value (not posted)" minor={timesheet.submitted_value_minor} code={currency} testId="value-submitted" />
              {decided ? <ValueRow term="Payable (approved hours x rate)" minor={timesheet.approved_payable_minor} code={currency} testId="value-payable" /> : null}
              {decided ? (
                <ValueRow term="Disputed value" minor={timesheet.disputed_value_minor} code={currency} testId="value-disputed" note={timesheet.disputed_value_minor > 0 ? 'Not payable' : undefined} />
              ) : null}
            </dl>
          </section>
          <section aria-labelledby="timesheet-weeks" className="space-y-2">
            <h2 id="timesheet-weeks">Weekly lines</h2>
            <div className="table-region" role="region" aria-label="Weekly lines" tabIndex={0}>
              <table className="table">
                <caption className="sr-only">Weekly hours of {timesheet.timesheet_number}</caption>
                <thead>
                  <tr>
                    <th scope="col">Week of</th>
                    <th scope="col" className="text-right">Submitted</th>
                    <th scope="col" className="text-right">Approved</th>
                    <th scope="col" className="text-right">Disputed</th>
                  </tr>
                </thead>
                <tbody>
                  {timesheet.lines.map((line) => (
                    <tr key={line.id}>
                      <th scope="row" className="num whitespace-nowrap">{formatDate(line.week_start)}</th>
                      <td className="num text-right">{line.hours}</td>
                      <td className="num text-right">{hoursText(line.hours_approved)}</td>
                      <td className="num text-right">{hoursText(line.hours_disputed)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
        </>
      )}
      {decided ? <CostFlowSection timesheetId={timesheet.id} /> : null}
    </div>
  )
}

export function TimesheetDetailPage() {
  const params = useParams()
  const id = Number(params.id)
  const link = useDocLink()
  return (
    <>
      <PageHeader title="Timesheet">
        <BackLink to={link('/ap/timesheets')}>Back to timesheets</BackLink>
      </PageHeader>
      <RequirePermission permission="contractors.read" what="timesheets">
        {Number.isInteger(id) && id > 0 ? (
          <DetailShell key={id} id={id} what="timesheet" load={(value, signal) => apApi.timesheet(value, signal)}>
            {(timesheet, context) => <TimesheetView timesheet={timesheet} context={context} />}
          </DetailShell>
        ) : (
          <EmptyState title="Timesheet not found">There is no timesheet at this address.</EmptyState>
        )}
      </RequirePermission>
    </>
  )
}
