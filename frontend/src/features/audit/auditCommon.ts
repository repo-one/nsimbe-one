import { useSearchParams } from 'react-router'
import type { FinancialPeriod } from '../../types/api'
import type { Measured, ManualResult, TestStatus } from '../../types/audit'
import type { ChipTone } from '../bank/bankMath'

/** Permission codes of Day 9 (judged per entity). */
export const P_CONTROLS_READ = 'controls.read'
export const P_CONTROLS_TEST = 'controls.test'
export const P_CONTROLS_SIGNOFF = 'controls.signoff'
export const P_PERIODS_CLOSE = 'periods.close'
export const P_PERIODS_REOPEN = 'periods.reopen'
export const P_AUDIT_READ = 'audit.read'
export const P_FINDINGS_READ = 'findings.read'
export const P_FINDINGS_RAISE = 'findings.raise'
export const P_COMPLIANCE_READ = 'compliance.read'
export const P_ACCESS_READ = 'access.read'

/** `needs` is the permission that opens a section; the section tabs show only the sections the caller may open. */
export const AUDIT_SECTIONS = [
  { path: '/audit/close', label: 'Period close', needs: P_CONTROLS_READ },
  { path: '/audit/controls', label: 'Controls', needs: P_CONTROLS_READ },
  { path: '/audit/log', label: 'Audit log', needs: P_AUDIT_READ },
  { path: '/audit/findings', label: 'Findings', needs: P_FINDINGS_READ },
  { path: '/audit/compliance', label: 'Compliance calendar', needs: P_COMPLIANCE_READ },
  { path: '/audit/access', label: 'Access and SoD', needs: P_ACCESS_READ },
] as const

/** Audit and Controls opens on the first section the caller may use (judged on the overall permission list). */
export function auditLandingPath(permissions: string[]): string {
  const first = AUDIT_SECTIONS.find((section) => permissions.includes(section.needs))
  return first?.path ?? '/audit/close'
}

// ---- Wording (status is always words, never colour alone) -----------------------------------------------------------------------

export const RESULT_LABEL: Record<string, string> = { pass: 'Passed', fail: 'Failed', effective: 'Effective', deficient: 'Deficient', blocked: 'Blocked', passed: 'Passed' }
export const RESULT_TONE: Record<string, ChipTone> = { pass: 'ok', fail: 'attention', effective: 'ok', deficient: 'attention', blocked: 'attention', passed: 'ok' }

export const MANUAL_RESULT_LABEL: Record<ManualResult, string> = { effective: 'Effective', deficient: 'Deficient' }

export const TEST_STATUS_LABEL: Record<TestStatus, string> = {
  recorded: 'Recorded',
  draft: 'Draft',
  submitted: 'Submitted for sign-off',
  signed_off: 'Signed off',
  returned: 'Returned to the tester',
}
export const TEST_STATUS_TONE: Record<TestStatus, ChipTone> = { recorded: 'closed', draft: 'closed', submitted: 'proposed', signed_off: 'ok', returned: 'attention' }

export const CATEGORY_LABEL: Record<string, string> = { close: 'Close control', key: 'Key control' }
export const TYPE_LABEL: Record<string, string> = { automated: 'Automated (reads the live ledger)', manual: 'Manual (tested by people)' }

/** Where a failing close control is fixed. The register codes are data; these destinations are the screens that fix them. */
export const FIX_LINK: Record<string, { path: string; label: string }> = {
  CC1: { path: '/gl/journals', label: 'Open the journals' },
  CC2: { path: '/bank/accounts', label: 'Open banking and reconciliation' },
  CC3: { path: '/bank/accounts', label: 'Open banking and reconciliation' },
  CC4: { path: '/ap/invoices', label: 'Open accounts payable' },
  CC5: { path: '/ar/invoices', label: 'Open accounts receivable' },
  CC6: { path: '/treasury/revaluations', label: 'Open the FX revaluations' },
  CC7: { path: '/payroll/runs', label: 'Open the payroll runs' },
  CC8: { path: '/bank/suspense', label: 'Open the suspense register' },
  CC9: { path: '/gl/journals', label: 'Open the journals' },
}

/** The seeded "Quarterly user access review" key control: the only one with a system snapshot as evidence. */
export const ACCESS_REVIEW_CODE = 'KC1'

// ---- Measured values -----------------------------------------------------------------------------------------------------------

const KEY_LABEL: Record<string, string> = {
  journals_checked: 'Journals checked',
  unbalanced_count: 'Journals out of balance',
  unbalanced: 'Journals out of balance',
  debit_minor: 'Debit',
  credit_minor: 'Credit',
  bank_account: 'Bank account',
  gl_account: 'Ledger account',
  currency: 'Currency',
  ledger_minor: 'Ledger balance',
  ledger_txn_minor: 'Ledger balance in the account currency',
  session_number: 'Reconciliation',
  session_status: 'Reconciliation status',
  reconciled_ledger_minor: 'Reconciled ledger balance',
  unreconciled_difference_minor: 'Unreconciled difference',
  statement_closing_minor: 'Statement closing balance',
  statement_reference: 'Statement',
  statement_date: 'Statement date',
  account: 'Account',
  control_balance_minor: 'Control account balance',
  subledger_balance_minor: 'Sub-ledger balance',
  difference_minor: 'Difference',
  revaluation_number: 'Revaluation',
  status: 'Status',
  journal_number: 'Journal',
  journal_status: 'Journal status',
  foreign_currency_items: 'Foreign-currency items held',
  runs: 'Payroll runs',
  run_number: 'Run',
  run_status: 'Run status',
  balance_minor: 'Balance',
  as_at: 'As at',
  total_debit_minor: 'Total debit',
  total_credit_minor: 'Total credit',
}

/** Keys whose amount is a signed ledger balance (debit positive): shown with Dr or Cr in words. */
const SIGNED_BALANCE_KEYS = new Set([
  'ledger_minor',
  'ledger_txn_minor',
  'reconciled_ledger_minor',
  'control_balance_minor',
  'subledger_balance_minor',
  'balance_minor',
  'difference_minor',
  'unreconciled_difference_minor',
])

export const isMinorKey = (key: string): boolean => key.endsWith('_minor')
export const isSignedBalanceKey = (key: string): boolean => SIGNED_BALANCE_KEYS.has(key)

/** A measured key in words; a key the UI does not know is humanised, never dropped. */
export function measuredLabel(key: string): string {
  const known = KEY_LABEL[key]
  if (known) return known
  const spaced = key.replace(/_minor$/, '').replaceAll('_', ' ')
  return spaced.charAt(0).toUpperCase() + spaced.slice(1)
}

export const hasMeasured = (measured: Measured | null | undefined): measured is Measured => !!measured && Object.keys(measured).length > 0

// ---- Evidence files ------------------------------------------------------------------------------------------------------------

export const MAX_EVIDENCE_BYTES = 2 * 1024 * 1024

interface FileKind {
  contentType: string
  label: string
  /** First bytes the server also checks; null for text types. */
  magic: number[] | null
}

/** The five types the server accepts (plan D11), by extension. The server checks the declared type, the extension and the first bytes again. */
export const EVIDENCE_TYPES: Record<string, FileKind> = {
  '.pdf': { contentType: 'application/pdf', label: 'PDF', magic: [0x25, 0x50, 0x44, 0x46, 0x2d] },
  '.png': { contentType: 'image/png', label: 'PNG', magic: [0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a] },
  '.jpg': { contentType: 'image/jpeg', label: 'JPEG', magic: [0xff, 0xd8, 0xff] },
  '.jpeg': { contentType: 'image/jpeg', label: 'JPEG', magic: [0xff, 0xd8, 0xff] },
  '.csv': { contentType: 'text/csv', label: 'CSV', magic: null },
  '.txt': { contentType: 'text/plain', label: 'TXT', magic: null },
}

export const EVIDENCE_ACCEPT = Object.keys(EVIDENCE_TYPES).join(',')
export const EVIDENCE_HINT =
  'PDF, PNG, JPEG, CSV or TXT, up to 2 MB. This page checks the extension and the first bytes before sending; the server checks the type again and rejects anything that does not match.'

export function extensionOf(name: string): string {
  const dot = name.lastIndexOf('.')
  return dot < 0 ? '' : name.slice(dot).toLowerCase()
}

export type EvidenceCheck = { ok: true; contentType: string } | { ok: false; error: string }

/** Early checks on a chosen file, with the server's wording for the limit. `head` is the file's first bytes. */
export function checkEvidenceFile(file: { name: string; size: number }, head: Uint8Array): EvidenceCheck {
  const kind = EVIDENCE_TYPES[extensionOf(file.name)]
  if (!kind) return { ok: false, error: 'This type of file is not accepted. Use a PDF, PNG, JPEG, CSV or TXT file.' }
  if (file.size === 0) return { ok: false, error: 'The file is empty.' }
  if (file.size > MAX_EVIDENCE_BYTES) return { ok: false, error: 'The file is larger than 2 MB.' }
  if (kind.magic && !kind.magic.every((byte, index) => head[index] === byte)) {
    return { ok: false, error: `The content of this file is not a ${kind.label}, whatever its name says.` }
  }
  return { ok: true, contentType: kind.contentType }
}

/** The file's bytes as base64 (the upload is JSON, plan D11). Reads with FileReader so nothing here depends on the file size limit of `btoa`. */
export function readFileBase64(file: Blob): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onerror = () => reject(new Error('The file could not be read.'))
    reader.onload = () => {
      const text = typeof reader.result === 'string' ? reader.result : ''
      resolve(text.slice(text.indexOf(',') + 1))
    }
    reader.readAsDataURL(file)
  })
}

export async function readFileHead(file: Blob): Promise<Uint8Array> {
  const base64 = await readFileBase64(file.slice(0, 16))
  const binary = atob(base64)
  return Uint8Array.from(binary, (char) => char.charCodeAt(0))
}

export function sizeText(bytes: number): string {
  if (bytes < 1024) return `${bytes} bytes`
  if (bytes < 1024 * 1024) return `${(Math.round((bytes / 1024) * 10) / 10).toString()} KB`
  return `${(Math.round((bytes / (1024 * 1024)) * 100) / 100).toString()} MB`
}

// ---- URL state -----------------------------------------------------------------------------------------------------------------

/** A numeric URL parameter (`?period=12`), or undefined when absent or not a positive integer. */
export function useNumberParam(name: string): [number | undefined, (value: number) => void] {
  const [params, setParams] = useSearchParams()
  const raw = params.get(name)
  const value = raw && /^[1-9][0-9]{0,9}$/.test(raw) ? Number(raw) : undefined
  return [
    value,
    (next) =>
      setParams(
        (current) => {
          const copy = new URLSearchParams(current)
          copy.set(name, String(next))
          return copy
        },
        { replace: true },
      ),
  ]
}

/** The period to work in: the URL's `period`, else the entity's current period, else the first one. */
export function choosePeriod(periods: readonly FinancialPeriod[], requested: number | undefined, currentId: number | undefined): FinancialPeriod | undefined {
  return periods.find((period) => period.id === requested) ?? periods.find((period) => period.id === currentId) ?? periods[0]
}
