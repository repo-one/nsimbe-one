import { auditLandingPath } from '../features/audit/auditCommon'

/** The 14 destinations of MASTER_BUILD_PROMPT PART 7.4, in task groups. */
export interface Destination {
  id: string
  label: string
  /** Only live destinations have a route. Everything else is shown as "Not built yet". */
  live: boolean
  /**
   * Where the destination opens, and the path prefix that marks it as the current one. Required when `live`.
   * `exact` matches the path exactly (Finance Home is "/", a prefix of everything).
   */
  path?: (permissions: string[]) => string
  prefix?: string
  exact?: boolean
}

export interface DestinationGroup {
  id: string
  label: string
  destinations: Destination[]
}

export const DESTINATION_GROUPS: DestinationGroup[] = [
  { id: 'home', label: 'Home', destinations: [{ id: 'home', label: 'Finance Home', live: true, path: () => '/', prefix: '/', exact: true }] },
  {
    id: 'record',
    label: 'Record and pay',
    destinations: [
      { id: 'gl', label: 'General Ledger', live: true, path: () => '/gl/journals', prefix: '/gl' },
      { id: 'ap', label: 'Accounts Payable', live: true, path: () => '/ap/invoices', prefix: '/ap' },
      { id: 'ar', label: 'Accounts Receivable', live: true, path: () => '/ar/invoices', prefix: '/ar' },
      { id: 'bank', label: 'Banking and Reconciliation', live: true, path: () => '/bank/accounts', prefix: '/bank' },
    ],
  },
  {
    id: 'treasury',
    label: 'Treasury and projects',
    destinations: [
      { id: 'fx', label: 'FX and Treasury', live: true, path: () => '/treasury/cash', prefix: '/treasury' },
      { id: 'projects', label: 'Project Finance', live: true, path: () => '/projects', prefix: '/projects' },
    ],
  },
  {
    id: 'people',
    label: 'People and spend',
    destinations: [
      { id: 'payroll', label: 'Payroll', live: true, path: () => '/payroll', prefix: '/payroll' },
      { id: 'expenses', label: 'Expenses', live: true, path: () => '/expenses/claims', prefix: '/expenses' },
      { id: 'procurement', label: 'Procurement', live: true, path: () => '/procurement/purchase-orders', prefix: '/procurement' },
    ],
  },
  {
    id: 'insight',
    label: 'Insight and control',
    destinations: [
      { id: 'reporting', label: 'Reporting', live: true, path: () => '/reports', prefix: '/reports' },
      { id: 'fpa', label: 'FP&A', live: true, path: () => '/fpa/budgets', prefix: '/fpa' },
      { id: 'audit', label: 'Audit and Controls', live: true, path: (permissions) => auditLandingPath(permissions), prefix: '/audit' },
    ],
  },
  { id: 'system', label: 'System', destinations: [{ id: 'admin', label: 'Administration', live: true, path: (permissions) => adminLandingPath(permissions), prefix: '/admin' }] },
]

/** Administration opens on the first section the caller may use. */
export function adminLandingPath(permissions: string[]): string {
  return permissions.includes('users.read') ? '/admin/users' : '/admin/organisation'
}
