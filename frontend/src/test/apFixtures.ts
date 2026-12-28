import type {
  ApprovalItem,
  AssignmentSummary,
  BatchPayment,
  Contractor,
  GoodsReceipt,
  InvoiceLine,
  PaymentBatch,
  PaymentDocument,
  PaymentProposal,
  PoLine,
  ProposedPayment,
  PurchaseOrder,
  PurchaseOrderSummary,
  Supplier,
  SupplierCreditNote,
  SupplierInvoice,
  SupplierInvoiceSummary,
  Timesheet,
  TimesheetSummary,
  UserRef,
  SettlementBankAccount,
} from '../types/ap'
import type { Account, ProjectRef } from '../types/gl'
import type { CurrencyFormat } from '../services/money'
import { makeMe } from './glFixtures'

export const currencyFmt = (code: string, symbol: string, minor_units = 2): CurrencyFormat => ({ code, symbol, minor_units })

/** Mock data for the Day 3 screens, typed against the API schemas. These are fixtures, not bar figures. */

export const AP_READ = ['ap.read', 'gl.accounts.read', 'projects.read', 'fx.rates.read']

export const apOfficer = makeMe(41, 'sophie.hartley', 'Sophie Hartley', [...AP_READ, 'ap.suppliers.manage', 'ap.invoices.prepare', 'ap.payments.prepare', 'contractors.read', 'timesheets.record'])
export const financeManager = makeMe(42, 'james.holloway', 'James Holloway', [...AP_READ, 'ap.invoices.approve', 'procurement.po.approve', 'procurement.po.prepare', 'contractors.read', 'contractors.manage', 'timesheets.approve'])
export const treasury = makeMe(43, 'harriet.lowe', 'Harriet Lowe', [...AP_READ, 'ap.payments.release'])
export const projectManagerAp = makeMe(44, 'michael.brennan', 'Michael Brennan', ['contractors.read', 'timesheets.approve', 'procurement.grn.record', 'projects.read'])
export const noAp = makeMe(45, 'owen.price', 'Owen Price', [])

export const user = (id: number, full_name: string, job_title = 'Finance'): UserRef => ({ id, full_name, job_title })
export const sophie = user(41, 'Sophie Hartley', 'AP Officer')
export const james = user(42, 'James Holloway', 'Finance Manager')
export const harriet = user(43, 'Harriet Lowe', 'Treasury Analyst')
export const richard = user(46, 'Richard Ashworth', 'Financial Controller')
export const michael = user(44, 'Michael Brennan', 'Project Manager')
export const hannah = user(31, 'Hannah Doyle', 'Project Accountant')

export const supplierRef = { id: 11, code: 'SUP-DE-RHEIN', name: 'Rhein Steel GmbH' }

export const cleanSupplier = (extra: Partial<Supplier> = {}): Supplier => ({
  id: 11,
  company_id: 1,
  code: 'SUP-DE-RHEIN',
  name: 'Rhein Steel GmbH',
  country_code: 'DE',
  currency_code: 'EUR',
  payment_terms_days: 30,
  supplier_type: 'materials',
  is_active: true,
  allowed_actions: ['edit'],
  created_at: '2026-09-01T09:00:00Z',
  updated_at: '2026-09-01T09:00:00Z',
  balances: [{ currency_code: 'EUR', open_minor: 4000000, open_functional_minor: 3460000 }],
  open_documents: [
    { id: 301, number: 'RB-7001', type: 'supplier_invoice', status: 'approved', currency_code: 'EUR', document_date: '2026-10-05', due_date: '2026-11-04', open_minor: 4000000 },
  ],
  ...extra,
})

export const accountsAp: Account[] = [
  { id: 4, code: '5100', name: 'Direct materials', account_type: 'cost_of_sales', normal_side: 'Dr', is_contra: false, control_type: null, description: null, is_active: true },
  { id: 5, code: '5200', name: 'Subcontractor costs', account_type: 'cost_of_sales', normal_side: 'Dr', is_contra: false, control_type: null, description: null, is_active: true },
  { id: 2, code: '2100', name: 'Trade payables', account_type: 'liability', normal_side: 'Cr', is_contra: false, control_type: 'supplier', description: null, is_active: true },
]

export const projectsAp: ProjectRef[] = [
  { id: 3, code: 'LCT', name: 'Leeds Civic Tower', company_id: 1, location: 'Leeds', project_type: 'Building', currency_code: 'GBP', status: 'active' },
]

export function makeInvoiceLine(extra: Partial<InvoiceLine> = {}): InvoiceLine {
  return {
    id: 1,
    line_number: 1,
    description: 'Structural steel',
    account: { id: 4, code: '5100', name: 'Direct materials' },
    project: { id: 3, code: 'LCT', name: 'Leeds Civic Tower' },
    purchase_order_line_id: 701,
    quantity: '64.00',
    quantity_centi: 6400,
    unit_price_minor: 62500,
    amount_minor: 4000000,
    functional_amount_minor: 3460000,
    ...extra,
  }
}

export function makeInvoiceSummary(id: number, extra: Partial<SupplierInvoiceSummary> = {}): SupplierInvoiceSummary {
  return {
    id,
    company_id: 1,
    counterparty: { id: 11, code: 'SUP-DE-RHEIN', name: 'Rhein Steel GmbH', type: 'supplier' },
    supplier_invoice_number: `RB-${7000 + (id % 100)}`,
    invoice_type: 'standard',
    invoice_date: '2026-10-05',
    due_date: '2026-11-04',
    currency_code: 'EUR',
    exchange_rate: '0.8650',
    total_minor: 4000000,
    functional_total_minor: 3460000,
    open_minor: 4000000,
    status: 'approved',
    match_status: 'matched',
    payment_status: 'unpaid',
    prepared_by: sophie,
    approved_by: james,
    journal: { id: 90, journal_number: 'AP-UK-2026-10-0001' },
    allowed_actions: [],
    ...extra,
  }
}

export function makeInvoice(id: number, extra: Partial<SupplierInvoice> = {}): SupplierInvoice {
  const summary = makeInvoiceSummary(id)
  return {
    ...summary,
    description: 'October steel delivery',
    purchase_order: { id: 501, number: 'PO-UK-2026-0050' },
    timesheet: null,
    possible_duplicate_of: null,
    lines: [makeInvoiceLine()],
    match: {
      status: 'matched',
      lines: [
        {
          line_number: 1,
          purchase_order_line_id: 701,
          variance: false,
          po_line_number: 1,
          ordered_centi: 6400,
          received_centi: 6400,
          already_invoiced_centi: 0,
          invoiced_centi: 6400,
          po_unit_price_minor: 62500,
          invoice_unit_price_minor: 62500,
          quantity_variance_centi: 0,
          price_variance_minor: 0,
          value_variance_minor: 0,
        },
      ],
    },
    balance: { currency_code: 'EUR', total_minor: 4000000, credited_minor: 0, paid_minor: 0, open_minor: 4000000, open_carrying_minor: 3460000, payment_status: 'unpaid', carrying_amount_minor: 3460000, revaluation_adjustment_minor: 0, carrying_rate: '0.8650', last_revaluation: null },
    credit_notes: [],
    payments: [],
    prepared_at: '2026-10-05T09:00:00Z',
    submitted_at: '2026-10-05T09:30:00Z',
    approved_at: '2026-10-05T11:00:00Z',
    rejected_at: null,
    rejected_by: null,
    rejection_reason: null,
    cancelled_at: null,
    ...extra,
  }
}

export function makeCreditNote(id: number, extra: Partial<SupplierCreditNote> = {}): SupplierCreditNote {
  return {
    id,
    company_id: 1,
    credit_note_number: `CN-900${id}`,
    credit_note_date: '2026-10-12',
    counterparty: { id: 11, code: 'SUP-DE-RHEIN', name: 'Rhein Steel GmbH', type: 'supplier' },
    supplier_invoice: { id: 301, number: 'RB-7001' },
    currency_code: 'EUR',
    exchange_rate: '0.8650',
    amount_minor: 500000,
    functional_amount_minor: 432500,
    status: 'pending_approval',
    prepared_by: sophie,
    approved_by: null,
    journal: null,
    allowed_actions: [],
    account: { id: 4, code: '5100', name: 'Direct materials' },
    project: null,
    reason: 'Damaged section returned',
    prepared_at: '2026-10-12T09:00:00Z',
    submitted_at: '2026-10-12T09:05:00Z',
    approved_at: null,
    rejected_at: null,
    rejected_by: null,
    rejection_reason: null,
    ...extra,
  }
}

export function makePoLine(extra: Partial<PoLine> = {}): PoLine {
  return {
    id: 701,
    line_number: 1,
    description: 'Structural steel',
    account: { id: 4, code: '5100', name: 'Direct materials' },
    project: { id: 3, code: 'LCT', name: 'Leeds Civic Tower' },
    unit: 'tonne',
    unit_price_minor: 62500,
    ordered_centi: 6400,
    ordered_quantity: '64.00',
    ordered_minor: 4000000,
    received_centi: 4000,
    received_quantity: '40.00',
    received_minor: 2500000,
    invoiced_centi: 1000,
    invoiced_quantity: '10.00',
    invoiced_minor: 625000,
    open_centi: 5400,
    open_quantity: '54.00',
    open_minor: 3375000,
    ...extra,
  }
}

export function makeGrn(extra: Partial<GoodsReceipt> = {}): GoodsReceipt {
  return {
    id: 801,
    company_id: 1,
    grn_number: 'GRN-UK-2026-0001',
    purchase_order_id: 501,
    po_number: 'PO-UK-2026-0050',
    received_date: '2026-10-03',
    received_by: michael,
    delivery_reference: 'DN-4411',
    notes: null,
    created_at: '2026-10-03T15:00:00Z',
    lines: [{ id: 1, line_number: 1, purchase_order_line_id: 701, description: 'Structural steel', quantity_received: '40.00', quantity_received_centi: 4000 }],
    ...extra,
  }
}

export function makePoSummary(id: number, extra: Partial<PurchaseOrderSummary> = {}): PurchaseOrderSummary {
  return {
    id,
    company_id: 1,
    po_number: 'PO-UK-2026-0050',
    supplier: supplierRef,
    currency_code: 'EUR',
    order_date: '2026-09-20',
    expected_delivery_date: '2026-10-10',
    description: 'Steel for level 4',
    status: 'approved',
    total_minor: 4000000,
    open_minor: 3375000,
    prepared_by: hannah,
    approved_by: james,
    allowed_actions: [],
    ...extra,
  }
}

export function makePo(id: number, extra: Partial<PurchaseOrder> = {}): PurchaseOrder {
  return {
    ...makePoSummary(id),
    prepared_at: '2026-09-20T09:00:00Z',
    submitted_at: '2026-09-20T09:10:00Z',
    approved_at: '2026-09-20T10:00:00Z',
    rejected_at: null,
    rejected_by: null,
    rejection_reason: null,
    cancelled_at: null,
    lines: [makePoLine()],
    totals: { ordered_minor: 4000000, received_minor: 2500000, invoiced_minor: 625000, open_minor: 3375000 },
    goods_receipts: [makeGrn()],
    ...extra,
  }
}

const doc = (kind: 'invoice' | 'credit_note', id: number, number: string, amount: number, carrying: number, rate = '0.8650'): PaymentDocument => ({
  id,
  kind,
  number,
  document_date: '2026-10-05',
  due_date: '2026-11-04',
  exchange_rate: rate,
  carrying_rate: rate,
  amount_minor: amount,
  carrying_minor: carrying,
})

export const proposedPayment = (extra: Partial<ProposedPayment> = {}): ProposedPayment => ({
  counterparty_code: 'SUP-DE-RHEIN',
  counterparty_name: 'Rhein Steel GmbH',
  counterparty_type: 'supplier',
  currency_code: 'EUR',
  amount_minor: 4000000,
  payment_rate: '0.8700',
  functional_paid_minor: 3480000,
  carrying_minor: 3460000,
  realised_fx_minor: -20000,
  realised_fx_direction: 'loss',
  invoices: [doc('invoice', 301, 'RB-7001', 4000000, 3460000)],
  credit_notes: [],
  ...extra,
})

export const proposal = (extra: Partial<PaymentProposal> = {}): PaymentProposal => ({
  company_id: 1,
  payment_date: '2026-11-04',
  due_by: '2026-11-30',
  functional_currency: 'GBP',
  payments: [proposedPayment()],
  total_functional_minor: 3480000,
  total_realised_fx_minor: -20000,
  ...extra,
})

export function makeBatchPayment(extra: Partial<BatchPayment> = {}): BatchPayment {
  return {
    id: 1,
    payment_number: 'PAY-UK-3001',
    counterparty: { id: 11, code: 'SUP-DE-RHEIN', name: 'Rhein Steel GmbH', type: 'supplier' },
    currency_code: 'EUR',
    amount_minor: 4000000,
    payment_rate: '0.8700',
    functional_paid_minor: 3480000,
    carrying_amount_minor: 3460000,
    realised_fx_minor: -20000,
    realised_fx_direction: 'loss',
    documents: [doc('invoice', 301, 'RB-7001', 4000000, 3460000)],
    journal: null,
    ...extra,
  }
}

export function makeBatch(id: number, extra: Partial<PaymentBatch> = {}): PaymentBatch {
  return {
    id,
    company_id: 1,
    batch_number: `PB-UK-2026-000${id}`,
    payment_date: '2026-11-04',
    bank_account_id: 11,
    bank_account_code: 'BA-UK-GBP-31',
    bank_gl_account_code: '1010',
    bank_account_name: 'Operating account',
    bank_account_currency: 'GBP',
    currency_code: 'GBP',
    status: 'approved',
    payment_count: 1,
    total_functional_minor: 3480000,
    created_by: sophie,
    approved_by: richard,
    released_by: null,
    allowed_actions: [],
    created_at: '2026-11-03T09:00:00Z',
    submitted_at: '2026-11-03T09:10:00Z',
    approved_at: '2026-11-03T10:00:00Z',
    released_at: null,
    rejected_at: null,
    rejected_by: null,
    rejection_reason: null,
    cancelled_at: null,
    total_realised_fx_minor: -20000,
    payments: [makeBatchPayment()],
    ...extra,
  }
}

export const assignment = (extra: Partial<AssignmentSummary> = {}): AssignmentSummary => ({
  id: 61,
  company_id: 1,
  assignment_number: 'ASG-UK-2026-031',
  contractor: { id: 21, code: 'CON-UK-OKAFOR', name: 'Okafor Groundworks Ltd' },
  project: { id: 3, code: 'LCT', name: 'Leeds Civic Tower' },
  description: 'Groundworks supervision',
  start_date: '2026-09-01',
  end_date: '2026-12-31',
  hourly_rate_minor: 6000,
  currency_code: 'GBP',
  approver: michael,
  status: 'active',
  allowed_actions: [],
  ...extra,
})

export const contractor = (extra: Partial<Contractor> = {}): Contractor => ({
  id: 21,
  company_id: 1,
  code: 'CON-UK-OKAFOR',
  name: 'Okafor Groundworks Ltd',
  contact_name: 'Ada Okafor',
  engagement_type: 'limited_company',
  currency_code: 'GBP',
  payment_terms_days: 14,
  is_active: true,
  allowed_actions: ['edit'],
  created_at: '2026-09-01T09:00:00Z',
  updated_at: '2026-09-01T09:00:00Z',
  assignments: [assignment()],
  balances: [],
  open_documents: [],
  ...extra,
})

export function makeTimesheet(extra: Partial<Timesheet> = {}): Timesheet {
  return {
    id: 71,
    company_id: 1,
    timesheet_number: 'TS-UK-2026-0100',
    assignment: { id: 61, assignment_number: 'ASG-UK-2026-031', contractor: { id: 21, code: 'CON-UK-OKAFOR', name: 'Okafor Groundworks Ltd' }, project: { id: 3, code: 'LCT', name: 'Leeds Civic Tower' }, hourly_rate_minor: 6000, currency_code: 'GBP', approver: michael },
    period_start: '2026-10-05',
    period_end: '2026-10-18',
    submitted_date: '2026-10-19',
    status: 'submitted',
    currency_code: 'GBP',
    hours_submitted: '80.00',
    hours_submitted_centi: 8000,
    hours_approved: null,
    hours_approved_centi: null,
    hours_disputed: null,
    hours_disputed_centi: null,
    submitted_value_minor: 480000,
    approved_payable_minor: 0,
    disputed_value_minor: 0,
    allowed_actions: [],
    recorded_by: hannah,
    recorded_at: '2026-10-19T08:00:00Z',
    approved_by: null,
    approved_at: null,
    dispute_reason: null,
    lines: [
      { id: 1, week_start: '2026-10-05', hours: '40.00', hours_centi: 4000, hours_approved: null, hours_approved_centi: null, hours_disputed: null, hours_disputed_centi: null },
      { id: 2, week_start: '2026-10-12', hours: '40.00', hours_centi: 4000, hours_approved: null, hours_approved_centi: null, hours_disputed: null, hours_disputed_centi: null },
    ],
    self_bill: null,
    journal: null,
    ...extra,
  }
}

export const timesheetSummary = (timesheet: Timesheet): TimesheetSummary => {
  const { recorded_by, recorded_at, approved_by, approved_at, dispute_reason, lines, self_bill, journal, ...rest } = timesheet
  void [recorded_by, recorded_at, approved_by, approved_at, dispute_reason, lines, self_bill, journal]
  return rest
}

export const approvalItem = (extra: Partial<ApprovalItem> = {}): ApprovalItem => ({
  type: 'supplier_invoice',
  id: 302,
  number: 'RB-7002',
  counterparty: 'Rhein Steel GmbH',
  currency_code: 'EUR',
  amount_minor: 1200000,
  action: 'approve',
  submitted_at: '2026-10-06T09:00:00Z',
  ...extra,
})

/** `GET /path?company_id=1&limit=25&offset=0` with a page of `items`. */
export const page = <T>(items: T[], total = items.length) => ({ items, total })
export const LIST = 'company_id=1&limit=25&offset=0'

/** What `GET /settlement-bank-accounts` returns for the company (neutral identifiers; not bar data): active accounts only. */
export const settlementBankAccounts: SettlementBankAccount[] = [
  { id: 12, code: 'BA-UK-GBP-32', name: 'GBP account 12', currency_code: 'GBP', gl_account_code: '1012', is_default: false },
  { id: 11, code: 'BA-UK-GBP-31', name: 'GBP account 11', currency_code: 'GBP', gl_account_code: '1011', is_default: true },
  { id: 13, code: 'BA-UK-EUR-31', name: 'EUR account 13', currency_code: 'EUR', gl_account_code: '1013', is_default: false },
  { id: 14, code: 'BA-UK-USD-31', name: 'USD account 14', currency_code: 'USD', gl_account_code: '1014', is_default: false },
]

/** The mocked route for one `kind` and set of document currencies, filtered the way the server filters (functional or a given currency). */
export function settlementRoute(kind: 'ap_payment' | 'ar_receipt', currencies: string[], functional = 'GBP'): Record<string, { status: number; body: unknown }> {
  const key = `GET /settlement-bank-accounts?company_id=1&kind=${kind}${currencies.map((currency) => `&currency=${currency}`).join('')}`
  const items = settlementBankAccounts.filter((account) => account.currency_code === functional || currencies.includes(account.currency_code))
  return { [key]: { status: 200, body: { items } } }
}
export const settlementRouteKey = (kind: 'ap_payment' | 'ar_receipt', currencies: string[]) => Object.keys(settlementRoute(kind, currencies))[0]!
