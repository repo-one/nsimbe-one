import { EmptyState } from '../../components/DataState'
import { useIsNarrow } from '../../hooks/useIsNarrow'
import type { TrialBalance, TrialBalanceRow } from '../../types/reporting'
import { Figure } from '../bank/bankUi'
import { useDocLink } from '../documents/documentCommon'
import { GuardedLink } from '../documents/DocumentUi'
import { EMPTY_TITLE } from './reportingCommon'
import { Money } from './reportingUi'

/** The accounts' name, linked to the Day 2 account ledger for the same range (the entries behind the closing figure). */
function AccountCell({ row, tb }: { row: TrialBalanceRow; tb: TrialBalance }) {
  const link = useDocLink()
  return (
    <>
      <GuardedLink permission="gl.ledger.read" to={link('/gl/ledger', { account: row.code, from: tb.date_from, to: tb.date_to })} className="code max-md:inline-flex max-md:min-h-11 max-md:items-center">
        {row.code}
      </GuardedLink>{' '}
      {row.name}
    </>
  )
}

/**
 * The trial balance with opening, period and closing debit and credit columns. "Dr" and "Cr" are in the column headings in
 * words. The closing columns carry the test ids `fs-tb-<account>-dr` and `-cr`, and the totals `fs-tb-total-dr` and `-cr`.
 */
export function TrialBalanceView({ tb }: { tb: TrialBalance }) {
  const narrow = useIsNarrow()
  const code = tb.currency_code
  const empty = tb.rows.every((row) => row.closing_debit_minor === 0 && row.closing_credit_minor === 0 && row.period_debit_minor === 0 && row.period_credit_minor === 0 && row.opening_debit_minor === 0 && row.opening_credit_minor === 0)
  if (empty && !tb.include_zero) {
    return <EmptyState title={EMPTY_TITLE}>Nothing has been posted to the ledger of {tb.company_code} for this view, so every balance is zero. Choose another period, or tick show zero balances to list every account.</EmptyState>
  }
  return (
    <div className="space-y-3">
      {narrow ? (
        <ul aria-label="Trial balance accounts" className="space-y-2" data-testid="tb-list">
          {tb.rows.map((row) => (
            <li key={row.account_id} className="panel min-w-0 p-3" data-testid={`fs-tb-row-${row.code}`}>
              <p className="break-words font-semibold">
                <AccountCell row={row} tb={tb} />
              </p>
              <dl className="mt-2 grid grid-cols-[minmax(0,2fr)_minmax(0,3fr)] gap-x-3 gap-y-1">
                <dt className="meta">Opening debit (Dr)</dt>
                <dd className="text-right">
                  <Money minor={row.opening_debit_minor} code={code} />
                </dd>
                <dt className="meta">Opening credit (Cr)</dt>
                <dd className="text-right">
                  <Money minor={row.opening_credit_minor} code={code} />
                </dd>
                <dt className="meta">Period debit (Dr)</dt>
                <dd className="text-right">
                  <Money minor={row.period_debit_minor} code={code} />
                </dd>
                <dt className="meta">Period credit (Cr)</dt>
                <dd className="text-right">
                  <Money minor={row.period_credit_minor} code={code} />
                </dd>
                <dt className="meta">Closing debit (Dr)</dt>
                <dd className="text-right font-semibold">
                  <Money minor={row.closing_debit_minor} code={code} testId={`fs-tb-${row.code}-dr`} />
                </dd>
                <dt className="meta">Closing credit (Cr)</dt>
                <dd className="text-right font-semibold">
                  <Money minor={row.closing_credit_minor} code={code} testId={`fs-tb-${row.code}-cr`} />
                </dd>
              </dl>
            </li>
          ))}
        </ul>
      ) : (
        <div className="table-region" role="region" aria-label="Trial balance" tabIndex={0} data-testid="tb-table">
          <table className="table">
            <caption className="sr-only">{`Trial balance in ${code}: opening, period and closing debit (Dr) and credit (Cr)`}</caption>
            <thead>
              <tr>
                <th scope="col" rowSpan={2}>
                  Account
                </th>
                <th scope="colgroup" colSpan={2} className="text-center">
                  Opening
                </th>
                <th scope="colgroup" colSpan={2} className="text-center">
                  Period
                </th>
                <th scope="colgroup" colSpan={2} className="text-center">
                  Closing
                </th>
              </tr>
              <tr>
                {['Opening', 'Period', 'Closing'].flatMap((group) => [
                  <th key={`${group}-dr`} scope="col" className="text-right">
                    {group} debit (Dr)
                  </th>,
                  <th key={`${group}-cr`} scope="col" className="text-right">
                    {group} credit (Cr)
                  </th>,
                ])}
              </tr>
            </thead>
            <tbody>
              {tb.rows.map((row) => (
                <tr key={row.account_id} data-testid={`fs-tb-row-${row.code}`}>
                  <th scope="row" className="sticky-col">
                    <AccountCell row={row} tb={tb} />
                  </th>
                  <td className="text-right">
                    <Money minor={row.opening_debit_minor} code={code} />
                  </td>
                  <td className="text-right">
                    <Money minor={row.opening_credit_minor} code={code} />
                  </td>
                  <td className="text-right">
                    <Money minor={row.period_debit_minor} code={code} />
                  </td>
                  <td className="text-right">
                    <Money minor={row.period_credit_minor} code={code} />
                  </td>
                  <td className="text-right">
                    <Money minor={row.closing_debit_minor} code={code} testId={`fs-tb-${row.code}-dr`} />
                  </td>
                  <td className="text-right">
                    <Money minor={row.closing_credit_minor} code={code} testId={`fs-tb-${row.code}-cr`} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <dl aria-label="Trial balance totals" className="panel p-3">
        <Figure term="Total closing debits (Dr)" strong>
          <Money minor={tb.closing_debit_total_minor} code={code} testId="fs-tb-total-dr" strong />
        </Figure>
        <Figure term="Total closing credits (Cr)" strong>
          <Money minor={tb.closing_credit_total_minor} code={code} testId="fs-tb-total-cr" strong />
        </Figure>
        <Figure term="Total opening debits (Dr) and credits (Cr)">
          <Money minor={tb.opening_debit_total_minor} code={code} /> Dr, <Money minor={tb.opening_credit_total_minor} code={code} /> Cr
        </Figure>
        <Figure term="Total period debits (Dr) and credits (Cr)">
          <Money minor={tb.period_debit_total_minor} code={code} /> Dr, <Money minor={tb.period_credit_total_minor} code={code} /> Cr
        </Figure>
      </dl>
    </div>
  )
}
