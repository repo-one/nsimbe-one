import type {
  BankAccountDetail,
  BankAccountInput,
  BankAccountSummary,
  BankStatement,
  BankStatementSummary,
  BsrOverview,
  BsrPrepareInput,
  BsrReconciliation,
  ClearanceInput,
  AdjustmentKind,
  ManualMatchInput,
  Page,
  Reconciliation,
  ReconciliationStatus,
  ReconciliationSummary,
  StatementImportInput,
  StatementMapping,
  StatementMappingInput,
  StatementPreview,
  SuspenseItem,
  SuspenseStatus,
} from '../types/bank'
import { query, request } from './api'

const post = <T>(path: string, body?: unknown) => request<T>(path, { method: 'POST', body })
const put = <T>(path: string, body: unknown) => request<T>(path, { method: 'PUT', body })

export interface BankListParams {
  companyId: number
  limit: number
  offset: number
  bankAccountId?: number
}

/** Day 4 endpoints: bank accounts, statements, reconciliations, suspense and balance sheet reconciliations. */
export const bankApi = {
  // Bank accounts and CSV mappings
  accounts: (companyId: number, signal?: AbortSignal) =>
    request<Page<BankAccountSummary>>(`/bank-accounts${query({ company_id: companyId })}`, { signal }),
  account: (id: number, signal?: AbortSignal) => request<BankAccountDetail>(`/bank-accounts/${id}`, { signal }),
  createAccount: (input: BankAccountInput) => post<BankAccountDetail>('/bank-accounts', input),
  updateAccount: (id: number, input: BankAccountInput) => put<BankAccountDetail>(`/bank-accounts/${id}`, input),
  mappings: (accountId: number, signal?: AbortSignal) =>
    request<Page<StatementMapping>>(`/bank-accounts/${accountId}/mappings`, { signal }),
  createMapping: (accountId: number, input: StatementMappingInput) => post<StatementMapping>(`/bank-accounts/${accountId}/mappings`, input),
  updateMapping: (id: number, input: StatementMappingInput) => put<StatementMapping>(`/statement-mappings/${id}`, input),

  // Statements
  previewStatement: (input: StatementImportInput) => post<StatementPreview>('/bank-statements/preview', input),
  importStatement: (input: StatementImportInput) => post<BankStatement>('/bank-statements', input),
  statements: (params: BankListParams, signal?: AbortSignal) =>
    request<Page<BankStatementSummary>>(
      `/bank-statements${query({ company_id: params.companyId, bank_account_id: params.bankAccountId, limit: params.limit, offset: params.offset })}`,
      { signal },
    ),
  statement: (id: number, signal?: AbortSignal) => request<BankStatement>(`/bank-statements/${id}`, { signal }),

  // Reconciliations (every workflow call returns the updated reconciliation)
  reconciliations: (params: BankListParams & { status?: ReconciliationStatus }, signal?: AbortSignal) =>
    request<Page<ReconciliationSummary>>(
      `/reconciliations${query({
        company_id: params.companyId,
        bank_account_id: params.bankAccountId,
        status: params.status,
        limit: params.limit,
        offset: params.offset,
      })}`,
      { signal },
    ),
  startReconciliation: (statementId: number) => post<Reconciliation>('/reconciliations', { statement_id: statementId }),
  reconciliation: (id: number, signal?: AbortSignal) => request<Reconciliation>(`/reconciliations/${id}`, { signal }),
  runMatching: (id: number) => post<Reconciliation>(`/reconciliations/${id}/run-matching`),
  manualMatch: (id: number, input: ManualMatchInput) => post<Reconciliation>(`/reconciliations/${id}/manual-matches`, input),
  reverseMatch: (id: number, matchId: number, reason: string) =>
    post<Reconciliation>(`/reconciliations/${id}/matches/${matchId}/reverse`, { reason }),
  confirmProposal: (id: number, exceptionId: number, reason: string) =>
    post<Reconciliation>(`/reconciliations/${id}/exceptions/${exceptionId}/confirm`, { reason }),
  rejectProposal: (id: number, exceptionId: number, reason: string) =>
    post<Reconciliation>(`/reconciliations/${id}/exceptions/${exceptionId}/reject`, { reason }),
  proposeAdjustment: (id: number, kind: AdjustmentKind) => post<Reconciliation>(`/reconciliations/${id}/adjustments`, { kind }),
  approveAdjustment: (id: number, adjustmentId: number) => post<Reconciliation>(`/reconciliations/${id}/adjustments/${adjustmentId}/approve`),
  rejectAdjustment: (id: number, adjustmentId: number, reason: string) =>
    post<Reconciliation>(`/reconciliations/${id}/adjustments/${adjustmentId}/reject`, { reason }),
  submit: (id: number) => post<Reconciliation>(`/reconciliations/${id}/submit`),
  signOff: (id: number) => post<Reconciliation>(`/reconciliations/${id}/sign-off`),
  rejectSignOff: (id: number, reason: string) => post<Reconciliation>(`/reconciliations/${id}/reject-signoff`, { reason }),

  // Suspense
  suspenseItems: (params: { companyId: number; status?: SuspenseStatus; limit: number; offset: number }, signal?: AbortSignal) =>
    request<Page<SuspenseItem>>(
      `/suspense-items${query({ company_id: params.companyId, status: params.status, limit: params.limit, offset: params.offset })}`,
      { signal },
    ),
  suspenseItem: (id: number, signal?: AbortSignal) => request<SuspenseItem>(`/suspense-items/${id}`, { signal }),
  prepareClearance: (id: number, input: ClearanceInput) => post<SuspenseItem>(`/suspense-items/${id}/clearance`, input),
  approveClearance: (id: number) => post<SuspenseItem>(`/suspense-items/${id}/clearance/approve`),
  rejectClearance: (id: number, reason: string) => post<SuspenseItem>(`/suspense-items/${id}/clearance/reject`, { reason }),

  // Balance sheet reconciliations
  bsrOverview: (companyId: number, periodId: number, signal?: AbortSignal) =>
    request<BsrOverview>(`/balance-sheet-reconciliations${query({ company_id: companyId, period_id: periodId })}`, { signal }),
  prepareBsr: (input: BsrPrepareInput) => post<BsrReconciliation>('/balance-sheet-reconciliations', input),
  reviewBsr: (id: number) => post<BsrReconciliation>(`/balance-sheet-reconciliations/${id}/review`),
  rejectBsr: (id: number, reason: string) => post<BsrReconciliation>(`/balance-sheet-reconciliations/${id}/reject`, { reason }),
}
