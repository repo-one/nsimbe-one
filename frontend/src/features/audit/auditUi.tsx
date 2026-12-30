import { useId, type ReactNode } from 'react'
import { EmptyState, ResourceView } from '../../components/DataState'
import { PeriodStatus } from '../../components/PeriodStatus'
import { useResource } from '../../hooks/useResource'
import { api } from '../../services/api'
import type { FinancialPeriod } from '../../types/api'
import type { Measured } from '../../types/audit'
import { Chip } from '../bank/bankUi'
import { useCompany, useCurrencyFor } from '../documents/documentCommon'
import { formatBracket } from '../reporting/reportingCommon'
import { RESULT_LABEL, RESULT_TONE, TEST_STATUS_LABEL, TEST_STATUS_TONE, choosePeriod, isMinorKey, isSignedBalanceKey, measuredLabel } from './auditCommon'
import type { TestStatus } from '../../types/audit'

/** A result in words with an icon of its own shape: "Passed", "Failed", "Effective", "Deficient", "Blocked". */
export function ResultChip({ result, testId }: { result: string; testId?: string }) {
  return (
    <span data-testid={testId}>
      <Chip label={RESULT_LABEL[result] ?? result} tone={RESULT_TONE[result] ?? 'closed'} />
    </span>
  )
}

export function TestStatusChip({ status }: { status: TestStatus }) {
  return <Chip label={TEST_STATUS_LABEL[status]} tone={TEST_STATUS_TONE[status]} />
}

// ---- Measured values -------------------------------------------------------------------------------------------------------------

function Amount({ minor, code, signed, testId }: { minor: number; code: string; signed: boolean; testId?: string }) {
  const currency = useCurrencyFor()(code)
  const value = BigInt(minor)
  const absolute = value < 0n ? -value : value
  return (
    <span className="whitespace-nowrap">
      <span className="num" data-testid={testId} data-minor={String(minor)}>
        {formatBracket(signed ? absolute : value, currency)}
      </span>
      {signed && value !== 0n ? <span className="meta"> {value < 0n ? 'Cr' : 'Dr'}</span> : null}
    </span>
  )
}

function Scalar({ value }: { value: unknown }): ReactNode {
  if (value === null || value === undefined) return <span className="meta">Not available</span>
  if (typeof value === 'boolean') return value ? 'Yes' : 'No'
  if (typeof value === 'string' || typeof value === 'number') return String(value)
  return null
}

function Entries({ values, code, testId }: { values: Record<string, unknown>; code: string; testId?: string }) {
  const entries = Object.entries(values)
  const rowCode = typeof values.currency === 'string' ? values.currency : code
  return (
    <dl className="grid min-w-0 gap-x-4 gap-y-1 sm:grid-cols-[minmax(0,max-content)_minmax(0,1fr)]">
      {entries.map(([key, value]) => {
        const id = testId ? `${testId}-${key}` : undefined
        return (
          <div key={key} className="contents">
            <dt className="meta">{measuredLabel(key)}</dt>
            <dd className="min-w-0 break-words font-medium">
              {isMinorKey(key) && typeof value === 'number' && Number.isInteger(value) ? (
                <Amount minor={value} code={rowCode} signed={isSignedBalanceKey(key)} testId={id} />
              ) : Array.isArray(value) ? (
                value.length === 0 ? (
                  <span className="meta">None</span>
                ) : (
                  <ul className="space-y-2">
                    {value.map((item, index) => (
                      <li key={index} className="rounded-md border border-line p-2">
                        {item !== null && typeof item === 'object' ? <Entries values={item as Record<string, unknown>} code={rowCode} /> : <Scalar value={item} />}
                      </li>
                    ))}
                  </ul>
                )
              ) : value !== null && typeof value === 'object' ? (
                <Entries values={value as Record<string, unknown>} code={rowCode} />
              ) : (
                <span data-testid={id}>
                  <Scalar value={value} />
                </span>
              )}
            </dd>
          </div>
        )
      })}
    </dl>
  )
}

/**
 * The values an evaluation measured, in words, straight from the API's JSON: amounts from integer minor units (never floats),
 * a signed balance with Dr or Cr, a missing value as "Not available". The wrapper carries `testId`; each amount carries
 * `<testId>-<key>` and its raw integer in `data-minor`.
 */
export function MeasuredValues({ measured, testId }: { measured: Measured; testId?: string }) {
  const company = useCompany()
  if (Object.keys(measured).length === 0) return <p className="meta">Nothing was measured.</p>
  return (
    <div data-testid={testId}>
      <Entries values={measured} code={company.functional_currency.code} testId={testId} />
    </div>
  )
}

// ---- Period picker ------------------------------------------------------------------------------------------------------------

/** A labelled period select (status in words) that loads the entity's periods and hands the chosen one to `children`. */
export function PeriodPicker({
  requested,
  onChange,
  children,
}: {
  requested: number | undefined
  onChange: (periodId: number) => void
  children: (period: FinancialPeriod) => ReactNode
}) {
  const company = useCompany()
  const resource = useResource(`audit-periods:${company.id}`, (signal) => api.financialPeriods(company.id, undefined, signal))
  return (
    <ResourceView resource={resource} what="financial periods" rows={2}>
      {(periods) => {
        const period = choosePeriod(periods, requested, company.current_period?.id)
        if (!period) return <EmptyState title={`No periods are defined for ${company.code}`} />
        return (
          <>
            <PeriodSelect periods={periods} value={period.id} onChange={onChange} />
            {children(period)}
          </>
        )
      }}
    </ResourceView>
  )
}

const STATUS_WORD = { open: 'open', closed: 'closed', future: 'future' } as const

export function PeriodSelect({ periods, value, onChange, label = 'Period' }: { periods: readonly FinancialPeriod[]; value: number; onChange: (id: number) => void; label?: string }) {
  const id = useId()
  return (
    <div className="flex flex-wrap items-center gap-2">
      <label htmlFor={id} className="label !mb-0">
        {label}
      </label>
      <select id={id} className="field w-full sm:w-auto sm:min-w-72" value={value} onChange={(event) => onChange(Number(event.target.value))}>
        {periods.map((period) => (
          <option key={period.id} value={period.id}>
            {`${period.name} (${STATUS_WORD[period.status]})`}
          </option>
        ))}
      </select>
    </div>
  )
}

export function PeriodStatusWord({ status, testId }: { status: FinancialPeriod['status']; testId?: string }) {
  return (
    <span data-testid={testId}>
      <PeriodStatus status={status} />
    </span>
  )
}
