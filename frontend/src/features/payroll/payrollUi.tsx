import type { ReactNode } from 'react'
import { Link } from 'react-router'
import { useCan } from '../../app/permissions'
import { useResource } from '../../hooks/useResource'
import { payrollApi } from '../../services/payrollApi'
import type { JournalLineView, RunStatus } from '../../types/workforce'
import { Chip, type RowColumn } from '../bank/bankUi'
import { useCompany, useDocLink } from '../documents/documentCommon'
import { Amount, Note } from '../documents/DocumentUi'
import { RowList } from '../projects/projectsUi'
import { describeDimensions, RUN_STATUS_LABEL, RUN_STATUS_ORDER, RUN_STEP_LABEL, RUN_STATUS_TONE } from './payrollCommon'

/** A link inside Payroll that keeps the entity. */
export function PayrollLink({ to, children, className }: { to: string; children: ReactNode; className?: string }) {
  const link = useDocLink()
  return (
    <Link to={link(to)} className={className}>
      {children}
    </Link>
  )
}

/**
 * The scope warning, verbatim, on a screen that shows a figure. `value` is the API's text; when a response has none
 * (employee pay) the stored rule set is read for a caller who may read it. Otherwise nothing is shown: no sentence is
 * invented here.
 */
export function ScopeWarning({ value }: { value?: string | null }) {
  const can = useCan()
  const company = useCompany()
  const needsLookup = !value && can('payroll.read')
  const rules = useResource(`scope-warning:${company.id}:${needsLookup ? 'rules' : 'none'}`, (signal) => (needsLookup ? payrollApi.ruleSets(company.id, signal) : Promise.resolve(null)))
  const text = value ?? rules.data?.scope_warning ?? rules.data?.items[0]?.scope_warning
  if (!text) return null
  return (
    <Note testId="scope-warning" tone="warn">
      {text}
    </Note>
  )
}

export function RunStatusChip({ status }: { status: RunStatus }) {
  return <Chip label={RUN_STATUS_LABEL[status]} tone={RUN_STATUS_TONE[status]} />
}

/** Draft, calculated, awaiting approval, approved, paid: where this run is. Each step says Done, Current or Not yet in words. */
export function StatusChain({ status }: { status: RunStatus }) {
  const at = RUN_STATUS_ORDER.indexOf(status)
  return (
    <ol className="flex flex-wrap gap-x-2 gap-y-2" aria-label="Run status, from draft to paid" data-testid="status-chain">
      {RUN_STATUS_ORDER.map((step, index) => {
        const state = index < at ? 'Done' : index === at ? 'Current' : 'Not yet'
        return (
          <li key={step} aria-current={index === at ? 'step' : undefined} className={`rounded-md border px-3 py-1 ${index === at ? 'border-accent-600 font-semibold' : 'border-line'}`}>
            {RUN_STEP_LABEL[step]}
            <span className="meta block">{state}</span>
          </li>
        )
      })}
    </ol>
  )
}

/** The lines of a payroll journal (as the run would post it, or a candidate stand-in), with Dr or Cr in words. */
export function JournalLines({ label, lines, code }: { label: string; lines: readonly JournalLineView[]; code: string }) {
  const columns: RowColumn<JournalLineView>[] = [
    { key: 'line', header: 'Line', rowHeader: true, cell: (row) => <span className="num">{row.line}</span> },
    { key: 'account', header: 'Account', cell: (row) => <span className="code">{row.account}</span> },
    { key: 'side', header: 'Dr or Cr', cell: (row) => <span>{row.side === 'Dr' ? 'Dr (debit)' : 'Cr (credit)'}</span> },
    { key: 'amount', header: 'Amount', align: 'right', cell: (row) => <Amount minor={row.functional_amount_minor} code={code} /> },
    { key: 'dimensions', header: 'Dimensions', cell: (row) => describeDimensions(row.dimensions) },
  ]
  return <RowList label={label} rows={lines} columns={columns} rowKey={(row) => row.line} />
}
