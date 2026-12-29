import { useId, type ReactNode } from 'react'
import { AlertIcon, CheckIcon } from '../../components/icons'
import { DateInput } from '../treasury/treasuryUi'
import type { DateField } from '../treasury/treasuryCommon'
import type { Integrity } from '../../types/reporting'
import { checkLabel, useMoney } from './reportingCommon'

/** A statement amount. Negatives are in brackets; the optional test id sits on this element so its text is exactly the amount. */
export function Money({ minor, code, testId, strong }: { minor: number | bigint; code: string; testId?: string; strong?: boolean }) {
  const text = useMoney()(minor, code)
  return (
    <span className={`num whitespace-nowrap ${strong ? 'font-semibold' : ''}`} data-testid={testId}>
      {text}
    </span>
  )
}

/**
 * Whether the figures balance, in words. A failing block is always shown: it lists every failing check and every unmapped
 * account, and it is an alert so a screen reader hears it. A passing block lists the checks that passed.
 */
export function IntegrityBanner({ integrity, currency }: { integrity: Integrity; currency: string }) {
  const money = useMoney()
  const failed = integrity.checks.filter((check) => !check.ok)
  const ok = integrity.ok && failed.length === 0
  return (
    <section
      aria-label="Integrity checks"
      data-testid="integrity-banner"
      role={ok ? undefined : 'alert'}
      className={`rounded-md border p-3 ${ok ? 'border-ok-700 bg-ok-50' : 'border-danger-700 bg-danger-50'}`}
    >
      <p className={`flex items-center gap-2 font-semibold ${ok ? 'text-ok-700' : 'text-danger-700'}`}>
        {ok ? <CheckIcon className="size-5" /> : <AlertIcon className="size-5" />}
        {ok
          ? `Integrity checks passed (${integrity.checks.length} of ${integrity.checks.length})`
          : `Integrity check failed: ${failed.length} of ${integrity.checks.length} ${failed.length === 1 ? 'check' : 'checks'} did not pass. Do not rely on these figures until it is explained.`}
      </p>
      <ul className="mt-2 space-y-1 text-ink-900">
        {integrity.checks.map((check) => (
          <li key={check.code} data-testid={`integrity-${check.code}`} data-ok={check.ok ? 'true' : 'false'}>
            <span className="font-semibold">{check.ok ? 'Passed' : 'Failed'}: </span>
            {checkLabel(check.code)}. <span className="meta">{check.detail}</span>
          </li>
        ))}
      </ul>
      {integrity.unmapped_accounts.length > 0 ? (
        <div className="mt-2 text-ink-900" data-testid="unmapped-accounts">
          <p className="font-semibold">Unmapped accounts (not on any statement line):</p>
          <ul className="list-inside list-disc">
            {integrity.unmapped_accounts.map((account) => (
              <li key={account.account_id}>
                <span className="code">{account.code}</span> {account.name}, {money(account.amount_minor, currency)}
              </li>
            ))}
          </ul>
        </div>
      ) : null}
    </section>
  )
}

/** The honesty statements the API sends with a report (labels, then the policies), shown verbatim. */
export function HonestyNotes({ labels = [], policies = [], extra = [] }: { labels?: readonly string[]; policies?: readonly string[]; extra?: readonly string[] }) {
  // A pack's sections carry no labels, and the API repeats a statement across labels, honesty and notes: show each once.
  const all = [...new Set([...labels, ...policies, ...extra])]
  if (all.length === 0) return null
  return (
    <section aria-label="Basis of preparation" data-testid="honesty-notes" className="flex items-start gap-2 rounded-md border border-warn-700 bg-warn-50 p-3 text-warn-700">
      <AlertIcon className="mt-0.5 size-5 shrink-0" />
      <ul className="space-y-1">
        {all.map((text) => (
          <li key={text}>{text}</li>
        ))}
      </ul>
    </section>
  )
}

/** A CSV (or ZIP) download. It is a plain link: the cookie session signs the request and the server answers with an attachment. */
export function ExportLink({ href, label, testId }: { href: string; label: string; testId?: string }) {
  return (
    <a className="btn-secondary no-underline" href={href} download data-testid={testId}>
      {label}
    </a>
  )
}

/** The pickers of a report, as one labelled group. */
export function Controls({ label, children }: { label: string; children: ReactNode }) {
  return (
    <form aria-label={label} className="panel flex flex-wrap items-end gap-3 p-3" onSubmit={(event) => event.preventDefault()}>
      {children}
    </form>
  )
}

export function Toggle({ label, checked, onChange, testId }: { label: string; checked: boolean; onChange: (on: boolean) => void; testId?: string }) {
  const id = useId()
  return (
    <div className="flex min-h-8 items-center gap-2 max-md:min-h-11">
      <input id={id} type="checkbox" className="size-4" checked={checked} data-testid={testId} onChange={(event) => onChange(event.target.checked)} />
      <label htmlFor={id} className="text-sm">
        {label}
      </label>
    </div>
  )
}

export function RangeInputs({ from, to }: { from: DateField; to: DateField }) {
  return (
    <>
      <DateInput label="From" field={from} />
      <DateInput label="To" field={to} />
    </>
  )
}
