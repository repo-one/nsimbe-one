import { useEffect, useId, useRef, type ReactNode } from 'react'
import { AlertIcon } from '../../components/icons'
import { describedBy, type SummaryItem } from './formState'

export interface ControlProps {
  id: string
  'aria-required'?: true
  'aria-invalid'?: true
  'aria-describedby'?: string
}

interface FormFieldProps {
  /** DOM id of the control. */
  id: string
  label: string
  /** Every field is marked, in text: "(required)" or "(optional)". */
  required: boolean
  hint?: string
  error?: string
  className?: string
  /** Render the control with the accessibility props it needs. */
  children: (props: ControlProps) => ReactNode
}

/** A persistent label with a required/optional mark, an optional hint, and the field's own error message. */
export function FormField({ id, label, required, hint, error, className, children }: FormFieldProps) {
  const hintId = `${id}-hint`
  const errorId = `${id}-error`
  return (
    <div className={className}>
      <label htmlFor={id} className="label">
        {label} <span className="font-normal text-ink-600">({required ? 'required' : 'optional'})</span>
      </label>
      {children({
        id,
        ...(required ? { 'aria-required': true as const } : {}),
        ...(error ? { 'aria-invalid': true as const } : {}),
        'aria-describedby': describedBy(hint && hintId, error && errorId),
      })}
      {hint ? (
        <p id={hintId} className="meta mt-1">
          {hint}
        </p>
      ) : null}
      {error ? (
        <p id={errorId} className="mt-1 flex items-start gap-1 text-[0.8125rem] font-medium text-danger-700">
          <AlertIcon className="mt-0.5 size-4" />
          {error}
        </p>
      ) : null}
    </div>
  )
}

/** Read-only value that sits in a form like a field (for example the supplier's currency or the synthetic rate). */
export function ReadOnlyField({ label, children, hint, className }: { label: string; children: ReactNode; hint?: string; className?: string }) {
  const id = useId()
  return (
    <div className={className}>
      <p id={id} className="label">
        {label} <span className="font-normal text-ink-600">(read only)</span>
      </p>
      <p className="flex min-h-8 items-center font-medium max-md:min-h-11">
        {children}
      </p>
      {hint ? <p className="meta mt-1">{hint}</p> : null}
    </div>
  )
}

/**
 * Error summary at the top of a form. It takes focus on EVERY failed attempt (`attempt` changes), and each item
 * moves focus to its field.
 */
export function ErrorSummary({ items, attempt }: { items: SummaryItem[]; attempt: number }) {
  const box = useRef<HTMLDivElement>(null)
  const visible = items.length > 0
  useEffect(() => {
    if (attempt > 0 && visible) box.current?.focus()
  }, [attempt, visible])
  if (!visible) return null
  return (
    <div ref={box} tabIndex={-1} role="alert" className="panel border-danger-700 bg-danger-50 p-4 text-danger-700" data-testid="error-summary">
      <h2 className="flex items-center gap-2 text-base">
        <AlertIcon className="size-5" />
        {items.length === 1 ? 'There is 1 problem to fix' : `There are ${items.length} problems to fix`}
      </h2>
      <ul className="mt-2 list-disc space-y-1 pl-5">
        {items.map((item, index) => (
          <li key={`${item.id ?? 'general'}-${index}`}>
            {item.id ? (
              <a
                href={`#${item.id}`}
                className="text-danger-700"
                onClick={(event) => {
                  event.preventDefault()
                  document.getElementById(item.id as string)?.focus()
                }}
              >
                {item.message}
              </a>
            ) : (
              item.message
            )}
          </li>
        ))}
      </ul>
    </div>
  )
}

/** Save / cancel row. Saving is the form's own submit; the page decides what it does. */
export function FormActions({ busy, saveLabel, children }: { busy: boolean; saveLabel: string; children?: ReactNode }) {
  return (
    <div className="flex flex-wrap items-center gap-2 max-md:sticky max-md:bottom-0 max-md:z-10 max-md:border-t max-md:border-line max-md:bg-panel max-md:p-3">
      <button type="submit" className="btn-primary" disabled={busy}>
        {busy ? 'Saving...' : saveLabel}
      </button>
      {children}
    </div>
  )
}
