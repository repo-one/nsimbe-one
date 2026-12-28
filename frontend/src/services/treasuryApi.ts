import type {
  CashPosition,
  CounterpartyAccount,
  Contract,
  ContractFxSummary,
  ContractInput,
  ContractSummary,
  CurrencyInfo,
  FxExposure,
  FxRate,
  FxRateInput,
  FxTransaction,
  FxTransactionInput,
  FxTransactionSummary,
  IntercompanyInput,
  IntercompanySummary,
  IntercompanyTransaction,
  LiquidityForecast,
  Page,
  RealisedFxRegister,
  Revaluation,
  RevaluationPreview,
  RevaluationStatus,
  RevaluationSummary,
} from '../types/treasury'
import type { CustomerInvoiceSummary } from '../types/ar'
import { query, request } from './api'

const post = <T>(path: string, body?: unknown) => request<T>(path, { method: 'POST', body })

export interface RateFilter {
  from?: string
  to?: string
  dateFrom?: string
  dateTo?: string
  rateType?: string
  source?: string
  limit: number
  offset: number
}

/** Day 5 endpoints: rates, revaluation, exposure, realised FX, contracts, FX transactions, intercompany, cash and liquidity. */
export const treasuryApi = {
  // Currencies and rates
  currencies: (signal?: AbortSignal) => request<CurrencyInfo[]>('/currencies', { signal }),
  rates: (filter: RateFilter, signal?: AbortSignal) =>
    request<Page<FxRate>>(
      `/exchange-rates${query({
        from: filter.from || undefined,
        to: filter.to || undefined,
        date_from: filter.dateFrom || undefined,
        date_to: filter.dateTo || undefined,
        rate_type: filter.rateType || undefined,
        source: filter.source || undefined,
        limit: filter.limit,
        offset: filter.offset,
      })}`,
      { signal },
    ),
  /** The rate for one pair on one exact date (a Page of 0 or 1), for the FX transaction preview. */
  rateOn: (from: string, to: string, date: string, signal?: AbortSignal) =>
    request<Page<FxRate>>(`/exchange-rates${query({ from, to, date_from: date, date_to: date, limit: 1, offset: 0 })}`, { signal }),
  createRate: (input: FxRateInput) => post<FxRate>('/exchange-rates', input),

  // Revaluation
  revaluations: (params: { companyId: number; status?: RevaluationStatus; limit: number; offset: number }, signal?: AbortSignal) =>
    request<Page<RevaluationSummary>>(
      `/fx-revaluations${query({ company_id: params.companyId, status: params.status, limit: params.limit, offset: params.offset })}`,
      { signal },
    ),
  previewRevaluation: (companyId: number, periodId: number) =>
    post<RevaluationPreview>('/fx-revaluations/preview', { company_id: companyId, period_id: periodId }),
  prepareRevaluation: (companyId: number, periodId: number) => post<Revaluation>('/fx-revaluations', { company_id: companyId, period_id: periodId }),
  revaluation: (id: number, signal?: AbortSignal) => request<Revaluation>(`/fx-revaluations/${id}`, { signal }),
  approveRevaluation: (id: number) => post<Revaluation>(`/fx-revaluations/${id}/approve`),
  rejectRevaluation: (id: number, reason: string) => post<Revaluation>(`/fx-revaluations/${id}/reject`, { reason }),

  // Exposure and realised FX
  exposure: (companyId: number, asAt: string, signal?: AbortSignal) =>
    request<FxExposure>(`/fx-exposure${query({ company_id: companyId, as_at: asAt })}`, { signal }),
  realised: (companyId: number, dateFrom: string, dateTo: string, signal?: AbortSignal) =>
    request<RealisedFxRegister>(`/fx-realised${query({ company_id: companyId, date_from: dateFrom, date_to: dateTo })}`, { signal }),

  // Contracts
  contracts: (params: { companyId: number; limit: number; offset: number }, signal?: AbortSignal) =>
    request<Page<ContractSummary>>(`/contracts${query({ company_id: params.companyId, limit: params.limit, offset: params.offset })}`, { signal }),
  createContract: (input: ContractInput) => post<Contract>('/contracts', input),
  contract: (id: number, signal?: AbortSignal) => request<Contract>(`/contracts/${id}`, { signal }),
  linkInvoice: (contractId: number, milestoneId: number, customerInvoiceId: number) =>
    post<Contract>(`/contracts/${contractId}/milestones/${milestoneId}/link-invoice`, { customer_invoice_id: customerInvoiceId }),
  /** Approved invoices of one customer (by code) of the company: the candidates for a milestone link. The endpoint has no currency filter, so the page filters currency and amount. */
  invoiceCandidates: (companyId: number, customerCode: string, signal?: AbortSignal) =>
    request<Page<CustomerInvoiceSummary>>(
      `/customer-invoices${query({ company_id: companyId, status: 'approved', customer_code: customerCode, limit: 100, offset: 0 })}`,
      { signal },
    ),
  contractFxSummary: (contractId: number, asAt: string, signal?: AbortSignal) =>
    request<ContractFxSummary>(`/contracts/${contractId}/fx-summary${query({ as_at: asAt })}`, { signal }),

  // FX transactions
  fxTransactions: (params: { companyId: number; status?: string; limit: number; offset: number }, signal?: AbortSignal) =>
    request<Page<FxTransactionSummary>>(
      `/fx-transactions${query({ company_id: params.companyId, status: params.status, limit: params.limit, offset: params.offset })}`,
      { signal },
    ),
  createFxTransaction: (input: FxTransactionInput) => post<FxTransaction>('/fx-transactions', input),
  fxTransaction: (id: number, signal?: AbortSignal) => request<FxTransaction>(`/fx-transactions/${id}`, { signal }),
  approveFxTransaction: (id: number) => post<FxTransaction>(`/fx-transactions/${id}/approve`),
  rejectFxTransaction: (id: number, reason: string) => post<FxTransaction>(`/fx-transactions/${id}/reject`, { reason }),

  // Intercompany
  intercompany: (params: { companyId: number; status?: string; limit: number; offset: number }, signal?: AbortSignal) =>
    request<Page<IntercompanySummary>>(
      `/intercompany-transactions${query({ company_id: params.companyId, status: params.status, limit: params.limit, offset: params.offset })}`,
      { signal },
    ),
  createIntercompany: (input: IntercompanyInput) => post<IntercompanyTransaction>('/intercompany-transactions', input),
  intercompanyTransaction: (id: number, signal?: AbortSignal) => request<IntercompanyTransaction>(`/intercompany-transactions/${id}`, { signal }),
  counterpartyAccounts: (companyId: number, signal?: AbortSignal) =>
    request<{ items: CounterpartyAccount[] }>(`/intercompany-transactions/counterparty-accounts${query({ company_id: companyId })}`, { signal }),
  approveIntercompany: (id: number) => post<IntercompanyTransaction>(`/intercompany-transactions/${id}/approve`),
  rejectIntercompany: (id: number, reason: string) => post<IntercompanyTransaction>(`/intercompany-transactions/${id}/reject`, { reason }),

  // Treasury
  cashPosition: (asAt: string, companyId: number | null, signal?: AbortSignal) =>
    request<CashPosition>(`/treasury/cash-position${query({ company_id: companyId ?? undefined, as_at: asAt })}`, { signal }),
  liquidity: (companyId: number, asAt: string, weeks: number, signal?: AbortSignal) =>
    request<LiquidityForecast>(`/treasury/liquidity-forecast${query({ company_id: companyId, as_at: asAt, weeks })}`, { signal }),
}
