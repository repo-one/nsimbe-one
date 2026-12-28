import { EmptyState, ResourceView } from '../../components/DataState'
import { PageHeader } from '../../components/PageHeader'
import { RequirePermission } from '../../components/RequirePermission'
import { useResource } from '../../hooks/useResource'
import { formatDate } from '../../services/format'
import { payrollApi } from '../../services/payrollApi'
import type { Liabilities, LiabilityAccount, LiabilityRun, Loan, RuleSet } from '../../types/workforce'
import { Figure, type RowColumn } from '../bank/bankUi'
import { useCompany } from '../documents/documentCommon'
import { Amount } from '../documents/DocumentUi'
import { DateInput } from '../treasury/treasuryUi'
import { RowList, Statement } from '../projects/projectsUi'
import { useAsAt } from '../projects/projectsCommon'
import { balanceSide, NOT_BUILT_STATEMENT, RULES_STATEMENT, RUN_STATUS_LABEL } from './payrollCommon'
import { PayrollLink, ScopeWarning } from './payrollUi'

// ---- Rule set ------------------------------------------------------------------------------------------------------------------

function RuleSetCard({ rule, code }: { rule: RuleSet; code: string }) {
  return (
    <article className="panel space-y-3 p-4 max-md:p-3" aria-label={`Rule set ${rule.code}`} data-testid={`rule-set-${rule.code}`}>
      <h2 className="text-base font-semibold">
        <span className="code">{rule.code}</span> {rule.label}
      </h2>
      <p className="meta">
        {rule.is_illustrative ? 'Illustrative, not HMRC tax tables.' : 'Not marked illustrative.'} Effective from {formatDate(rule.effective_from)}. {rule.in_use ? 'In use by a payroll run, so it cannot change.' : 'Not yet used by a run.'}
      </p>
      <dl aria-label={`Rates and thresholds of ${rule.code}`}>
        <Figure term="Hours divisor (annual salary divided by)">{rule.hours_divisor}</Figure>
        <Figure term="Overtime multiplier">{rule.overtime_multiplier}</Figure>
        <Figure term="Employee pension, % of gross pay">{rule.employee_pension_pct}%</Figure>
        <Figure term="Employer pension, % of gross pay">{rule.employer_pension_pct}%</Figure>
        <Figure term="Income tax rate">{rule.income_tax_pct}%</Figure>
        <Figure term="Income tax threshold (per month)">
          <Amount minor={rule.income_tax_threshold_minor} code={code} />
        </Figure>
        <Figure term="Employee NIC rate">{rule.employee_nic_pct}%</Figure>
        <Figure term="Employee NIC threshold (per month)">
          <Amount minor={rule.employee_nic_threshold_minor} code={code} />
        </Figure>
        <Figure term="Employer NIC rate">{rule.employer_nic_pct}%</Figure>
        <Figure term="Employer NIC threshold (per month)">
          <Amount minor={rule.employer_nic_threshold_minor} code={code} />
        </Figure>
      </dl>
    </article>
  )
}

function RulesBody() {
  const company = useCompany()
  const resource = useResource(`payroll-rules:${company.id}`, (signal) => payrollApi.ruleSets(company.id, signal))
  return (
    <ResourceView resource={resource} what="the payroll rule set" rows={5}>
      {(page) =>
        page.total === 0 ? (
          <EmptyState title="No rule set">This entity has no payroll rule set, so no run can be created.</EmptyState>
        ) : (
          <div className="space-y-4">
            <ScopeWarning value={page.scope_warning ?? page.items[0]?.scope_warning} />
            <Statement testId="rules-statement">{RULES_STATEMENT}</Statement>
            {page.items.map((rule) => (
              <RuleSetCard key={rule.id} rule={rule} code={company.functional_currency.code} />
            ))}
          </div>
        )
      }
    </ResourceView>
  )
}

export function RulesPage() {
  return (
    <>
      <PageHeader title="Payroll rule set">The rates and thresholds every payroll run reads. They are stored with the entity, labelled illustrative, and cannot be edited here.</PageHeader>
      <RequirePermission permission="payroll.read" what="the payroll rule set">
        <RulesBody />
      </RequirePermission>
    </>
  )
}

// ---- Liabilities and loans --------------------------------------------------------------------------------------------------

function Balance({ account, minor, code }: { account: string; minor: number; code: string }) {
  const { side, magnitude } = balanceSide(account, minor)
  return (
    <span className="whitespace-nowrap">
      <Amount minor={magnitude} code={code} /> <span className="meta">{side === 'Dr' ? 'Dr (debit)' : 'Cr (credit)'}</span>
    </span>
  )
}

function Reconciled({ difference }: { difference: number }) {
  return difference === 0 ? <span>Reconciled: the register equals the ledger.</span> : <span>Not reconciled: the register and the ledger differ.</span>
}

function AccountsTable({ data }: { data: Liabilities }) {
  const code = data.currency_code
  const columns: RowColumn<LiabilityAccount>[] = [
    {
      key: 'account',
      header: 'Account',
      rowHeader: true,
      cell: (row) => (
        <>
          <span className="code">{row.account}</span>
          <br />
          <span className="meta">{row.name}</span>
        </>
      ),
    },
    { key: 'ledger', header: 'Ledger balance', align: 'right', cell: (row) => <Balance account={row.account} minor={row.ledger_minor} code={code} /> },
    { key: 'sub', header: 'Payroll sub-ledger', align: 'right', cell: (row) => <Balance account={row.account} minor={row.subledger_minor} code={code} /> },
    {
      key: 'diff',
      header: 'Difference',
      align: 'right',
      cell: (row) => (
        <span data-testid={`liability-difference-${row.account}`}>
          <Amount minor={row.difference_minor} code={code} />
          <span className="meta block">{row.difference_minor === 0 ? 'Reconciled' : 'Not reconciled'}</span>
        </span>
      ),
    },
  ]
  return <RowList label="Liability balances against the ledger" rows={data.accounts} columns={columns} rowKey={(row) => row.account} testId="liability-accounts" />
}

function RunsTable({ data }: { data: Liabilities }) {
  const code = data.currency_code
  const columns: RowColumn<LiabilityRun>[] = [
    {
      key: 'run',
      header: 'Run',
      rowHeader: true,
      cell: (row) => (
        <PayrollLink to={`/payroll/runs/${row.run_id}`} className="code">
          {row.run_number}
        </PayrollLink>
      ),
    },
    { key: 'status', header: 'Status', cell: (row) => RUN_STATUS_LABEL[row.status as keyof typeof RUN_STATUS_LABEL] ?? row.status },
    { key: 'paye', header: 'PAYE and NIC (2210)', align: 'right', cell: (row) => <Amount minor={row.paye_nic_minor} code={code} /> },
    { key: 'pension', header: 'Pension (2220)', align: 'right', cell: (row) => <Amount minor={row.pension_minor} code={code} /> },
    { key: 'net', header: 'Net wages (2230)', align: 'right', cell: (row) => <Amount minor={row.net_wages_minor} code={code} /> },
    { key: 'paid', header: 'Net wages paid', align: 'right', cell: (row) => <Amount minor={row.net_wages_paid_minor} code={code} /> },
    { key: 'unpaid', header: 'Net wages unpaid', align: 'right', cell: (row) => <Amount minor={row.net_wages_unpaid_minor} code={code} /> },
  ]
  return <RowList label="Liabilities by payroll run" rows={data.runs} columns={columns} rowKey={(row) => row.run_id} testId="liability-runs" />
}

function LoansTable({ loans, code }: { loans: Loan[]; code: string }) {
  const columns: RowColumn<Loan>[] = [
    {
      key: 'employee',
      header: 'Employee',
      rowHeader: true,
      cell: (row) => (
        <>
          <span className="code">{row.employee_number}</span>
          <br />
          <span className="meta">{row.description}</span>
        </>
      ),
    },
    { key: 'bf', header: 'Brought forward', align: 'right', cell: (row) => <Amount minor={row.balance_bf_minor} code={code} /> },
    {
      key: 'repayments',
      header: 'Repayments from payroll',
      cell: (row) =>
        row.repayments.length === 0 ? (
          <span className="meta">None</span>
        ) : (
          <>
            {row.repayments.map((repayment) => (
              <span key={repayment.run_id} className="block">
                {repayment.run_number}, {formatDate(repayment.gl_date)}: <Amount minor={repayment.amount_minor} code={code} />
              </span>
            ))}
          </>
        ),
    },
    { key: 'repaid', header: 'Repaid', align: 'right', cell: (row) => <Amount minor={row.repaid_minor} code={code} /> },
    { key: 'balance', header: 'Balance', align: 'right', cell: (row) => <Amount minor={row.balance_minor} code={code} /> },
  ]
  return <RowList label="Loans register" rows={loans} columns={columns} rowKey={(row) => row.loan_id} testId="loans-table" />
}

function LiabilitiesView({ data }: { data: Liabilities }) {
  const code = data.currency_code
  const loans = data.loans
  return (
    <div className="space-y-6">
      <ScopeWarning value={data.scope_warning ?? loans.scope_warning} />
      <p className="meta">
        As at {formatDate(data.as_at)}. {data.note}
      </p>
      <section aria-labelledby="liab-accounts-heading" className="space-y-2">
        <h2 id="liab-accounts-heading">Payroll liabilities against the ledger</h2>
        <AccountsTable data={data} />
      </section>
      <section aria-labelledby="liab-runs-heading" className="space-y-2">
        <h2 id="liab-runs-heading">By payroll run</h2>
        {data.runs.length === 0 ? <p className="meta">No payroll run has posted by this date.</p> : <RunsTable data={data} />}
      </section>
      <section aria-labelledby="loans-heading" className="space-y-2">
        <h2 id="loans-heading">Employee loans</h2>
        <p className="meta">Loans repaid through payroll. The register must equal the ledger balance of account 1190, Employee loans.</p>
        {loans.loans.length === 0 ? <p className="meta">No employee loans.</p> : <LoansTable loans={loans.loans} code={loans.currency_code} />}
        <dl aria-labelledby="loans-heading" className="panel p-4 max-md:p-3">
          <Figure term="Loan register total" testId="loans-total">
            <Amount minor={loans.total_balance_minor} code={loans.currency_code} />
          </Figure>
          <Figure term="Ledger balance of account 1190" testId="loans-ledger-1190">
            <Balance account="1190" minor={loans.ledger_1190_minor} code={loans.currency_code} />
          </Figure>
          <Figure term="Difference" testId="loans-difference">
            <Amount minor={loans.difference_minor} code={loans.currency_code} />
            <span className="meta block text-right font-normal">
              <Reconciled difference={loans.difference_minor} />
            </span>
          </Figure>
        </dl>
      </section>
      <p className="meta">{NOT_BUILT_STATEMENT}</p>
      <p className="meta">Every amount is in {code}.</p>
    </div>
  )
}

function LiabilitiesBody({ asAt }: { asAt: string }) {
  const company = useCompany()
  const resource = useResource(`payroll-liabilities:${company.id}:${asAt}`, (signal) => payrollApi.liabilities(company.id, asAt, signal))
  return (
    <ResourceView resource={resource} what="payroll liabilities" rows={6}>
      {(data) => <LiabilitiesView data={data} />}
    </ResourceView>
  )
}

export function LiabilitiesPage() {
  const asAt = useAsAt()
  return (
    <>
      <PageHeader title="Liabilities and loans">PAYE and NIC (2210), pension (2220), net wages (2230) and employee loans (1190), each reconciled to the ledger with the difference shown.</PageHeader>
      <RequirePermission permission="payroll.read" what="payroll liabilities">
        <div className="space-y-4">
          <DateInput label="As at" field={asAt} />
          <LiabilitiesBody asAt={asAt.valid} />
        </div>
      </RequirePermission>
    </>
  )
}
