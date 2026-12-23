import { useMemo } from 'react'
import { useEntity } from '../../app/entity-context'
import { EmptyState, ResourceView } from '../../components/DataState'
import { PageHeader } from '../../components/PageHeader'
import { useAnnouncement } from '../../hooks/useAnnouncer'
import { useResource } from '../../hooks/useResource'
import { api } from '../../services/api'
import { plural } from '../../services/format'
import type { Company, Department } from '../../types/api'

interface TreeRow {
  department: Department
  depth: number
}

/** Depth-first walk of the reporting lines, siblings ordered by code. */
function buildTree(departments: Department[]): TreeRow[] {
  const ids = new Set(departments.map((department) => department.id))
  const children = new Map<number | null, Department[]>()
  for (const department of departments) {
    const parentId = department.parent && ids.has(department.parent.id) ? department.parent.id : null
    children.set(parentId, [...(children.get(parentId) ?? []), department])
  }
  const rows: TreeRow[] = []
  const seen = new Set<number>()
  const visit = (parentId: number | null, depth: number) => {
    const siblings = [...(children.get(parentId) ?? [])].sort((a, b) => a.code.localeCompare(b.code))
    for (const department of siblings) {
      if (seen.has(department.id)) continue
      seen.add(department.id)
      rows.push({ department, depth })
      visit(department.id, depth + 1)
    }
  }
  visit(null, 0)
  return rows
}

function CostCentreList({ department, companies, showEntity }: { department: Department; companies: Company[]; showEntity: boolean }) {
  if (department.cost_centres.length === 0) return <span className="meta">None in scope</span>
  const entities = companies
    .map((company) => ({ company, items: department.cost_centres.filter((item) => item.company_id === company.id) }))
    .filter((entry) => entry.items.length > 0)
  return (
    <div className="space-y-1">
      {entities.map(({ company, items }) => (
        <div key={company.id}>
          {showEntity ? (
            <p className="meta">
              {company.code} ({items.length})
            </p>
          ) : null}
          <ul>
            {items.map((item) => (
              <li key={item.id}>
                <span className="code">{item.code}</span> {item.name}
              </li>
            ))}
          </ul>
        </div>
      ))}
    </div>
  )
}

function DepartmentsTable({ departments }: { departments: Department[] }) {
  const { companies, company, isGroup } = useEntity()
  const rows = useMemo(() => buildTree(departments), [departments])
  const scope = isGroup ? 'all accessible entities' : (company?.code ?? '')
  return (
    <div className="table-region" role="region" aria-label="Departments" tabIndex={0}>
      <table className="table">
        <caption className="sr-only">{`Department reporting lines and cost centres for ${scope}`}</caption>
        <thead>
          <tr>
            <th scope="col">Department</th>
            <th scope="col">Reports to</th>
            <th scope="col">Cost centres ({isGroup ? 'by entity' : company?.code})</th>
          </tr>
        </thead>
        <tbody>
          {rows.map(({ department, depth }) => (
            <tr key={department.id}>
              <th scope="row" className="sticky-col" style={{ paddingLeft: `${0.75 + depth * 1.25}rem` }}>
                <span className="code">{department.code}</span> {department.name}
                {department.description ? <span className="meta block font-normal">{department.description}</span> : null}
              </th>
              <td>{department.parent ? department.parent.name : <span className="meta">Top of structure</span>}</td>
              <td>
                <CostCentreList department={department} companies={companies} showEntity={isGroup} />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

export function OrganisationPage() {
  const { company, isGroup } = useEntity()
  const resource = useResource(`departments:${company?.id ?? 'all'}`, (signal) => api.departments(company?.id, signal))
  useAnnouncement(resource.status === 'success' ? `${plural(resource.data?.length ?? 0, 'department')} loaded` : null)
  return (
    <>
      <PageHeader title="Organisation">
        Departments are group-wide and report up the structure shown. Cost centres belong to one entity.{' '}
        {isGroup ? 'Showing every entity you can access.' : `Showing cost centres for ${company?.code}.`}
      </PageHeader>
      <ResourceView resource={resource} what="departments">
        {(departments) =>
          departments.length === 0 ? <EmptyState title="No departments are defined" /> : <DepartmentsTable departments={departments} />
        }
      </ResourceView>
    </>
  )
}
