// Mirrors docs/architecture/day-01-plan.md "API contract" schemas exactly.

export type PeriodStatus = 'future' | 'open' | 'closed'

export interface Currency {
  code: string
  name: string
  symbol: string
  minor_units: number
}

export interface FinancialPeriod {
  id: number
  company_id: number
  fiscal_year: number
  period_number: number
  name: string
  start_date: string
  end_date: string
  status: PeriodStatus
}

export interface CompanyRef {
  id: number
  code: string
  short_name: string
}

export interface Company {
  id: number
  code: string
  legal_name: string
  short_name: string
  country_code: string
  country_name: string
  functional_currency: Currency
  registration_number: string
  registered_address: string
  timezone: string
  fiscal_year_start_month: number
  current_period: FinancialPeriod | null
}

export interface MeRole {
  role_code: string
  role_name: string
  company: CompanyRef | null
}

export interface Me {
  user: {
    id: number
    username: string
    full_name: string
    email: string
    job_title: string
    home_company: CompanyRef
    department: { code: string; name: string }
  }
  roles: MeRole[]
  /** Union of the caller's permission codes across companies. Use `useCan()` for entity-scoped gates. */
  permissions: string[]
  /** Permission codes the caller holds in each accessible company, keyed by company id as text. */
  permissions_by_company: Record<string, string[]>
  has_group_scope: boolean
  accessible_company_ids: number[]
}

export interface CostCentre {
  id: number
  code: string
  name: string
  company_id: number
  department: { id: number; code: string; name: string }
  owner: { id: number; full_name: string; job_title: string } | null
  is_active: boolean
}

export interface Department {
  id: number
  code: string
  name: string
  description: string
  parent: { id: number; code: string; name: string } | null
  cost_centres: { id: number; code: string; name: string; company_id: number }[]
}

export interface UserSummary {
  id: number
  username: string
  full_name: string
  email: string
  job_title: string
  home_company: CompanyRef
  department: { code: string; name: string }
  roles: { role_code: string; role_name: string; company_code: string | null }[]
  is_active: boolean
  last_login_at: string | null
}

export interface Role {
  code: string
  name: string
  description: string
  allows_group_scope: boolean
  permissions: string[]
  user_count: number
}
