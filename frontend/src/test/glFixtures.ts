import type { Me } from '../types/api'
import type { Account, Journal, JournalAction, JournalLine, JournalStatus, ProjectRef, TrialBalance } from '../types/gl'
import { groupFinanceDirector } from './fixtures'

export const GL_READ = ['gl.accounts.read', 'projects.read', 'gl.journals.read', 'gl.ledger.read']

const BASE_PERMISSIONS = ['companies.read', 'org.read', 'periods.read', 'currencies.read']

/**
 * A signed-in user. `permissions` are held in every accessible company unless `byCompany` says otherwise
 * (company id as text -> codes; it replaces the default for those companies only).
 */
export function makeMe(
  id: number,
  username: string,
  fullName: string,
  permissions: string[],
  groupScope = false,
  byCompany: Record<string, string[]> = {},
): Me {
  const all = [...BASE_PERMISSIONS, ...permissions]
  const accessible = groupScope ? [1, 2, 3] : [1]
  return {
    ...groupFinanceDirector,
    user: { ...groupFinanceDirector.user, id, username, full_name: fullName },
    permissions: all,
    permissions_by_company: {
      ...Object.fromEntries(accessible.map((companyId) => [String(companyId), all])),
      ...Object.fromEntries(Object.entries(byCompany).map(([key, codes]) => [key, [...BASE_PERMISSIONS, ...codes]])),
    },
    has_group_scope: groupScope,
    accessible_company_ids: groupScope ? [1, 2, 3] : [1],
    roles: [{ role_code: 'X', role_name: 'Finance', company: null }],
  }
}

export const preparer = makeMe(31, 'hannah.doyle', 'Hannah Doyle', [...GL_READ, 'gl.journals.prepare'])
export const approver = makeMe(32, 'richard.ashworth', 'Richard Ashworth', [...GL_READ, 'gl.journals.approve', 'gl.journals.post'])
export const noGl = makeMe(40, 'owen.price', 'Owen Price', [])
export const groupGl = makeMe(7, 'helen.carter', 'Helen Carter', [...GL_READ], true)

const account = (id: number, code: string, name: string, extra: Partial<Account> = {}): Account => ({
  id,
  code,
  name,
  account_type: 'expense',
  normal_side: 'Dr',
  is_contra: false,
  control_type: null,
  description: null,
  is_active: true,
  ...extra,
})

export const accounts: Account[] = [
  account(1, '1100', 'Trade receivables', { account_type: 'asset', control_type: 'customer' }),
  account(2, '2100', 'Trade payables', { account_type: 'liability', normal_side: 'Cr', control_type: 'supplier' }),
  account(3, '2160', 'Goods received not invoiced', { account_type: 'liability', normal_side: 'Cr' }),
  account(4, '5100', 'Direct materials', { account_type: 'cost_of_sales' }),
]

export const projects: ProjectRef[] = [
  { id: 3, code: 'BTH', name: 'Birmingham Transport Hub', company_id: 1, location: 'Birmingham', project_type: 'Infrastructure', currency_code: 'GBP', status: 'active' },
]

const user = (id: number, full_name: string) => ({ id, full_name, job_title: 'Finance' })

export function makeLine(n: number, code: string, name: string, side: 'Dr' | 'Cr', minor: number): JournalLine {
  return {
    id: n,
    line_number: n,
    account: { id: n, code, name },
    side,
    currency_code: 'GBP',
    transaction_amount_minor: minor,
    exchange_rate: '1.0000',
    functional_amount_minor: minor,
    description: null,
    project: null,
    cost_centre: null,
    counterparty_type: null,
    counterparty_code: null,
    reference: 'GRN-UK-2026-0877',
  }
}

export function makeJournal(
  id: number,
  status: JournalStatus,
  allowed: JournalAction[],
  creditMinor = 10000000,
  extra: Partial<Journal> = {},
): Journal {
  const numbered = status !== 'draft'
  return {
    id,
    journal_number: numbered ? `MJ-UK-2026-11-000${id}` : null,
    display_number: numbered ? `MJ-UK-2026-11-000${id}` : `Draft D-${id}`,
    company_id: 1,
    source: 'manual',
    source_reference: null,
    source_document: null,
    journal_type: 'accrual',
    gl_date: '2026-11-10',
    period: { id: 1002, name: 'Nov 2026', fiscal_year: 2026, period_number: 2, status: 'open' },
    description: 'Accrue structural steel delivered under GRN-UK-2026-0877',
    reference: null,
    currency_code: 'GBP',
    status,
    total_debit_minor: 10000000,
    total_credit_minor: creditMinor,
    prepared_by: user(31, 'Hannah Doyle'),
    approved_by: null,
    posted_by: null,
    reverses: null,
    reversed_by: null,
    imbalance_minor: 10000000 - creditMinor,
    prepared_at: '2026-11-10T09:00:00Z',
    submitted_at: null,
    approved_at: null,
    posted_at: null,
    rejected_at: null,
    rejected_by: null,
    rejection_source: null,
    rejection_reasons: [],
    reversal_reason: null,
    lines: [makeLine(1, '5100', 'Direct materials', 'Dr', 10000000), makeLine(2, '2160', 'Goods received not invoiced', 'Cr', creditMinor)],
    allowed_actions: allowed,
    ...extra,
  }
}

export const trialBalance: TrialBalance = {
  company_id: 1,
  currency_code: 'GBP',
  as_at: '2026-11-16',
  rows: [
    { account_id: 4, code: '5100', name: 'Direct materials', account_type: 'cost_of_sales', debit_minor: 10000000, credit_minor: 0 },
    { account_id: 3, code: '2160', name: 'Goods received not invoiced', account_type: 'liability', debit_minor: 0, credit_minor: 10000000 },
  ],
  total_debit_minor: 10000000,
  total_credit_minor: 10000000,
  is_balanced: true,
}

export const groupPreparer = makeMe(8, 'group.preparer', 'Group Preparer', [...GL_READ, 'gl.journals.prepare', 'gl.journals.approve', 'gl.journals.post'], true)
