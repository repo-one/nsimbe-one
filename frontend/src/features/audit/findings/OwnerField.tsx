import { useResource } from '../../../hooks/useResource'
import { auditApi } from '../../../services/auditApi'
import { FormField } from '../../documents/FormKit'
import { P_FINDINGS_RESPOND } from './findingsCommon'

/**
 * The owner of a finding or an action: a choice among the people who hold `findings.respond` in this entity (the server
 * refuses anyone else with 422 invalid_owner). The list comes from the access report, which needs `access.read`; where
 * the caller lacks it, the user id is typed and the server judges it.
 */
export function OwnerField({
  id,
  companyId,
  label = 'Owner',
  value,
  onChange,
  error,
}: {
  id: string
  companyId: number
  label?: string
  value: string
  onChange: (value: string) => void
  error?: string
}) {
  const resource = useResource(`finding-owners:${companyId}`, (signal) => auditApi.accessUsers(companyId, signal))
  if (resource.status === 'error' || resource.status === 'restricted') {
    return (
      <FormField id={id} label={label} required hint="The list of people needs the access.read permission, so enter the user id. The server accepts only a person who holds findings.respond in this entity." error={error}>
        {(props) => <input {...props} type="text" inputMode="numeric" className="field" value={value} onChange={(event) => onChange(event.target.value)} />}
      </FormField>
    )
  }
  const owners = (resource.data?.items ?? []).filter((user) => user.permissions.includes(P_FINDINGS_RESPOND))
  return (
    <FormField id={id} label={label} required hint="Only people who can respond to findings in this entity are listed." error={error}>
      {(props) => (
        <select {...props} className="field" value={value} disabled={resource.status === 'loading'} onChange={(event) => onChange(event.target.value)}>
          <option value="">{resource.status === 'loading' ? 'Loading people' : 'Choose an owner'}</option>
          {owners.map((user) => (
            <option key={user.user_id} value={String(user.user_id)}>
              {`${user.full_name} (${user.username})`}
            </option>
          ))}
        </select>
      )}
    </FormField>
  )
}
