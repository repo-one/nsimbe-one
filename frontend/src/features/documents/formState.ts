import { useCallback, useState } from 'react'
import { ApiError } from '../../services/api'

/** Field problems keyed by form field key ("number", "lines.0.account_code"). */
export type FieldErrors = Record<string, string>

export interface FormProblem {
  /** The server's message, always shown in the summary. */
  message: string
  /** Problems the server tied to a field (by request location, or by error code through `codeToField`). */
  fields: FieldErrors
  /** The server's error code (`duplicate_invoice`), or null when the failure was not an API error. */
  code: string | null
  /** The server's detail object (for example `existing_invoice_id`), when there was one. */
  detail: Record<string, unknown> | null
}

export interface ProblemOptions {
  /** Domain error code (`duplicate_invoice`) -> the form field it belongs to. */
  codeToField?: Record<string, string>
  /** Request body location (`['supplier_invoice_number']`, `['lines', 0, 'amount_minor']`) -> form field key. Default: joined with ".". */
  locToField?: (loc: (string | number)[]) => string
}

const joinLoc = (loc: (string | number)[]) => loc.join('.')

/** Turns any thrown error into a message for the summary plus per-field problems. Never throws. */
export function problemFromError(error: unknown, options: ProblemOptions = {}): FormProblem {
  if (!(error instanceof ApiError)) {
    return { message: error instanceof Error ? error.message : 'That did not work. Try again.', fields: {}, code: null, detail: null }
  }
  const fields: FieldErrors = {}
  const toKey = options.locToField ?? joinLoc
  for (const issue of error.issues) {
    const key = toKey(issue.loc)
    if (key !== '' && fields[key] === undefined) fields[key] = issue.message
  }
  const mapped = options.codeToField?.[error.code]
  if (mapped !== undefined && fields[mapped] === undefined) fields[mapped] = error.message
  return { message: error.message, fields, code: error.code, detail: error.detail }
}

export interface Submission {
  /** Counts failed attempts; the summary takes focus on every one (not just the first). */
  attempt: number
  busy: boolean
  problem: FormProblem | null
  /** True once the user has tried to save: client-side problems are only shown from then on. */
  tried: boolean
  /** Runs `action`; on a thrown error keeps the form as it is and records the problem. Resolves true on success. */
  run: (action: () => Promise<void>, options?: ProblemOptions) => Promise<boolean>
  /** Records a client-side failure (nothing sent): the summary takes focus. */
  stop: () => void
  clearProblem: () => void
}

/** Busy flag, server problem and attempt counter for one form. Input is never cleared: the page owns it. */
export function useSubmission(): Submission {
  const [attempt, setAttempt] = useState(0)
  const [busy, setBusy] = useState(false)
  const [tried, setTried] = useState(false)
  const [problem, setProblem] = useState<FormProblem | null>(null)

  const run = useCallback(async (action: () => Promise<void>, options: ProblemOptions = {}) => {
    setBusy(true)
    setTried(true)
    setProblem(null)
    try {
      await action()
      setBusy(false)
      return true
    } catch (error) {
      setProblem(problemFromError(error, options))
      setAttempt((value) => value + 1)
      setBusy(false)
      return false
    }
  }, [])
  const stop = useCallback(() => {
    setTried(true)
    setAttempt((value) => value + 1)
  }, [])
  const clearProblem = useCallback(() => setProblem(null), [])
  return { attempt, busy, problem, tried, run, stop, clearProblem }
}

export interface SummaryItem {
  /** DOM id of the field the problem is about, or null for a problem that is not about one field. */
  id: string | null
  message: string
}

/** The error summary: each field problem in field order, other problems after them, then the server message if no field carries it. */
export function summaryItems(
  fields: { key: string; label: string; id: string }[],
  errors: FieldErrors,
  serverMessage: string | null,
): SummaryItem[] {
  const items: SummaryItem[] = []
  const declared = new Set(fields.map((field) => field.key))
  for (const field of fields) {
    const message = errors[field.key]
    if (message) items.push({ id: field.id, message: `${field.label}: ${message}` })
  }
  for (const [key, message] of Object.entries(errors)) {
    if (!declared.has(key)) items.push({ id: null, message })
  }
  if (serverMessage && !Object.values(errors).includes(serverMessage)) items.push({ id: null, message: serverMessage })
  return items
}

/** `aria-describedby` for a field: its hint and its error message, when present. */
export function describedBy(...ids: (string | false | null | undefined)[]): string | undefined {
  const present = ids.filter((id): id is string => typeof id === 'string' && id !== '')
  return present.length > 0 ? present.join(' ') : undefined
}
