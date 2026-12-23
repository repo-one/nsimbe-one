import { useEntity } from '../../app/entity-context'
import { EntityHome } from './EntityHome'
import { GroupHome } from './GroupHome'

export function FinanceHome() {
  const { company, isGroup } = useEntity()
  if (isGroup) return <GroupHome />
  if (!company) return null
  return <EntityHome company={company} />
}
