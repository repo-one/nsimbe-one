import type { SettlementBankAccount } from '../../types/ap'

/**
 * `GET /settlement-bank-accounts` already lists only the active accounts of the company that the server accepts for the
 * kind of document (functional currency, or the given document currency). A batch with several document currencies must
 * satisfy every one of them, so the list is narrowed again here to the currencies of the current selection.
 */
export function allowedBankAccounts(accounts: readonly SettlementBankAccount[], functional: string, documentCurrencies: readonly string[]): SettlementBankAccount[] {
  return accounts.filter((account) => documentCurrencies.every((currency) => account.currency_code === functional || account.currency_code === currency))
}

export interface BankSelection {
  account: SettlementBankAccount | null
  /** Why the account the user (or the draft) had is not the one in force, or null. */
  reason: string | null
}

/**
 * The account in force: the user's choice while it is still allowed, otherwise the server's `is_default` account (else
 * the first allowed). When a choice is replaced, `reason` says why in words.
 */
export function effectiveBankAccount(
  allowed: readonly SettlementBankAccount[],
  all: readonly SettlementBankAccount[],
  chosenId: number | null,
  functional: string,
  documentCurrencies: readonly string[],
  noun: string,
): BankSelection {
  const chosen = chosenId === null ? undefined : allowed.find((account) => account.id === chosenId)
  if (chosen) return { account: chosen, reason: null }
  const account = allowed.find((item) => item.is_default) ?? allowed[0] ?? null
  if (chosenId === null) return { account, reason: null }
  const previous = all.find((item) => item.id === chosenId)
  const instead = account ? `${account.code} is selected instead.` : 'No other bank account can be used.'
  const accepted =
    documentCurrencies.length > 1 ? `${functional} (this ${noun} covers ${documentCurrencies.join(' and ')})` : Array.from(new Set([functional, ...documentCurrencies])).join(' or ')
  if (previous) return { account, reason: `${previous.code} (${previous.currency_code}) cannot be used for this ${noun}: its currency is not ${accepted}. ${instead}` }
  return { account, reason: `The bank account chosen earlier cannot be used for this ${noun}: it is inactive or its currency is not ${accepted}. ${instead}` }
}

/** "BA-UK-GBP-01 - Operating account (GBP)". */
export function bankAccountLabel(account: Pick<SettlementBankAccount, 'code' | 'name' | 'currency_code'>): string {
  return `${account.code} - ${account.name} (${account.currency_code})`
}

/** Server error codes that belong to the bank account select. */
export const BANK_CODE_FIELDS: Record<string, string> = {
  bank_currency_mismatch: 'bank_account_id',
  unknown_bank_account: 'bank_account_id',
}
