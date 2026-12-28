import { useAnnouncement } from '../../hooks/useAnnouncer'
import type { Resource } from '../../hooks/useResource'
import type { SettlementBankAccount } from '../../types/ap'
import { FormField } from '../documents/FormKit'
import { bankAccountLabel } from './bankChoice'

/**
 * The bank account select of a payment batch or receipt. While the accounts load, or when the caller may not read them,
 * it says so and the form sends no `bank_account_id` (the server uses the company's operating account).
 */
export function BankAccountSelect({
  id,
  resource,
  allowed,
  value,
  onChange,
  error,
  noun,
  functional,
  reason,
}: {
  id: string
  resource: Resource<{ items: SettlementBankAccount[] }>
  allowed: SettlementBankAccount[]
  value: number | null
  onChange: (id: number) => void
  error?: string
  noun: string
  functional: string
  /** Why the account in force is not the one chosen earlier (see `effectiveBankAccount`), or null. */
  reason?: string | null
}) {
  useAnnouncement(reason ?? null)
  if (resource.status === 'loading') {
    return (
      <div>
        <p className="label">Bank account</p>
        <p className="meta">Loading bank accounts</p>
      </div>
    )
  }
  if (resource.status !== 'success') {
    return (
      <div>
        <p className="label">Bank account</p>
        <p className="meta" role="status">
          {resource.status === 'restricted' ? 'You cannot list bank accounts' : 'Bank accounts could not be loaded'}: the {noun} uses the server's default account, the entity's operating account in {functional}.{' '}
          {resource.status === 'error' ? (
            <button type="button" className="btn-quiet" onClick={resource.retry}>
              Retry loading bank accounts
            </button>
          ) : null}
        </p>
        {error ? (
          <p role="alert" className="mt-1 text-[0.8125rem] font-medium text-danger-700">
            {error}
          </p>
        ) : null}
      </div>
    )
  }
  return (
    <FormField
      id={id}
      label="Bank account"
      required
      error={error}
      hint={reason ?? `Accounts in ${functional} or in the currency of the ${noun}. The default is the entity's operating account in ${functional}.`}
    >
      {(props) =>
        allowed.length === 0 ? (
          <p {...{ id: props.id }} className="font-medium text-danger-700">
            No active bank account can be used for this {noun}.
          </p>
        ) : (
          <select {...props} className="field" value={value ?? ''} onChange={(event) => onChange(Number(event.target.value))}>
            {allowed.map((account) => (
              <option key={account.id} value={account.id}>
                {bankAccountLabel(account)}
              </option>
            ))}
          </select>
        )
      }
    </FormField>
  )
}
