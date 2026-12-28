import type { OpenDocument } from '../types/ap'
import type {
  AgeingCustomer,
  AgeingRow,
  Customer,
  CustomerInvoice,
  CustomerInvoiceSummary,
  CustomerReceipt,
  CustomerReceiptSummary,
  CustomerStatement,
  CustomerSummary,
  DebtorAgeing,
} from '../types/ar'
import { user } from './apFixtures'
import { makeMe } from './glFixtures'

/** Mock data for the Accounts Receivable screens, typed against the API schemas. These are fixtures, not bar figures. */

export const AR_READ = ['ar.read', 'projects.read', 'fx.rates.read']

export const arPreparer = makeMe(51, 'hannah.doyle', 'Hannah Doyle', [...AR_READ, 'ar.invoices.prepare', 'ar.receipts.record', 'ar.customers.manage'])
export const arApprover = makeMe(52, 'james.holloway', 'James Holloway', [...AR_READ, 'ar.invoices.approve', 'ar.receipts.approve'])
export const arReader = makeMe(53, 'sophie.hartley', 'Sophie Hartley', AR_READ)
export const noAr = makeMe(45, 'owen.price', 'Owen Price', [])

export const hannahAr = user(51, 'Hannah Doyle', 'Project Accountant')
export const jamesAr = user(52, 'James Holloway', 'Finance Manager')

export const customerRef = { id: 21, code: 'CUS-GB-THAMES', name: 'Thames Estates Ltd' }
export const euroCustomerRef = { id: 22, code: 'CUS-DE-RHEINBAU', name: 'Rheinbau AG' }

export function makeCustomerSummary(extra: Partial<CustomerSummary> = {}): CustomerSummary {
  return {
    id: 21,
    company_id: 1,
    code: 'CUS-GB-THAMES',
    name: 'Thames Estates Ltd',
    country_code: 'GB',
    currency_code: 'GBP',
    payment_terms_days: 30,
    credit_limit_minor: 50000000,
    is_active: true,
    allowed_actions: ['edit'],
    created_at: '2026-09-01T09:00:00Z',
    updated_at: '2026-09-01T09:00:00Z',
    ...extra,
  }
}

export const euroCustomerSummary = (extra: Partial<CustomerSummary> = {}): CustomerSummary =>
  makeCustomerSummary({ id: 22, code: 'CUS-DE-RHEINBAU', name: 'Rheinbau AG', country_code: 'DE', currency_code: 'EUR', payment_terms_days: 45, credit_limit_minor: null, ...extra })

export const openInvoiceDoc = (id: number, number: string, open_minor: number, extra: Partial<OpenDocument> = {}): OpenDocument => ({
  id,
  number,
  type: 'customer_invoice',
  status: 'open',
  currency_code: 'GBP',
  document_date: '2026-10-09',
  due_date: '2026-11-08',
  open_minor,
  ...extra,
})

export function makeCustomer(extra: Partial<Customer> = {}): Customer {
  return {
    ...makeCustomerSummary(),
    balances: [{ currency_code: 'GBP', open_minor: 950000, open_functional_minor: 950000, retention_held_minor: 50000 }],
    open_documents: [openInvoiceDoc(401, 'INV-UK-0001', 950000)],
    ...extra,
  }
}

export function makeInvoiceSummary(id: number, extra: Partial<CustomerInvoiceSummary> = {}): CustomerInvoiceSummary {
  return {
    id,
    company_id: 1,
    invoice_number: `INV-UK-${String(id).padStart(4, '0')}`,
    customer: customerRef,
    project: { id: 3, code: 'LCT', name: 'Leeds Civic Tower' },
    contract_reference: 'CT-100',
    invoice_date: '2026-10-09',
    due_date: '2026-11-08',
    currency_code: 'GBP',
    exchange_rate: '1.0000',
    gross_minor: 1000000,
    retention_rate: '5.00',
    retention_minor: 50000,
    amount_due_minor: 950000,
    received_minor: 0,
    outstanding_minor: 950000,
    retention_held_minor: 50000,
    status: 'approved',
    journal: { id: 95, journal_number: 'AR-UK-2026-10-0001' },
    prepared_by: hannahAr,
    approved_by: jamesAr,
    allowed_actions: [],
    ...extra,
  }
}

export function makeInvoice(id: number, extra: Partial<CustomerInvoice> = {}): CustomerInvoice {
  return {
    ...makeInvoiceSummary(id),
    description: 'Stage 2 certificate',
    functional_gross_minor: 1000000,
    functional_retention_minor: 50000,
    functional_amount_due_minor: 950000,
    outstanding_functional_minor: 950000,
    carrying_amount_minor: 950000,
    revaluation_adjustment_minor: 0,
    carrying_rate: '1.0000',
    last_revaluation: null,
    lines: [
      {
        id: 1,
        line_number: 1,
        description: 'Valuation 3',
        account: { id: 9, code: '4000', name: 'Contract revenue' },
        project: { id: 3, code: 'LCT', name: 'Leeds Civic Tower' },
        amount_minor: 1000000,
        functional_amount_minor: 1000000,
      },
    ],
    receipts: [],
    prepared_at: '2026-10-09T09:00:00Z',
    submitted_at: '2026-10-09T09:30:00Z',
    approved_at: '2026-10-09T10:00:00Z',
    rejected_by: null,
    rejected_at: null,
    rejection_reason: null,
    cancelled_at: null,
    ...extra,
  }
}

export function makeReceiptSummary(id: number, extra: Partial<CustomerReceiptSummary> = {}): CustomerReceiptSummary {
  return {
    id,
    company_id: 1,
    receipt_number: `RCT-UK-${String(id).padStart(4, '0')}`,
    customer: customerRef,
    receipt_date: '2026-11-02',
    currency_code: 'GBP',
    amount_minor: 950000,
    payer_reference: 'BACS 88123',
    status: 'approved',
    journal: { id: 96, journal_number: 'AR-UK-2026-11-0001' },
    recorded_by: hannahAr,
    approved_by: jamesAr,
    allowed_actions: [],
    ...extra,
  }
}

export function makeReceipt(id: number, extra: Partial<CustomerReceipt> = {}): CustomerReceipt {
  return {
    ...makeReceiptSummary(id),
    bank_account_id: 11,
    bank_account_code: 'BA-UK-GBP-31',
    bank_gl_account_code: '1010',
    bank_account_name: 'Operating account',
    bank_account_currency: 'GBP',
    receipt_rate: '1.0000',
    functional_amount_minor: 950000,
    carrying_amount_minor: 950000,
    realised_fx_minor: 0,
    realised_fx_direction: 'none',
    allocations: [{ invoice_id: 401, invoice_number: 'INV-UK-0001', amount_minor: 950000, carrying_minor: 950000 }],
    recorded_at: '2026-11-02T09:00:00Z',
    submitted_at: '2026-11-02T09:30:00Z',
    approved_at: '2026-11-02T10:00:00Z',
    rejected_by: null,
    rejected_at: null,
    rejection_reason: null,
    ...extra,
  }
}

const zeroBuckets = { not_due: 0, '1_30': 0, '31_60': 0, '61_90': 0, over_90: 0 }

export function ageingRow(invoiceId: number, number: string, bucket: AgeingRow['bucket'], daysPastDue: number, outstanding: number, extra: Partial<AgeingRow> = {}): AgeingRow {
  return {
    invoice_id: invoiceId,
    invoice_number: number,
    invoice_date: '2026-09-01',
    due_date: '2026-10-01',
    currency_code: 'GBP',
    days_past_due: daysPastDue,
    bucket,
    amount_due_minor: outstanding,
    received_minor: 0,
    outstanding_minor: outstanding,
    outstanding_functional_minor: outstanding,
    ...extra,
  }
}

export const thamesAgeing: AgeingCustomer = {
  customer_id: 21,
  customer_code: 'CUS-GB-THAMES',
  customer_name: 'Thames Estates Ltd',
  currency_code: 'GBP',
  rows: [ageingRow(401, 'INV-UK-0001', 'not_due', 0, 950000), ageingRow(402, 'INV-UK-0002', '31_60', 40, 200000)],
  bucket_totals_minor: { ...zeroBuckets, not_due: 950000, '31_60': 200000 },
  bucket_totals_functional_minor: { ...zeroBuckets, not_due: 950000, '31_60': 200000 },
  outstanding_minor: 1150000,
  outstanding_functional_minor: 1150000,
  retention_held_minor: 60000,
  retention_held_functional_minor: 60000,
}

export const rheinAgeing: AgeingCustomer = {
  customer_id: 22,
  customer_code: 'CUS-DE-RHEINBAU',
  customer_name: 'Rheinbau AG',
  currency_code: 'EUR',
  rows: [ageingRow(403, 'INV-UK-0003', 'over_90', 120, 1000000, { currency_code: 'EUR', outstanding_functional_minor: 865000 })],
  bucket_totals_minor: { ...zeroBuckets, over_90: 1000000 },
  bucket_totals_functional_minor: { ...zeroBuckets, over_90: 865000 },
  outstanding_minor: 1000000,
  outstanding_functional_minor: 865000,
  retention_held_minor: 0,
  retention_held_functional_minor: 0,
}

export function makeAgeing(extra: Partial<DebtorAgeing> = {}): DebtorAgeing {
  return {
    company_id: 1,
    as_at: '2026-11-16',
    functional_currency: 'GBP',
    buckets: ['not_due', '1_30', '31_60', '61_90', 'over_90'],
    customers: [thamesAgeing, rheinAgeing],
    bucket_totals_functional_minor: { ...zeroBuckets, not_due: 950000, '31_60': 200000, over_90: 865000 },
    outstanding_functional_minor: 2015000,
    retention_held_functional_minor: 60000,
    retention_note: 'Retention held is not aged: it falls due on the certificate.',
    ...extra,
  }
}

export function makeStatement(extra: Partial<CustomerStatement> = {}): CustomerStatement {
  return {
    customer_id: 21,
    customer_code: 'CUS-GB-THAMES',
    customer_name: 'Thames Estates Ltd',
    currency_code: 'GBP',
    date_from: '2026-01-01',
    date_to: '2026-11-16',
    opening_balance_minor: 100000,
    entries: [
      { entry_date: '2026-10-09', kind: 'invoice', number: 'INV-UK-0001', description: 'Stage 2 certificate', reference: null, debit_minor: 950000, credit_minor: 0, balance_minor: 1050000, document_id: 401 },
      { entry_date: '2026-11-02', kind: 'receipt', number: 'RCT-UK-0001', description: null, reference: 'BACS 88123', debit_minor: 0, credit_minor: 400000, balance_minor: 650000, document_id: 11 },
    ],
    closing_balance_minor: 650000,
    retention_held_minor: 50000,
    ...extra,
  }
}
