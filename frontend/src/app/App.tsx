import { Link, Navigate, Route, Routes, useLocation } from 'react-router'
import { AnnouncerProvider } from '../components/AnnouncerProvider'
import { PageHeader } from '../components/PageHeader'
import { AdminLayout } from '../features/admin/AdminLayout'
import { BackupsPage } from '../features/admin/backups/BackupsPage'
import { ApLayout } from '../features/ap/ApLayout'
import { CreditNoteDetailPage, CreditNoteEditPage, CreditNoteNewPage, CreditNotesPage } from '../features/ap/CreditNotesPages'
import { InvoiceEditPage, InvoiceNewPage } from '../features/ap/InvoiceFormPage'
import { InvoiceDetailPage, InvoicesPage } from '../features/ap/InvoicesPages'
import { PaymentBatchDetailPage, PaymentBatchNewPage, PaymentBatchesPage } from '../features/ap/PaymentBatchesPages'
import { SupplierDetailPage, SupplierEditPage, SupplierNewPage, SuppliersPage } from '../features/ap/SuppliersPages'
import { ApprovalsPage } from '../features/approvals/ApprovalsPage'
import { AgeingPage } from '../features/ar/AgeingPage'
import { ArLayout } from '../features/ar/ArLayout'
import { CustomerDetailPage, CustomerEditPage, CustomerNewPage, CustomersPage } from '../features/ar/CustomersPages'
import { CustomerInvoiceEditPage, CustomerInvoiceNewPage } from '../features/ar/InvoiceFormPage'
import { CustomerInvoiceDetailPage, CustomerInvoicesPage } from '../features/ar/InvoicesPages'
import { ReceiptEditPage, ReceiptNewPage } from '../features/ar/ReceiptFormPage'
import { ReceiptDetailPage, ReceiptsPage } from '../features/ar/ReceiptsPages'
import { StatementPage } from '../features/ar/StatementPage'
import { AssignmentNewPage, ContractorDetailPage, ContractorEditPage, ContractorNewPage, ContractorsPage } from '../features/contractors/ContractorsPages'
import { TimesheetNewPage } from '../features/contractors/TimesheetFormPage'
import { TimesheetDetailPage, TimesheetsPage } from '../features/contractors/TimesheetsPages'
import { CalendarPage } from '../features/admin/CalendarPage'
import { OrganisationPage } from '../features/admin/OrganisationPage'
import { RolesPage } from '../features/admin/RolesPage'
import { UsersPage } from '../features/admin/UsersPage'
import { LoginPage } from '../features/auth/LoginPage'
import { BalanceSheetPage } from '../features/bank/BalanceSheetPage'
import { BankAccountDetailPage, BankAccountEditPage, BankAccountNewPage, BankAccountsPage } from '../features/bank/BankAccountsPages'
import { BankLayout } from '../features/bank/BankLayout'
import { ReconciliationPage } from '../features/bank/ReconciliationWorkspace'
import { ReconciliationsPage } from '../features/bank/ReconciliationsPages'
import { StatementDetailPage, StatementImportPage, StatementsPage } from '../features/bank/StatementsPages'
import { SuspensePage } from '../features/bank/SuspensePage'
import { AccountsPage } from '../features/gl/AccountsPage'
import { GlLayout } from '../features/gl/GlLayout'
import { JournalDetailPage } from '../features/gl/JournalDetailPage'
import { JournalEditPage, JournalNewPage } from '../features/gl/JournalFormPage'
import { JournalsPage } from '../features/gl/JournalsPage'
import { LedgerPage } from '../features/gl/LedgerPage'
import { TrialBalancePage } from '../features/gl/TrialBalancePage'
import { FinanceHome } from '../features/home/FinanceHome'
import { AllocationPage } from '../features/payroll/AllocationPage'
import { EmployeeDetailPage, EmployeesPage } from '../features/payroll/EmployeesPages'
import { LiabilitiesPage, RulesPage } from '../features/payroll/RulesLiabilitiesPages'
import { PayrollIndex, PayrollLayout } from '../features/payroll/PayrollLayout'
import { MyPayPage } from '../features/payroll/MyPayPage'
import { PayslipPage } from '../features/payroll/PayslipPage'
import { RunDetailPage } from '../features/payroll/RunDetailPage'
import { RunNewPage, RunsPage } from '../features/payroll/RunsPages'
import { WorkforcePage } from '../features/payroll/WorkforcePage'
import { expensesRoutes } from '../features/expenses/expensesRoutes'
import { requisitionRoutes } from '../features/procurement/requisitionRoutes'
import { ProcurementLayout } from '../features/procurement/ProcurementLayout'
import { PurchaseOrderEditPage, PurchaseOrderNewPage } from '../features/procurement/PurchaseOrderFormPage'
import { PurchaseOrderDetailPage, PurchaseOrdersPage } from '../features/procurement/PurchaseOrdersPages'
import { BillingWipPage } from '../features/projects/BillingWipPage'
import { BudgetPage } from '../features/projects/BudgetPage'
import { CommitmentsPage } from '../features/projects/CommitmentsPage'
import { CostsPage } from '../features/projects/CostsPage'
import { ForecastsPage } from '../features/projects/ForecastsPage'
import { PortfolioPage } from '../features/projects/PortfolioPage'
import { ProjectIndex, ProjectLayout, ProjectsLayout } from '../features/projects/ProjectsLayout'
import { ReleaseDetailPage, RetentionPage } from '../features/projects/RetentionPage'
import { SummaryPage } from '../features/projects/SummaryPage'
import { VariationsPage } from '../features/projects/VariationsPage'
import { CashPositionPage } from '../features/treasury/CashPositionPage'
import { ContractDetailPage, ContractNewPage, ContractsPage } from '../features/treasury/ContractsPages'
import { ExposurePage } from '../features/treasury/ExposurePage'
import { FxTransactionDetailPage, FxTransactionNewPage, FxTransactionsPage } from '../features/treasury/FxTransactionsPages'
import { IntercompanyDetailPage, IntercompanyNewPage, IntercompanyPage } from '../features/treasury/IntercompanyPages'
import { LiquidityPage } from '../features/treasury/LiquidityPage'
import { RatesPage } from '../features/treasury/RatesPage'
import { RevaluationDetailPage, RevaluationNewPage, RevaluationsPage } from '../features/treasury/RevaluationPages'
import { fpaRoutes } from '../features/fpa/fpaRoutes'
import { auditRoutes } from '../features/audit/auditRoutes'
import { ProjectProfitabilityPage } from '../features/reporting/ProjectProfitabilityPage'
import { ManagementAccountPackPage, ManagementAccountsListPage } from '../features/reporting/ManagementAccountsPages'
import { ReportingIndex, ReportingLayout } from '../features/reporting/ReportingLayout'
import { ReportBalanceSheetPage, ReportCashFlowPage, ReportProfitAndLossPage, ReportTrialBalancePage } from '../features/reporting/StatementPages'
import { TreasuryLayout } from '../features/treasury/TreasuryLayout'
import { AppShell } from '../layouts/AppShell'
import { adminLandingPath } from './navigation'
import { RequireAuth } from './RequireAuth'
import { SessionProvider } from './SessionProvider'
import { useMe } from './session-context'

function AdminIndex() {
  const me = useMe()
  const { search } = useLocation()
  return <Navigate to={`${adminLandingPath(me.permissions)}${search}`} replace />
}

function GlIndex() {
  const { search } = useLocation()
  return <Navigate to={`/gl/journals${search}`} replace />
}

function ApIndex() {
  const { search } = useLocation()
  return <Navigate to={`/ap/invoices${search}`} replace />
}

function ProcurementIndex() {
  const { search } = useLocation()
  return <Navigate to={`/procurement/purchase-orders${search}`} replace />
}

function ArIndex() {
  const { search } = useLocation()
  return <Navigate to={`/ar/invoices${search}`} replace />
}

function BankIndex() {
  const { search } = useLocation()
  return <Navigate to={`/bank/accounts${search}`} replace />
}

function TreasuryIndex() {
  const { search } = useLocation()
  return <Navigate to={`/treasury/cash${search}`} replace />
}

function NotFound() {
  const { search } = useLocation()
  return (
    <>
      <PageHeader title="Page not found">There is nothing at this address.</PageHeader>
      <Link to={`/${search}`}>Go to Finance Home</Link>
    </>
  )
}

export function App() {
  return (
    <AnnouncerProvider>
      <SessionProvider>
        <Routes>
          <Route path="/login" element={<LoginPage />} />
          <Route
            element={
              <RequireAuth>
                <AppShell />
              </RequireAuth>
            }
          >
            <Route index element={<FinanceHome />} />
            <Route path="gl" element={<GlLayout />}>
              <Route index element={<GlIndex />} />
              <Route path="journals" element={<JournalsPage />} />
              <Route path="journals/new" element={<JournalNewPage />} />
              <Route path="journals/:id" element={<JournalDetailPage />} />
              <Route path="journals/:id/edit" element={<JournalEditPage />} />
              <Route path="accounts" element={<AccountsPage />} />
              <Route path="ledger" element={<LedgerPage />} />
              <Route path="trial-balance" element={<TrialBalancePage />} />
            </Route>
            <Route path="ap" element={<ApLayout />}>
              <Route index element={<ApIndex />} />
              <Route path="invoices" element={<InvoicesPage />} />
              <Route path="invoices/new" element={<InvoiceNewPage />} />
              <Route path="invoices/:id" element={<InvoiceDetailPage />} />
              <Route path="invoices/:id/edit" element={<InvoiceEditPage />} />
              <Route path="credit-notes" element={<CreditNotesPage />} />
              <Route path="credit-notes/new" element={<CreditNoteNewPage />} />
              <Route path="credit-notes/:id" element={<CreditNoteDetailPage />} />
              <Route path="credit-notes/:id/edit" element={<CreditNoteEditPage />} />
              <Route path="payment-batches" element={<PaymentBatchesPage />} />
              <Route path="payment-batches/new" element={<PaymentBatchNewPage />} />
              <Route path="payment-batches/:id" element={<PaymentBatchDetailPage />} />
              <Route path="suppliers" element={<SuppliersPage />} />
              <Route path="suppliers/new" element={<SupplierNewPage />} />
              <Route path="suppliers/:id" element={<SupplierDetailPage />} />
              <Route path="suppliers/:id/edit" element={<SupplierEditPage />} />
              <Route path="contractors" element={<ContractorsPage />} />
              <Route path="contractors/new" element={<ContractorNewPage />} />
              <Route path="contractors/assignments/new" element={<AssignmentNewPage />} />
              <Route path="contractors/:id" element={<ContractorDetailPage />} />
              <Route path="contractors/:id/edit" element={<ContractorEditPage />} />
              <Route path="timesheets" element={<TimesheetsPage />} />
              <Route path="timesheets/new" element={<TimesheetNewPage />} />
              <Route path="timesheets/:id" element={<TimesheetDetailPage />} />
            </Route>
            <Route path="procurement" element={<ProcurementLayout />}>
              <Route index element={<ProcurementIndex />} />
              <Route path="purchase-orders" element={<PurchaseOrdersPage />} />
              <Route path="purchase-orders/new" element={<PurchaseOrderNewPage />} />
              <Route path="purchase-orders/:id" element={<PurchaseOrderDetailPage />} />
              <Route path="purchase-orders/:id/edit" element={<PurchaseOrderEditPage />} />
              {requisitionRoutes}
            </Route>
            {expensesRoutes}
            <Route path="approvals" element={<ApprovalsPage />} />
            <Route path="ar" element={<ArLayout />}>
              <Route index element={<ArIndex />} />
              <Route path="invoices" element={<CustomerInvoicesPage />} />
              <Route path="invoices/new" element={<CustomerInvoiceNewPage />} />
              <Route path="invoices/:id" element={<CustomerInvoiceDetailPage />} />
              <Route path="invoices/:id/edit" element={<CustomerInvoiceEditPage />} />
              <Route path="receipts" element={<ReceiptsPage />} />
              <Route path="receipts/new" element={<ReceiptNewPage />} />
              <Route path="receipts/:id" element={<ReceiptDetailPage />} />
              <Route path="receipts/:id/edit" element={<ReceiptEditPage />} />
              <Route path="ageing" element={<AgeingPage />} />
              <Route path="customers" element={<CustomersPage />} />
              <Route path="customers/new" element={<CustomerNewPage />} />
              <Route path="customers/:id" element={<CustomerDetailPage />} />
              <Route path="customers/:id/edit" element={<CustomerEditPage />} />
              <Route path="customers/:id/statement" element={<StatementPage />} />
            </Route>
            <Route path="bank" element={<BankLayout />}>
              <Route index element={<BankIndex />} />
              <Route path="accounts" element={<BankAccountsPage />} />
              <Route path="accounts/new" element={<BankAccountNewPage />} />
              <Route path="accounts/:id" element={<BankAccountDetailPage />} />
              <Route path="accounts/:id/edit" element={<BankAccountEditPage />} />
              <Route path="statements" element={<StatementsPage />} />
              <Route path="statements/import" element={<StatementImportPage />} />
              <Route path="statements/:id" element={<StatementDetailPage />} />
              <Route path="reconciliations" element={<ReconciliationsPage />} />
              <Route path="reconciliations/:id" element={<ReconciliationPage />} />
              <Route path="suspense" element={<SuspensePage />} />
              <Route path="balance-sheet" element={<BalanceSheetPage />} />
            </Route>
            <Route path="treasury" element={<TreasuryLayout />}>
              <Route index element={<TreasuryIndex />} />
              <Route path="cash" element={<CashPositionPage />} />
              <Route path="rates" element={<RatesPage />} />
              <Route path="revaluations" element={<RevaluationsPage />} />
              <Route path="revaluations/new" element={<RevaluationNewPage />} />
              <Route path="revaluations/:id" element={<RevaluationDetailPage />} />
              <Route path="exposure" element={<ExposurePage />} />
              <Route path="contracts" element={<ContractsPage />} />
              <Route path="contracts/new" element={<ContractNewPage />} />
              <Route path="contracts/:id" element={<ContractDetailPage />} />
              <Route path="transactions" element={<FxTransactionsPage />} />
              <Route path="transactions/new" element={<FxTransactionNewPage />} />
              <Route path="transactions/:id" element={<FxTransactionDetailPage />} />
              <Route path="liquidity" element={<LiquidityPage />} />
              <Route path="intercompany" element={<IntercompanyPage />} />
              <Route path="intercompany/new" element={<IntercompanyNewPage />} />
              <Route path="intercompany/:id" element={<IntercompanyDetailPage />} />
            </Route>
            <Route path="projects" element={<ProjectsLayout />}>
              <Route index element={<PortfolioPage />} />
              <Route path=":id" element={<ProjectLayout />}>
                <Route index element={<ProjectIndex />} />
                <Route path="summary" element={<SummaryPage />} />
                <Route path="costs" element={<CostsPage />} />
                <Route path="commitments" element={<CommitmentsPage />} />
                <Route path="billing" element={<BillingWipPage />} />
                <Route path="variations" element={<VariationsPage />} />
                <Route path="forecasts" element={<ForecastsPage />} />
                <Route path="budget" element={<BudgetPage />} />
                <Route path="retention" element={<RetentionPage />} />
                <Route path="retention/releases/:releaseId" element={<ReleaseDetailPage />} />
              </Route>
            </Route>
            <Route path="payroll" element={<PayrollLayout />}>
              <Route index element={<PayrollIndex />} />
              <Route path="runs" element={<RunsPage />} />
              <Route path="runs/new" element={<RunNewPage />} />
              <Route path="runs/:id" element={<RunDetailPage />} />
              <Route path="runs/:id/allocation" element={<AllocationPage />} />
              <Route path="runs/:runId/payslips/:employeeId" element={<PayslipPage />} />
              <Route path="employees" element={<EmployeesPage />} />
              <Route path="employees/:id" element={<EmployeeDetailPage />} />
              <Route path="workforce" element={<WorkforcePage />} />
              <Route path="my-pay" element={<MyPayPage />} />
              <Route path="rules" element={<RulesPage />} />
              <Route path="liabilities" element={<LiabilitiesPage />} />
            </Route>
            <Route path="reports" element={<ReportingLayout />}>
              <Route index element={<ReportingIndex />} />
              <Route path="trial-balance" element={<ReportTrialBalancePage />} />
              <Route path="profit-and-loss" element={<ReportProfitAndLossPage />} />
              <Route path="balance-sheet" element={<ReportBalanceSheetPage />} />
              <Route path="cash-flow" element={<ReportCashFlowPage />} />
              <Route path="projects" element={<ProjectProfitabilityPage />} />
              <Route path="management-accounts" element={<ManagementAccountsListPage />} />
              <Route path="management-accounts/:id" element={<ManagementAccountPackPage />} />
            </Route>
            {fpaRoutes}
            {auditRoutes}
            <Route path="admin" element={<AdminLayout />}>
              <Route index element={<AdminIndex />} />
              <Route path="users" element={<UsersPage />} />
              <Route path="roles" element={<RolesPage />} />
              <Route path="organisation" element={<OrganisationPage />} />
              <Route path="calendar" element={<CalendarPage />} />
              <Route path="backups" element={<BackupsPage />} />
            </Route>
            <Route path="*" element={<NotFound />} />
          </Route>
        </Routes>
      </SessionProvider>
    </AnnouncerProvider>
  )
}
