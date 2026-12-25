import type { Company, CostCentre, Currency, Department, FinancialPeriod, Me, Role, UserSummary } from '../types/api'

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
const DAYS = [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
const isLeap = (year: number) => (year % 4 === 0 && year % 100 !== 0) || year % 400 === 0
/** Real seed: the financial year runs October to September; fiscal_year is the year it starts. */
export const FY_START_MONTH = 10
const two = (value: number) => String(value).padStart(2, '0')

export function makePeriod(companyId: number, fiscalYear: number, number: number, startMonth = FY_START_MONTH): FinancialPeriod {
  const status = fiscalYear < 2026 ? 'closed' : fiscalYear > 2026 || number > 2 ? 'future' : 'open'
  const offset = startMonth - 1 + number - 1
  const month = offset % 12
  const year = fiscalYear + Math.floor(offset / 12)
  const lastDay = month === 1 && isLeap(year) ? 29 : DAYS[month]
  return {
    id: companyId * 1000 + (fiscalYear - 2025) * 12 + number,
    company_id: companyId,
    fiscal_year: fiscalYear,
    period_number: number,
    name: `${MONTHS[month]} ${year}`,
    start_date: `${year}-${two(month + 1)}-01`,
    end_date: `${year}-${two(month + 1)}-${lastDay}`,
    status,
  }
}

export function makePeriods(companyId: number, fiscalYear: number, startMonth = FY_START_MONTH): FinancialPeriod[] {
  return Array.from({ length: 12 }, (_, index) => makePeriod(companyId, fiscalYear, index + 1, startMonth))
}

const GBP: Currency = { code: 'GBP', name: 'Pound sterling', symbol: '£', minor_units: 2 }
const EUR: Currency = { code: 'EUR', name: 'Euro', symbol: '€', minor_units: 2 }
const AED: Currency = { code: 'AED', name: 'UAE dirham', symbol: 'د.إ', minor_units: 2 }
const USD: Currency = { code: 'USD', name: 'US dollar', symbol: '$', minor_units: 2 }
export const currencies: Currency[] = [GBP, EUR, USD, AED]

export const companies: Company[] = [
  {
    id: 1,
    code: 'MCUK',
    legal_name: 'Marrenby Construction UK Ltd',
    short_name: 'Marrenby UK',
    country_code: 'GB',
    country_name: 'United Kingdom',
    functional_currency: GBP,
    registration_number: 'SYN-GB-0481516',
    registered_address: '14 Granary Wharf, Leeds LS1 4AB',
    timezone: 'Europe/London',
    fiscal_year_start_month: FY_START_MONTH,
    current_period: makePeriod(1, 2026, 2),
  },
  {
    id: 2,
    code: 'MIEG',
    legal_name: 'Marrenby Infrastructure Europe GmbH',
    short_name: 'Marrenby Europe',
    country_code: 'DE',
    country_name: 'Germany',
    functional_currency: EUR,
    registration_number: 'SYN-DE-0234235',
    registered_address: 'Kaistrasse 9, 40221 Dusseldorf',
    timezone: 'Europe/Berlin',
    fiscal_year_start_month: FY_START_MONTH,
    current_period: makePeriod(2, 2026, 2),
  },
  {
    id: 3,
    code: 'MPME',
    legal_name: 'Marrenby Projects Middle East LLC',
    short_name: 'Marrenby Middle East',
    country_code: 'AE',
    country_name: 'United Arab Emirates',
    functional_currency: AED,
    registration_number: 'SYN-AE-0426789',
    registered_address: 'Office 1204, Marina Plaza, Dubai',
    timezone: 'Asia/Dubai',
    fiscal_year_start_month: FY_START_MONTH,
    current_period: makePeriod(3, 2026, 2),
  },
]

const ALL_PERMISSIONS = ['companies.read', 'org.read', 'periods.read', 'currencies.read', 'users.read', 'roles.read']

export const groupFinanceDirector: Me = {
  user: {
    id: 7,
    username: 'helen.carter',
    full_name: 'Helen Carter',
    email: 'helen.carter@marrenby-construction.example',
    job_title: 'Group Finance Director',
    home_company: { id: 1, code: 'MCUK', short_name: 'Marrenby UK' },
    department: { code: 'FIN', name: 'Finance' },
  },
  roles: [{ role_code: 'GROUP_FD', role_name: 'Group Finance Director', company: null }],
  permissions: ALL_PERMISSIONS,
  permissions_by_company: { '1': ALL_PERMISSIONS, '2': ALL_PERMISSIONS, '3': ALL_PERMISSIONS },
  has_group_scope: true,
  accessible_company_ids: [1, 2, 3],
}

export const projectManager: Me = {
  user: {
    id: 21,
    username: 'owen.price',
    full_name: 'Owen Price',
    email: 'owen.price@marrenby-construction.example',
    job_title: 'Project Manager',
    home_company: { id: 1, code: 'MCUK', short_name: 'Marrenby UK' },
    department: { code: 'PM', name: 'Project Management' },
  },
  roles: [{ role_code: 'PROJECT_MANAGER', role_name: 'Project Manager', company: { id: 1, code: 'MCUK', short_name: 'Marrenby UK' } }],
  permissions: ['companies.read', 'org.read', 'periods.read', 'currencies.read'],
  permissions_by_company: { '1': ['companies.read', 'org.read', 'periods.read', 'currencies.read'] },
  has_group_scope: false,
  accessible_company_ids: [1],
}

const owner = (id: number, full_name: string, job_title: string) => ({ id, full_name, job_title })

export const costCentres: CostCentre[] = [
  { id: 1, code: 'MCUK-AP-100', name: 'Accounts Payable', company_id: 1, department: { id: 4, code: 'AP', name: 'Accounts Payable' }, owner: owner(11, 'Grace Okafor', 'Accounts Payable Manager'), is_active: true },
  { id: 2, code: 'MCUK-EXE-100', name: 'Executive Management', company_id: 1, department: { id: 1, code: 'EXE', name: 'Executive Management' }, owner: owner(7, 'Helen Carter', 'Group Finance Director'), is_active: true },
  { id: 3, code: 'MCUK-FIN-100', name: 'Finance', company_id: 1, department: { id: 2, code: 'FIN', name: 'Finance' }, owner: owner(8, 'Daniel Whitfield', 'Finance Director'), is_active: true },
  { id: 4, code: 'MCUK-OPS-100', name: 'Operations', company_id: 1, department: { id: 11, code: 'OPS', name: 'Operations' }, owner: null, is_active: true },
  { id: 5, code: 'MCUK-OPS-200', name: 'Operations - Northern Region', company_id: 1, department: { id: 11, code: 'OPS', name: 'Operations' }, owner: owner(21, 'Owen Price', 'Project Manager'), is_active: true },
  { id: 6, code: 'MCUK-PM-200', name: 'Project Management - Major Projects', company_id: 1, department: { id: 9, code: 'PM', name: 'Project Management' }, owner: owner(21, 'Owen Price', 'Project Manager'), is_active: true },
]

export const departments: Department[] = [
  { id: 1, code: 'EXE', name: 'Executive Management', description: 'Group leadership', parent: null, cost_centres: [{ id: 2, code: 'MCUK-EXE-100', name: 'Executive Management', company_id: 1 }] },
  { id: 2, code: 'FIN', name: 'Finance', description: 'Finance function', parent: { id: 1, code: 'EXE', name: 'Executive Management' }, cost_centres: [{ id: 3, code: 'MCUK-FIN-100', name: 'Finance', company_id: 1 }, { id: 33, code: 'MIEG-FIN-100', name: 'Finance', company_id: 2 }] },
  { id: 3, code: 'FCT', name: 'Financial Control', description: 'Financial control', parent: { id: 2, code: 'FIN', name: 'Finance' }, cost_centres: [] },
  { id: 11, code: 'OPS', name: 'Operations', description: 'Delivery operations', parent: { id: 1, code: 'EXE', name: 'Executive Management' }, cost_centres: [{ id: 4, code: 'MCUK-OPS-100', name: 'Operations', company_id: 1 }] },
]

export const roles: Role[] = [
  { code: 'GROUP_FD', name: 'Group Finance Director', description: 'Group-wide finance oversight', allows_group_scope: true, permissions: ALL_PERMISSIONS, user_count: 1 },
  { code: 'EMPLOYEE', name: 'Employee', description: 'Self-service access', allows_group_scope: false, permissions: ['companies.read', 'org.read'], user_count: 6 },
]

export function makeUsers(count: number): UserSummary[] {
  return Array.from({ length: count }, (_, index) => {
    const n = index + 1
    const home = companies[index % 3] as Company
    return {
      id: 100 + n,
      username: `user.${String(n).padStart(2, '0')}`,
      full_name: `Test User ${String(n).padStart(2, '0')}`,
      email: `user.${n}@marrenby-construction.example`,
      job_title: n % 2 === 0 ? 'Accounts Payable Officer' : 'Project Accountant',
      home_company: { id: home.id, code: home.code, short_name: home.short_name },
      department: { code: 'AP', name: 'Accounts Payable' },
      roles: [{ role_code: n % 2 === 0 ? 'AP_OFFICER' : 'PROJECT_ACCOUNTANT', role_name: n % 2 === 0 ? 'Accounts Payable Officer' : 'Project Accountant', company_code: home.code }],
      is_active: true,
      last_login_at: n === 1 ? null : `2026-11-${two(1 + (n % 15))}T09:${two(n % 60)}:00Z`,
    }
  })
}
