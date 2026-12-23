/** The 14 destinations of MASTER_BUILD_PROMPT PART 7.4, in task groups. */
export interface Destination {
  id: string
  label: string
  /** Only live destinations have a route. Everything else is shown as "Not built yet". */
  live: boolean
}

export interface DestinationGroup {
  id: string
  label: string
  destinations: Destination[]
}

export const DESTINATION_GROUPS: DestinationGroup[] = [
  { id: 'home', label: 'Home', destinations: [{ id: 'home', label: 'Finance Home', live: true }] },
  {
    id: 'record',
    label: 'Record and pay',
    destinations: [
      { id: 'gl', label: 'General Ledger', live: false },
      { id: 'ap', label: 'Accounts Payable', live: false },
      { id: 'ar', label: 'Accounts Receivable', live: false },
      { id: 'bank', label: 'Banking and Reconciliation', live: false },
    ],
  },
  {
    id: 'treasury',
    label: 'Treasury and projects',
    destinations: [
      { id: 'fx', label: 'FX and Treasury', live: false },
      { id: 'projects', label: 'Project Finance', live: false },
    ],
  },
  {
    id: 'people',
    label: 'People and spend',
    destinations: [
      { id: 'payroll', label: 'Payroll', live: false },
      { id: 'expenses', label: 'Expenses', live: false },
      { id: 'procurement', label: 'Procurement', live: false },
    ],
  },
  {
    id: 'insight',
    label: 'Insight and control',
    destinations: [
      { id: 'reporting', label: 'Reporting', live: false },
      { id: 'fpa', label: 'FP&A', live: false },
      { id: 'audit', label: 'Audit and Controls', live: false },
    ],
  },
  { id: 'system', label: 'System', destinations: [{ id: 'admin', label: 'Administration', live: true }] },
]

/** Administration opens on the first section the caller may use. */
export function adminLandingPath(permissions: string[]): string {
  return permissions.includes('users.read') ? '/admin/users' : '/admin/organisation'
}
